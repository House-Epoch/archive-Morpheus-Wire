$ErrorActionPreference = 'Stop'
$OutputEncoding = [Text.UTF8Encoding]::new($false)
$target = & railway status --json | ConvertFrom-Json
if ($target.id -ne '4abf953e-fa73-4db0-8a2a-62da94ec697b') { throw 'Not linked to MW2 Railway' }
$values=@{}
foreach($line in Get-Content -LiteralPath '.env') {
  if($line -match '^([A-Z_]+)=(.*)$') { $values[$matches[1]]=$matches[2] }
}
foreach($key in @('DATABASE_URL','SUPABASE_URL','SUPABASE_PUBLISHABLE_KEY')) {
  if(!$values[$key]) { throw "Missing configuration key $key" }
  $result = & railway variable set "$key=$($values[$key])" --skip-deploys --service api --environment development --project 4abf953e-fa73-4db0-8a2a-62da94ec697b --json
  if($LASTEXITCODE -ne 0) { throw "Failed setting $key" }
  Write-Output "Configured $key (value hidden)"
}
& railway up --service api --environment development --project 4abf953e-fa73-4db0-8a2a-62da94ec697b --detach --message 'MW2 live development foundation'
if($LASTEXITCODE -ne 0) { throw 'Deployment upload failed' }
