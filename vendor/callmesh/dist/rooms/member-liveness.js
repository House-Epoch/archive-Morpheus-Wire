"use strict";
var __createBinding = (this && this.__createBinding) || (Object.create ? (function(o, m, k, k2) {
    if (k2 === undefined) k2 = k;
    var desc = Object.getOwnPropertyDescriptor(m, k);
    if (!desc || ("get" in desc ? !m.__esModule : desc.writable || desc.configurable)) {
      desc = { enumerable: true, get: function() { return m[k]; } };
    }
    Object.defineProperty(o, k2, desc);
}) : (function(o, m, k, k2) {
    if (k2 === undefined) k2 = k;
    o[k2] = m[k];
}));
var __setModuleDefault = (this && this.__setModuleDefault) || (Object.create ? (function(o, v) {
    Object.defineProperty(o, "default", { enumerable: true, value: v });
}) : function(o, v) {
    o["default"] = v;
});
var __importStar = (this && this.__importStar) || (function () {
    var ownKeys = function(o) {
        ownKeys = Object.getOwnPropertyNames || function (o) {
            var ar = [];
            for (var k in o) if (Object.prototype.hasOwnProperty.call(o, k)) ar[ar.length] = k;
            return ar;
        };
        return ownKeys(o);
    };
    return function (mod) {
        if (mod && mod.__esModule) return mod;
        var result = {};
        if (mod != null) for (var k = ownKeys(mod), i = 0; i < k.length; i++) if (k[i] !== "default") __createBinding(result, mod, k[i]);
        __setModuleDefault(result, mod);
        return result;
    };
})();
Object.defineProperty(exports, "__esModule", { value: true });
exports.LivenessMonitor = exports.START_TOLERANCE_MS = exports.LIVENESS_VERIFY_MS = exports.LIVENESS_POLL_MS = void 0;
exports.pidExists = pidExists;
exports.processStartMs = processStartMs;
exports.runningTargets = runningTargets;
exports.watchRoomLiveness = watchRoomLiveness;
exports.checkRoomLivenessOnce = checkRoomLivenessOnce;
const child_process_1 = require("child_process");
const fs = __importStar(require("fs"));
const os = __importStar(require("os"));
const room_progress_1 = require("./room-progress");
/**
 * Member liveness: notices within a quarter second when the process running a member's turn is gone.
 *
 * progress.json records, for every running member, the pid of the process running its turn and when that process
 * started. A pid alone is not enough: once a process exits, the system can hand its pid to an unrelated process, and
 * a plain "is this pid alive" check would then report the dead member as alive. So a pid counts as the member only
 * while the process holding it started when the recorded one did.
 *
 * The cheap check (does the pid exist) runs every 50 ms. The start-time check costs more on some systems (a
 * PowerShell call on Windows), so it runs when a pid is first watched and then every 10 s. A death is reported as a
 * `member_died` progress event on the room's hub channel and in progress.json.
 */
exports.LIVENESS_POLL_MS = 50;
exports.LIVENESS_VERIFY_MS = 10_000;
/** Start times are compared to within this much: Node's own start-up and clock rounding stay well inside it */
exports.START_TOLERANCE_MS = 3_000;
/** Whether a process with this pid exists (EPERM means it exists but belongs to someone else). */
function pidExists(pid) {
    if (!Number.isInteger(pid) || pid <= 0)
        return false;
    try {
        process.kill(pid, 0);
        return true;
    }
    catch (err) {
        return err.code === 'EPERM';
    }
}
let linuxBoot;
function linuxStartMs(pid) {
    try {
        if (!linuxBoot) {
            const btime = /^btime\s+(\d+)/m.exec(fs.readFileSync('/proc/stat', 'utf8'));
            if (!btime)
                return undefined;
            linuxBoot = { bootMs: Number(btime[1]) * 1000, hz: 100 };
        }
        const stat = fs.readFileSync(`/proc/${pid}/stat`, 'utf8');
        // the command name (field 2) can hold spaces and brackets: count fields after its closing bracket
        const fields = stat.slice(stat.lastIndexOf(')') + 2).split(' ');
        const ticks = Number(fields[19]); // field 22 overall
        return Number.isFinite(ticks) ? Math.round(linuxBoot.bootMs + (ticks * 1000) / linuxBoot.hz) : undefined;
    }
    catch {
        return undefined;
    }
}
function run(file, args) {
    return new Promise((resolve) => {
        (0, child_process_1.execFile)(file, args, { windowsHide: true, timeout: 15_000 }, (err, stdout) => resolve(err ? undefined : String(stdout).trim()));
    });
}
/** When the process with this pid started, in ms since the epoch; undefined when it is gone or cannot be read. */
async function processStartMs(pid) {
    if (!Number.isInteger(pid) || pid <= 0)
        return undefined;
    if (process.platform === 'linux')
        return linuxStartMs(pid);
    if (process.platform === 'win32') {
        const out = await run('powershell.exe', [
            '-NoProfile', '-NonInteractive', '-Command',
            `try { [DateTimeOffset]::new((Get-Process -Id ${pid} -ErrorAction Stop).StartTime).ToUnixTimeMilliseconds() } catch { '' }`,
        ]);
        const n = Number(out);
        return out && Number.isFinite(n) && n > 0 ? n : undefined;
    }
    const out = await run('ps', ['-o', 'lstart=', '-p', String(pid)]);
    const t = out ? Date.parse(out) : NaN;
    return Number.isFinite(t) ? t : undefined;
}
/**
 * Watches member processes and calls `onDied` once per target whose process exits, or whose pid now belongs to a
 * process that started at another time. Clock, pid check and start-time reader can be swapped for tests.
 */
