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
exports.MemberTurnProgress = exports.RoomProgress = exports.ProgressExtractor = exports.DEAD_AFTER_MS = exports.HEARTBEAT_MS = exports.PROGRESS_TEXT_MAX = void 0;
exports.oneLine = oneLine;
exports.redactSecrets = redactSecrets;
exports.describeToolUse = describeToolUse;
exports.readProgressState = readProgressState;
exports.selfStartMs = selfStartMs;
exports.formatProgressLine = formatProgressLine;
const crypto = __importStar(require("crypto"));
const fs = __importStar(require("fs"));
const os = __importStar(require("os"));
const path = __importStar(require("path"));
exports.PROGRESS_TEXT_MAX = 200;
/** Text is kept whole up to this length until redaction has run; only then is it cut to 200. */
const RAW_MAX = 4000;
/** Text ending in a secret's label: a streamed line is never cut right after one */
const LABEL_BEFORE_CUT_RE = /(KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL)\w*\s*[=:]?\s*$|\b(Bearer|Basic|Authorization:?)\s*$|["'][^"'\s]*$/i;
exports.HEARTBEAT_MS = 30_000;
exports.DEAD_AFTER_MS = 3 * 60_000;
/** One line, whitespace collapsed, at most `max` characters. */
function oneLine(text, max = exports.PROGRESS_TEXT_MAX) {
    const s = String(text ?? '').replace(/\s+/g, ' ').trim();
    return s.length > max ? s.slice(0, max - 1) + '…' : s;
}
const SECRET_TOKEN_RE = /\b(sk-[A-Za-z0-9_-]{8,}|sk_(live|test)_[A-Za-z0-9]{8,}|gh[pousr]_[A-Za-z0-9]{20,}|xox[abprs]-[A-Za-z0-9-]{10,}|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{20,}|eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}|lnp_[A-Za-z0-9]{8,})/g;
const SECRET_ASSIGN_RE = /\b([A-Za-z0-9_]*(?:KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL)[A-Za-z0-9_]*)(\s*[=:]\s*)("[^"]*"|'[^']*'|\S+)/gi;
const SECRET_HEADER_RE = /\b(Bearer|Basic)\s+[A-Za-z0-9._~+\/=-]{8,}/g;
/**
 * Hides secrets in a progress line before it leaves the process (hub, progress.json, the supervisor's model call):
 * the member's own environment values, key-shaped tokens, NAME_KEY=value assignments and bearer headers.
 */
function redactSecrets(text, known = []) {
    let out = text;
    for (const v of known)
        if (v && v.length >= 6)
            out = out.split(v).join('[redacted]');
    return out
        .replace(SECRET_TOKEN_RE, '[redacted]')
        .replace(SECRET_ASSIGN_RE, (_m, name, sep) => `${name}${sep}[redacted]`)
        .replace(SECRET_HEADER_RE, (_m, kind) => `${kind} [redacted]`);
}
function str(v) {
    return typeof v === 'string' && v.trim() ? v : undefined;
}
/** The interesting argument of a tool call: its command, file, pattern, query or address. */
function toolDetail(input) {
    if (typeof input === 'string') {
        try {
            return toolDetail(JSON.parse(input));
        }
        catch {
            return str(input);
        }
    }
    if (!input || typeof input !== 'object')
        return undefined;
    const o = input;
    for (const key of ['command', 'cmd', 'file_path', 'path', 'filePath', 'pattern', 'query', 'url', 'prompt', 'description']) {
        const v = o[key];
        if (typeof v === 'string' && v.trim())
            return v;
        if (Array.isArray(v) && v.length && v.every((x) => typeof x === 'string'))
            return v.join(' ');
    }
    return undefined;
}
/** Describes a tool call from the raw event the driver already parsed, whatever shape that provider uses. */
function describeToolUse(ev) {
    const raw = (ev.raw && typeof ev.raw === 'object' ? ev.raw : {});
    const item = raw.item && typeof raw.item === 'object' ? raw.item : undefined;
    const name = str(ev.text) || str(raw.name) || str(raw.function?.name) || str(raw.tool_name) || str(raw.tool) ||
        (item ? str(item.type)?.replace(/_/g, ' ') : undefined) || 'tool';
    const detail = toolDetail(raw.input) || toolDetail(raw.arguments) || toolDetail(raw.function?.arguments) ||
        toolDetail(raw.params) || (item ? toolDetail(item) : undefined) || toolDetail(raw);
    return oneLine(detail && detail !== name ? `${name}: ${detail}` : name, RAW_MAX);
}
const WAITING_RE = /permission|approval|approve|input[_ .-]?required|elicit|confirm/i;
/**
 * Turns one member's parsed provider events into progress events. Holds a little state: codex reports a command
 * when it starts and again when it completes, and streamed text arrives in fragments that are joined into one line.
 */
