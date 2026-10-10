[CmdletBinding()]
param(
    [ValidateSet('all', 'ui', 'no-sidecar', 'worker', 'gateway', 'studio', 'sidecar', 'web')]
    [string]$Mode = 'all',
    [switch]$OpenBrowser,
    [ValidateRange(0, 65535)]
    [int]$SidecarPort = 0,
    [ValidateRange(0, 65535)]
    [int]$GatewayPort = 0,
    [ValidateRange(0, 65535)]
    [int]$StudioPort = 0,
    [ValidateRange(0, 65535)]
    [int]$WorkerHealthPort = 0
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
# Queue admission and automatic continuation require the same real build ID.
$localBuildRevision = (git -C $repo rev-parse HEAD).Trim()
if ($LASTEXITCODE -ne 0 -or $localBuildRevision -notmatch '^[0-9a-f]{40}$') {
    throw 'Local parity requires a checked-out Git revision.'
}
$env:MORPHEUSWIRE_BUILD_REVISION = $localBuildRevision
if ([string]::IsNullOrWhiteSpace($env:DEEPSEEK_API) -and -not [string]::IsNullOrWhiteSpace($env:DEEPSEEK_API_KEY)) {
    $env:DEEPSEEK_API = $env:DEEPSEEK_API_KEY
}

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
        throw 'vendors/story_atom is still empty after submodule init. See docs/01-architecture/Story Atom Runner.md (private repo access required).'
    }
}

# The Electron/Vite studio is local-only: it uses local project files and the
# SQLite workspace catalog and must start without cloud credentials. The other
# modes are the legacy hosted gateway/worker stack and retain their own
# provider requirements until that stack is retired separately.
if ($Mode -ne 'studio' -and
    ([string]::IsNullOrWhiteSpace($env:SUPABASE_URL) -or
     [string]::IsNullOrWhiteSpace($env:SUPABASE_SERVICE_ROLE_KEY))) {
    throw 'Cloud gateway/worker modes require SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY; use -Mode studio for the local Electron/Vite app.'
}

# Local launcher defaults for the legacy gateway/worker modes. The Electron
# studio's durable state is local project files plus the SQLite workspace
# catalog; these environment defaults do not participate in studio mode.
# Do not set MORPHEUSWIRE_LOCAL_DEV — it no longer changes workflow, and leftover
# copies in .env.local must not be treated as a second architecture.
$env:MORPHEUSWIRE_DOTENV_LOADED = '1'
# Local integration runs exercise the same post-paid item authorization fence
# as production. Without this explicit parity default, a reused/legacy sidecar
# can approve a gate without creating the database authorization that a
# per-item production worker requires, making valid Story Atom output look like
# a downstream render failure.
if ([string]::IsNullOrWhiteSpace($env:MORPHEUSWIRE_MEDIA_BILLING_MODE)) {
    $env:MORPHEUSWIRE_MEDIA_BILLING_MODE = 'per_item'
}
$workerOrigin = if (-not [string]::IsNullOrWhiteSpace($env:MORPHEUSWIRE_WORKER_ORIGIN)) {
    $env:MORPHEUSWIRE_WORKER_ORIGIN
} elseif (-not [string]::IsNullOrWhiteSpace($env:SCREENWIRE_WORKER_ORIGIN)) {
    $env:SCREENWIRE_WORKER_ORIGIN
} else {
    'local-dev'
}
$env:MORPHEUSWIRE_WORKER_ORIGIN = $workerOrigin
$env:SCREENWIRE_WORKER_ORIGIN = $workerOrigin
$env:MORPHEUSWIRE_WORKER_NAME = if ($env:MORPHEUSWIRE_WORKER_NAME) { $env:MORPHEUSWIRE_WORKER_NAME } else { "local-$env:USERNAME-$env:COMPUTERNAME-worker" }
$env:SCREENWIRE_WORKER_NAME = $env:MORPHEUSWIRE_WORKER_NAME

function Resolve-Port([int]$ParameterValue, [string]$EnvironmentValue, [int]$DefaultValue) {
    if ($ParameterValue -gt 0) { return $ParameterValue }
    if (-not [string]::IsNullOrWhiteSpace($EnvironmentValue)) {
        $parsed = 0
        if (-not [int]::TryParse($EnvironmentValue, [ref]$parsed) -or $parsed -lt 1 -or $parsed -gt 65535) {
            throw "Invalid local-dev port: $EnvironmentValue"
        }
        return $parsed
    }
    return $DefaultValue
}

