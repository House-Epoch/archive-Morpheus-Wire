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
$saCandidates = @(
  (Join-Path (Split-Path $root -Parent) 'storyatom-cloud-mcp'),
  (Join-Path (Split-Path (Split-Path (Split-Path $root -Parent) -Parent) -Parent) 'storyatom-cloud-mcp')
)
$sa = $saCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if ($sa) { $env:STAGE2_SA_ROOT = $sa } else { Write-Warning "storyatom-cloud-mcp not found ($($saCandidates -join ', ')); the graph build needs it." }

function Stop-Port($port) {
  $p = (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue).OwningProcess | Select-Object -Unique
  foreach ($id in $p) { Stop-Process -Id $id -Force -ErrorAction SilentlyContinue }
}

Stop-Port 3911
$saExport = if ($sa) { "set `"STAGE2_SA_ROOT=$sa`" && " } else { "" }
$apiCmd = "cmd.exe /c `"set STUDIO_PORT=3911&& set STUDIO_STORE=file&& set FILE_DIR=.data-loop&& set STUDIO_HOMEPAGE_ORIGIN=https://morpheuswire.io&& ${saExport}node --env-file=.env studio/server.mjs 1>>`"$root\.data-loop\studio.out.log`" 2>>`"$root\.data-loop\studio.err.log`"`""
Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{ CommandLine = $apiCmd; CurrentDirectory = $root } | Out-Null
if ($Only -ne 'api') {
  Stop-Port 5911
  $viteCmd = "cmd.exe /c `"node node_modules/vite/bin/vite.js --mode studio --port 5911 --strictPort 1>>`"$root\.data-loop\vite.out.log`" 2>>`"$root\.data-loop\vite.err.log`"`""
  Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{ CommandLine = $viteCmd; CurrentDirectory = $root } | Out-Null
}
for ($i = 0; $i -lt 30; $i++) {
  Start-Sleep -Seconds 1
  try { $h = Invoke-RestMethod 'http://localhost:3911/studio-api/health'; Write-Output ("API ready: model {0}, effort {1}" -f $h.model, $h.effort); break } catch { }
}
if ($Only -ne 'api') { Write-Output 'Studio page: http://localhost:5911' }
Write-Output "Logs: $root\.data-loop\studio.err.log"