class ProgressExtractor {
    startedItems = new Set();
    textBuf = '';
    /** Returns zero or more {kind, text} for one event. Streamed text is held until flushText(). */
    push(ev) {
        const raw = (ev.raw && typeof ev.raw === 'object' ? ev.raw : {});
        const rawType = String(raw.type || '');
        const out = [];
        if (WAITING_RE.test(rawType) || WAITING_RE.test(String(raw.item?.type || ''))) {
            return [{ kind: 'waiting', text: oneLine(`waiting for input: ${str(raw.message) || str(raw.item?.message) || rawType}`, RAW_MAX) }];
        }
        switch (ev.type) {
            case 'tool_use': {
                const id = str(raw.item?.id) || str(raw.id);
                if (/\.completed$|^item\.updated$/.test(rawType) && id && this.startedItems.has(id))
                    return out; // already reported at its start
                if (id && /\.started$/.test(rawType))
                    this.startedItems.add(id);
                out.push(...this.flushText());
                out.push({ kind: 'doing', text: describeToolUse(ev) });
                return out;
            }
            case 'message': {
                out.push(...this.flushText());
                if (str(ev.text))
                    out.push({ kind: 'found', text: oneLine(ev.text, RAW_MAX) });
                return out;
            }
            case 'error': {
                if (str(ev.text))
                    out.push({ kind: 'found', text: oneLine(`error: ${ev.text}`, RAW_MAX) });
                return out;
            }
            case 'text_delta': {
                if (ev.text)
                    this.textBuf += ev.text;
                if (this.textBuf.replace(/\s+/g, ' ').trim().length >= exports.PROGRESS_TEXT_MAX)
                    out.push(...this.flushText(true));
                return out;
            }
            case 'raw': {
                // OpenAI-style tool calls (kimi and friends) come through as raw lines carrying tool_calls
                const calls = Array.isArray(raw.tool_calls) ? raw.tool_calls : Array.isArray(raw.message?.tool_calls) ? raw.message.tool_calls : undefined;
                if (calls && calls.length) {
                    out.push(...this.flushText());
                    for (const c of calls)
                        out.push({ kind: 'doing', text: describeToolUse({ ...ev, type: 'tool_use', text: undefined, raw: c }) });
                }
                return out;
            }
            default:
                return out; // session_init and result carry nothing new: the reply itself is posted when the turn ends
        }
    }
    /**
     * Emits held streamed text as one 'found' line. A mid-stream flush (keepTail) stops at the last whitespace and
     * holds back the final word, so a key arriving in fragments is never split across two lines and so escapes redaction.
     */
    flushText(keepTail = false) {
        let take = this.textBuf;
        if (keepTail) {
            // never cut between a label and its value ("API_KEY= x", "Bearer x"): step back to an earlier space
            const lastSpace = (t, before) => Math.max(t.lastIndexOf(' ', before), t.lastIndexOf('\n', before), t.lastIndexOf('\t', before));
            let cut = lastSpace(take, take.length);
            const labelEndsAt = (c) => LABEL_BEFORE_CUT_RE.test(take.slice(0, c).trimEnd().slice(-80));
            for (let steps = 0; cut > 0 && steps < 16 && labelEndsAt(cut); steps++)
                cut = lastSpace(take, cut - 1);
            if (cut > 0 && labelEndsAt(cut))
                cut = 0; // no safe place found: hold everything rather than risk a split
            if (cut <= 0) {
                if (take.length < RAW_MAX)
                    return []; // one long word so far: keep holding it
            }
            else {
                take = this.textBuf.slice(0, cut);
            }
        }
        this.textBuf = this.textBuf.slice(take.length);
        const t = oneLine(take, RAW_MAX);
        return t ? [{ kind: 'found', text: t }] : [];
    }
}
exports.ProgressExtractor = ProgressExtractor;
function atomicWriteJson(file, value) {
    const tmp = `${file}.${process.pid}.${crypto.randomBytes(3).toString('hex')}.tmp`;
    fs.writeFileSync(tmp, JSON.stringify(value, null, 2), 'utf8');
    for (let attempt = 0;; attempt++) {
        try {
            fs.renameSync(tmp, file);
            return;
        }
        catch (err) {
            const code = err.code;
            if ((code === 'EPERM' || code === 'EBUSY' || code === 'EACCES') && attempt < 8) {
                Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 15 * (attempt + 1));
                continue;
            }
            try {
                fs.unlinkSync(tmp);
            }
            catch { /* ignore */ }
            throw err;
        }
    }
}
function readProgressState(roomDir) {
    try {
        const s = JSON.parse(fs.readFileSync(path.join(roomDir, 'progress.json'), 'utf8'));
        return { seq: Number(s.seq) || 0, members: s.members || {}, jobs: s.jobs || [] };
    }
    catch {
        return { seq: 0, members: {}, jobs: [] };
    }
}
/**
 * Publishes a room's progress events: numbers them, keeps progress.json current and hands each event to `publish`
 * (the hub). One per room per process; members running in parallel share it.
 */
