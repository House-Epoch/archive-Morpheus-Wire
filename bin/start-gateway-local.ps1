# Compatibility launcher for the local Morpheus Electron/Vite surface.
#
# The former version started the Supabase-backed Python gateway and sidecar.
# Local Morpheus state now lives in project files plus the SQLite workspace
# catalog, so this entry point intentionally starts only the local Studio.
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
Set-Location $repo

& (Join-Path $repo 'bin/local-dev.ps1') -Mode studio -OpenBrowser
if ($LASTEXITCODE -ne 0) {
    throw "Local Studio failed to start (exit $LASTEXITCODE)."
}
