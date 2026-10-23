# Keeps the Morpheus lead-dev orchestrators running until their plan is done.
# Stop a project: create STOP in its folder. Done: lead writes ORCH_DONE.md after the final proof passes.
$ErrorActionPreference = 'Continue'
$root = 'C:\Users\Nikoles\Downloads\_orch_watchdog'
$wlog = Join-Path $root 'watchdog.log'
$projects = @(
  @{ name='local'; dir='C:\Users\Nikoles\Downloads\Morpheus Local Iso'; title='Morpheus Local Iso' },
  @{ name='cloud'; dir='C:\Users\Nikoles\Downloads\morpheuswire cloud app'; title='Morpheus Wire Cloud Studio' }
)
function W($m) { Add-Content $wlog ((Get-Date).ToString('yyyy-MM-dd HH:mm:ss') + '  ' + $m) }
$fails = @{}
W 'watchdog started'
while ($true) {
  $pj = Join-Path $root 'projects.json'
  if (Test-Path $pj) { try { $projects = Get-Content $pj -Raw | ConvertFrom-Json } catch { W 'projects.json unreadable; using last list' } }
  foreach ($p in $projects) {
    $d = $p.dir; $n = $p.name
    if ((Test-Path (Join-Path $d 'ORCH_DONE.md')) -or (Test-Path (Join-Path $d 'STOP'))) { continue }
    $pidFile = Join-Path $root "$n.pid"
    $alive = $false
    if (Test-Path $pidFile) { $id = [int](Get-Content $pidFile); $alive = [bool](Get-Process -Id $id -ErrorAction SilentlyContinue) }
    if ($alive) { continue }
    $startFile = Join-Path $root "$n.started"
    if (Test-Path $startFile) {
      $ran = (Get-Date) - [datetime](Get-Content $startFile)
      if ($ran.TotalMinutes -lt 3) { $fails[$n] = 1 + [int]$fails[$n] } else { $fails[$n] = 0 }
    }
    if ([int]$fails[$n] -ge 3) {
      if (-not (Test-Path (Join-Path $d 'STOP'))) {
        Set-Content (Join-Path $d 'STOP') 'Watchdog paused: the lead exited within 3 minutes three times in a row. Check _orch.log, then delete this file to resume.'
        Add-Content (Join-Path $d 'ORCH_STATUS.md') ("`n- " + (Get-Date).ToString('HH:mm') + ' WATCHDOG: lead keeps exiting right after start. Paused; see STOP and _orch.log.')
        W "$n paused after 3 quick exits"
      }
      continue
    }
    $pkt = "You are the lead developer for $($p.title), resuming after your previous run ended. Work only inside this folder. Re-read ORCH_DIRECTIVES.md, ORCH_PLAN.md, ORCH_STATUS.md, ORCH_QUESTIONS.md and ORCH_ANSWERS.md, check what is actually on disk and running, then continue the plan from where it stands. Keep ORCH_STATUS.md and your FigJam ops board current (directive 11). Ask questions only in ORCH_QUESTIONS.md with a recommended default and proceed on the default. Keep working phase after phase; do not stop after a slice. Only when the final phase is proven live, write ORCH_DONE.md with the proof summary."
    $esc = $pkt -replace "'", "''"
    $cmd = "Set-Location '$d'; claude -p '$esc' --model opus --dangerously-skip-permissions *>> '_orch.log'"
    $proc = Start-Process powershell -WindowStyle Hidden -ArgumentList '-NoProfile','-Command',$cmd -PassThru
    Set-Content $pidFile $proc.Id
    Set-Content $startFile (Get-Date).ToString('o')
    Add-Content (Join-Path $d 'ORCH_STATUS.md') ("`n- " + (Get-Date).ToString('HH:mm') + ' WATCHDOG: previous run ended; lead relaunched to continue the plan.')
    W "$n relaunched pid $($proc.Id)"
  }
  Start-Sleep -Seconds 120
}