class LivenessMonitor {
    onDied;
    watched = new Map();
    timer;
    pollMs;
    verifyMs;
    toleranceMs;
    exists;
    startTime;
    now;
    constructor(onDied, opts = {}) {
        this.onDied = onDied;
        this.pollMs = opts.pollMs ?? exports.LIVENESS_POLL_MS;
        this.verifyMs = opts.verifyMs ?? exports.LIVENESS_VERIFY_MS;
        this.toleranceMs = opts.toleranceMs ?? exports.START_TOLERANCE_MS;
        this.exists = opts.exists ?? pidExists;
        this.startTime = opts.startTime ?? processStartMs;
        this.now = opts.now ?? Date.now;
    }
    key(t) {
        return `${t.member}|${t.pid}|${t.startMs ?? ''}`;
    }
    /** Makes the watched set exactly `targets` (members no longer running are dropped). */
    sync(targets) {
        const keep = new Set(targets.map((t) => this.key(t)));
        for (const [k, w] of this.watched)
            if (!keep.has(k)) {
                w.done = true;
                this.watched.delete(k);
            }
        for (const t of targets) {
            const k = this.key(t);
            if (this.watched.has(k))
                continue;
            const w = { t: { ...t }, verifiedAt: 0, verifying: false, done: false };
            this.watched.set(k, w);
            this.checkOne(k, w); // a process already gone is reported at once
        }
    }
    get size() {
        return this.watched.size;
    }
    died(k, w, reason) {
        if (w.done)
            return;
        w.done = true;
        this.watched.delete(k);
        try {
            this.onDied(w.t, reason);
        }
        catch { /* a listener never stops the monitor */ }
    }
    checkOne(k, w) {
        if (w.done)
            return;
        if (!this.exists(w.t.pid))
            return this.died(k, w, 'exited');
        if (!w.verifying && this.now() - w.verifiedAt >= this.verifyMs) {
            w.verifying = true;
            this.startTime(w.t.pid).then((started) => {
                w.verifying = false;
                w.verifiedAt = this.now();
                if (w.done)
                    return;
                if (started === undefined) {
                    // unreadable: gone by now (the next poll reports it) or not ours to read; the pid check still runs
                    return;
                }
                if (w.t.startMs === undefined) {
                    w.t.startMs = started;
                    return;
                }
                if (Math.abs(started - w.t.startMs) > this.toleranceMs)
                    this.died(k, w, 'exited (its pid now belongs to another process)');
            }, () => { w.verifying = false; w.verifiedAt = this.now(); });
        }
    }
    /** One round of checks (the timer calls this; tests may call it by hand). */
    check() {
        for (const [k, w] of [...this.watched])
            this.checkOne(k, w);
    }
    start() {
        if (!this.timer) {
            this.timer = setInterval(() => this.check(), this.pollMs);
            this.timer.unref?.();
        }
        return this;
    }
    stop() {
        if (this.timer)
            clearInterval(this.timer);
        this.timer = undefined;
        for (const w of this.watched.values())
            w.done = true;
        this.watched.clear();
    }
}
exports.LivenessMonitor = LivenessMonitor;
/** The running members in progress.json whose process this machine can check. */
function runningTargets(roomDir) {
    const state = (0, room_progress_1.readProgressState)(roomDir);
    const host = os.hostname();
    const out = [];
    for (const [member, m] of Object.entries(state.members)) {
        if (!m.running || !m.pid || (m.host && m.host !== host))
            continue;
        out.push({ member, pid: m.pid, startMs: m.pidStartMs });
    }
    return out;
}
/**
 * Watches one room's running members: re-reads progress.json every `refreshMs` for turns that started or ended,
 * and reports each death through RoomProgress (progress.json) and `publish` (the hub channel room:<roomId>).
 */
function watchRoomLiveness(roomDir, publish, opts = {}) {
    const progress = new room_progress_1.RoomProgress(roomDir, publish);
    const monitor = new LivenessMonitor((t, reason) => {
        const ev = progress.died(t.member, { pid: t.pid, startMs: t.startMs }, reason);
        if (ev)
            opts.onDied?.(ev);
    }, opts);
    const refresh = () => monitor.sync(runningTargets(roomDir));
    refresh();
    monitor.start();
    const timer = setInterval(refresh, opts.refreshMs ?? 1000);
    timer.unref?.();
    return { monitor, refresh, stop: () => { clearInterval(timer); monitor.stop(); } };
}
/**
 * A one-off check for `room read --progress`: any running member whose process is gone (or whose pid was reused) is
 * reported dead now, so a reader never shows a turn as running after its process has gone.
 */
async function checkRoomLivenessOnce(roomDir, publish, opts = {}) {
    const exists = opts.exists ?? pidExists;
    const startTime = opts.startTime ?? processStartMs;
    const tolerance = opts.toleranceMs ?? exports.START_TOLERANCE_MS;
    const progress = new room_progress_1.RoomProgress(roomDir, publish);
    const out = [];
    await Promise.all(runningTargets(roomDir).map(async (t) => {
        let reason;
        if (!exists(t.pid))
            reason = 'exited';
        else if (t.startMs !== undefined) {
            const started = await startTime(t.pid);
            if (started !== undefined && Math.abs(started - t.startMs) > tolerance)
                reason = 'exited (its pid now belongs to another process)';
            else if (started === undefined && !exists(t.pid))
                reason = 'exited';
        }
        if (!reason)
            return;
        const ev = progress.died(t.member, t, reason);
        if (ev)
            out.push(ev);
    }));
    return out;
}
//# sourceMappingURL=member-liveness.js.map