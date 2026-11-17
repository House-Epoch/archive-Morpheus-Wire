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
exports.JobLogProgress = exports.FileTail = exports.RoomWatcher = void 0;
exports.legacyRunningMember = legacyRunningMember;
exports.runRoomWatch = runRoomWatch;
const fs = __importStar(require("fs"));
const path = __importStar(require("path"));
const agy_1 = require("../providers/agy");
const claude_1 = require("../providers/claude");
const codex_1 = require("../providers/codex");
const grok_1 = require("../providers/grok");
const kimi_1 = require("../providers/kimi");
const muse_1 = require("../providers/muse");
const member_liveness_1 = require("./member-liveness");
const room_progress_1 = require("./room-progress");
/**
 * `callmesh room watch`: prints a room's progress events live, one line each, and `<member> dead` when a running
 * member has sent nothing (not even a heartbeat) for three minutes.
 *
 * The events come from the hub log, which every process appends to, so watch works from any terminal while the turn
 * runs in a background job. A turn started by an engine older than progress events publishes nothing; for those,
 * watch reads the job's own log through the drivers' existing stream parsers and prints the same kinds of line.
 */
const PARSERS = {
    agy: agy_1.parseAgyStreamLine,
    claude: claude_1.parseClaudeStreamLine,
    codex: codex_1.parseCodexStreamLine,
    grok: grok_1.parseGrokStreamLine,
    kimi: kimi_1.parseKimiStreamLine,
    muse: muse_1.parseMuseStreamLine,
};
/** Diagnostic lines a CLI writes to stderr (timestamps, log levels): never progress. */
const NOISE_RE = /^\s*(\d{4}-\d\d-\d\dT\S+\s+)?(ERROR|WARN|WARNING|INFO|DEBUG|TRACE)\b|^\s*$/;
/**
 * The watch state machine. It takes hub lines and clock ticks and returns the lines to print, so it can be tested
 * without files or timers.
 */
class RoomWatcher {
    opts;
    deadAfterMs;
    lastAt = new Map();
    dead = new Set();
    active = new Set();
    /** member_died events already printed (they arrive both from this watch's own monitor and from the hub) */
    diedSeqs = new Set();
    constructor(opts) {
        this.opts = opts;
        this.deadAfterMs = opts.deadAfterMs ?? room_progress_1.DEAD_AFTER_MS;
    }
    /** Marks a member as running since `at` (from progress.json when watch starts). */
    running(member, at) {
        this.active.add(member);
        this.lastAt.set(member, at);
    }
    isRunning(member) {
        return this.active.has(member);
    }
    render(ev, note) {
        return this.opts.json ? JSON.stringify(note ? { ...ev, source: note } : ev) : (0, room_progress_1.formatProgressLine)(ev) + (note ? ` (${note})` : '');
    }
    /** A progress event, from the hub or from a job log. */
    event(ev, now, note) {
        if (ev.kind === 'member_died') {
            // the turn's process is gone: the member is no longer running, and is not reported again as silent
            if (this.diedSeqs.has(ev.seq))
                return [];
            this.diedSeqs.add(ev.seq);
            this.active.delete(ev.member);
            this.dead.add(ev.member);
            this.lastAt.delete(ev.member);
            return [this.render(ev, note)];
        }
        this.active.add(ev.member);
        this.lastAt.set(ev.member, now);
        this.dead.delete(ev.member);
        return [this.render(ev, note)];
    }
    /** One line of the hub log. */
    hubLine(line, now) {
        let msg;
        try {
            msg = JSON.parse(line);
        }
        catch {
            return [];
        }
        if (msg.channel !== `room:${this.opts.roomId}`)
            return [];
        const p = msg.metadata?.progress;
        if (msg.type === 'session_event' && p && typeof p.member === 'string')
            return this.event(p, now);
        if (msg.type === 'message')
            return this.roomMessage(msg.sender || '', msg.text || '', msg.metadata?.seq, msg.timestamp, now);
        return [];
    }
    /** A message posted to the room: a member's reply ends its turn; a stop or failure notice ends the named member's. */
    roomMessage(sender, text, seq, timestamp, now) {
        const t = (timestamp || new Date(now).toISOString()).slice(11, 19);
        const ended = [];
        if (this.opts.members.some((m) => m.name === sender))
            ended.push(sender);
        if (sender === 'room') {
            const m = /^@([a-z][a-z0-9_-]*) (did not answer|was stopped|is at its cap)/.exec(text);
            if (m)
                ended.push(m[1]);
        }
        for (const name of ended) {
            this.active.delete(name);
            this.dead.delete(name);
        }
        if (!ended.length && sender !== 'room')
            return [];
        const line = `${t} message #${seq ?? '?'} ${sender}: ${text.replace(/\s+/g, ' ').trim().slice(0, 160)}`;
        return [this.opts.json ? JSON.stringify({ message: { seq, from: sender, text, at: timestamp } }) : line];
    }
    /** Clock tick: reports each running member silent for longer than the dead limit, once. */
    tick(now) {
        const out = [];
        for (const name of this.active) {
            const last = this.lastAt.get(name) ?? now;
            if (now - last >= this.deadAfterMs && !this.dead.has(name)) {
                this.dead.add(name);
                out.push(this.opts.json ? JSON.stringify({ member: name, dead: true, silentMs: now - last }) : `${name} dead`);
            }
        }
        return out;
    }
}
exports.RoomWatcher = RoomWatcher;
/** Reads what has been appended to a file since the last call, in whole lines. */
class FileTail {
    file;
    offset;
    rest = '';
    constructor(file, opts = {}) {
        this.file = file;
        let size = 0;
        try {
            size = fs.statSync(file).size;
        }
        catch { /* not yet */ }
        this.offset = opts.fromStart ? 0 : opts.fromOffset ?? size;
    }
    read() {
        let size;
        try {
            size = fs.statSync(this.file).size;
        }
        catch {
            return [];
        }
        if (size < this.offset) {
            this.offset = 0;
            this.rest = '';
        } // truncated or replaced
        if (size === this.offset)
            return [];
        const fd = fs.openSync(this.file, 'r');
        try {
            const len = Math.min(size - this.offset, 8 * 1024 * 1024);
            const buf = Buffer.alloc(len);
            fs.readSync(fd, buf, 0, len, this.offset);
            this.offset += len;
            const text = this.rest + buf.toString('utf8');
            const lines = text.split(/\r?\n/);
            this.rest = lines.pop() || '';
            return lines.filter((l) => l.length > 0);
        }
        finally {
            fs.closeSync(fd);
        }
    }
}
exports.FileTail = FileTail;
/**
 * Who is running in a turn started by the older engine, which ran mentioned members one at a time in mention order:
 * the first member mentioned by the job's post (or by a reply after it) that has not answered yet.
 */
