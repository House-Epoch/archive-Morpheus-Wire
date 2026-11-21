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
exports.AgentStateStore = exports.RECOVERY_CAUSES = exports.MAX_LISTED = exports.AGENT_STATE_DEFAULTS = exports.DEFAULT_RELAUNCH_LIMIT = exports.CYCLE_LIMIT_DEFAULTS = exports.AGENT_HEALTHS = exports.AGENT_STATE_NAMES = void 0;
exports.resolveAgentStateConfig = resolveAgentStateConfig;
exports.jobIsOwed = jobIsOwed;
exports.cutBytes = cutBytes;
exports.requestIsOpen = requestIsOpen;
exports.deriveAgentState = deriveAgentState;
exports.searchWaitCycles = searchWaitCycles;
exports.findWaitCycles = findWaitCycles;
exports.recoveryMessage = recoveryMessage;
exports.writeFileAtomic = writeFileAtomic;
const crypto = __importStar(require("crypto"));
const fs = __importStar(require("fs"));
const path = __importStar(require("path"));
const effects_1 = require("../ops/effects");
/** The three agent states, and the three kinds of health. */
exports.AGENT_STATE_NAMES = ['idle', 'working', 'waiting'];
exports.AGENT_HEALTHS = ['available', 'silent', 'gone'];
exports.CYCLE_LIMIT_DEFAULTS = { maxEdges: 200, maxSearchSteps: 20_000, maxWarnings: 20 };
/** How many times an interrupted turn is started again (the budget belongs to the original turn); a host sets it with agentState.relaunchLimit. */
exports.DEFAULT_RELAUNCH_LIMIT = 1;
exports.AGENT_STATE_DEFAULTS = { noteMaxBytes: 200, noteMaxAgeMs: 180_000, silentMs: 180_000 };
function positive(v) {
    const n = Number(v);
    return Number.isFinite(n) && n > 0 ? n : undefined;
}
/** The configuration: explicit values first, then the CALLMESH_AGENT_* variables, then the defaults. */
function resolveAgentStateConfig(given = {}, env = process.env) {
    const seconds = (v) => {
        const n = positive(v);
        return n === undefined ? undefined : n * 1000;
    };
    return {
        noteMaxBytes: positive(given.noteMaxBytes) ?? positive(env.CALLMESH_AGENT_NOTE_BYTES) ?? exports.AGENT_STATE_DEFAULTS.noteMaxBytes,
        noteMaxAgeMs: positive(given.noteMaxAgeMs) ?? seconds(env.CALLMESH_AGENT_NOTE_AGE_SECONDS) ?? exports.AGENT_STATE_DEFAULTS.noteMaxAgeMs,
        silentMs: positive(given.silentMs) ?? seconds(env.CALLMESH_AGENT_SILENT_SECONDS) ?? exports.AGENT_STATE_DEFAULTS.silentMs,
    };
}
const TERMINAL_JOB_STATES = new Set(['done', 'failed', 'cancelled', 'interrupted']);
function jobIsOwed(job) {
    return !TERMINAL_JOB_STATES.has(job.state);
}
/** Most owed jobs or waited-on entries one reason lists. */
exports.MAX_LISTED = 20;
/** The text cut to at most `maxBytes` of UTF-8, never inside a character. */
function cutBytes(text, maxBytes) {
    const buf = Buffer.from(text, 'utf8');
    if (buf.length <= maxBytes)
        return text;
    let end = maxBytes;
    while (end > 0 && (buf[end] & 0xc0) === 0x80)
        end--;
    return buf.subarray(0, end).toString('utf8');
}
function firstLine(text) {
    return String(text).split(/\r?\n/).find((l) => l.trim() !== '')?.trim() ?? '';
}
const ms = (iso) => {
    const t = iso ? Date.parse(iso) : NaN;
    return Number.isFinite(t) ? t : 0;
};
function byTime(items, at, newestFirst = false) {
    const sorted = [...items].sort((a, b) => ms(at(a)) - ms(at(b)) || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0));
    return newestFirst ? sorted.reverse() : sorted;
}
function requestIsOpen(req, nowMs) {
    if (req.closed)
        return false;
    return !(req.expiresAt && ms(req.expiresAt) <= nowMs);
}
/**
 * The state object for one member. Pure: the same facts and time give the same answer.
 */
