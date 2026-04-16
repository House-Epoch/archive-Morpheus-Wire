$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$launchPy = Join-Path $scriptDir "launch.py"

if (Get-Command py -ErrorAction SilentlyContinue) {
    & py -3 $launchPy @args
    exit $LASTEXITCODE
}

if (Get-Command python -ErrorAction SilentlyContinue) {
    & python $launchPy @args
    exit $LASTEXITCODE
}

Write-Error "Python 3 was not found. Install Python and try again."