# Sidecar runs on 8002 locally, NOT the 8000 that web/sidecar_app.py and
# SW_SERVER_URL default to. 8000 is a popular port and something else usually
# owns it on a developer box -- on this machine Docker Desktop
# (com.docker.backend.exe) has held it since 2026-08-14 and answers /health with
# a 200, so a health check "passes" while every sidecar call actually reaches
# Docker. That is the confusing half of "dev servers won't connect"; the other
# half was the gateway defaulting to 8000 too (see web/gateway.py).
#
# SW_SERVER_URL is set from this port below, so the 8000 default never applies
# locally. Production is unaffected: Railway's worker sets SW_PORT=8000 itself.
$env:SW_PORT = [string](Resolve-Port $SidecarPort $env:SW_PORT 8002)
$env:WEB_PORT = [string](Resolve-Port $GatewayPort $env:WEB_PORT 3000)
$env:STUDIO_PORT = [string](Resolve-Port $StudioPort $env:STUDIO_PORT 5173)
$env:MORPHEUSWIRE_WORKER_HEALTH_PORT = [string](Resolve-Port $WorkerHealthPort $env:MORPHEUSWIRE_WORKER_HEALTH_PORT 8001)
if ($SidecarPort -gt 0 -or [string]::IsNullOrWhiteSpace($env:SW_SERVER_URL)) { $env:SW_SERVER_URL = "http://127.0.0.1:$($env:SW_PORT)" }
if ($GatewayPort -gt 0 -or [string]::IsNullOrWhiteSpace($env:VITE_API_URL)) { $env:VITE_API_URL = "http://127.0.0.1:$($env:WEB_PORT)" }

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

# Logs live beside the repo by default. They used to go only to a Dropbox
# folder, which meant a machine without that path (or with the sync client
# holding a handle) lost the one record of why a hidden service failed to boot.
# Set MORPHEUSWIRE_DEV_LOG_DIR to override; the Dropbox path still works if you
# point at it.
$centralLogDir = if ($env:MORPHEUSWIRE_DEV_LOG_DIR) {
    $env:MORPHEUSWIRE_DEV_LOG_DIR
} else {
    Join-Path $repo '.dev-logs'
}
try {
    New-Item -ItemType Directory -Force -Path $centralLogDir -ErrorAction Stop | Out-Null
} catch {
    $centralLogDir = Join-Path $repo '.dev-logs'
    New-Item -ItemType Directory -Force -Path $centralLogDir | Out-Null
    Write-Warning "[local-dev] log dir unavailable; falling back to $centralLogDir"
}
$stamp = Get-Date -Format 'yyyyMMdd-HHmmssfff'
$pythonCandidates = @(
    (Join-Path $repo '.venv\Scripts\python.exe'),
    (Join-Path $repo 'venv\Scripts\python.exe')
)
$python = $pythonCandidates | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
if (-not $python) {
    $python = (Get-Command python.exe -ErrorAction SilentlyContinue).Source
}
$studioDir = Join-Path $repo 'apps\morpheus-studio'

