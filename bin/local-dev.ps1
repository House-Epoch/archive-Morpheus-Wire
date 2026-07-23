[CmdletBinding()]
param(
    [ValidateSet('all', 'no-sidecar', 'worker', 'gateway', 'studio', 'sidecar', 'web')]
    [string]$Mode = 'all'
)

$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
Set-Location $repo

function Import-DotEnv([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path)) { return }
    foreach ($line in Get-Content -LiteralPath $Path) {
        if ($line -match '^\s*#' -or $line -match '^\s*$') { continue }
        if ($line -match '^\s*([A-Za-z_][A-Za-z0-9_]*)=(.*)$') {
            $name = $Matches[1]
            $value = $Matches[2]
            if ($value.Length -ge 2 -and (($value[0] -eq '"' -and $value[$value.Length - 1] -eq '"') -or ($value[0] -eq "'" -and $value[$value.Length - 1] -eq "'"))) {
                $value = $value.Substring(1, $value.Length - 2)
            }
            [Environment]::SetEnvironmentVariable($name, $value, 'Process')
        }
    }
}

Import-DotEnv (Join-Path $repo '.env')
Import-DotEnv (Join-Path $repo '.env.local')

# Spatial is an opt-in product path while its quality is being evaluated.
# Keep explicit dotenv values, but default every local service to the
# non-spatial path when these keys are left unset.
if ([string]::IsNullOrWhiteSpace($env:MORPHEUSWIRE_LOCATION_PREVIS)) { $env:MORPHEUSWIRE_LOCATION_PREVIS = 'off' }
if ([string]::IsNullOrWhiteSpace($env:MORPHEUSWIRE_PREFERRED_SPATIAL)) { $env:MORPHEUSWIRE_PREFERRED_SPATIAL = '0' }
if ([string]::IsNullOrWhiteSpace($env:MORPHEUSWIRE_NATIVE3D_REQUIRED)) { $env:MORPHEUSWIRE_NATIVE3D_REQUIRED = '0' }
if ([string]::IsNullOrWhiteSpace($env:MORPHEUSWIRE_REQUIRE_FRAME_SPATIAL_REFERENCE)) { $env:MORPHEUSWIRE_REQUIRE_FRAME_SPATIAL_REFERENCE = '0' }

# Story Atom submodule powers the default story engine (subprocess, not import).
$storyAtomInit = Join-Path $repo 'vendors\story_atom\storyatom\__init__.py'
if (-not (Test-Path -LiteralPath $storyAtomInit)) {
    Write-Host 'vendors/story_atom not initialized; running git submodule update --init vendors/story_atom ...'
    git -C $repo submodule update --init vendors/story_atom
    if (-not (Test-Path -LiteralPath $storyAtomInit)) {
        throw 'vendors/story_atom is still empty after submodule init. See docs/VENDORS.md (private repo access required).'
    }
}

if ([string]::IsNullOrWhiteSpace($env:SUPABASE_URL) -or [string]::IsNullOrWhiteSpace($env:SUPABASE_SERVICE_ROLE_KEY)) {
    throw 'SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY must be configured in .env or .env.local.'
}

# Local deployment-parity defaults. Durable application state remains in Supabase.
$env:MORPHEUSWIRE_DOTENV_LOADED = '1'
$env:MORPHEUSWIRE_LOCAL_DEV = '1'
$env:SCREENWIRE_LOCAL_DEV = '1'
$env:MORPHEUSWIRE_LOCAL_ALLOW_QUEUE_CLAIMS = '1'
$env:SCREENWIRE_LOCAL_ALLOW_QUEUE_CLAIMS = '1'
$env:MORPHEUSWIRE_WORKER_ORIGIN = 'local-dev'
$env:SCREENWIRE_WORKER_ORIGIN = 'local-dev'
$env:MORPHEUSWIRE_WORKER_NAME = if ($env:MORPHEUSWIRE_WORKER_NAME) { $env:MORPHEUSWIRE_WORKER_NAME } else { "local-$env:USERNAME-$env:COMPUTERNAME-worker" }
$env:SCREENWIRE_WORKER_NAME = $env:MORPHEUSWIRE_WORKER_NAME
$env:SW_PORT = '8002'
$env:WEB_PORT = '3000'
$env:STUDIO_PORT = '5173'
$env:SW_SERVER_URL = 'http://127.0.0.1:8002'
$env:VITE_API_URL = 'http://localhost:3000'
$env:MORPHEUSWIRE_WORKER_HEALTH_PORT = '8001'

$localData = if ($env:MORPHEUSWIRE_LOCAL_DATA_DIR) { $env:MORPHEUSWIRE_LOCAL_DATA_DIR } else { Join-Path $env:USERPROFILE '.morpheuswire-local-data' }
$env:MORPHEUSWIRE_LOCAL_DATA_DIR = $localData
$env:SCREENWIRE_LOCAL_DATA_DIR = $localData
$env:MORPHEUSWIRE_PROJECTS_ROOT = Join-Path $localData 'projects'
$env:SCREENWIRE_PROJECTS_ROOT = $env:MORPHEUSWIRE_PROJECTS_ROOT
$env:MORPHEUSWIRE_LOG_DIR = Join-Path $localData 'logs'
$env:SCREENWIRE_LOG_DIR = $env:MORPHEUSWIRE_LOG_DIR
$env:TMPDIR = Join-Path $localData 'tmp'
$env:TMP = $env:TMPDIR
$env:TEMP = $env:TMPDIR
New-Item -ItemType Directory -Force -Path $env:MORPHEUSWIRE_PROJECTS_ROOT, $env:MORPHEUSWIRE_LOG_DIR, $env:TMPDIR | Out-Null

