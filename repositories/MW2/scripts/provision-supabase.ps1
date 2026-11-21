$ErrorActionPreference = 'Stop'
Remove-Item Env:SUPABASE_ACCESS_TOKEN -ErrorAction SilentlyContinue
$credentialDir = 'C:\Users\Nikoles\Dropbox\01-Central-Docs\MW2\credentials'
New-Item -ItemType Directory -Path $credentialDir -Force | Out-Null
$credentialPath = Join-Path $credentialDir 'database-password.windows.xml'
if (Test-Path -LiteralPath $credentialPath) {
  throw 'MW2 credential already exists. Inspect project creation status before retrying.'
}
$randomBytes = New-Object byte[] 32
$rng = [Security.Cryptography.RandomNumberGenerator]::Create()
$rng.GetBytes($randomBytes)
$rng.Dispose()
$password = [Convert]::ToBase64String($randomBytes)
$secure = ConvertTo-SecureString $password -AsPlainText -Force
$secure | Export-Clixml -LiteralPath $credentialPath
$result = & supabase projects create MW2 --org-id ysyxdfipqrnzncvvqqhk --region us-west-2 --db-password $password 2>&1
$exitCode = $LASTEXITCODE
$safeResult = ($result | Out-String).Replace($password, '[REDACTED]')
Write-Output $safeResult
$password = $null
if ($exitCode -ne 0) { throw 'Project creation failed. Retained encrypted credential for recovery; do not blindly retry.' }
