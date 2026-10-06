[CmdletBinding()]
param(
    [switch]$Dev
)

$repo = Split-Path -Parent $PSScriptRoot
$studioDir = Join-Path $repo 'apps\morpheus-studio'

Write-Host "=========================================="
Write-Host "   Morpheus Studio - Local Desktop App   "
Write-Host "=========================================="

if (-not (Test-Path (Join-Path $studioDir 'node_modules'))) {
    Write-Host "Installing dependencies in $studioDir..."
    Push-Location $studioDir
    npm install
    Pop-Location
}

# Start Vite dev server in background if not already running on :5173
$viteListening = netstat -ano | Select-String ":5173\s+.*LISTENING"
if (-not $viteListening) {
    Write-Host "[Desktop] Starting Vite web server on :5173..."
    Start-Process -FilePath "cmd.exe" -ArgumentList "/c npm run dev:web" -WorkingDirectory $studioDir -WindowStyle Minimized
    Start-Sleep -Seconds 3
} else {
    Write-Host "[Desktop] Vite dev server already running on :5173"
}

Write-Host "[Desktop] Launching Electron Desktop Window..."
Push-Location $studioDir
& npx electron electron/main.cjs
Pop-Location