function deriveAgentState(facts, nowMs, cfg) {
    const owed = facts.revoked ? [] : byTime(facts.jobs.filter(jobIsOwed), (j) => j.admittedAt);
    const open = byTime(facts.requests.filter((r) => requestIsOpen(r, nowMs)), (r) => r.at);
    const state = open.length ? 'waiting' : owed.length ? 'working' : 'idle';
    const previousState = facts.previous?.state ?? 'idle';
    const changed = state !== previousState;
    const nowIso = new Date(nowMs).toISOString();
    // what moved the state out of waiting: the newest request answered or withdrawn, or the newest to expire, since the last transition
    let causeId;
    let causeAt;
    let cause;
    if (changed && previousState === 'waiting' && state !== 'waiting') {
        const since0 = ms(facts.previous?.since);
        const closed = byTime(facts.requests.filter((r) => r.closed && ms(r.closed.at) >= since0), (r) => r.closed.at, true)[0];
        const expired = byTime(facts.requests.filter((r) => !r.closed && r.expiresAt && ms(r.expiresAt) <= nowMs && ms(r.expiresAt) >= since0), (r) => r.expiresAt, true)[0];
        if (expired && (!closed || ms(expired.expiresAt) > ms(closed.closed.at))) {
            causeId = expired.id;
            causeAt = expired.expiresAt;
        }
        else if (closed) {
            causeId = closed.closed.recordId ?? closed.id;
            cause = closed.closed.cause;
        }
    }
    const since = changed ? causeAt ?? nowIso : facts.previous?.since ?? facts.joinedAt ?? nowIso;
    const stateRevision = (facts.previous?.stateRevision ?? 0) + (changed ? 1 : 0);
    // the finished jobs, newest first: what an idle member last completed, and what a finished job caused
    const finished = byTime(facts.jobs.filter((j) => !jobIsOwed(j)), (j) => j.finishedAt ?? j.admittedAt, true);
    let reason;
    if (state === 'waiting') {
        reason = {
            waitingOn: open.slice(0, exports.MAX_LISTED).map((r) => ({ kind: r.kind, id: r.kind === 'host_prompt' ? r.id : String(r.to), ...(r.toMembershipId ? { membershipId: r.toMembershipId } : {}), requestRef: r.id, since: r.at })),
        };
    }
    else if (state === 'working') {
        const listed = owed.slice(0, exports.MAX_LISTED);
        const turnIds = listed.filter((j) => j.turn).map((j) => j.id);
        reason = {
            jobIds: listed.filter((j) => !j.turn).map((j) => j.id),
            ...(turnIds.length ? { turnIds } : {}),
            operationIds: listed.map((j) => j.operationId).filter((x) => Boolean(x)),
            ...(owed[0].requestedBy ? { requestedBy: owed[0].requestedBy } : {}),
            oldestAdmittedAt: owed[0].admittedAt,
        };
    }
    else {
        const completed = finished.find((j) => j.state === 'done');
        const latest = finished[0];
        reason = {
            since,
            ...(completed ? { lastCompletedOperationId: completed.operationId ?? completed.id } : {}),
            // a turn that was cut off (its process died, its membership ended) is said so, apart from the work that completed
            ...(latest && latest.state === 'interrupted' ? { lastTurn: 'interrupted', lastTurnId: latest.id } : {}),
        };
    }
    // the note: advisory, in the agent's own words, cut to the byte limit and left out once old
    let note;
    if (state === 'waiting') {
        const oldest = open[0];
        const text = cutBytes(firstLine(oldest.text), cfg.noteMaxBytes);
        // a request note stays for as long as its request is outstanding; only a progress note ages out
        if (text)
            note = { text, source: 'request', eventId: oldest.id, observedAt: oldest.at, authoredBy: 'agent' };
    }
    else if (state === 'working') {
        const p = facts.progress;
        const line = p?.lastNote;
        if (p?.running && line && ms(line.at) >= ms(p.startedAt) && nowMs - ms(line.at) <= cfg.noteMaxAgeMs) {
            const text = cutBytes(line.text, cfg.noteMaxBytes);
            if (text)
                note = { text, source: 'progress', eventId: String(line.seq), observedAt: line.at, authoredBy: 'agent' };
        }
    }
    // health: a separate fact, never derived from the note or from what the member says
    let health = 'available';
    // gone means the membership was revoked; a process that died ends its turn as interrupted and leaves the agent available
    if (!facts.present) {
        health = 'gone';
    }
    else if (owed.length) {
        const seen = Math.max(...owed.map((j) => ms(j.admittedAt)), ...owed.map((j) => ms(j.lastOutputAt)), ms(facts.progress?.startedAt), ms(facts.progress?.lastEventAt));
        if (nowMs - seen > cfg.silentMs)
            health = 'silent';
    }
    // the record that moved the state
    if (changed) {
        if (state === 'waiting')
            causeId = byTime(open, (r) => r.at, true)[0].id;
        if (!causeId && facts.revoked && previousState !== 'idle') {
            causeId = facts.revoked.recordId;
            cause = 'membership_revoked';
        }
        if (!causeId) {
            if (state === 'working')
                causeId = owed[owed.length - 1].id;
            else if (state === 'idle')
                causeId = finished[0]?.id;
        }
        causeId = causeId ?? `member:${facts.member}`;
    }
    return { state, since, stateRevision, reason, note, health, changed, previousState, causeId, cause, causeAt, open };
}
/**
 * Every cycle among members that wait on one another (A waits on B, B on C, C on A), each reported once, found by a
 * search that gives up after `maxSteps` steps (then `cut` says so). `edges` are one outstanding membership request per
 * pair of members: the waiting member, the member waited on and the request.
 */
