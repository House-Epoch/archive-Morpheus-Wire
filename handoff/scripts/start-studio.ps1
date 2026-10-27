# Starts the local Studio: API on 3911 and the Studio page on 5911, logs in .data-loop\. It starts the Studio only.
# Run from anywhere:  powershell -ExecutionPolicy Bypass -File handoff\scripts\start-studio.ps1        (both)
#                     powershell -ExecutionPolicy Bypass -File handoff\scripts\start-studio.ps1 api    (restart the API only)
#                     ... start-studio.ps1 [api] -Dev   (local dev, no sign-in: wires the Studio to a local Story Atom on 3216
#                                                        and a local Morpheus Wire media on 3217)
# The local Story Atom and Morpheus Wire media are started by their own repos; the morpheuswire umbrella's
# scripts/dev-stack.ps1 starts all three in order (PLAN-009 A4: each repo starts itself, the Studio never starts its neighbours).
param([string]$Only = '', [switch]$Dev)
$root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
Set-Location -LiteralPath $root
if (-not (Test-Path '.env')) { Write-Error 'No .env in the repo folder. Get it from Nik.'; exit 1 }
New-Item -ItemType Directory -Force '.data-loop' | Out-Null

$env:STUDIO_PORT = '3911'
$env:STUDIO_STORE = 'file'
$env:FILE_DIR = '.data-loop'
$env:STUDIO_HOMEPAGE_ORIGIN = 'https://morpheuswire.io'
# STAGE2_SA_ROOT: the Story Atom checkout the Studio's graph build still reads definitions from, until the engine moves to
# story-atom (PLAN-009 B7). Set beforehand it wins (the umbrella's dev-stack.ps1 sets it); else the first sibling found.
$parent = Split-Path $root -Parent
$saCandidates = @(
  (Join-Path $parent 'story-atom'),
  (Join-Path $parent 'storyatom-cloud-mcp-main'),
  (Join-Path $parent 'storyatom-cloud-mcp')
)
$sa = if ($env:STAGE2_SA_ROOT) { $env:STAGE2_SA_ROOT } else { $saCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1 }
if ($sa -and -not (Test-Path (Join-Path $sa 'service\sa\semantics.mjs'))) { Write-Warning "Story Atom at $sa has no service\sa\semantics.mjs; the graph build's second stage needs a clone on main." }
if ($sa -and (Test-Path $sa)) { $env:STAGE2_SA_ROOT = $sa } else { Write-Warning "No Story Atom checkout found ($($saCandidates -join ', ')); the graph build needs one (set STAGE2_SA_ROOT)." }

function Stop-Port($port) {
  $p = (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue).OwningProcess | Select-Object -Unique
  foreach ($id in $p) { Stop-Process -Id $id -Force -ErrorAction SilentlyContinue }
}
function Wait-Port($port, $seconds) {
  for ($i = 0; $i -lt $seconds; $i++) {
    if (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue) { return $true }
    Start-Sleep -Seconds 1
  }
  return $false
}

if ($Dev) {
  # Wait for the neighbours instead of racing them: a full start used to check 3217 before the media server listened, and the
  # Studio then pointed media at the cloud ("mw":"cloud").
  if (-not (Wait-Port 3216 30)) { Write-Warning 'No local Story Atom on 3216 (start it from story-atom, or run the umbrella dev-stack.ps1).' }
  $env:STORY_ATOM_ORIGIN = 'http://localhost:3216'
  # The Graph view's live feed (open_workspace) comes from the SDK, which the local Story Atom serves at /internal/sdk/mcp.
  # Left on the cloud SDK it answers 401 and a finished story shows no graph.
  $env:STORY_ATOM_SDK_ORIGIN = 'http://localhost:3216'
  $env:STUDIO_SA_DEV_TOKENLESS = '1'
  $env:STUDIO_DEV_NO_AUTH = '1'
  $env:VITE_STUDIO_DEV_NO_AUTH = '1'
  # Several conversations per project, each its own workspace on the same story and graph (EJ 2026-10-25). The file store keeps
  # them locally, so no database migration is involved; the hosted Studio keeps conversations off until its migration is applied.
  $env:STUDIO_CONVERSATIONS_ENABLED = 'true'
  if (Wait-Port 3217 30) { $env:MORPHEUS_CLOUD_ORIGIN = 'http://localhost:3217' }
  else { Write-Warning 'No local Morpheus Wire media on 3217 (morpheus-media: npm run dev:local); media calls go to the cloud and fail without a sign-in.' }
}

Stop-Port 3911
# A process made through Win32_Process Create does not inherit this script's environment: every variable the API or the page
# needs is written into its command line (loop 8: the -Dev settings never reached them, so the page asked for a sign-in and the
# API pointed at the cloud services).
function Export-Env([string[]]$names) {
  ($names | Where-Object { [Environment]::GetEnvironmentVariable($_) } | ForEach-Object { "set `"$_=$([Environment]::GetEnvironmentVariable($_))`" && " }) -join ''
}
$apiEnv = Export-Env @('STUDIO_PORT', 'STUDIO_STORE', 'FILE_DIR', 'STUDIO_HOMEPAGE_ORIGIN', 'STAGE2_SA_ROOT', 'STORY_ATOM_ORIGIN', 'STORY_ATOM_SDK_ORIGIN',
  'MORPHEUS_CLOUD_ORIGIN', 'STUDIO_SA_DEV_TOKENLESS', 'STUDIO_DEV_NO_AUTH', 'STUDIO_CONVERSATIONS_ENABLED')
$apiCmd = "cmd.exe /c `"${apiEnv}node --env-file=.env studio/server.mjs 1>>`"$root\.data-loop\studio.out.log`" 2>>`"$root\.data-loop\studio.err.log`"`""
Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{ CommandLine = $apiCmd; CurrentDirectory = $root } | Out-Null
if ($Only -ne 'api') {
  Stop-Port 5911
  # vite.config.ts reads STUDIO_PORT (the /studio-api proxy), MORPHEUS_CLOUD_ORIGIN and LIVE_HOMEPAGE; the page reads VITE_*.
  $viteEnv = Export-Env @('VITE_STUDIO_DEV_NO_AUTH', 'STUDIO_PORT', 'MORPHEUS_CLOUD_ORIGIN', 'LIVE_HOMEPAGE')
  $viteCmd = "cmd.exe /c `"${viteEnv}node node_modules/vite/bin/vite.js --mode studio --port 5911 --strictPort 1>>`"$root\.data-loop\vite.out.log`" 2>>`"$root\.data-loop\vite.err.log`"`""
  Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{ CommandLine = $viteCmd; CurrentDirectory = $root } | Out-Null
}
for ($i = 0; $i -lt 30; $i++) {
  Start-Sleep -Seconds 1
  try { $h = Invoke-RestMethod 'http://localhost:3911/studio-api/health'; Write-Output ("API ready: model {0}, effort {1}" -f $h.model, $h.effort); break } catch { }
}
if ($Only -ne 'api') { Write-Output 'Studio page: http://localhost:5911' }
Write-Output "Logs: $root\.data-loop\studio.err.log"