class RoomProgress {
    roomDir;
    publish;
    now;
    state;
    constructor(roomDir, publish, now = Date.now) {
        this.roomDir = roomDir;
        this.publish = publish;
        this.now = now;
        this.state = readProgressState(roomDir);
    }
    save() {
        try {
            fs.mkdirSync(this.roomDir, { recursive: true });
            atomicWriteJson(path.join(this.roomDir, 'progress.json'), this.state);
        }
        catch { /* progress is best effort: it never breaks a turn */ }
    }
    /** Re-reads the counter from disk so two processes posting to one room keep numbering upward. */
    sync() {
        const disk = readProgressState(this.roomDir);
        if (disk.seq > this.state.seq)
            this.state.seq = disk.seq;
        for (const [name, m] of Object.entries(disk.members)) {
            if (!this.state.members[name] || (m.last && (!this.state.members[name].last || m.last.seq > this.state.members[name].last.seq))) {
                this.state.members[name] = m;
            }
        }
        this.state.jobs = [...new Set([...(this.state.jobs || []), ...(disk.jobs || [])])].slice(-50);
    }
    emit(member, kind, text, secrets = []) {
        this.sync();
        const ev = { seq: ++this.state.seq, member, kind, text: oneLine(redactSecrets(String(text ?? ''), secrets)), at: new Date(this.now()).toISOString() };
        const m = (this.state.members[member] = this.state.members[member] || { running: false });
        m.last = ev;
        if (kind !== 'heartbeat')
            m.lastWork = ev;
        if (kind === 'doing' || kind === 'found')
            m.lastNote = ev;
        if (kind === 'doing' || kind === 'found' || kind === 'waiting')
            m.lastOwn = ev;
        this.save();
        try {
            this.publish(ev);
        }
        catch { /* listeners never break a turn */ }
        return ev;
    }
    begin(member, jobId, proc = { pid: process.pid, startMs: selfStartMs() }) {
        this.sync();
        this.state.members[member] = {
            ...(this.state.members[member] || {}), running: true, startedAt: new Date(this.now()).toISOString(), endedAt: undefined, jobId,
            pid: proc.pid, pidStartMs: proc.startMs, host: os.hostname(), died: undefined,
        };
        if (jobId && !(this.state.jobs || []).includes(jobId))
            this.state.jobs = [...(this.state.jobs || []), jobId].slice(-50);
        this.save();
    }
    end(member) {
        this.sync();
        const m = (this.state.members[member] = this.state.members[member] || { running: false });
        m.running = false;
        m.endedAt = new Date(this.now()).toISOString();
        this.save();
    }
    /**
     * The process running `member`'s turn is gone. Emits one `member_died` event and marks the member stopped, but only
     * if progress.json still shows that same process (pid and start time) running the member: a turn that ended in
     * order, or a newer turn, is left alone. When several watchers see the death at once, one of them reports it.
     */
    died(member, proc, reason) {
        this.sync();
        const m = this.state.members[member];
        if (!m || !m.running || m.pid !== proc.pid || (proc.startMs !== undefined && m.pidStartMs !== undefined && m.pidStartMs !== proc.startMs)) {
            return undefined;
        }
        const claimDir = path.join(this.roomDir, 'progress-died');
        try {
            fs.mkdirSync(claimDir, { recursive: true });
            fs.closeSync(fs.openSync(path.join(claimDir, `${member}-${proc.pid}-${m.pidStartMs ?? 0}`), 'wx'));
        }
        catch {
            return undefined; // another watcher already reported it
        }
        const ev = this.emit(member, 'member_died', `process ${proc.pid} ${reason}`);
        const after = this.state.members[member];
        after.running = false;
        after.endedAt = ev.at;
        after.died = { at: ev.at, reason };
        this.save();
        return ev;
    }
    get snapshot() {
        return JSON.parse(JSON.stringify(this.state));
    }
}
exports.RoomProgress = RoomProgress;
/**
 * One member's running turn: feeds its provider events through the extractor, and sends a heartbeat after every
 * 30 seconds without an event so a quiet member is still seen to be alive.
 */
