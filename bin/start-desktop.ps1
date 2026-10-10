[CmdletBinding()]
param(
    [switch]$Dev,
    [switch]$Relaunch,
    [int]$Port = 0
)

$repo = Split-Path -Parent $PSScriptRoot
$studioDir = Join-Path $repo 'apps\morpheus-studio'
$relaunchScript = Join-Path $PSScriptRoot 'relaunch-servers.ps1'

Write-Host "==========================================" -ForegroundColor Cyan
Write-Host "   Morpheus Studio - Local Desktop App   " -ForegroundColor Cyan
Write-Host "==========================================" -ForegroundColor Cyan

$env:MORPHEUSWIRE_LOCAL_DEV = "1"
$env:MORPHEUSWIRE_LOCAL_DEV_AUTH = "1"
$env:MORPHEUSWIRE_SERVICE_ROLE = "local"
$env:MORPHEUSWIRE_ALLOW_UNCONFIGURED_SUPABASE = "1"
$env:MORPHEUSWIRE_LOCAL_PIPELINE_EXECUTION = "1"

if ($Relaunch) {
    & powershell -NoLogo -NoProfile -ExecutionPolicy Bypass -File $relaunchScript -RestartApp
    exit $LASTEXITCODE
}

if (-not (Test-Path (Join-Path $studioDir 'node_modules'))) {
    Write-Host "Installing dependencies in $studioDir..."
    Push-Location $studioDir
    npm install
    Pop-Location
}

# Read settings for configured port
$settingsFile = Join-Path $env:USERPROFILE '.morpheuswire\settings.json'
$vitePort = 5173
if (Test-Path -LiteralPath $settingsFile) {
    try {
        $cfg = Get-Content -LiteralPath $settingsFile -Raw -Encoding UTF8 | ConvertFrom-Json
        if ($cfg.servers.vitePort) { $vitePort = [int]$cfg.servers.vitePort }
    } catch {}
}
if ($Port -gt 0) { $vitePort = $Port }

# Start Vite dev server in background if not already running on :$vitePort
$viteListening = netstat -ano | Select-String ":$vitePort\s+.*LISTENING"
if (-not $viteListening) {
    Write-Host "[Desktop] Starting local servers via relauncher..." -ForegroundColor Cyan
    & powershell -NoLogo -NoProfile -ExecutionPolicy Bypass -File $relaunchScript -OnlyServers -Port $vitePort
} else {
    Write-Host "[Desktop] Vite dev server already running on :$vitePort" -ForegroundColor Green
}

Write-Host "[Desktop] Launching Electron Desktop Window..." -ForegroundColor Green
Push-Location $studioDir
$env:VITE_DEV_SERVER_URL = "http://localhost:$vitePort"
& npx electron electron/main.cjs
Pop-Location
