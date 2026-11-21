$ErrorActionPreference = 'Stop'
Remove-Item Env:SUPABASE_ACCESS_TOKEN -ErrorAction SilentlyContinue
$projectRef = (Get-Content 'supabase/.temp/project-ref' -Raw).Trim()
if ($projectRef -ne 'vbngnuvzcqpvzizrmvdj') { throw 'Not linked to fresh MW2 project' }
$secure = Import-Clixml -LiteralPath 'C:\Users\Nikoles\Dropbox\01-Central-Docs\MW2\credentials\database-password.windows.xml'
$password = [Net.NetworkCredential]::new('', $secure).Password
$pooler = [UriBuilder]::new((Get-Content 'supabase/.temp/pooler-url' -Raw).Trim())
$pooler.Password = [Uri]::EscapeDataString($password)
$pooler.Query = 'sslmode=require'
$keys = (& supabase projects api-keys --project-ref $projectRef | ConvertFrom-Json).keys
if ($LASTEXITCODE -ne 0) { throw 'Cannot retrieve MW2 API keys' }
$publishable = ($keys | Where-Object type -eq 'publishable' | Select-Object -First 1).api_key
$secret = ($keys | Where-Object name -eq 'service_role' | Select-Object -First 1).api_key
if (!$publishable -or !$secret) { throw 'Expected MW2 keys unavailable' }
$content = "DATABASE_URL=$($pooler.Uri.AbsoluteUri)`nSUPABASE_URL=https://$projectRef.supabase.co`nSUPABASE_PUBLISHABLE_KEY=$publishable`nSUPABASE_SECRET_KEY=$secret`nPORT=3000`n"
if(Test-Path -LiteralPath '.env') {
  $providerLines = Get-Content -LiteralPath '.env' | Where-Object { $_ -match '^(OPENAI_API_KEY|XAI_API_KEY|REPLICATE_API_TOKEN|MESHY_API_KEY)=' }
  if($providerLines) { $content += ($providerLines -join "`n") + "`n" }
}
# Generated secret output, never printed. .env is gitignored.
[IO.File]::WriteAllText((Join-Path (Get-Location) '.env'),$content,[Text.UTF8Encoding]::new($false))
Write-Output 'MW2 local environment configured (values hidden).'
