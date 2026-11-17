"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.ChildStopper = exports.StopRequested = exports.DEFAULT_STOP_GRACE_MS = void 0;
exports.defaultStopGraceMs = defaultStopGraceMs;
exports.bindStopContext = bindStopContext;
exports.stopCallFor = stopCallFor;
exports.strongestStopped = strongestStopped;
exports.warmWindowsProcessTable = warmWindowsProcessTable;
exports.listWindowsProcessTable = listWindowsProcessTable;
exports.hardKillTree = hardKillTree;
exports.sweepProcessGroup = sweepProcessGroup;
const child_process_1 = require("child_process");
const child_env_1 = require("./child-env");
/**
 * THE STOP CONTRACT. Every process this engine starts for a provider is stopped the same way, whichever driver
 * started it and whoever asked (cancel, abort signal, timeout, session close):
 *
 *   (a) stop request   the polite stop: stdin is closed when it is still open (the live pipe's own "you are done"),
 *                      and on macOS/Linux the process group gets SIGTERM.
 *   (b) grace period   the process gets `graceMs` (default 3 s) to end by itself.
 *   (c) hard kill      if it is still there, its whole process TREE is killed: on Windows, descendant process ids are
 *                      captured first via Win32 Toolhelp32 snapshot, then the root and every captured descendant id
 *                      are terminated; elsewhere, SIGKILL goes to the detached process group (`-pid`).
 *   (d) one event      exactly ONE `stopped` event is reported per process, saying why and whether it ended
 *                      'graceful' or was 'killed'. `stop()` resolves only after the process has exited; calling it
 *                      again returns the same promise and reports nothing more.
 *
 * Windows has no SIGTERM for a console process. So when stdin is not open there (a one-shot call, whose stdin was
 * closed right after the prompt), there is no polite stop to deliver; the grace period is then skipped and the
 * tree is killed at once (`graceMs: 0` in the event).
 *
 * After a graceful end, anything the process left behind is swept too (its process group on macOS/Linux; the
 * descendants it had when the stop began on Windows), so "stopped" always means the whole tree is gone.
 */
exports.DEFAULT_STOP_GRACE_MS = 3000;
/** How long to wait for the exit to be confirmed after a hard kill, before trying once more and then reporting `exited: false`. */
const EXIT_CONFIRM_MS = 5000;
/** The default grace period: CALLMESH_STOP_GRACE_MS when it is a number of milliseconds, else 3000. */
function defaultStopGraceMs() {
    const fromEnv = Number(process.env.CALLMESH_STOP_GRACE_MS);
    return Number.isFinite(fromEnv) && fromEnv >= 0 && process.env.CALLMESH_STOP_GRACE_MS !== '' ? fromEnv : exports.DEFAULT_STOP_GRACE_MS;
}
function cleanGraceMs(...candidates) {
    for (const value of candidates) {
        if (typeof value === 'number' && Number.isFinite(value) && value >= 0)
            return value;
    }
    return defaultStopGraceMs();
}
/** The abort reason of a stop asked through the stop contract: carries why, and optionally its own grace period. */
class StopRequested extends Error {
    stopReason;
    graceMs;
    constructor(options = {}) {
        super(`CLI process stopped (${options.reason || 'stop'})`);
        this.name = 'StopRequested';
        this.stopReason = options.reason || 'stop';
        this.graceMs = options.graceMs;
    }
}
exports.StopRequested = StopRequested;
const stopContexts = new WeakMap();
/**
 * Ties a stop context to an abort signal. Whatever process is started with that signal reports its `stopped` event
 * to the context, without the driver in between having to pass anything along.
 */
function bindStopContext(signal, context) {
    stopContexts.set(signal, context);
}
/**
 * The stop to perform for a signal: its reason (from a `StopRequested` abort reason, else 'aborted'), its grace
 * period and where to report. `reason` overrides the reason, e.g. 'timeout' for a stop the signal did not ask for.
 */
function stopCallFor(signal, reason, fallbackGraceMs) {
    const context = signal ? stopContexts.get(signal) : undefined;
    const requested = signal?.aborted && signal.reason instanceof StopRequested ? signal.reason : undefined;
    return {
        reason: reason || requested?.stopReason || 'aborted',
        graceMs: requested?.graceMs ?? context?.graceMs ?? fallbackGraceMs,
        onStopped: context?.onStopped,
    };
}
/**
 * The one event for a turn out of what its process(es) reported. One process per turn is the rule; should a driver
 * have stopped several, a kill outranks a graceful end.
 */