class MemberTurnProgress {
    room;
    member;
    opts;
    extractor = new ProgressExtractor();
    lastEventMs;
    timer;
    textTimer;
    ended = false;
    startedMs;
    /** Every event this turn produced (the supervisor reads the recent ones) */
    events = [];
    constructor(room, member, opts = {}) {
        this.room = room;
        this.member = member;
        this.opts = opts;
        const now = opts.now || Date.now;
        this.startedMs = now();
        this.lastEventMs = this.startedMs;
        room.begin(member, opts.jobId);
        const hb = opts.heartbeatMs ?? exports.HEARTBEAT_MS;
        this.timer = setInterval(() => this.tick(), Math.max(10, Math.min(hb, 1000)));
        this.timer.unref?.();
    }
    now() {
        return (this.opts.now || Date.now)();
    }
    /** Checks for silence; exposed for tests that drive time by hand. */
    tick() {
        if (this.ended)
            return;
        const hb = this.opts.heartbeatMs ?? exports.HEARTBEAT_MS;
        const quiet = this.now() - this.lastEventMs;
        if (quiet >= hb) {
            const secs = Math.round((this.now() - this.startedMs) / 1000);
            const what = this.events.filter((e) => e.kind !== 'heartbeat' && e.kind !== 'supervisor').pop();
            this.record('heartbeat', `still working (${secs}s in)${what ? '; last: ' + what.text : ''}`);
        }
    }
    record(kind, text) {
        if (this.ended || !oneLine(text))
            return undefined;
        this.lastEventMs = this.now();
        const ev = this.room.emit(this.member, kind, text, this.opts.secrets);
        this.events.push(ev);
        if (this.events.length > 200)
            this.events.splice(0, this.events.length - 200);
        try {
            this.opts.onEvent?.(ev);
        }
        catch { /* the supervisor never breaks a turn */ }
        return ev;
    }
    /** A provider event from the member's stream. */
    providerEvent(ev) {
        for (const p of this.extractor.push(ev))
            this.record(p.kind, p.text);
        // streamed text with no closing event is flushed after a short pause
        if (ev.type === 'text_delta') {
            if (this.textTimer)
                clearTimeout(this.textTimer);
            // a pause flushes up to the last safe space; the held-back word goes out with the next line or at the end
            this.textTimer = setTimeout(() => { for (const p of this.extractor.flushText(true))
                this.record(p.kind, p.text); }, 2000);
            this.textTimer.unref?.();
        }
    }
    waiting(text) {
        this.record('waiting', text);
    }
    supervisor(text) {
        this.record('supervisor', text);
    }
    end() {
        if (this.ended)
            return;
        for (const p of this.extractor.flushText())
            this.record(p.kind, p.text);
        this.ended = true;
        if (this.timer)
            clearInterval(this.timer);
        if (this.textTimer)
            clearTimeout(this.textTimer);
        this.room.end(this.member);
    }
}
exports.MemberTurnProgress = MemberTurnProgress;
/** When this process started, in ms since the epoch (the OS start time, to within the start-up of Node). */
function selfStartMs() {
    return Math.round(Date.now() - process.uptime() * 1000);
}
/** The line `room watch` prints for one event. */
function formatProgressLine(ev) {
    const t = ev.at.slice(11, 19);
    return `${t} #${ev.seq} ${ev.member} ${ev.kind}: ${ev.text}`;
}
//# sourceMappingURL=room-progress.js.map