$centralLogDir = Join-Path $env:USERPROFILE 'Dropbox\01-Central-Docs\morpheus-wire\logs'
New-Item -ItemType Directory -Force -Path $centralLogDir | Out-Null
$stamp = Get-Date -Format 'yyyyMMdd-HHmmssfff'
$python = Join-Path $repo '.venv\Scripts\python.exe'
$studioDir = Join-Path $repo 'apps\morpheus-studio'

if (-not (Test-Path -LiteralPath $python)) {
    throw "Missing virtualenv Python: $python"
}

function Test-Port([int]$Port) {
    $match = netstat -ano | Select-String -Pattern (":$Port\s+.*LISTENING")
    return $null -ne $match
}

function Start-Role([string]$Name, [string]$File, [string[]]$Arguments, [string]$WorkingDirectory, [int]$Port) {
    if ($Port -gt 0 -and (Test-Port $Port)) {
        Write-Host "[local-dev] $Name already listening on :$Port - reusing it"
        return
    }

    $stdout = Join-Path $centralLogDir ("${stamp}_${Name}.out.log")
    $stderr = Join-Path $centralLogDir ("${stamp}_${Name}.err.log")
    $process = Start-Process -FilePath $File -ArgumentList $Arguments -WorkingDirectory $WorkingDirectory -RedirectStandardOutput $stdout -RedirectStandardError $stderr -WindowStyle Hidden -PassThru
    Write-Host "[local-dev] Started $Name (PID $($process.Id)); logs: $stdout"
}

function Start-Sidecar {
    $env:MORPHEUSWIRE_SERVICE_ROLE = 'web'
    $env:SCREENWIRE_SERVICE_ROLE = 'web'
    $env:PORT = $env:SW_PORT
    Start-Role 'sidecar' $python @('-m', 'web.sidecar_app') $repo ([int]$env:SW_PORT)
}

function Start-Worker {
    $env:MORPHEUSWIRE_SERVICE_ROLE = 'worker'
    $env:SCREENWIRE_SERVICE_ROLE = 'worker'
    $env:PORT = $env:MORPHEUSWIRE_WORKER_HEALTH_PORT
    Start-Role 'worker' $python @('workers\supabase_pipeline_worker.py') $repo ([int]$env:MORPHEUSWIRE_WORKER_HEALTH_PORT)
}

function Start-Gateway {
    $env:MORPHEUSWIRE_SERVICE_ROLE = 'web'
    $env:SCREENWIRE_SERVICE_ROLE = 'web'
    $env:PORT = $env:WEB_PORT
    Start-Role 'gateway' $python @('-m', 'web.gateway') $repo ([int]$env:WEB_PORT)
}

function Start-Studio {
    if (-not (Test-Path -LiteralPath (Join-Path $studioDir 'package.json'))) {
        Write-Warning "Studio package missing at $studioDir; skipping."
        return
    }
    if (-not (Test-Path -LiteralPath (Join-Path $studioDir 'node_modules'))) {
        Write-Warning "Studio node_modules missing; run npm ci in $studioDir."
        return
    }
    $npm = (Get-Command npm.cmd -ErrorAction Stop).Source
    Start-Role 'studio' $npm @('run', 'dev:web') $studioDir ([int]$env:STUDIO_PORT)
}

Write-Host "[local-dev] mode=$Mode gateway=:$($env:WEB_PORT) studio=:$($env:STUDIO_PORT) sidecar=:$($env:SW_PORT) worker_health=:$($env:MORPHEUSWIRE_WORKER_HEALTH_PORT)"
Write-Host "[local-dev] worker=$($env:MORPHEUSWIRE_WORKER_NAME) origin=$($env:MORPHEUSWIRE_WORKER_ORIGIN) live_queue_claims=1"

switch ($Mode) {
    'all' {
        Start-Sidecar
        Start-Sleep -Seconds 2
        Start-Worker
        Start-Gateway
        Start-Sleep -Seconds 1
        Start-Studio
    }
    'no-sidecar' {
        Start-Worker
        Start-Gateway
        Start-Sleep -Seconds 1
        Start-Studio
    }
    'worker' { Start-Worker }
    'gateway' { Start-Gateway }
    'studio' { Start-Studio }
    'sidecar' { Start-Sidecar }
    'web' { Start-Sidecar }
}

Write-Host '[local-dev] Launch complete.'
Write-Host '           Studio:  http://127.0.0.1:5173/?surface=studio'
Write-Host '           Gateway: http://127.0.0.1:3000'
Write-Host '           Worker:  http://127.0.0.1:8001/health'
