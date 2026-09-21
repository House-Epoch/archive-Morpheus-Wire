$ErrorActionPreference = 'Stop'
Remove-Item Env:SUPABASE_ACCESS_TOKEN -ErrorAction SilentlyContinue
$secure = Import-Clixml -LiteralPath 'C:\Users\Nikoles\Dropbox\01-Central-Docs\MW2\credentials\database-password.windows.xml'
$env:SUPABASE_DB_PASSWORD = [Net.NetworkCredential]::new('', $secure).Password
try {
  & supabase link --project-ref vbngnuvzcqpvzizrmvdj
  if ($LASTEXITCODE -ne 0) { throw 'MW2 link failed' }
} finally { Remove-Item Env:SUPABASE_DB_PASSWORD -ErrorAction SilentlyContinue }
