# Starts the local Studio: API on 3911 and the Studio page on 5911, logs in .data-loop\.
# Run from anywhere:  powershell -ExecutionPolicy Bypass -File handoff\scripts\start-studio.ps1        (both)
#                     powershell -ExecutionPolicy Bypass -File handoff\scripts\start-studio.ps1 api    (restart the API only)
param([string]$Only = '')
$root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
Set-Location -LiteralPath $root
if (-not (Test-Path '.env')) { Write-Error 'No .env in the repo folder. Get it from Nik.'; exit 1 }
New-Item -ItemType Directory -Force '.data-loop' | Out-Null

$env:STUDIO_PORT = '3911'
$env:STUDIO_STORE = 'file'
$env:FILE_DIR = '.data-loop'
$env:STUDIO_HOMEPAGE_ORIGIN = 'https://morpheuswire.io'
# STAGE2_SA_ROOT set beforehand wins (for a Story Atom clone on main under another folder name); else the sibling folder.
$sa = if ($env:STAGE2_SA_ROOT) { $env:STAGE2_SA_ROOT } else { Join-Path (Split-Path $root -Parent) 'storyatom-cloud-mcp' }
if (-not (Test-Path (Join-Path $sa 'service\sa\semantics.mjs'))) { Write-Warning "Story Atom at $sa has no service\sa\semantics.mjs; the graph build's second stage needs a clone on main." }
if (Test-Path $sa) { $env:STAGE2_SA_ROOT = $sa } else { Write-Warning "storyatom-cloud-mcp not found next to this repo ($sa); the graph build needs it." }

function Stop-Port($port) {
  $p = (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue).OwningProcess | Select-Object -Unique
  foreach ($id in $p) { Stop-Process -Id $id -Force -ErrorAction SilentlyContinue }
}

Stop-Port 3911
Start-Process -WindowStyle Hidden -FilePath node -ArgumentList '--env-file=.env', 'studio/server.mjs' -RedirectStandardOutput "$root\.data-loop\studio.out.log" -RedirectStandardError "$root\.data-loop\studio.err.log"
if ($Only -ne 'api') {
  Stop-Port 5911
  Start-Process -WindowStyle Hidden -FilePath node -ArgumentList 'node_modules/vite/bin/vite.js', '--mode', 'studio', '--port', '5911', '--strictPort' -RedirectStandardOutput "$root\.data-loop\vite.out.log" -RedirectStandardError "$root\.data-loop\vite.err.log"
}
for ($i = 0; $i -lt 30; $i++) {
  Start-Sleep -Seconds 1
  try { $h = Invoke-RestMethod 'http://localhost:3911/studio-api/health'; Write-Output ("API ready: model {0}, effort {1}" -f $h.model, $h.effort); break } catch { }
}
if ($Only -ne 'api') { Write-Output 'Studio page: http://localhost:5911' }
Write-Output "Logs: $root\.data-loop\studio.err.log"
