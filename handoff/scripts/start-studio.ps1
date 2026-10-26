# Starts the local Studio: API on 3911 and the Studio page on 5911, logs in .data-loop\.
# Run from anywhere:  powershell -ExecutionPolicy Bypass -File handoff\scripts\start-studio.ps1        (both)
#                     powershell -ExecutionPolicy Bypass -File handoff\scripts\start-studio.ps1 api    (restart the API only)
#                     ... start-studio.ps1 [api] -Dev   (local dev, no sign-in: local Story Atom on 3216, local Morpheus Wire on 3217
#                                                        when it is running; temporary, EJ 2026-10-25)
param([string]$Only = '', [switch]$Dev)
$root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
Set-Location -LiteralPath $root
if (-not (Test-Path '.env')) { Write-Error 'No .env in the repo folder. Get it from Nik.'; exit 1 }
New-Item -ItemType Directory -Force '.data-loop' | Out-Null

$env:STUDIO_PORT = '3911'
$env:STUDIO_STORE = 'file'
$env:FILE_DIR = '.data-loop'
$env:STUDIO_HOMEPAGE_ORIGIN = 'https://morpheuswire.io'
# STAGE2_SA_ROOT set beforehand wins (for a Story Atom clone on main under another folder name). -Dev prefers the sibling
# storyatom-cloud-mcp-main, which it also runs as the local Story Atom below. Otherwise the first storyatom-cloud-mcp found.
$saMainSibling = Join-Path (Split-Path $root -Parent) 'storyatom-cloud-mcp-main'
if ($Dev -and -not $env:STAGE2_SA_ROOT -and (Test-Path $saMainSibling)) { $env:STAGE2_SA_ROOT = $saMainSibling }
$saCandidates = @(
  (Join-Path (Split-Path $root -Parent) 'storyatom-cloud-mcp'),
  (Join-Path (Split-Path (Split-Path (Split-Path $root -Parent) -Parent) -Parent) 'storyatom-cloud-mcp')
)
$sa = if ($env:STAGE2_SA_ROOT) { $env:STAGE2_SA_ROOT } else { $saCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1 }
if ($sa -and -not (Test-Path (Join-Path $sa 'service\sa\semantics.mjs'))) { Write-Warning "Story Atom at $sa has no service\sa\semantics.mjs; the graph build's second stage needs a clone on main." }
if ($sa -and (Test-Path $sa)) { $env:STAGE2_SA_ROOT = $sa } else { Write-Warning "storyatom-cloud-mcp not found ($($saCandidates -join ', ')); the graph build needs it." }

function Stop-Port($port) {
  $p = (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue).OwningProcess | Select-Object -Unique
  foreach ($id in $p) { Stop-Process -Id $id -Force -ErrorAction SilentlyContinue }
}

