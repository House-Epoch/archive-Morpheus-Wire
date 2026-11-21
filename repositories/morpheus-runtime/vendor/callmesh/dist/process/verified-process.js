"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.captureWindowsIdentity = captureWindowsIdentity;
exports.captureSelfWindowsIdentity = captureSelfWindowsIdentity;
exports.terminateVerifiedWindowsProcess = terminateVerifiedWindowsProcess;
exports.terminateVerifiedWindowsTree = terminateVerifiedWindowsTree;
const node_child_process_1 = require("node:child_process");
const node_util_1 = require("node:util");
const run = (0, node_util_1.promisify)(node_child_process_1.execFile);
/** Capture the exact Windows creation FILETIME only while the spawning host still owns the live child. */
async function captureWindowsIdentity(pid, stillOwned) {
    if (process.platform !== 'win32' || !Number.isSafeInteger(pid) || pid <= 0 || !stillOwned())
        return undefined;
    try {
        const script = `try { (Get-Process -Id ${pid} -ErrorAction Stop).StartTime.ToUniversalTime().ToFileTimeUtc().ToString() } catch { '' }`;
        const { stdout } = await run('powershell.exe', ['-NoProfile', '-NonInteractive', '-Command', script], { windowsHide: true, timeout: 15000 });
        const value = stdout.trim();
        return stillOwned() && /^\d+$/.test(value) ? value : undefined;
    }
    catch {
        return undefined;
    }
}
let selfIdentity;
/** The process can capture its own OS identity once and reuse it throughout its lifetime. */
function captureSelfWindowsIdentity() {
    return selfIdentity ||= captureWindowsIdentity(process.pid, () => true);
}
/** Terminate only the process whose opened Windows handle has the captured exact creation FILETIME. */
async function terminateVerifiedWindowsProcess(pid, identity) {
    if (process.platform !== 'win32' || !Number.isSafeInteger(pid) || pid <= 0 || !/^\d+$/.test(identity))
        return 'unknown';
    const source = `using System; using System.Runtime.InteropServices;
public static class VerifiedProcess {
 [DllImport("kernel32.dll", SetLastError=true)] public static extern IntPtr OpenProcess(uint a,bool i,uint p);
 [DllImport("kernel32.dll", SetLastError=true)] public static extern bool GetProcessTimes(IntPtr h,out long c,out long e,out long k,out long u);
 [DllImport("kernel32.dll", SetLastError=true)] public static extern bool TerminateProcess(IntPtr h,uint c);
 [DllImport("kernel32.dll", SetLastError=true)] public static extern uint WaitForSingleObject(IntPtr h,uint ms);
 [DllImport("kernel32.dll")] public static extern bool CloseHandle(IntPtr h);
}`;
    const script = `Add-Type -TypeDefinition @'\n${source}\n'@; $h=[VerifiedProcess]::OpenProcess(0x101001,$false,${pid}); if ($h -eq [IntPtr]::Zero) { 'unknown'; exit }; try { [long]$c=0;[long]$e=0;[long]$k=0;[long]$u=0; if (-not [VerifiedProcess]::GetProcessTimes($h,[ref]$c,[ref]$e,[ref]$k,[ref]$u) -or $c.ToString() -ne '${identity}') { 'unknown'; exit }; if (-not [VerifiedProcess]::TerminateProcess($h,1)) { 'unknown'; exit }; if ([VerifiedProcess]::WaitForSingleObject($h,5000) -eq 0) { 'exited' } else { 'unknown' } } finally { [void][VerifiedProcess]::CloseHandle($h) }`;
    try {
        const { stdout } = await run('powershell.exe', ['-NoProfile', '-NonInteractive', '-Command', script], { windowsHide: true, timeout: 15000 });
        return stdout.trim() === 'exited' ? 'exited' : 'unknown';
    }
    catch {
        return 'unknown';
    }
}
/** Terminate a captured Windows root and descendants through identity-checked handles; ambiguity stays unknown. */
async function terminateVerifiedWindowsTree(pid, identity) {
    if (process.platform !== 'win32' || !Number.isSafeInteger(pid) || pid <= 0 || !/^\d+$/.test(identity))
        return 'unknown';
    const source = `using System; using System.Runtime.InteropServices;
public static class OwnedTree {
 [DllImport("kernel32.dll",SetLastError=true)] public static extern IntPtr OpenProcess(uint a,bool i,uint p);
 [DllImport("kernel32.dll",SetLastError=true)] public static extern bool GetProcessTimes(IntPtr h,out long c,out long e,out long k,out long u);
 [DllImport("kernel32.dll",SetLastError=true)] public static extern bool TerminateProcess(IntPtr h,uint c);
 [DllImport("kernel32.dll",SetLastError=true)] public static extern uint WaitForSingleObject(IntPtr h,uint ms);
 [DllImport("kernel32.dll")] public static extern bool CloseHandle(IntPtr h);
}`;
    const script = `Add-Type -TypeDefinition @'\n${source}\n'@;
$handles=@{}; $createdAt=@{}; $failed=$false;
function OpenOwned([int]$p,[long]$expected,[long]$tolerance) {
 $h=[OwnedTree]::OpenProcess(0x101001,$false,$p); if($h -eq [IntPtr]::Zero){return $false};
 [long]$c=0;[long]$e=0;[long]$k=0;[long]$u=0;
 if(-not [OwnedTree]::GetProcessTimes($h,[ref]$c,[ref]$e,[ref]$k,[ref]$u) -or [Math]::Abs($c-$expected) -gt $tolerance){[void][OwnedTree]::CloseHandle($h);return $false};
 $handles[$p]=$h; $createdAt[$p]=$c; return $true
}
try {
 if(-not (OpenOwned ${pid} ([long]'${identity}') 0)){$failed=$true}
 if(-not $failed) {
  $all=@(Get-CimInstance Win32_Process -ErrorAction Stop);
  do { $changed=$false; foreach($proc in $all) {
   $id=[int]$proc.ProcessId; $parent=[int]$proc.ParentProcessId;
   if($handles.ContainsKey($parent) -and -not $handles.ContainsKey($id)) {
    if($null -eq $proc.CreationDate){$failed=$true;break}; $created=$proc.CreationDate.ToUniversalTime().ToFileTimeUtc();
    if($created -lt $createdAt[$parent] -or -not (OpenOwned $id $created 10)){$failed=$true;break}; $changed=$true
   }
  }} while($changed -and -not $failed)
 }
 if(-not $failed) {
  foreach($id in @($handles.Keys | Where-Object { $_ -ne ${pid} })) { if(-not [OwnedTree]::TerminateProcess($handles[$id],1)){$failed=$true} }
  if(-not [OwnedTree]::TerminateProcess($handles[${pid}],1)){$failed=$true}
  foreach($h in $handles.Values){if([OwnedTree]::WaitForSingleObject($h,5000) -ne 0){$failed=$true}}
 }
 if(-not $failed) {
  $after=@(Get-CimInstance Win32_Process -ErrorAction Stop); $known=@{};foreach($id in $handles.Keys){$known[$id]=$true}
  do { $changed=$false; foreach($proc in $after){$id=[int]$proc.ProcessId;$parent=[int]$proc.ParentProcessId;if($known.ContainsKey($parent) -and -not $known.ContainsKey($id)){$known[$id]=$true;$failed=$true;$changed=$true}} } while($changed)
 }
 if($failed){'unknown'}else{'exited'}
} catch {'unknown'} finally {foreach($h in $handles.Values){[void][OwnedTree]::CloseHandle($h)}}`;
    try {
        const { stdout } = await run('powershell.exe', ['-NoProfile', '-NonInteractive', '-Command', script], { windowsHide: true, timeout: 30000 });
        return stdout.trim() === 'exited' ? 'observed_descendants_exit' : 'unknown';
    }
    catch {
        return 'unknown';
    }
}
//# sourceMappingURL=verified-process.js.map