function searchWaitCycles(edges, maxSteps = 20_000) {
    const out = [];
    const seen = new Set();
    let steps = 0;
    let cut = false;
    const members = [...new Set(edges.flatMap((e) => [e.from, e.to]))].sort();
    for (const start of members) {
        const walk = (node, trail, used) => {
            for (const e of edges.filter((x) => x.from === node).sort((a, b) => (a.request < b.request ? -1 : 1))) {
                if (cut)
                    return;
                if (++steps > maxSteps) {
                    cut = true;
                    return;
                }
                if (e.to === start) {
                    const requests = [...used, e.request];
                    const key = [...requests].sort().join('|');
                    if (!seen.has(key)) {
                        seen.add(key);
                        out.push({ members: [...trail].sort(), requests: [...requests].sort() });
                    }
                }
                else if (!trail.includes(e.to) && e.to > start) {
                    walk(e.to, [...trail, e.to], [...used, e.request]);
                }
            }
        };
        walk(start, [start], []);
        if (cut)
            break;
    }
    return { cycles: out, ...(cut ? { cut: 'search_steps' } : {}) };
}
/** Every cycle among members that wait on one another, each reported once (no step cap beyond the default). */
function findWaitCycles(edges) {
    return searchWaitCycles(edges).cycles;
}
// ---------------------------------------------------------------------------------------------------------------
// the recovery catalog
/** The close causes that leave the waiting agent a recovery message. */
exports.RECOVERY_CAUSES = ['recipient_revoked', 'recipient_unavailable', 'recipient_turn_interrupted', 'recipient_did_not_answer'];
const WHAT_HAPPENED = {
    recipient_revoked: (f) => `@${f.recipient} was removed from the room, so it will not answer.`,
    recipient_unavailable: (f) => `@${f.recipient} could not be given a turn (its turn or try budget is spent, or the room is closed), so the request was not delivered.`,
    recipient_turn_interrupted: (f) => `The turn of @${f.recipient} was interrupted and could not be started again, so it will not answer.`,
    recipient_did_not_answer: (f) => `@${f.recipient} was given a turn for the request and did not answer it (it passed, failed or was stopped).`,
};
/**
 * The recovery message for a closed request: a fixed template per cause, filled only with recorded facts, and the next
 * operations the agent may choose from. The same facts always give the same bytes; no model writes any of it.
 */