function legacyRunningMember(messages, payload, agents) {
    let start = -1;
    for (let i = messages.length - 1; i >= 0; i--) {
        if (messages[i].from === payload.from && messages[i].text === payload.text) {
            start = i;
            break;
        }
    }
    if (start < 0)
        return undefined;
    const pending = messages[start].mentions.filter((n) => agents.includes(n));
    for (const m of messages.slice(start + 1)) {
        let who;
        if (m.kind === 'message' && agents.includes(m.from))
            who = m.from;
        const stopped = /^@([a-z][a-z0-9_-]*) (did not answer|was stopped)/.exec(m.text);
        if (m.from === 'room' && stopped)
            who = stopped[1];
        if (who) {
            const idx = pending.indexOf(who);
            if (idx >= 0)
                pending.splice(idx, 1);
        }
        if (m.kind === 'message' && agents.includes(m.from))
            for (const n of m.mentions)
                if (agents.includes(n))
                    pending.push(n);
    }
    return pending[0];
}
/** Turns lines from an older engine's job log into progress events for the member that is running. */
class JobLogProgress {
    now;
    extractors = new Map();
    seq = 0;
    lastEventMs;
    constructor(now = Date.now) {
        this.now = now;
        this.lastEventMs = now();
    }
    line(line, member, provider) {
        if (!member || !provider || NOISE_RE.test(line))
            return [];
        const parse = PARSERS[provider];
        if (!parse)
            return [];
        let ex = this.extractors.get(member);
        if (!ex) {
            ex = new room_progress_1.ProgressExtractor();
            this.extractors.set(member, ex);
        }
        const out = [];
        for (const ev of parse(line)) {
            for (const p of ex.push(ev))
                out.push(this.make(member, p.kind, p.text));
        }
        return out;
    }
    heartbeat(member, quietMs) {
        return this.make(member, 'heartbeat', `job alive, quiet for ${Math.round(quietMs / 1000)}s`);
    }
    make(member, kind, text) {
        this.lastEventMs = this.now();
        return { seq: ++this.seq, member, kind, text: (0, room_progress_1.oneLine)((0, room_progress_1.redactSecrets)(text)), at: new Date(this.now()).toISOString() };
    }
}
exports.JobLogProgress = JobLogProgress;
function readMessages(roomDir) {
    const out = [];
    try {
        for (const line of fs.readFileSync(path.join(roomDir, 'messages.jsonl'), 'utf8').split('\n')) {
            if (!line.trim())
                continue;
            try {
                out.push(JSON.parse(line));
            }
            catch { /* torn line */ }
        }
    }
    catch { /* none yet */ }
    return out;
}
async function runRoomWatch(o) {
    const now = Date.now;
    const watcher = new RoomWatcher({ roomId: o.roomId, members: o.members, deadAfterMs: o.deadAfterMs, json: o.json });
    const pollMs = o.pollMs ?? 500;
    const heartbeatMs = o.heartbeatMs ?? room_progress_1.HEARTBEAT_MS;
    const jobsDir = o.jobsDir || path.join(path.dirname(path.dirname(o.roomDir)), 'jobs');
    const agents = o.members.map((m) => m.name);
    const providerOf = (name) => o.members.find((m) => m.name === name)?.provider;
    // members the engine marks as running right now
    const state = (0, room_progress_1.readProgressState)(o.roomDir);
    for (const [name, m] of Object.entries(state.members)) {
        if (m.running)
            watcher.running(name, m.last ? Date.parse(m.last.at) : m.startedAt ? Date.parse(m.startedAt) : now());
    }
    if (o.history && o.history > 0) {
        let size = 0;
        try {
            size = fs.statSync(o.hubLog).size;
        }
        catch { /* none */ }
        const back = new FileTail(o.hubLog, { fromOffset: Math.max(0, size - 4 * 1024 * 1024) }).read();
        const mine = back.filter((l) => l.includes(`"room:${o.roomId}"`) && l.includes('"progress"')).slice(-o.history);
        for (const l of mine) {
            try {
                const ev = JSON.parse(l).metadata?.progress;
                if (ev)
                    o.print(o.json ? JSON.stringify(ev) : (0, room_progress_1.formatProgressLine)(ev) + ' (earlier)');
            }
            catch { /* skip */ }
        }
    }
    const hub = new FileTail(o.hubLog);
    // jobs from an older engine: tailed through their logs
    const legacy = new Map();
    let lastJobScan = 0;
    const scanJobs = () => {
        lastJobScan = now();
        const native = new Set((0, room_progress_1.readProgressState)(o.roomDir).jobs || []);
        let names = [];
        try {
            names = fs.readdirSync(jobsDir).filter((n) => /^job-.*\.json$/.test(n));
        }
        catch {
            return;
        }
        for (const n of names) {
            const id = n.slice(0, -5);
            if (legacy.has(id) || native.has(id))
                continue;
            try {
                const rec = JSON.parse(fs.readFileSync(path.join(jobsDir, n), 'utf8'));
                if (rec.kind !== 'room_post' || rec.state !== 'running' || rec.payload?.roomId !== o.roomId)
                    continue;
                legacy.set(id, { tail: new FileTail(path.join(jobsDir, id + '.log')), payload: rec.payload, prog: new JobLogProgress(now), quietSince: now() });
                o.print(o.json ? JSON.stringify({ job: id, source: 'job log' }) : `watching job ${id} through its log (it started before live progress)`);
            }
            catch { /* mid-write */ }
        }
    };
    const deadline = o.forMs !== undefined ? now() + o.forMs : undefined;
    let stopped = false;
    const onSig = () => { stopped = true; };
    process.once('SIGINT', onSig);
    // a member whose turn process exits is reported within a quarter second, on the hub and in progress.json
    const liveness = o.liveness === false ? undefined : (0, member_liveness_1.watchRoomLiveness)(o.roomDir, o.publish || (() => undefined), {
        onDied: (ev) => { for (const out of watcher.event(ev, now()))
            o.print(out); },
    });
    try {
        scanJobs();
        while (!stopped && (deadline === undefined || now() < deadline)) {
            for (const line of hub.read())
                for (const out of watcher.hubLine(line, now()))
                    o.print(out);
            if (now() - lastJobScan > 10_000)
                scanJobs();
            for (const [id, j] of legacy) {
                let rec;
                try {
                    rec = JSON.parse(fs.readFileSync(path.join(jobsDir, id + '.json'), 'utf8'));
                }
                catch {
                    continue;
                }
                const member = legacyRunningMember(readMessages(o.roomDir), j.payload, agents);
                if (member && !watcher.isRunning(member))
                    watcher.running(member, now());
                for (const line of j.tail.read()) {
                    for (const ev of j.prog.line(line, member, member ? providerOf(member) : undefined)) {
                        for (const out of watcher.event(ev, now(), 'from job log'))
                            o.print(out);
                    }
                }
                const alive = rec.state === 'running' && rec.heartbeatAt && now() - Date.parse(rec.heartbeatAt) < 20_000;
                if (member && alive && now() - j.prog.lastEventMs >= heartbeatMs) {
                    for (const out of watcher.event(j.prog.heartbeat(member, now() - j.prog.lastEventMs), now(), 'from job log'))
                        o.print(out);
                }
                if (rec.state !== 'running') {
                    legacy.delete(id);
                    o.print(o.json ? JSON.stringify({ job: id, state: rec.state }) : `job ${id} ${rec.state}`);
                }
            }
            for (const out of watcher.tick(now()))
                o.print(out);
            await new Promise((r) => setTimeout(r, pollMs));
        }
    }
    finally {
        liveness?.stop();
        process.off('SIGINT', onSig);
    }
}
//# sourceMappingURL=room-watch.js.map