function strongestStopped(events) {
    return events.find((event) => event.outcome === 'killed') ?? events[events.length - 1];
}
function hasExited(child) {
    return child.exitCode !== null || child.signalCode !== null;
}
function waitForExit(child, maxWaitMs) {
    if (hasExited(child))
        return Promise.resolve();
    return new Promise((resolve) => {
        const done = () => {
            clearTimeout(giveUp);
            child.removeListener('exit', done);
            resolve();
        };
        const giveUp = setTimeout(done, maxWaitMs);
        child.once('exit', done);
    });
}
/** macOS/Linux: signal the process group (the child is its leader, spawned detached), else the process alone. */
function signalGroup(pid, signal) {
    try {
        process.kill(-pid, signal);
    }
    catch {
        try {
            process.kill(pid, signal);
        }
        catch {
            // already gone
        }
    }
}
const TOOLHELP_DAEMON_SCRIPT = [
    "$mod = [AppDomain]::CurrentDomain.DefineDynamicAssembly([Reflection.AssemblyName]::new('T'),'Run').DefineDynamicModule('M')",
    "$tb = $mod.DefineType('K','Public,Abstract,Sealed')",
    "function Def($n, $ret, $prms) { $m = $tb.DefinePInvokeMethod($n,'kernel32.dll',([Reflection.MethodAttributes]'Public,Static,PinvokeImpl'),[Reflection.CallingConventions]::Standard,$ret,$prms,[Runtime.InteropServices.CallingConvention]::Winapi,[Runtime.InteropServices.CharSet]::Unicode); $m.SetImplementationFlags([Reflection.MethodImplAttributes]::PreserveSig) }",
    "Def 'CreateToolhelp32Snapshot' ([IntPtr]) @([uint32],[uint32])",
    "Def 'Process32FirstW' ([bool]) @([IntPtr],[IntPtr])",
    "Def 'Process32NextW' ([bool]) @([IntPtr],[IntPtr])",
    "Def 'OpenProcess' ([IntPtr]) @([uint32],[bool],[uint32])",
    "Def 'GetProcessTimes' ([bool]) @([IntPtr],[Int64].MakeByRefType(),[Int64].MakeByRefType(),[Int64].MakeByRefType(),[Int64].MakeByRefType())",
    "Def 'CloseHandle' ([bool]) @([IntPtr])",
    "$k = $tb.CreateType()",
    "function CTime([int]$id) { if ($id -le 0) { return [Int64]0 }; $ct=[Int64]0;$et=[Int64]0;$kt=[Int64]0;$ut=[Int64]0; $ph=$k::OpenProcess(0x1000,$false,[uint32]$id); if ($ph -ne [IntPtr]::Zero) { [void]$k::GetProcessTimes($ph,[ref]$ct,[ref]$et,[ref]$kt,[ref]$ut); [void]$k::CloseHandle($ph) }; return $ct }",
    "$buf = [Runtime.InteropServices.Marshal]::AllocHGlobal(600)",
    "$sz = if ([IntPtr]::Size -eq 8) { 568 } else { 556 }",
    "$ppOff = if ([IntPtr]::Size -eq 8) { 32 } else { 24 }",
    "[Console]::Out.WriteLine('READY')",
    "[Console]::Out.Flush()",
    "while ($null -ne ($cmd = [Console]::In.ReadLine())) {",
    "  $h = $k::CreateToolhelp32Snapshot(2, 0)",
    "  [Runtime.InteropServices.Marshal]::WriteInt32($buf, 0, $sz)",
    "  $rows = [System.Collections.Generic.List[int[]]]::new(1536)",
    "  $byParent = @{}",
    "  if ($k::Process32FirstW($h, $buf)) {",
    "    do {",
    "      $id = [Runtime.InteropServices.Marshal]::ReadInt32($buf, 8)",
    "      $pp = [Runtime.InteropServices.Marshal]::ReadInt32($buf, $ppOff)",
    "      $rows.Add([int[]]@($id, $pp))",
    "      if (-not $byParent.ContainsKey($pp)) { $byParent[$pp] = [System.Collections.Generic.List[int]]::new() }",
    "      $byParent[$pp].Add($id)",
    "    } while ($k::Process32NextW($h, $buf))",
    "  }",
    "  [void]$k::CloseHandle($h)",
    "  $want = [System.Collections.Generic.HashSet[int]]::new()",
    "  $q = [System.Collections.Generic.Queue[int]]::new()",
    "  if ($cmd -ne '*') {",
    "    foreach ($tok in ($cmd -split ',')) {",
    "      $v = 0",
    "      if ([int]::TryParse($tok, [ref]$v) -and $v -gt 0) {",
    "        if ($want.Add($v)) { $q.Enqueue($v) }",
    "      }",
    "    }",
    "    while ($q.Count -gt 0) {",
    "      $cur = $q.Dequeue()",
    "      if ($byParent.ContainsKey($cur)) {",
    "        foreach ($ch in $byParent[$cur]) {",
    "          if ($want.Add($ch)) { $q.Enqueue($ch) }",
    "        }",
    "      }",
    "    }",
    "  }",
    "  $sb = [Text.StringBuilder]::new(16384)",
    "  foreach ($r in $rows) {",
    "    $ct = if ($want.Contains($r[0])) { CTime $r[0] } else { [Int64]0 }",
    "    [void]$sb.Append($r[0]).Append(' ').Append($r[1]).Append(' ').Append($ct).Append([char]10)",
    "  }",
    "  [void]$sb.Append('END').Append([char]10)",
    "  [Console]::Out.Write($sb.ToString())",
    "  [Console]::Out.Flush()",
    "}",
].join('; ');
let helperInstance;
function parseSnapshotOutput(raw, helperPid) {
    const rows = [];
    for (const line of raw.split(/\r?\n/)) {
        const trimmed = line.trim();
        if (!trimmed || trimmed === 'END' || trimmed === 'READY')
            continue;
        const parts = trimmed.split(' ');
        if (parts.length < 2)
            continue;
        const pid = Number(parts[0]);
        const parent = Number(parts[1]);
        const created = parts[2] || '0';
        if (pid > 0 && pid !== helperPid && Number.isFinite(parent)) {
            rows.push({ pid, parent, created });
        }
    }
    return rows;
}
function getSnapshotHelper() {
    if (helperInstance)
        return helperInstance;
    const proc = (0, child_process_1.spawn)('powershell.exe', ['-NoProfile', '-NonInteractive', '-Command', TOOLHELP_DAEMON_SCRIPT], {
        windowsHide: true,
        stdio: ['pipe', 'pipe', 'ignore'],
        env: (0, child_env_1.inheritedParentEnv)(),
    });
    proc.unref();
    proc.stdin?.unref?.();
    proc.stdout?.unref?.();
    let buffer = '';
    let waiter;
    let waitingFor = 'READY\n';
    const reset = () => {
        if (helperInstance?.proc === proc)
            helperInstance = undefined;
        const w = waiter;
        waiter = undefined;
        w?.(undefined);
    };
    proc.on('exit', reset);
    proc.on('error', reset);
    proc.stdin?.on('error', reset);
    process.once('exit', () => {
        try {
            proc.kill();
        }
        catch {
            // already gone
        }
    });
    proc.stdout?.on('data', (chunk) => {
        buffer += chunk.toString('utf8').replace(/\r\n/g, '\n');
        if (waiter) {
            const idx = buffer.indexOf(waitingFor);
            if (idx >= 0) {
                const out = buffer.slice(0, idx);
                buffer = buffer.slice(idx + waitingFor.length);
                const w = waiter;
                waiter = undefined;
                w(out);
            }
        }
    });
    const awaitMarker = (marker, timeoutMs) => new Promise((resolve) => {
        const existingIdx = buffer.indexOf(marker);
        if (existingIdx >= 0) {
            const out = buffer.slice(0, existingIdx);
            buffer = buffer.slice(existingIdx + marker.length);
            resolve(out);
            return;
        }
        proc.stdout?.ref?.();
        waitingFor = marker;
        const timer = setTimeout(() => {
            if (waiter === finish) {
                waiter = undefined;
                proc.stdout?.unref?.();
                try {
                    proc.kill();
                }
                catch {
                    // ignore
                }
                reset();
                resolve(undefined);
            }
        }, timeoutMs);
        timer.unref?.();
        const finish = (raw) => {
            clearTimeout(timer);
            proc.stdout?.unref?.();
            resolve(raw);
        };
        waiter = finish;
    });
    const ready = awaitMarker('READY\n', 6000).then(async (r) => {
        if (r === undefined)
            return false;
        // Prime JIT once on startup so the first real tree capture runs in ~20ms (well within the 250ms death-record budget).
        try {
            proc.stdin?.write(`${process.pid}\n`);
            const warm = await awaitMarker('END\n', 4000);
            return warm !== undefined;
        }
        catch {
            return false;
        }
    });
    const helper = {
        proc,
        ready,
        queue: ready,
        query(cmd) {
            const next = helper.queue.then(async () => {
                const ok = await ready;
                if (!ok || !proc.stdin || proc.stdin.destroyed)
                    return undefined;
                try {
                    proc.stdin.write(`${cmd}\n`);
                }
                catch {
                    reset();
                    return undefined;
                }
                const out = await awaitMarker('END\n', 5000);
                if (out === undefined)
                    return undefined;
                return parseSnapshotOutput(out, proc.pid);
            });
            helper.queue = next.catch(() => undefined);
            return next;
        },
    };
    helperInstance = helper;
    return helper;
}
/** Pre-warms the unref'd Windows Toolhelp32 helper in the background when a supervised child is created. */
function warmWindowsProcessTable() {
    if (process.platform !== 'win32')
        return;
    try {
        void getSnapshotHelper();
    }
    catch {
        // best effort
    }
}
/**
 * Windows: reads the live process parent table (and creation times for `roots` and their descendants) via Win32
 * `CreateToolhelp32Snapshot`. Shared by `stop-contract.ts` and `rooms/holder-tree.ts`.
 */