function recoveryMessage(f) {
    const principals = f.principals.length ? f.principals.map((p) => `@${p}`).join(', ') : 'a principal of the room';
    const inspect = f.effectsUnknown === true && f.cause === 'recipient_turn_interrupted';
    const nextOperations = [
        ...(inspect ? [{ operation: 'inspect_effects', use: 'inspect what the interrupted turn changed', input: { member: f.recipient } }] : []),
        { operation: 'room.send', use: 'ask another member', input: { awaitsReply: true } },
        { operation: 'room.withdraw', use: 'withdraw and continue without', input: { requestId: f.requestRef } },
        { operation: 'room.send', use: 'report to a principal', input: { to: f.principals } },
    ];
    const steps = [
        ...(inspect ? [`inspect what the interrupted turn changed: look at the files, commands and services @${f.recipient} was working with before relying on anything it started.`] : []),
        `ask another member: room.send with awaitsReply set, to a member other than @${f.recipient}.`,
        `withdraw and continue without: room.withdraw with requestId ${f.requestRef}.`,
        `report to a principal: room.send to ${principals}.`,
    ];
    const text = [
        `Engine notice: your request ${f.requestRef} to @${f.recipient}, sent ${f.since}, was closed (${f.cause}).`,
        WHAT_HAPPENED[f.cause](f) + (inspect ? ` The engine did not prove what the interrupted turn changed, so it was not started again.` : ''),
        'You can choose one of these next steps:',
        ...steps.map((line, i) => `${i + 1}. ${line}`),
    ].join('\n');
    return { text, nextOperations };
}
/** Replaces a file whole: the content goes to a temporary file beside it, then a rename puts it in place. */
function writeFileAtomic(file, content) {
    (0, effects_1.effectStarted)();
    const tmp = `${file}.${process.pid}.${crypto.randomBytes(3).toString('hex')}.tmp`;
    fs.writeFileSync(tmp, content, 'utf8');
    for (let attempt = 0;; attempt++) {
        try {
            fs.renameSync(tmp, file);
            return;
        }
        catch (err) {
            const code = err.code;
            // Windows refuses a rename while another process has the file open, even to read it: wait a moment and try again
            if ((code === 'EPERM' || code === 'EBUSY' || code === 'EACCES') && attempt < 8) {
                Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 15 * (attempt + 1));
                continue;
            }
            try {
                fs.unlinkSync(tmp);
            }
            catch { /* already gone */ }
            throw err;
        }
    }
}
/** A room's agent records: its blocking requests and its event stream, one JSON line each, only ever appended. */
class AgentStateStore {
    roomDir;
    constructor(roomDir) {
        this.roomDir = roomDir;
    }
    file(name) {
        return path.join(this.roomDir, name);
    }
    readLines(name) {
        let raw;
        try {
            raw = fs.readFileSync(this.file(name), 'utf8');
        }
        catch {
            return [];
        }
        const out = [];
        for (const line of raw.split('\n')) {
            if (!line.trim())
                continue;
            try {
                out.push(JSON.parse(line));
            }
            catch { /* a half-written last line is not a record */ }
        }
        return out;
    }
    append(name, value) {
        fs.mkdirSync(this.roomDir, { recursive: true });
        // a write cut off mid-line leaves no newline: end that line first, so this record starts on a line of its own
        let prefix = '';
        try {
            const fd = fs.openSync(this.file(name), 'r');
            try {
                const size = fs.fstatSync(fd).size;
                if (size > 0) {
                    const last = Buffer.alloc(1);
                    fs.readSync(fd, last, 0, 1, size - 1);
                    if (last[0] !== 0x0a)
                        prefix = '\n';
                }
            }
            finally {
                fs.closeSync(fd);
            }
        }
        catch { /* no file yet */ }
        (0, effects_1.effectStarted)();
        fs.appendFileSync(this.file(name), prefix + JSON.stringify(value) + '\n', 'utf8');
    }
    addHostPrompt(input) {
        const rec = { t: 'request', id: `hp-${crypto.randomUUID()}`, kind: 'host_prompt', ...input };
        this.append('agent-requests.jsonl', rec);
        return rec;
    }
    withdraw(requestId, at, by) {
        this.append('agent-requests.jsonl', { t: 'close', requestId, how: 'withdrawn', at, by });
    }
    requests() {
        const all = this.readLines('agent-requests.jsonl');
        const withdrawn = new Map();
        const closes = new Map();
        const deliveries = new Map();
        for (const r of all) {
            if (r.t === 'close' && !withdrawn.has(r.requestId))
                withdrawn.set(r.requestId, r);
            else if (r.t === 'closed' && !closes.has(r.requestId))
                closes.set(r.requestId, r);
            else if (r.t === 'delivery')
                deliveries.set(r.requestId, r); // the latest word on a message wins
        }
        return { requests: all.filter((r) => r.t === 'request'), withdrawn, closes, deliveries };
    }
    /** The engine closes a request for a cause of its own. Returns the record id; a request is closed once. */
    addEngineClose(requestId, cause, at, detail = {}) {
        const id = `cls-${crypto.randomUUID()}`;
        this.append('agent-requests.jsonl', { t: 'closed', id, requestId, cause, at, ...(detail.effectsUnknown ? { effectsUnknown: true } : {}), ...(detail.turnId ? { turnId: detail.turnId } : {}) });
        return id;
    }
    addDelivery(requestId, how, at, jobId) {
        this.append('agent-requests.jsonl', { t: 'delivery', requestId, how, at, ...(jobId ? { jobId } : {}) });
    }
    relaunchDir() {
        return path.join(this.roomDir, 'agent-relaunch');
    }
    relaunchFile(turnId) {
        return path.join(this.relaunchDir(), `${turnId}.json`);
    }
    createRelaunch(turnId, record) {
        fs.mkdirSync(this.relaunchDir(), { recursive: true });
        (0, effects_1.effectStarted)();
        try {
            fs.writeFileSync(this.relaunchFile(turnId), JSON.stringify(record), { encoding: 'utf8', flag: 'wx' });
            return true;
        }
        catch (err) {
            if (err.code === 'EEXIST')
                return false;
            throw err;
        }
    }
    /**
     * Step one of a relaunch, written before anything is dispatched: the interrupted turn, the root turn the budget belongs to,
     * this attempt's ordinal and the stable operation key the replacement is started under. Created exclusively, so whichever
     * process gets here first decides; false when the turn already has a record.
     */
    reserveRelaunch(turnId, rec) {
        return this.createRelaunch(turnId, { turnId, state: 'reserved', outcome: 'relaunched', ...rec });
    }
    /** The decision not to relaunch (or that there is nothing to relaunch), recorded once. */
    closeRelaunch(turnId, outcome, rec) {
        return this.createRelaunch(turnId, { turnId, state: 'closed', outcome, ...rec });
    }
    getRelaunch(turnId) {
        try {
            return JSON.parse(fs.readFileSync(this.relaunchFile(turnId), 'utf8'));
        }
        catch {
            return undefined;
        }
    }
    /** Step two (and any later fact): replaces the record whole through a temporary file. */
    updateRelaunch(turnId, patch) {
        const current = this.getRelaunch(turnId);
        if (!current)
            return;
        writeFileAtomic(this.relaunchFile(turnId), JSON.stringify({ ...current, ...patch, turnId }));
    }
    /** Every relaunch record the engine wrote for this room. */
    allRelaunches() {
        const out = [];
        try {
            for (const f of fs.readdirSync(this.relaunchDir())) {
                if (!f.endsWith('.json'))
                    continue;
                try {
                    out.push(JSON.parse(fs.readFileSync(path.join(this.relaunchDir(), f), 'utf8')));
                }
                catch { /* a record being written */ }
            }
        }
        catch { /* no relaunches yet */ }
        return out;
    }
    /** The relaunch record whose replacement job is `jobId`: the lineage of work that job belongs to. */
    relaunchOfJob(jobId) {
        if (!jobId)
            return undefined;
        let found;
        try {
            for (const f of fs.readdirSync(this.relaunchDir())) {
                if (!f.endsWith('.json'))
                    continue;
                try {
                    const rec = JSON.parse(fs.readFileSync(path.join(this.relaunchDir(), f), 'utf8'));
                    if (rec.jobId === jobId)
                        found = rec;
                }
                catch { /* a record being written */ }
            }
        }
        catch { /* no relaunches yet */ }
        return found;
    }
    addTurnStart(input) {
        const id = `turn-${crypto.randomUUID()}`;
        this.append('agent-turns.jsonl', { t: 'start', id, ...input });
        return id;
    }
    addTurnEnd(id, how, at, cause, effects) {
        this.append('agent-turns.jsonl', { t: 'end', id, how, at, ...(cause ? { cause } : {}), ...(effects ? { effects } : {}) });
    }
    /** Every recorded turn, with how and when it ended once it has. */
    turns() {
        const all = this.readLines('agent-turns.jsonl');
        const byId = new Map();
        for (const r of all) {
            if (r.t === 'start')
                byId.set(r.id, { id: r.id, member: String(r.member), ...(r.membershipId ? { membershipId: r.membershipId } : {}), ...(typeof r.postSeq === 'number' ? { postSeq: r.postSeq } : {}), from: r.from, jobId: r.jobId, at: r.at, pid: Number(r.pid), host: String(r.host), ...(typeof r.startMs === 'number' ? { startMs: r.startMs } : {}) });
            else if (r.t === 'end') {
                const turn = byId.get(r.id);
                if (turn && !turn.end)
                    turn.end = { how: r.how === 'interrupted' ? 'interrupted' : 'ended', at: r.at, ...(r.cause ? { cause: r.cause } : {}), ...(r.effects ? { effects: r.effects } : {}) };
            }
        }
        return [...byId.values()];
    }
    cycles() {
        try {
            const v = JSON.parse(fs.readFileSync(this.file('agent-cycles.json'), 'utf8'));
            return { active: Array.isArray(v.active) ? v.active.map(String) : [], cut: typeof v.cut === 'string' ? v.cut : undefined };
        }
        catch {
            return { active: [] };
        }
    }
    saveCycles(state) {
        fs.mkdirSync(this.roomDir, { recursive: true });
        writeFileAtomic(this.file('agent-cycles.json'), JSON.stringify(state));
    }
    events() {
        return this.readLines('agent-events.jsonl');
    }
    /** Numbers and appends one event. The caller holds the room's agent-state lock. */
    appendEvent(input, existing) {
        const seq = (existing.length ? existing[existing.length - 1].seq : 0) + 1;
        const event = { seq, id: `ase-${crypto.randomUUID()}`, ...input };
        this.append('agent-events.jsonl', event);
        return event;
    }
}
exports.AgentStateStore = AgentStateStore;
//# sourceMappingURL=agent-state.js.map