if (-not $python) {
    throw 'Python was not found. Create .venv, venv, or put python.exe on PATH.'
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

function Wait-HttpService([string]$Name, [string]$Url, [int]$TimeoutSeconds = 60) {
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    do {
        try {
            $response = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 3
            if ($response.StatusCode -ge 200 -and $response.StatusCode -lt 400) {
                Write-Host "[local-dev] $Name ready: $Url"
                return
            }
        } catch {
            Start-Sleep -Milliseconds 500
        }
    } while ((Get-Date) -lt $deadline)
    throw "Timed out waiting for $Name at $Url. Check the local-dev logs above."
}

function Start-Sidecar {
    $env:MORPHEUSWIRE_SERVICE_ROLE = 'web'
    $env:SCREENWIRE_SERVICE_ROLE = 'web'
    $env:PORT = $env:SW_PORT
    Start-Role 'sidecar' $python @('-m', 'web.sidecar_app') $repo ([int]$env:SW_PORT)
    Wait-HttpService 'sidecar' "http://127.0.0.1:$($env:SW_PORT)/health"
    $identity = Invoke-RestMethod -Uri "http://127.0.0.1:$($env:SW_PORT)/health" -TimeoutSec 5
    $expectedOrigin = [string]$env:MORPHEUSWIRE_WORKER_ORIGIN
    $expectedBilling = [string]$env:MORPHEUSWIRE_MEDIA_BILLING_MODE
    if (
        -not [bool]$identity.localDev -or
        [string]$identity.workerOrigin -ne $expectedOrigin -or
        [string]$identity.mediaBillingMode -ne $expectedBilling
    ) {
        throw (
            "Sidecar identity mismatch on :$($env:SW_PORT). " +
            "Expected localDev=true, workerOrigin=$expectedOrigin, " +
            "mediaBillingMode=$expectedBilling; got localDev=$($identity.localDev), " +
            "workerOrigin=$($identity.workerOrigin), " +
            "mediaBillingMode=$($identity.mediaBillingMode). " +
            "Choose a free -SidecarPort or stop the stale listener."
        )
    }
}

function Start-Worker {
    $env:MORPHEUSWIRE_SERVICE_ROLE = 'worker'
    $env:SCREENWIRE_SERVICE_ROLE = 'worker'
    $env:PORT = $env:MORPHEUSWIRE_WORKER_HEALTH_PORT
    Start-Role 'worker' $python @('workers\supabase_pipeline_worker.py') $repo ([int]$env:MORPHEUSWIRE_WORKER_HEALTH_PORT)
    Wait-HttpService 'worker' "http://127.0.0.1:$($env:MORPHEUSWIRE_WORKER_HEALTH_PORT)/health"
    $workerIdentity = Invoke-RestMethod -Uri "http://127.0.0.1:$($env:MORPHEUSWIRE_WORKER_HEALTH_PORT)/health" -TimeoutSec 5
    if ([string]$workerIdentity.workerRevision -ne $localBuildRevision.Substring(0, 12)) {
        throw "Worker on :$($env:MORPHEUSWIRE_WORKER_HEALTH_PORT) has a different build revision. Stop the stale listener and restart the local stack."
    }
}

function Start-Gateway {
    $env:MORPHEUSWIRE_SERVICE_ROLE = 'web'
    $env:SCREENWIRE_SERVICE_ROLE = 'web'
    $env:PORT = $env:WEB_PORT
    Start-Role 'gateway' $python @('-m', 'web.gateway') $repo ([int]$env:WEB_PORT)
    Wait-HttpService 'gateway' "http://127.0.0.1:$($env:WEB_PORT)/healthz"
    $gatewayIdentity = Invoke-RestMethod -Uri "http://127.0.0.1:$($env:WEB_PORT)/version" -TimeoutSec 5
    if ([string]$gatewayIdentity.commit -ne $localBuildRevision.Substring(0, 12)) {
        throw "Gateway on :$($env:WEB_PORT) has a different build revision. Stop the stale listener and restart the local stack."
    }
}

function Start-Studio {
    if (-not (Test-Path -LiteralPath (Join-Path $studioDir 'package.json'))) {
        Write-Warning "Studio package missing at $studioDir; skipping."
        return
    }
    if (-not (Test-Path -LiteralPath (Join-Path $studioDir 'node_modules'))) {
        throw "Studio node_modules missing; run npm ci in $studioDir."
    }
    $npm = (Get-Command npm.cmd -ErrorAction Stop).Source
    Start-Role 'studio' $npm @('run', 'dev:web') $studioDir ([int]$env:STUDIO_PORT)
    Wait-HttpService 'studio' "http://127.0.0.1:$($env:STUDIO_PORT)/?surface=studio" 90
}

Write-Host "[local-dev] mode=$Mode gateway=:$($env:WEB_PORT) studio=:$($env:STUDIO_PORT) sidecar=:$($env:SW_PORT) worker_health=:$($env:MORPHEUSWIRE_WORKER_HEALTH_PORT)"
Write-Host "[local-dev] worker=$($env:MORPHEUSWIRE_WORKER_NAME) origin=$($env:MORPHEUSWIRE_WORKER_ORIGIN) (claims jobs for this origin)"

switch ($Mode) {
    'all' {
        Start-Sidecar
        Start-Sleep -Seconds 2
        Start-Worker
        Start-Gateway
        Start-Sleep -Seconds 1
        Start-Studio
    }
    'ui' {
        Start-Sidecar
        Start-Gateway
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
Write-Host "           Studio:  http://127.0.0.1:$($env:STUDIO_PORT)/?surface=studio"
Write-Host "           Gateway: http://127.0.0.1:$($env:WEB_PORT)"
Write-Host "           Worker:  http://127.0.0.1:$($env:MORPHEUSWIRE_WORKER_HEALTH_PORT)/health"

if ($OpenBrowser -and $Mode -in @('all', 'ui', 'studio', 'no-sidecar')) {
    Start-Process "http://127.0.0.1:$($env:STUDIO_PORT)/?surface=studio"
}
