# Local dev stack for the morpheuswire umbrella (PLAN-009 A4). Starts each repo with its own start command, from its submodule
# folder, in order, and waits for each one before the next. The umbrella holds no product code; this script only starts the repos.
#   powershell -ExecutionPolicy Bypass -File scripts\dev-stack.ps1            start whatever is not running
#   powershell -ExecutionPolicy Bypass -File scripts\dev-stack.ps1 -Restart   stop all four first, then start
#   powershell -ExecutionPolicy Bypass -File scripts\dev-stack.ps1 -Stop      stop all four
# Ports: Morpheus Wire media 3217, Story Atom 3216, Studio API 3911, Studio page 5911. Local only, no sign-in (dev user user_ejdev).
param([switch]$Restart, [switch]$Stop)
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$mm = Join-Path $root 'morpheus-media'
$sa = Join-Path $root 'story-atom'
$cs = Join-Path $root 'cloud-studio'

function Listening($port) { [bool](Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue) }
function Stop-Port($port) {
  $p = (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue).OwningProcess | Select-Object -Unique
  foreach ($id in $p) { Stop-Process -Id $id -Force -ErrorAction SilentlyContinue }
}
function Wait-Port($port, $seconds) {
  for ($i = 0; $i -lt $seconds; $i++) { if (Listening $port) { return $true }; Start-Sleep -Seconds 1 }
  return $false
}

if ($Stop -or $Restart) {
  foreach ($port in 5911, 3911, 3216, 3217) { Stop-Port $port }
  if ($Stop) { Write-Output 'Stopped the local stack.'; exit 0 }
  Start-Sleep -Seconds 2
}
foreach ($d in $mm, $sa, $cs) {
  if (-not (Test-Path (Join-Path $d 'package.json'))) { Write-Error "Missing $d. Run: git submodule update --init"; exit 1 }
}

# 1. Morpheus Wire media: morpheus-media's own dev server (npm run dev:local). Its keys come from morpheus-media\.env.
#    It writes the dev link token that the local Story Atom's internal endpoints accept.
$token = Join-Path $mm '.dev-local\story-atom-link.token'
if (-not (Listening 3217)) {
  New-Item -ItemType Directory -Force (Join-Path $mm '.dev-local') | Out-Null
  $env:DEV_SERVICE_TOKEN_FILE = '.dev-local/story-atom-link.token'
  Start-Process -WindowStyle Hidden -WorkingDirectory $mm -FilePath node -ArgumentList '--env-file-if-exists=.env', 'scripts/dev-local.mjs' `
    -RedirectStandardOutput "$mm\.dev-local\dev.log" -RedirectStandardError "$mm\.dev-local\dev.err.log"
}
if (-not (Wait-Port 3217 60)) { Write-Warning 'Morpheus Wire media did not start on 3217; see morpheus-media\.dev-local\dev.err.log' }
for ($i = 0; $i -lt 20 -and -not (Test-Path $token); $i++) { Start-Sleep -Seconds 1 }

# 2. Story Atom: story-atom's own server (npm run serve) as the dev user, on its local store file, linked to the local media server.
if (-not (Listening 3216)) {
  New-Item -ItemType Directory -Force (Join-Path $sa 'story-atom-data') | Out-Null
  $env:SA_DEV_USER = 'user_ejdev'
  $env:SA_PORT = '3216'
  $env:SA_DEV_STORE_FILE = 'story-atom-data/dev-store.jsonl'
  if (Test-Path $token) { $env:SA_DEV_INTERNAL_TOKEN_FILE = $token; $env:MW_INTERNAL_URL = 'http://127.0.0.1:3217' }
  Start-Process -WindowStyle Hidden -WorkingDirectory $sa -FilePath node -ArgumentList '--env-file-if-exists=.env', 'service/server.mjs' `
    -RedirectStandardOutput "$sa\story-atom-data\sa.out.log" -RedirectStandardError "$sa\story-atom-data\sa.err.log"
}
if (-not (Wait-Port 3216 60)) { Write-Warning 'Story Atom did not start on 3216; see story-atom\story-atom-data\sa.err.log' }

# 3. Studio: cloud-studio's own start script. STAGE2_SA_ROOT is transitional: the Studio's graph build still reads Story Atom's
#    definitions until the engine moves into story-atom (PLAN-009 B7); then this line goes.
$env:STAGE2_SA_ROOT = $sa
& powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $cs 'handoff\scripts\start-studio.ps1') -Dev

foreach ($u in 'http://localhost:3217/healthz', 'http://localhost:3216/health', 'http://localhost:3911/studio-api/health') {
  try { $null = Invoke-WebRequest $u -TimeoutSec 8 -UseBasicParsing; Write-Output "ok   $u" } catch { Write-Output "FAIL $u" }
}
