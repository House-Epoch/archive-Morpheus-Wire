# Start local Morpheus Wire stack from this worktree (Windows ARM uses system Python).
# Requires: .env.local (pulled from Railway web vars + local overrides).
$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
if (-not (Test-Path (Join-Path $repo ".env.local"))) { throw "Missing .env.local in $repo" }
Set-Location $repo
function Import-DotEnv([string]$Path) {
  Get-Content $Path | ForEach-Object {
    if ($_ -match "^\s*#" -or $_ -match "^\s*$") { return }
    if ($_ -match "^\s*([A-Za-z_][A-Za-z0-9_]*)=(.*)$") {
      $n=$Matches[1]; $v=$Matches[2]
      if ($v.Length -ge 2 -and (($v[0] -eq '"' -and $v[-1] -eq '"') -or ($v[0] -eq "'" -and $v[-1] -eq "'"))) { $v=$v.Substring(1,$v.Length-2) }
      [Environment]::SetEnvironmentVariable($n,$v,"Process")
    }
  }
}
Import-DotEnv (Join-Path $repo ".env.local")
$env:MORPHEUSWIRE_LOCAL_DEV="1"; $env:SCREENWIRE_LOCAL_DEV="1"
$env:MORPHEUSWIRE_WORKER_ORIGIN="local-dev"; $env:MORPHEUSWIRE_LOCAL_ALLOW_QUEUE_CLAIMS="1"
$env:MORPHEUSWIRE_LOCATION_PREVIS="off"; $env:MORPHEUSWIRE_PREFERRED_SPATIAL="0"
$env:MORPHEUSWIRE_NATIVE3D_REQUIRED="0"; $env:MORPHEUSWIRE_REQUIRE_FRAME_SPATIAL_REFERENCE="0"
$localData = Join-Path $env:USERPROFILE ".morpheuswire-local-data"
$env:MORPHEUSWIRE_LOCAL_DATA_DIR=$localData
$env:MORPHEUSWIRE_PROJECTS_ROOT=Join-Path $localData "projects"
$env:MORPHEUSWIRE_LOG_DIR=Join-Path $localData "logs"
New-Item -ItemType Directory -Force -Path $env:MORPHEUSWIRE_PROJECTS_ROOT,$env:MORPHEUSWIRE_LOG_DIR | Out-Null
if (-not $env:SUPABASE_URL -and $env:MORPHEUSWIRE_SUPABASE_URL) { $env:SUPABASE_URL=$env:MORPHEUSWIRE_SUPABASE_URL }
if (-not $env:SUPABASE_SERVICE_ROLE_KEY -and $env:MORPHEUSWIRE_SUPABASE_SERVICE_ROLE_KEY) { $env:SUPABASE_SERVICE_ROLE_KEY=$env:MORPHEUSWIRE_SUPABASE_SERVICE_ROLE_KEY }
if (-not $env:SUPABASE_ANON_KEY -and $env:MORPHEUSWIRE_SUPABASE_ANON_KEY) { $env:SUPABASE_ANON_KEY=$env:MORPHEUSWIRE_SUPABASE_ANON_KEY }
$env:SW_SERVER_URL="http://127.0.0.1:8002"
Write-Host "Starting sidecar :8002 and gateway :3000 (system python)"
Start-Process python -ArgumentList "-m","uvicorn","web.sidecar_app:app","--host","127.0.0.1","--port","8002" -WorkingDirectory $repo -WindowStyle Minimized
Start-Sleep 2
$env:MORPHEUSWIRE_SERVICE_ROLE="web"; $env:PORT="3000"
Start-Process python -ArgumentList "-m","uvicorn","web.gateway:app","--host","127.0.0.1","--port","3000" -WorkingDirectory $repo -WindowStyle Minimized
Write-Host "Gateway http://127.0.0.1:3000  Studio: cd apps/morpheus-studio; npx vite --host 127.0.0.1 --port 5173"
