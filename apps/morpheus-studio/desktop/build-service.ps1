param([string]$Python = 'python')

$ErrorActionPreference = 'Stop'
$desktopDir = $PSScriptRoot
$repoRoot = (Resolve-Path (Join-Path $desktopDir '../../..')).Path
$vendorRoot = Join-Path $repoRoot 'vendors\story_atom'
$vendorPackage = Join-Path $vendorRoot 'storyatom'
$pinFile = Join-Path $repoRoot 'vendors\STORY_ATOM_REF'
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
$pin = (Get-Content -LiteralPath $pinFile -Raw).Trim()
if ($pin -notmatch '^[0-9a-f]{40}$' -or -not (Test-Path -LiteralPath (Join-Path $vendorPackage 'store\schema.sql'))) {
    throw 'Pinned Story Atom vendor package or schema is unavailable.'
}
$vendorHead = (& git -C $vendorRoot rev-parse HEAD).Trim()
if ($LASTEXITCODE -ne 0 -or $vendorHead -ne $pin) {
    throw 'Story Atom checkout does not match the pinned vendor ref.'
}
$vendorChanges = & git -C $vendorRoot status --porcelain
if ($LASTEXITCODE -ne 0 -or $vendorChanges) {
    throw 'Story Atom vendor checkout has uncommitted changes; desktop build would not match its pin.'
}
$buildDir = Join-Path $desktopDir 'build-service'
New-Item -ItemType Directory -Path $buildDir -Force | Out-Null
$vendorStamp = Join-Path $buildDir '.story_atom_ref'
Set-Content -LiteralPath $vendorStamp -Value $pin -NoNewline -Encoding ASCII
& $environmentPython -m PyInstaller --noconfirm --clean --onefile --console `
    --name morpheus-local-service `
    --distpath (Join-Path $desktopDir 'bin') `
    --workpath $buildDir `
    --specpath $buildDir `
    --paths $repoRoot `
    --paths $vendorRoot `
    --hidden-import storyatom.store.db `
    --collect-data storyatom `
    --add-data "$pinFile;vendors" `
    --add-data "$vendorStamp;vendors/story_atom" `
    --add-data "$vendorPackage;vendors/story_atom/storyatom" `
    (Join-Path $desktopDir 'local_service.py')
if ($LASTEXITCODE -ne 0) { throw 'Desktop service build failed.' }
Write-Output (Join-Path $desktopDir 'bin\morpheus-local-service.exe')
