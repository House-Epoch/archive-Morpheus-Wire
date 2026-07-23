[CmdletBinding()]
param()

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$repoRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
$runner = Join-Path $repoRoot "docs\Architecture\run_architecture_reports.bat"
if (-not (Test-Path -LiteralPath $runner -PathType Leaf)) {
    throw "Architecture report runner not found: $runner"
}

Push-Location $repoRoot
try {
    & $runner
    if ($LASTEXITCODE -ne 0) {
        throw "Architecture report runner failed with exit code $LASTEXITCODE."
    }
}
finally {
    Pop-Location
}