async function listWindowsProcessTable(roots) {
    if (process.platform !== 'win32')
        return undefined;
    const valid = (roots || []).filter((p) => Number.isInteger(p) && p > 0);
    const cmd = valid.length > 0 ? valid.join(',') : '*';
    const rows = await getSnapshotHelper().query(cmd);
    if (rows !== undefined)
        return rows;
    // Retry once on a fresh helper if the previous one died mid-flight
    return getSnapshotHelper().query(cmd);
}
/** Compares two non-zero creation times given as decimal tick counts. */
function isStrictlyOlder(a, b) {
    if (!a || !b || a === '0' || b === '0')
        return false;
    return a.length !== b.length ? a.length < b.length : a < b;
}
/**
 * Captures every descendant row under `rootPids` from a single snapshot. Works both while a root is still running
 * and when a root just exited (children still carry its parent id in the kernel table).
 */
async function captureWindowsDescendants(rootPids) {
    const valid = rootPids.filter((p) => Number.isInteger(p) && p > 0 && p !== process.pid);
    if (valid.length === 0)
        return [];
    const rows = await listWindowsProcessTable(valid);
    if (!rows)
        return [];
    const byPid = new Map();
    const byParent = new Map();
    for (const row of rows) {
        byPid.set(row.pid, row);
        let children = byParent.get(row.parent);
        if (!children) {
            children = [];
            byParent.set(row.parent, children);
        }
        children.push(row);
    }
    const descendants = [];
    const seen = new Set(valid);
    const queue = valid.map((pid) => ({
        pid,
        created: byPid.get(pid)?.created || '0',
    }));
    while (queue.length > 0) {
        const parent = queue.shift();
        for (const child of byParent.get(parent.pid) || []) {
            if (child.pid === process.pid || seen.has(child.pid))
                continue;
            // A child cannot have started before its parent; an older entry belongs to a reused parent pid.
            if (isStrictlyOlder(child.created, parent.created))
                continue;
            seen.add(child.pid);
            descendants.push(child);
            queue.push({ pid: child.pid, created: child.created });
        }
    }
    return descendants;
}
/**
 * THE ONE WINDOWS TREE-KILL PATH:
 *   1. Capture all descendant process ids first (while the tree is intact so no grandchild is orphaned out of view).
 *   2. End each root and every captured descendant id.
 */