if ($Dev) {
  # Story Atom on main (sibling storyatom-cloud-mcp-main, else STAGE2_SA_ROOT) in its SA_DEV_USER mode: no token, local store.
  $saMain = Join-Path (Split-Path $root -Parent) 'storyatom-cloud-mcp-main'
  if (Test-Path $saMain) { $env:STAGE2_SA_ROOT = $saMain }
  # Its data survives restarts in a journal file (storyatom-cloud-mcp SA_DEV_STORE_FILE, PR #38), under its gitignored folder.
  $env:SA_DEV_STORE_FILE = 'story-atom-data/dev-store.jsonl'
  # Local Morpheus Wire (morpheus-cloud-mcp scripts/dev-local.mjs, PR #26), started first: it writes the dev link token that Story
  # Atom's internal endpoints accept (SA_DEV_INTERNAL_TOKEN_FILE), so waves (references, cover, storyboards) run locally.
  $mw = Join-Path (Split-Path $root -Parent) 'morpheus-cloud-mcp-main'
  $mwToken = Join-Path $mw '.dev-local\story-atom-link.token'
  if ((Test-Path $mw) -and -not (Get-NetTCPConnection -LocalPort 3217 -State Listen -ErrorAction SilentlyContinue)) {
    $env:DEV_SERVICE_TOKEN_FILE = '.dev-local/story-atom-link.token'
    Start-Process -WindowStyle Hidden -WorkingDirectory $mw -FilePath node -ArgumentList "--env-file=`"$root\.env`"", 'scripts/dev-local.mjs' -RedirectStandardOutput "$mw\.dev-local\dev.log" -RedirectStandardError "$mw\.dev-local\dev.err.log"
    for ($i = 0; $i -lt 30 -and -not (Test-Path $mwToken); $i++) { Start-Sleep 1 }
  }
  if (Test-Path $mwToken) { $env:SA_DEV_INTERNAL_TOKEN_FILE = $mwToken; $env:MW_INTERNAL_URL = 'http://127.0.0.1:3217' }
  if ($env:STUDIO_RESTART_SA -eq '1') { Stop-Port 3216 }
  if (-not (Get-NetTCPConnection -LocalPort 3216 -State Listen -ErrorAction SilentlyContinue)) {
    $env:SA_DEV_USER = 'user_ejdev'; $env:SA_PORT = '3216'
    Start-Process -WindowStyle Hidden -WorkingDirectory $env:STAGE2_SA_ROOT -FilePath node -ArgumentList 'service/server.mjs' -RedirectStandardOutput "$root\.data-loop\sa.out.log" -RedirectStandardError "$root\.data-loop\sa.err.log"
  }
  $env:STORY_ATOM_ORIGIN = 'http://localhost:3216'
  # The Graph view's live feed (open_workspace) comes from the SDK, which the local Story Atom serves at /internal/sdk/mcp.
  # Left on the cloud SDK it answers 401 and a finished story shows no graph.
  $env:MORPHEUS_SDK_ORIGIN = 'http://localhost:3216'
  $env:STUDIO_SA_DEV_TOKENLESS = '1'
  $env:STUDIO_DEV_NO_AUTH = '1'
  $env:VITE_STUDIO_DEV_NO_AUTH = '1'
  # Several conversations per project, each its own workspace on the same story and graph (EJ 2026-10-25). The file store keeps
  # them locally, so no database migration is involved; the hosted Studio keeps conversations off until its migration is applied.
  $env:STUDIO_CONVERSATIONS_ENABLED = 'true'
  if (Get-NetTCPConnection -LocalPort 3217 -State Listen -ErrorAction SilentlyContinue) { $env:MORPHEUS_CLOUD_ORIGIN = 'http://localhost:3217' }
  else { Write-Warning 'No local Morpheus Wire on 3217 (morpheus-cloud-mcp: npm run dev:local); media calls go to the cloud and fail without a sign-in.' }
}

Stop-Port 3911
# A process made through Win32_Process Create does not inherit this script's environment: every variable the API or the page
# needs is written into its command line (loop 8: the -Dev settings never reached them, so the page asked for a sign-in and the
# API pointed at the cloud services).
function Export-Env([string[]]$names) {
  ($names | Where-Object { [Environment]::GetEnvironmentVariable($_) } | ForEach-Object { "set `"$_=$([Environment]::GetEnvironmentVariable($_))`" && " }) -join ''
}
$apiEnv = Export-Env @('STUDIO_PORT', 'STUDIO_STORE', 'FILE_DIR', 'STUDIO_HOMEPAGE_ORIGIN', 'STAGE2_SA_ROOT', 'STORY_ATOM_ORIGIN', 'MORPHEUS_SDK_ORIGIN',
  'MORPHEUS_CLOUD_ORIGIN', 'STUDIO_SA_DEV_TOKENLESS', 'STUDIO_DEV_NO_AUTH', 'STUDIO_CONVERSATIONS_ENABLED', 'SA_DEV_INTERNAL_TOKEN_FILE', 'MW_INTERNAL_URL')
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
