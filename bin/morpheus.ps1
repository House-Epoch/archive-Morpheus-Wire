param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$CliArgs
)

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$repoRoot = Split-Path -Parent $scriptDir
$python = Join-Path $repoRoot ".venv\Scripts\python.exe"

if (-not (Test-Path $python)) {
    $python = (Get-Command python.exe -ErrorAction SilentlyContinue).Source
}

if (-not $python) {
    Write-Error "Python executable not found in .venv or PATH."
    exit 1
}

& $python -m cli.morpheus_cli $CliArgs
exit $LASTEXITCODE
