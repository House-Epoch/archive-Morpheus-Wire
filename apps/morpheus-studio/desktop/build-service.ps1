param([string]$Python = 'python')

$ErrorActionPreference = 'Stop'
$desktopDir = $PSScriptRoot
$environmentDir = Join-Path $desktopDir '.venv'
$environmentPython = Join-Path $environmentDir 'Scripts\python.exe'
$version = & $Python --version
if ($LASTEXITCODE -ne 0 -or $version -notmatch '^Python 3\.12\.') {
    throw 'The desktop service must be built with CPython 3.12.'
}
if (-not (Test-Path -LiteralPath $environmentPython)) {
    & $Python -m venv $environmentDir
    if ($LASTEXITCODE -ne 0) { throw 'Could not create the desktop build environment.' }
}
& $environmentPython -m pip install --disable-pip-version-check -r (Join-Path $desktopDir 'requirements-build.txt')
if ($LASTEXITCODE -ne 0) { throw 'Could not install the pinned desktop build dependency.' }
& $environmentPython -m PyInstaller --noconfirm --clean --onefile --console `
    --name morpheus-local-service `
    --distpath (Join-Path $desktopDir 'bin') `
    --workpath (Join-Path $desktopDir 'build-service') `
    --specpath (Join-Path $desktopDir 'build-service') `
    (Join-Path $desktopDir 'local_service.py')
if ($LASTEXITCODE -ne 0) { throw 'Desktop service build failed.' }
Write-Output (Join-Path $desktopDir 'bin\morpheus-local-service.exe')