async function killWindowsProcessTrees(rootPids) {
    const roots = rootPids.filter((p) => Number.isInteger(p) && p > 0 && p !== process.pid);
    if (roots.length === 0)
        return;
    const descendants = await captureWindowsDescendants(roots);
    for (const id of [...roots, ...descendants.map((d) => d.pid)]) {
        if (id === process.pid)
            continue;
        try {
            process.kill(id, 'SIGKILL');
        }
        catch {
            // already gone
        }
    }
}
/**
 * Step (c) on its own: kills a process and everything under it, now. On Windows, captures the descendant process ids
 * first, then ends the root and every captured id, so no grandchild survives.
 */
async function hardKillTree(pid, _opts = {}) {
    if (!pid || pid <= 0 || pid === process.pid)
        return;
    if (process.platform === 'win32') {
        await killWindowsProcessTrees([pid]);
        return;
    }
    signalGroup(pid, 'SIGKILL');
}
/** After a process has ended by itself: removes what it left running in its process group (macOS/Linux). */
function sweepProcessGroup(pid) {
    // On Windows nothing can be found through a parent that is gone, and its number may already belong to another
    // program, so nothing is done there.
    if (!pid || pid <= 0 || process.platform === 'win32')
        return;
    try {
        // the group only: the leader is gone, so its own number is never signalled
        process.kill(-pid, 'SIGKILL');
    }
    catch {
        // nothing left in the group
    }
}
/** Windows: kills those of `before` that are still the same running processes (and anything spawned under them). */
async function killWindowsSurvivors(before) {
    if (before.length === 0)
        return;
    const now = await listWindowsProcessTable(before.map((b) => b.pid));
    if (!now)
        return;
    const aliveRoots = before
        .filter((b) => now.some((n) => n.pid === b.pid && (b.created !== '0' && n.created !== '0' && n.created === b.created)))
        .map((b) => b.pid);
    await killWindowsProcessTrees(aliveRoots);
}
/**
 * Stops one child process by the stop contract. One stopper per process; `stop()` may be called any number of
 * times and by anyone: the first call runs the contract, every call gets the same promise and the same event.
 */
class ChildStopper {
    child;
    defaults;
    stopping;
    constructor(child, defaults = {}) {
        this.child = child;
        this.defaults = defaults;
        warmWindowsProcessTable();
    }
    /** Whether a stop has been asked for (it may still be in its grace period). */
    get requested() {
        return this.stopping !== undefined;
    }
    stop(call = {}) {
        if (!this.stopping) {
            this.stopping = this.run(call).then((event) => {
                try {
                    call.onStopped?.(event);
                }
                catch {
                    // a listener's failure must not undo a finished stop
                }
                return event;
            });
        }
        return this.stopping;
    }
    async run(call) {
        const started = Date.now();
        const child = this.child;
        const pid = child.pid;
        const windows = process.platform === 'win32';
        let graceMs = cleanGraceMs(call.graceMs, this.defaults.graceMs);
        let outcome = 'graceful';
        if (pid && !hasExited(child)) {
            const stdinOpen = Boolean(child.stdin && !child.stdin.destroyed && !child.stdin.writableEnded);
            const politeStopExists = graceMs > 0 && (windows ? stdinOpen : true);
            let before = [];
            if (politeStopExists) {
                // Windows: note the tree while it is whole, so nothing it leaves behind is lost once the parent is gone
                if (windows)
                    before = await captureWindowsDescendants([pid]);
                // (a) the stop request
                if (stdinOpen) {
                    try {
                        child.stdin.end();
                    }
                    catch {
                        // already closing
                    }
                }
                if (!windows)
                    signalGroup(pid, 'SIGTERM');
                // (b) the grace period
                await waitForExit(child, graceMs);
            }
            else {
                graceMs = 0;
            }
            if (!hasExited(child)) {
                // (c) the hard kill of the whole tree
                outcome = 'killed';
                await hardKillTree(pid, { wait: true });
                await waitForExit(child, EXIT_CONFIRM_MS);
                if (!hasExited(child)) {
                    await hardKillTree(pid, { wait: true });
                    await waitForExit(child, EXIT_CONFIRM_MS);
                }
            }
            if (windows)
                await killWindowsSurvivors(before);
            else
                sweepProcessGroup(pid);
        }
        else if (pid) {
            graceMs = 0;
            sweepProcessGroup(pid);
        }
        else {
            graceMs = 0;
        }
        // (d) the one event
        return {
            reason: call.reason || 'stop',
            outcome,
            pid,
            exited: !pid || hasExited(child),
            exitCode: child.exitCode,
            signal: child.signalCode,
            graceMs,
            durationMs: Date.now() - started,
        };
    }
}
exports.ChildStopper = ChildStopper;
//# sourceMappingURL=stop-contract.js.map