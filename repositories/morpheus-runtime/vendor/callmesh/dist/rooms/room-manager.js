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
exports.RoomManager = exports.staleTicket = exports.MAX_ROOM_DEPTH = exports.PROMPT_MESSAGE_BYTES = exports.DEFAULT_PRINCIPALS = exports.MAX_HOPS_CEILING = exports.DEFAULT_MAX_HOPS = void 0;
exports.messageHash = messageHash;
exports.membersDigest = membersDigest;
exports.mergeRoom = mergeRoom;
exports.createOperatorAgentTurn = createOperatorAgentTurn;
const opstead_beads_1 = require("./opstead-beads");
const opstead_coordination_1 = require("./opstead-coordination");
const execution_policy_1 = require("../process/execution-policy");
const contained_context_1 = require("../process/contained-context");
const message_source_1 = require("./message-source");
const provenance_1 = require("../ops/provenance");
const opstead_coordination_2 = require("./opstead-coordination");
const state_root_1 = require("../process/state-root");
const legacy_name_1 = require("../migration/legacy-name");
const crypto = __importStar(require("crypto"));
const fs = __importStar(require("fs"));
const os = __importStar(require("os"));
const path = __importStar(require("path"));
const node_child_process_1 = require("node:child_process");
const child_env_1 = require("../process/child-env");
const stop_contract_1 = require("../process/stop-contract");
const confinement_1 = require("../process/confinement");
const secret_refs_1 = require("../process/secret-refs");
const resolve_1 = require("../selection/resolve");
const room_sandbox_1 = require("./room-sandbox");
const member_liveness_1 = require("./member-liveness");
const room_progress_1 = require("./room-progress");
const agent_state_1 = require("./agent-state");
const reply_schema_1 = require("./reply-schema");
const envelope_1 = require("./envelope");
const long_prompt_1 = require("../process/long-prompt");
const lock_ticket_1 = require("./lock-ticket");
const path_leases_1 = require("./path-leases");
const promote_1 = require("./promote");
const tokens_1 = require("../auth/tokens");
const effects_1 = require("../ops/effects");
const room_supervisor_1 = require("./room-supervisor");
/** The lock that serialises a room's agent-state writes (a leading dot cannot clash with a member name) */
const AGENT_STATE_SCOPE = '.agentstate';
const NAME_RE = /^[a-z][a-z0-9_-]{0,31}$/;
const RESERVED = new Set(['all', 'everyone', 'room', 'turn']);
exports.DEFAULT_MAX_HOPS = 6;
/** The most agent turns one post may trigger, whatever maxHops asks for. */
exports.MAX_HOPS_CEILING = 50;
/** Who may write to a room without being a member of it, when neither the room nor the host names anyone: nobody.
 *  There is no login: a sender is a declared name, and a name that is neither a member nor a principal is refused.
 *  The host may supply its own list (`defaultPrincipals` on the manager); a room's own `principals` replace both. */
exports.DEFAULT_PRINCIPALS = [];
/** Longest single message pasted into a prompt; the rest is cut with a note. */
exports.PROMPT_MESSAGE_BYTES = 16 * 1024;
function clampHops(n) {
    if (n === undefined || !Number.isFinite(n))
        return exports.DEFAULT_MAX_HOPS;
    return Math.max(0, Math.min(exports.MAX_HOPS_CEILING, Math.floor(n)));
}
function slug(name) {
    const s = name.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 40);
    return s || 'room';
}
function sleepSync(ms) {
    Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, ms);
}
function atomicWrite(file, content, mode) {
    const tmp = `${file}.${process.pid}.${crypto.randomBytes(3).toString('hex')}.tmp`;
    fs.writeFileSync(tmp, content, mode !== undefined ? { encoding: 'utf8', mode } : 'utf8');
    let lastErr;
    // On Windows the rename is refused while any other process has the file open, even just to read it. Readers are
    // brief, so this waits them out (about 4 seconds at most) rather than failing a write whose ledger line is on disk.
    for (let attempt = 0; attempt < 45; attempt++) {
        try {
            fs.renameSync(tmp, file);
            return;
        }
        catch (err) {
            lastErr = err;
            const code = err.code;
            if (code !== 'EPERM' && code !== 'EBUSY' && code !== 'EACCES')
                break;
            sleepSync(Math.min(100, 15 * (attempt + 1)));
        }
    }
    try {
        fs.unlinkSync(tmp);
    }
    catch { /* ignore */ }
    throw lastErr;
}
function sha256(text) {
    return crypto.createHash('sha256').update(text, 'utf8').digest('hex');
}
function genesisHash(roomId) {
    return sha256(legacy_name_1.LEGACY.roomHashDomain + roomId); // a room written before genesis records existed (and before the rename)
}
/** The chain's starting hash for a room with a genesis record: its id and its configuration, so neither can change. */
function genesisHashOf(roomId, genesis) {
    return genesis ? sha256((genesis.v === 3 ? legacy_name_1.LEGACY.roomHashDomainV3 : 'callmesh-room-v4:') + roomId + String.fromCharCode(10) + canonical(genesis.config)) : genesisHash(roomId);
}
/** A member as the ledger records it: everything but its session and the values of its environment. */
function memberRecord(m) {
    const { env, sessionId: _s, mcpServers, ...rest } = m;
    return JSON.parse(JSON.stringify({ ...rest, ...(mcpServers ? { mcpServers: (0, secret_refs_1.maskMcpServers)(mcpServers) } : {}), envKeys: env ? Object.keys(env).sort() : undefined }));
}
/** A member's read positions and usage as a ledger message carries them. seenSeq undefined = the carrying message. */
function cursorOf(m, seenSeq) {
    return JSON.parse(JSON.stringify({ member: m.name, seenSeq, inboxSeq: m.inboxSeq || 0, steerSeq: m.steerSeq || 0, usage: m.usage }));
}
/** Rooms chained by parentRoomId may go this deep, the root counting as 1 */
exports.MAX_ROOM_DEPTH = 3;
function canonical(value) {
    if (value === null || typeof value !== 'object')
        return JSON.stringify(value ?? null);
    if (Array.isArray(value))
        return '[' + value.map(canonical).join(',') + ']';
    const obj = value;
    return '{' + Object.keys(obj).filter((k) => obj[k] !== undefined).sort().map((k) => JSON.stringify(k) + ':' + canonical(obj[k])).join(',') + '}';
}
/** The hash that chains one room message to the one before it. */
function messageHash(prevHash, m) {
    if (m.v === 2) {
        const { hash: _h, prevHash: _p, ...rest } = m;
        return sha256(prevHash + '\n' + canonical(rest));
    }
    return sha256(prevHash + '\n' + JSON.stringify([m.seq, m.timestamp, m.from, m.kind, m.text, m.inReplyTo ?? null]));
}
/** What a member is allowed to be and do; any change to it must be visible in the ledger. */
function membersDigest(members) {
    const auth = members
        .map((m) => ({
        name: m.name, kind: m.kind, provider: m.provider, model: m.model, effort: m.effort, designation: m.designation,
        systemInstruction: m.systemInstruction, toolless: m.toolless, isolated: m.isolated, cwd: m.cwd,
        envKeys: m.env ? Object.keys(m.env).sort() : undefined,
        // the servers a member loads are commands it runs: part of what it is allowed to do (names, commands, arguments, key names)
        mcpServers: m.mcpServers ? (0, secret_refs_1.maskMcpServers)(m.mcpServers) : undefined,
    }))
        .sort((a, b) => a.name.localeCompare(b.name));
    return sha256(canonical(auth));
}
// the one ticket schema for every lock (R6) lives in lock-ticket.ts, shared with the path and promote leases
var lock_ticket_2 = require("./lock-ticket");
Object.defineProperty(exports, "staleTicket", { enumerable: true, get: function () { return lock_ticket_2.staleTicket; } });
function coded(code, message) {
    return Object.assign(new Error(message), { code });
}
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
function shortReason(text) {
    const one = String(text || '').replace(/\s+/g, ' ').trim();
    return one.length > 200 ? one.slice(0, 197) + '...' : one || 'unknown reason';
}
function cut(text, max) {
    if (Buffer.byteLength(text) <= max)
        return text;
    const head = Buffer.from(text).subarray(0, max).toString('utf8');
    return `${head}\n[... ${Buffer.byteLength(text) - max} more bytes not shown; read the room for the full message]`;
}
/** Quoted text and code are prose, not addresses: "@name" inside quotes or backticks wakes nobody. */
function stripQuoted(text) {
    return text
        .replace(/```[\s\S]*?```/g, ' ')
        .replace(/`[^`\n]*`/g, ' ')
        .replace(/"[^"\n]*"/g, ' ')
        .replace(/“[^”\n]*”/g, ' ');
}
/** Exactly PASS (surrounding space aside): "PASS!" or "PASS." is an ordinary reply, posted as written. */
const isPass = (text) => text.trim() === 'PASS';
const ROOM_CLOSED_TEXT = 'Room closed.';
const same = (a, b) => canonical(a) === canonical(b);
/** Three-way pick: our value when we changed it since `base`, else the other writer's. */
function pick(ours, base, theirs) {
    return same(ours, base) ? theirs : ours;
}
const MEMBER_COUNTERS = new Set(['seenSeq', 'directSeq', 'inboxSeq', 'steerSeq', 'usage']);
/**
 * Merges into `ours` (in place) what another writer saved to room.json since `base` was read. A field we did not
 * change takes the other writer's value. A member the other writer added is kept and one it removed stays removed;
 * the same holds for our own adds and removes. Read positions and usage counts only ever move forward.
 */
function mergeRoom(ours, base, theirs) {
    const o = ours;
    const b = base;
    const t = theirs;
    for (const key of new Set([...Object.keys(o), ...Object.keys(t)])) {
        if (key === 'members' || key === 'id' || key === 'lastSeq' || key === 'headHash' || key === 'closed')
            continue;
        const v = pick(o[key], b[key], t[key]);
        if (v === undefined)
            delete o[key];
        else
            o[key] = v;
    }
    ours.closed = Boolean(ours.closed || theirs.closed); // a closed room is never reopened by a late save
    if ((theirs.lastSeq || 0) > (ours.lastSeq || 0)) {
        ours.lastSeq = theirs.lastSeq;
        ours.headHash = theirs.headHash;
    }
    const mine = new Map(ours.members.map((m) => [m.name, m]));
    const was = new Map((base.members || []).map((m) => [m.name, m]));
    const merged = [];
    for (const tm of theirs.members || []) {
        const om = mine.get(tm.name);
        const bm = was.get(tm.name);
        // the same handle admitted again is another membership: the writer that did it replaces the old one
        if (om && tm.membershipId && om.membershipId && tm.membershipId !== om.membershipId) {
            mine.delete(tm.name);
            merged.push(bm && bm.membershipId === om.membershipId ? tm : om);
            continue;
        }
        if (!om) {
            if (!bm)
                merged.push(tm); // added by the other writer
            continue; // else: we removed it
        }
        mine.delete(tm.name);
        const or = om;
        const br = (bm || {});
        const tr = tm;
        for (const key of new Set([...Object.keys(or), ...Object.keys(tr)])) {
            if (MEMBER_COUNTERS.has(key))
                continue;
            const v = pick(or[key], br[key], tr[key]);
            if (v === undefined)
                delete or[key];
            else
                or[key] = v;
        }
        om.seenSeq = Math.max(om.seenSeq || 0, tm.seenSeq || 0);
        // each lane keeps the higher position; a writer from before the split lanes (directSeq only) moves neither
        if (om.inboxSeq !== undefined || tm.inboxSeq !== undefined)
            om.inboxSeq = Math.max(om.inboxSeq || 0, tm.inboxSeq || 0);
        if (om.steerSeq !== undefined || tm.steerSeq !== undefined)
            om.steerSeq = Math.max(om.steerSeq || 0, tm.steerSeq || 0);
        delete om.directSeq;
        if (om.usage || tm.usage) {
            om.usage = {
                turns: Math.max(om.usage?.turns ?? 0, tm.usage?.turns ?? 0),
                tries: Math.max(om.usage?.tries ?? 0, tm.usage?.tries ?? 0),
            };
        }
        merged.push(om);
    }
    // left in `mine`: members the other writer does not have. Ours to keep only if we added them since `base`.
    for (const om of mine.values())
        if (!was.has(om.name))
            merged.push(om);
    ours.members = merged;
}
class RoomManager {
    agentTurn;
    dir;
    secretsDir;
    onMessage;
    rooms = new Map();
    messages = new Map();
    ledgerState = new Map();
    /** The last fence this process saw for each lock file */
    fences = new Map();
    onLockHold;
    genesisCache = new Map();
    /** The stop switches of the turns running in each room, in this process */
    liveTurns = new Map();
    /** What was last read of each ledger, so a refresh reads only the bytes appended since (see readLedger) */
    ledgerCache = new Map();
    chains = new Map();
    /** room.json as this manager last read or wrote it: what a later save compares the file on disk against */
    bases = new Map();
    /** Rooms whose snapshot disagreed with the ledger at the last refresh, with what the snapshot claimed */
    drift = new Map();
    /** Called for every member before it is added; throw to refuse it (e.g. a talk-only member that cannot be held to it). */
    memberGuard;
    /** Called when a member's conversation is over (room closed, member removed) so its session can be shut. */
    onMemberSessionEnd;
    resolveMember;
    selectionCatalog;
    /** Rooms whose lock this process holds right now (only inside a short, synchronous ledger write). */
    holding = new Set();
    turnWaitMs;
    turnPollMs;
    makeSandbox;
    /** true = sandboxes are made by prepareMemberSandbox, so a failed create can take back the ones it made */
    defaultSandbox;
    ticketCounter = 0;
    onProgress;
    supervisorAsk;
    heartbeatMs;
    supervisorEveryMs;
    progressByRoom = new Map();
    defaultPrincipals;
    deliveryLimit;
    /** Agent operational state (agent-state.ts): limits, clock, the jobs that target members, and the event callback */
    agentCfg;
    agentNow;
    agentJobs;
    agentRequestTtlMs;
    cycleLimits;
    verifyProcess;
    /** Start-time checks of turn processes in flight, and when each turn was last checked (real time) */
    verifying = new Map();
    verifiedAt = new Map();
    onAgentEvent;
    startTurnHost;
    relaunchLimit;
    replaySafe;
    /** What the coordinator pass under way has started and closed (returned by coordinateAgents) */
    coordReport;
    lastStartedJob;
    /** Set when a settle started a turn: the admission is itself a cause, settled once more */
    startedInSettle = false;
    onSettleError;
    settleFailureCounts = new Map();
    agentStores = new Map();
    /** Members of this process whose provider prompt has not yet been followed by a line of their own (room id:member) */
    openPrompts = new Set();
    /** The membership whose turn is running in this process, by room id:handle (so a late event cannot reach a newer admission) */
    activeTurns = new Map();
    stopAgentJob;
    kernelControl;
    holdSource;
    constructor(opts) {
        this.agentCfg = (0, agent_state_1.resolveAgentStateConfig)(opts.agentState || {});
        this.agentNow = opts.agentState?.now || Date.now;
        this.agentJobs = opts.agentState?.jobs;
        this.stopAgentJob = opts.agentState?.stopJob;
        this.agentRequestTtlMs = opts.agentState?.requestTtlMs;
        this.verifyProcess = opts.agentState?.verifyProcess || member_liveness_1.processStartMs;
        this.cycleLimits = {
            maxEdges: opts.agentState?.maxEdges ?? agent_state_1.CYCLE_LIMIT_DEFAULTS.maxEdges,
            maxSearchSteps: opts.agentState?.maxSearchSteps ?? agent_state_1.CYCLE_LIMIT_DEFAULTS.maxSearchSteps,
            maxWarnings: opts.agentState?.maxWarnings ?? agent_state_1.CYCLE_LIMIT_DEFAULTS.maxWarnings,
        };
        this.onAgentEvent = opts.agentState?.onEvent;
        this.onSettleError = opts.agentState?.onSettleError;
        this.startTurnHost = opts.agentState?.startTurn;
        this.relaunchLimit = opts.agentState?.relaunchLimit ?? agent_state_1.DEFAULT_RELAUNCH_LIMIT;
        this.replaySafe = opts.agentState?.replaySafe;
        this.deliveryLimit = opts.deliveryLimit;
        this.onLockHold = opts.onLockHold;
        this.defaultPrincipals = (opts.defaultPrincipals || exports.DEFAULT_PRINCIPALS).map((p) => String(p).trim().toLowerCase()).filter(Boolean);
        this.agentTurn = opts.agentTurn;
        this.onMessage = opts.onMessage;
        this.memberGuard = opts.memberGuard;
        this.onMemberSessionEnd = opts.onMemberSessionEnd;
        this.resolveMember = opts.resolveMember;
        this.selectionCatalog = opts.selectionCatalog;
        this.turnWaitMs = opts.turnWaitMs ?? 30 * 60_000;
        this.turnPollMs = opts.turnPollMs ?? 150;
        this.makeSandbox = opts.makeSandbox || ((cd, member) => (0, room_sandbox_1.prepareMemberSandbox)(cd, member));
        this.defaultSandbox = !opts.makeSandbox;
        const stateRoot = (0, state_root_1.defaultStateRoot)();
        this.dir = opts.stateDir || path.join(stateRoot, 'rooms');
        this.kernelControl = opts.kernelControl;
        this.holdSource = opts.holdSource;
        this.secretsDir = opts.secretsDir || (opts.stateDir ? path.join(opts.stateDir, '.secrets') : path.join(stateRoot, 'secrets', 'rooms'));
        this.onProgress = opts.onProgress;
        let resolved;
        const factory = opts.supervisorAskFactory;
        this.supervisorAsk = opts.supervisorAsk
            ? () => opts.supervisorAsk
            : () => (factory ? (resolved ??= { v: factory() }).v : undefined);
        this.heartbeatMs = opts.heartbeatMs;
        this.supervisorEveryMs = opts.supervisorEveryMs;
        fs.mkdirSync(this.dir, { recursive: true });
        this.loadAll();
        this.reconcileOnLoad();
        this.migrateMembershipIds();
    }
    /** Reads every room from disk. Another process may have written since. */
    loadAll() {
        for (const entry of fs.readdirSync(this.dir, { withFileTypes: true })) {
            if (entry.isDirectory() && !entry.name.startsWith('.'))
                this.refresh(entry.name);
        }
    }
    /**
     * Reads a room's ledger. A ledger only grows, so after the first read only the bytes appended since are read and
     * parsed: the last bytes already read are compared first, and anything unexpected (the file shrank, an earlier
     * byte changed, a line that cannot be read) falls back to reading the whole file. `full` always reads it all.
     */
    readLedger(id, full = false) {
        const file = path.join(this.dir, id, 'messages.jsonl');
        let st;
        try {
            st = fs.statSync(file);
        }
        catch {
            this.ledgerCache.delete(id);
            return { messages: [], tornTail: false };
        }
        const c = this.ledgerCache.get(id);
        if (!full && c && st.size === c.size && st.mtimeMs === c.mtimeMs) {
            return { messages: c.messages.slice(), tornTail: c.goodBytes < c.size };
        }
        if (!full && c && st.size >= c.goodBytes && c.goodBytes > 0) {
            const from = Math.max(0, c.goodBytes - c.tail.length);
            let buf;
            try {
                const fd = fs.openSync(file, 'r');
                try {
                    buf = Buffer.alloc(st.size - from);
                    let off = 0;
                    while (off < buf.length) {
                        const n = fs.readSync(fd, buf, off, buf.length - off, from + off);
                        if (n <= 0)
                            break;
                        off += n;
                    }
                    buf = buf.subarray(0, off);
                }
                finally {
                    fs.closeSync(fd);
                }
            }
            catch {
                buf = undefined;
            }
            if (buf && buf.subarray(0, c.tail.length).equals(c.tail)) {
                const fresh = buf.subarray(c.tail.length);
                const lastNl = fresh.lastIndexOf(0x0a);
                const whole = lastNl >= 0 ? fresh.subarray(0, lastNl + 1).toString('utf8') : '';
                const messages = c.messages.slice();
                let ok = true;
                for (const line of whole.split('\n')) {
                    if (!line.trim())
                        continue;
                    try {
                        messages.push(JSON.parse(line));
                    }
                    catch {
                        ok = false;
                        break;
                    }
                }
                if (ok) {
                    const goodBytes = c.goodBytes + (lastNl + 1);
                    this.remember(id, file, st, goodBytes, messages);
                    return { messages: messages.slice(), tornTail: goodBytes < st.size };
                }
            }
        }
        let raw;
        try {
            raw = fs.readFileSync(file);
        }
        catch {
            this.ledgerCache.delete(id);
            return { messages: [], tornTail: false };
        }
        const text = raw.toString('utf8');
        const lines = text.split('\n');
        const tornTail = text.length > 0 && !text.endsWith('\n');
        const messages = [];
        let corrupt;
        for (let i = 0; i < lines.length; i++) {
            const line = lines[i];
            if (!line.trim())
                continue;
            try {
                messages.push(JSON.parse(line));
            }
            catch {
                if (i === lines.length - 1 && tornTail)
                    continue; // a write cut off mid-line by a crash: not part of the ledger
                corrupt = corrupt || `line ${i + 1} of the ledger cannot be read`;
            }
        }
        if (corrupt)
            this.ledgerCache.delete(id);
        else
            this.remember(id, file, st, raw.lastIndexOf(0x0a) + 1, messages, raw);
        return { messages, corrupt, tornTail };
    }
    /** Keeps what was read of a ledger: its size, its last complete line's end and the bytes just before it. */
    remember(id, file, st, goodBytes, messages, raw) {
        let tail;
        const n = Math.min(64, goodBytes);
        if (raw)
            tail = Buffer.from(raw.subarray(goodBytes - n, goodBytes));
        else {
            tail = Buffer.alloc(n);
            try {
                const fd = fs.openSync(file, 'r');
                try {
                    fs.readSync(fd, tail, 0, n, goodBytes - n);
                }
                finally {
                    fs.closeSync(fd);
                }
            }
            catch {
                this.ledgerCache.delete(id);
                return;
            }
        }
        this.ledgerCache.set(id, { size: st.size, mtimeMs: st.mtimeMs, goodBytes, tail, messages: messages.slice() });
    }
    /** Reads room.json as text. Under the room lock (`strict`) a read that fails is tried again, then reported: a
     *  writer must never go on with an old view of the room. */
    readSnapshot(id, strict) {
        const roomFile = path.join(this.dir, id, 'room.json');
        let lastErr;
        for (let attempt = 0; attempt < (strict ? 8 : 1); attempt++) {
            try {
                // room.json is small and same-size rewrites within one clock tick are common (single-digit counters, fixed-width
                // hashes), so read the file directly rather than trusting (size, mtimeMs) metadata.
                const raw = fs.readFileSync(roomFile, 'utf8');
                return { raw, room: this.hydrate(JSON.parse(raw)) };
            }
            catch (err) {
                lastErr = err;
                // no room.json at all: the ledger is the authority, so the room is rebuilt from its genesis and messages
                if (err.code === 'ENOENT') {
                    const rebuilt = this.replayRoom(id, this.readLedger(id).messages);
                    if (rebuilt) {
                        const raw = JSON.stringify(rebuilt, null, 2);
                        return { raw, room: this.hydrate(JSON.parse(raw)) };
                    }
                }
                if (strict)
                    sleepSync(15 * (attempt + 1));
            }
        }
        if (strict) {
            throw coded('room_busy', `Room ${id} could not be read (${shortReason(lastErr instanceof Error ? lastErr.message : String(lastErr))}). Try again shortly.`);
        }
        return undefined;
    }
    /** Gives each member its environment values back from the secret store (room.json keeps only the keys). */
    hydrate(loaded) {
        const secrets = this.readSecrets(loaded.id);
        loaded.members = loaded.members || [];
        for (const m of loaded.members) {
            // a member saved before the split lanes: its one direct position becomes both lanes
            if (m.directSeq !== undefined) {
                m.inboxSeq = Math.max(m.inboxSeq || 0, m.directSeq);
                m.steerSeq = Math.max(m.steerSeq || 0, m.directSeq);
                delete m.directSeq;
            }
            const keys = m.envKeys;
            delete m.envKeys;
            if (keys && keys.length) {
                m.env = (0, secret_refs_1.decodeEnvRefs)(secrets[m.name], keys);
            }
            // MCP server environments are kept apart the same way; a record that still carries them is left as it is
            if (m.mcpServers)
                m.mcpServers = (0, secret_refs_1.restoreMcpEnv)(m.mcpServers, secrets[m.name]);
        }
        return loaded;
    }
    /** Reloads one room and its messages from disk into the objects already handed out. The ledger is the authority:
     *  everything room.json says about the messages (last number, head hash, read positions, closed) is rebuilt from
     *  messages.jsonl. A snapshot that disagrees is corrected in memory here and on disk at the next locked write. */
    refresh(id, strict = false) {
        if (this.holding.has(id))
            return;
        // the snapshot is read before the ledger: a writer caught between its two writes then looks like "ledger ahead",
        // never like messages missing
        const snap = this.readSnapshot(id, strict);
        if (!snap)
            return; // missing or mid-write: keep what we have
        const loaded = snap.room;
        // who may write and what was granted come from the genesis record, never from an edited room.json
        const genesis = this.genesisOf(loaded.id);
        if (genesis) {
            const c = genesis.config;
            if (c.createdBy !== undefined)
                loaded.createdBy = String(c.createdBy);
            if (c.createdByBasis === 'token' || c.createdByBasis === 'declared' || c.createdByBasis === 'verified_owner')
                loaded.createdByBasis = c.createdByBasis;
            if (c.opstead !== undefined)
                loaded.opstead = (0, opstead_coordination_2.validateRoomMetadata)(c.opstead);
            else
                delete loaded.opstead;
            if (c.principals !== undefined)
                loaded.principals = c.principals;
            else
                delete loaded.principals;
            if (c.grants !== undefined)
                loaded.grants = c.grants;
            else
                delete loaded.grants;
        }
        this.bases.set(loaded.id, { raw: snap.raw, room: structuredClone(loaded) });
        const ledger = this.readLedger(loaded.id);
        const claim = { lastSeq: loaded.lastSeq || 0, headHash: loaded.headHash };
        let differs = false;
        if (!ledger.corrupt) {
            for (const event of ledger.messages) {
                if (event.meta?.opsteadDirection || event.meta?.opsteadMembership) {
                    loaded.opstead = (0, opstead_coordination_2.validateRoomMetadata)(event.meta.opsteadDirection || event.meta.opsteadMembership);
                    loaded.topic = loaded.opstead.topic;
                }
            }
            const last = ledger.messages[ledger.messages.length - 1];
            let head;
            for (let i = ledger.messages.length - 1; i >= 0 && !head; i--)
                head = ledger.messages[i].hash;
            const lastSeq = last ? last.seq : 0;
            if (claim.lastSeq !== lastSeq || (claim.headHash || undefined) !== head)
                differs = true;
            loaded.lastSeq = lastSeq;
            if (head)
                loaded.headHash = head;
            else
                delete loaded.headHash;
            // when room.json lagged behind the ledger, advance member cursors from the ledger events it missed
            if (claim.lastSeq < lastSeq) {
                for (const m of ledger.messages) {
                    if (m.seq <= claim.lastSeq)
                        continue;
                    const cursor = m.meta?.cursor;
                    if (cursor && typeof cursor === 'object' && typeof cursor.member === 'string') {
                        const who = loaded.members.find((x) => x.name === cursor.member);
                        if (who) {
                            const seen = typeof cursor.seenSeq === 'number' ? cursor.seenSeq : m.seq;
                            who.seenSeq = Math.max(who.seenSeq || 0, seen);
                            if (typeof cursor.inboxSeq === 'number')
                                who.inboxSeq = Math.max(who.inboxSeq || 0, cursor.inboxSeq);
                            if (typeof cursor.steerSeq === 'number')
                                who.steerSeq = Math.max(who.steerSeq || 0, cursor.steerSeq);
                            if (cursor.usage && typeof cursor.usage === 'object') {
                                const u = cursor.usage;
                                who.usage = {
                                    turns: Math.max(who.usage?.turns ?? 0, u.turns ?? 0),
                                    tries: Math.max(who.usage?.tries ?? 0, u.tries ?? 0),
                                };
                            }
                        }
                    }
                }
            }
            // a read position can never be past the end of the ledger
            for (const m of loaded.members) {
                if (m.seenSeq > lastSeq) {
                    m.seenSeq = lastSeq;
                    differs = true;
                }
                if ((m.inboxSeq || 0) > lastSeq) {
                    m.inboxSeq = lastSeq;
                    differs = true;
                }
                if ((m.steerSeq || 0) > lastSeq) {
                    m.steerSeq = lastSeq;
                    differs = true;
                }
            }
            if (!loaded.closed && ledger.messages.some((m) => m.kind === 'system' && m.from === 'room' && m.text === ROOM_CLOSED_TEXT)) {
                loaded.closed = true;
                differs = true;
            }
        }
        if (differs)
            this.drift.set(loaded.id, claim);
        else
            this.drift.delete(loaded.id);
        const existing = this.rooms.get(loaded.id);
        if (existing) {
            for (const key of Object.keys(existing))
                delete existing[key];
            Object.assign(existing, loaded);
        }
        else {
            this.rooms.set(loaded.id, loaded);
        }
        this.messages.set(loaded.id, ledger.messages);
        this.ledgerState.set(loaded.id, { corrupt: ledger.corrupt, tornTail: ledger.tornTail });
    }
    /** Writes a snapshot that disagreed with the ledger back in line with it. The caller holds the room lock and has
     *  just refreshed. A snapshot that claimed more messages than the ledger holds is put on record first. */
    reconcileHeld(room) {
        const claim = this.drift.get(room.id);
        if (!claim)
            return;
        if (this.ledgerState.get(room.id)?.corrupt)
            return; // nothing is written to a damaged room
        this.drift.delete(room.id);
        if (claim.lastSeq > room.lastSeq) {
            this.append(room, {
                from: 'room',
                text: `The room's snapshot said it held ${claim.lastSeq} message(s) but the ledger ends at ${room.lastSeq}. The ledger is the record; the snapshot was corrected from it.`,
                mentions: [], kind: 'system', meta: { reconciled: true, snapshotLastSeq: claim.lastSeq, ledgerLastSeq: room.lastSeq },
            });
            return; // append saved the snapshot
        }
        this.saveRoom(room);
    }
    /** On load: a snapshot that disagrees with its ledger is corrected now, if no writer holds the room. */
    reconcileOnLoad() {
        for (const id of [...this.drift.keys()]) {
            const room = this.rooms.get(id);
            if (!room)
                continue;
            const token = crypto.randomBytes(6).toString('hex');
            let taken = false;
            try {
                taken = this.tryTakeLock(id, token);
            }
            catch {
                taken = false;
            }
            if (!taken)
                continue; // a writer is at work: it corrects the snapshot itself
            try {
                this.refresh(id, true);
                this.holding.add(id);
                this.reconcileHeld(room);
            }
            catch {
                /* left for the next locked write */
            }
            finally {
                this.holding.delete(id);
                this.releaseLock(id, token);
            }
        }
    }
    // ---- secrets: member environment values live outside room.json ----
    secretsFile(roomId) {
        return path.join(this.secretsDir, `${roomId}.json`);
    }
    readSecrets(roomId) {
        try {
            return JSON.parse(fs.readFileSync(this.secretsFile(roomId), 'utf8'));
        }
        catch {
            return {};
        }
    }
    writeSecrets(room) {
        const data = {};
        for (const m of room.members) {
            const mine = { ...(m.env && Object.keys(m.env).length ? (0, secret_refs_1.encodeEnvRefs)(m.env) : {}), ...(0, secret_refs_1.encodeMcpEnv)(m.mcpServers) };
            if (Object.keys(mine).length)
                data[m.name] = mine;
        }
        const file = this.secretsFile(room.id);
        if (!Object.keys(data).length) {
            try {
                fs.unlinkSync(file);
            }
            catch { /* none */ }
            return;
        }
        fs.mkdirSync(this.secretsDir, { recursive: true, mode: 0o700 });
        atomicWrite(file, JSON.stringify(data, null, 2), 0o600);
    }
    // ---- locks: a short room lock for ledger and membership writes; a per-member lock for a member's own turn ----
    lockPath(id, scope = 'turn') {
        return scope === 'turn' ? path.join(this.roomDir(id), 'turn.lock') : path.join(this.roomDir(id), 'members', `${scope}.lock`);
    }
    queueDir(id, scope = 'turn') {
        return scope === 'turn' ? path.join(this.roomDir(id), 'queue') : path.join(this.roomDir(id), 'members', `${scope}.queue`);
    }
    /**
     * Tries to take a lock. A ticket whose holder is gone, whose lease ran out, or whose pid was reused is taken over
     * at once with the next fence. Nothing outside this process is asked: identity is the pid, its start time and the
     * lease written in the ticket.
     */
    tryTakeLock(id, token, scope = 'turn') {
        const lock = this.lockPath(id, scope);
        fs.mkdirSync(path.dirname(lock), { recursive: true });
        for (let attempt = 0; attempt < 2; attempt++) {
            const now = Date.now();
            {
                const fence = (this.fences.get(lock) ?? 0) + 1;
                const ticket = { pid: process.pid, startMs: lock_ticket_1.PROCESS_START_MS, leaseUntilMs: now + lock_ticket_1.LOCK_LEASE_MS, fence, token, since: new Date(now).toISOString() };
                const wrote = (0, lock_ticket_1.writeTicketExclusive)(lock, ticket);
                // Windows answers busy while another process is still letting go of the file: try again
                if (wrote === 'busy')
                    return false;
                if (wrote === 'ok') {
                    this.fences.set(lock, fence);
                    return true;
                }
            }
            const read = (0, lock_ticket_1.readTicket)(lock);
            // unreadable: either being written this instant or damaged; only an old one is treated as abandoned
            if (read === undefined || read === 'unreadable')
                return false;
            const held = Object.keys(read).length ? read : undefined;
            if (held && !(0, lock_ticket_1.staleTicket)(held))
                return false;
            if (held && typeof held.fence === 'number')
                this.fences.set(lock, Math.max(this.fences.get(lock) ?? 0, held.fence));
            try {
                fs.unlinkSync(lock);
            }
            catch { /* someone else cleared it */ }
        }
        return false; // taken over by someone else in between: retry on the next pass
    }
    /** Renews a ticket this process holds, so a long turn never looks abandoned. */
    renewLock(id, token, scope) {
        (0, lock_ticket_1.renewTicket)(this.lockPath(id, scope), token); // gone or taken over: the holder learns it at release
    }
    releaseLock(id, token, scope = 'turn') {
        (0, lock_ticket_1.releaseTicket)(this.lockPath(id, scope), token);
    }
    /** True when a live process holds this member's turn right now. */
    memberTurnRunning(roomId, member) {
        const room = this.require(roomId);
        try {
            return (0, lock_ticket_1.pidAlive)(Number(JSON.parse(fs.readFileSync(this.lockPath(room.id, member.toLowerCase()), 'utf8')).pid));
        }
        catch {
            return false;
        }
    }
    /** Waits in line for a lock. Resolves with the function that gives it back. */
    async acquire(room, signal, scope = 'turn') {
        return (await this.waitForLock(room, signal, scope)).release;
    }
    /**
     * Waits in line for a lock. With `critical`, runs it synchronously the instant the lock is taken and gives the
     * lock back before resolving, so no other code of this process can run while it is held (a synchronous waiter
     * such as withRoom can never spin on a lock this process took but has not used yet).
     */
    async waitForLock(room, signal, scope, critical) {
        const qdir = this.queueDir(room.id, scope);
        fs.mkdirSync(qdir, { recursive: true });
        const token = crypto.randomBytes(6).toString('hex');
        // ticket names sort by arrival: time, then this process's own order, then pid
        const ticket = `${String(Date.now()).padStart(15, '0')}-${String(this.ticketCounter++).padStart(6, '0')}-${process.pid}-${token}.ticket`;
        const ticketPath = path.join(qdir, ticket);
        fs.writeFileSync(ticketPath, '');
        const deadline = Date.now() + this.turnWaitMs;
        try {
            for (;;) {
                if (signal?.aborted)
                    throw coded('aborted', 'Cancelled while waiting for the room');
                const ahead = fs.readdirSync(qdir).filter((f) => f.endsWith('.ticket') && f < ticket).filter((f) => {
                    if ((0, lock_ticket_1.pidAlive)(Number(f.split('-')[2])))
                        return true;
                    try {
                        fs.unlinkSync(path.join(qdir, f));
                    }
                    catch { /* gone */ }
                    return false;
                });
                if (ahead.length === 0 && this.tryTakeLock(room.id, token, scope))
                    break;
                if (Date.now() > deadline) {
                    throw coded('room_busy', scope === 'turn'
                        ? `Room "${room.name}" is busy: another writer still holds it. Try again shortly.`
                        : `@${scope} in room "${room.name}" is still busy with another turn. Try again shortly.`);
                }
                await sleep(this.turnPollMs);
            }
        }
        catch (err) {
            try {
                fs.unlinkSync(ticketPath);
            }
            catch { /* gone */ }
            throw err;
        }
        // a lock held across awaits (a member's turn) renews its lease, so a long turn never looks abandoned
        const renew = critical ? undefined : setInterval(() => this.renewLock(room.id, token, scope), lock_ticket_1.LEASE_RENEW_MS);
        renew?.unref?.();
        const takenAt = Date.now();
        const release = () => {
            if (renew)
                clearInterval(renew);
            this.releaseLock(room.id, token, scope);
            try {
                fs.unlinkSync(ticketPath);
            }
            catch { /* gone */ }
            if (scope === 'turn')
                this.reportHold(room.id, Date.now() - takenAt, critical ? 'write' : 'held');
        };
        if (!critical)
            return { release };
        try {
            return { release: () => undefined, value: critical() };
        }
        finally {
            release();
        }
    }
    /** Runs a short synchronous change under the room lock, on fresh state; one at a time in this process. */
    locked(room, change, signal) {
        const prev = this.chains.get(room.id) || Promise.resolve();
        const run = prev.catch(() => undefined).then(async () => {
            const taken = await this.waitForLock(room, signal, 'turn', () => {
                this.refresh(room.id, true);
                this.holding.add(room.id);
                try {
                    this.reconcileHeld(room);
                    return change();
                }
                finally {
                    this.holding.delete(room.id);
                }
            });
            return taken.value;
        });
        this.chains.set(room.id, run.catch(() => undefined));
        return run;
    }
    /** The synchronous form, for membership changes and close (their API is synchronous). */
    /** Runs fn under a named lock of the room other than the ledger lock (synchronous; waits a few seconds at most). */
    withScope(room, scope, fn) {
        const token = crypto.randomBytes(6).toString('hex');
        const deadline = Date.now() + Math.max(this.turnWaitMs, 60_000);
        while (!this.tryTakeLock(room.id, token, scope)) {
            if (Date.now() > deadline)
                throw coded('room_busy', `Room "${room.name}" is busy (${scope}). Try again shortly.`);
            sleepSync(Math.min(this.turnPollMs, 50));
        }
        try {
            return fn();
        }
        finally {
            this.releaseLock(room.id, token, scope);
        }
    }
    reportHold(roomId, ms, label) {
        try {
            this.onLockHold?.(roomId, ms, label);
        }
        catch { /* a report never fails a write */ }
    }
    withRoom(room, change, label = 'membership') {
        if (this.holding.has(room.id))
            return change();
        const token = crypto.randomBytes(6).toString('hex');
        const deadline = Date.now() + Math.min(this.turnWaitMs, 5000);
        while (!this.tryTakeLock(room.id, token)) {
            if (Date.now() > deadline) {
                throw coded('room_busy', `Room "${room.name}" is busy: another writer holds it. Try again shortly.`);
            }
            sleepSync(Math.min(this.turnPollMs, 50));
        }
        const takenAt = Date.now();
        try {
            this.refresh(room.id, true);
            this.holding.add(room.id);
            this.reconcileHeld(room);
            return change();
        }
        finally {
            this.holding.delete(room.id);
            this.releaseLock(room.id, token);
            this.reportHold(room.id, Date.now() - takenAt, label);
        }
    }
    endSession(room, member, sessionId = member.sessionId) {
        if (!sessionId)
            return;
        try {
            this.onMemberSessionEnd?.(room, { ...member, sessionId });
        }
        catch { /* a failed shutdown never blocks the room change */ }
        if (member.sessionId === sessionId)
            member.sessionId = undefined;
    }
    /** Recomputes the hash chain from disk. `ok` is false when any message was changed, removed or reordered, when the
     *  snapshot disagrees with the ledger, or when the members on record differ from the ones the ledger last saw. */
    verify(roomId) {
        const room = this.require(roomId);
        this.ledgerCache.delete(room.id); // verify always reads the whole ledger, never the cached part
        this.refresh(room.id);
        const msgs = this.messages.get(room.id) || [];
        const state = this.ledgerState.get(room.id);
        let prev = genesisHashOf(room.id, this.genesisOf(room.id));
        let unchained = 0;
        let lastSeq = 0;
        let lastDigest;
        if (state?.corrupt)
            return { ok: false, messages: msgs.length, unchained, headHash: prev, reason: state.corrupt };
        for (const m of msgs) {
            if (m.seq !== lastSeq + 1)
                return { ok: false, messages: msgs.length, unchained, headHash: prev, brokenAtSeq: m.seq, reason: `expected message ${lastSeq + 1}` };
            lastSeq = m.seq;
            if (!m.hash) {
                unchained++;
                continue;
            }
            if (m.prevHash !== prev || m.hash !== messageHash(prev, m)) {
                return { ok: false, messages: msgs.length, unchained, headHash: prev, brokenAtSeq: m.seq, reason: 'hash does not match the message or the one before it' };
            }
            prev = m.hash;
            if (m.v === 2 && m.membersDigest)
                lastDigest = m.membersDigest;
        }
        // judged on what room.json itself says (refresh has already corrected the copy in memory from the ledger)
        const claim = this.drift.get(room.id) || { lastSeq: room.lastSeq, headHash: room.headHash };
        if (claim.lastSeq > lastSeq || (claim.lastSeq === lastSeq && claim.headHash && claim.headHash !== prev)) {
            return { ok: false, messages: msgs.length, unchained, headHash: prev, brokenAtSeq: lastSeq + 1, reason: 'messages are missing from the end' };
        }
        // room.json is a snapshot of the ledger: who may write and what was granted must be exactly what the ledger says
        if (this.genesisOf(room.id)) {
            let disk;
            try {
                disk = JSON.parse(fs.readFileSync(path.join(this.roomDir(room.id), 'room.json'), 'utf8'));
            }
            catch {
                disk = undefined;
            }
            const replay = this.replayRoom(room.id, msgs);
            if (disk && replay) {
                const sorted = (v) => canonical(Array.isArray(v) ? [...v].map(String).sort() : v ?? null);
                if (sorted(disk.principals) !== sorted(replay.principals)) {
                    return { ok: false, messages: msgs.length, unchained, headHash: prev, reason: "room.json's principals differ from the ledger's" };
                }
                if (canonical(disk.grants ?? null) !== canonical(replay.grants ?? null)) {
                    return { ok: false, messages: msgs.length, unchained, headHash: prev, reason: "room.json's grants differ from the ledger's" };
                }
            }
        }
        if (lastDigest && lastDigest !== membersDigest(room.members)) {
            return { ok: false, messages: msgs.length, unchained, headHash: prev, reason: 'the members on record differ from the ones the ledger last recorded' };
        }
        return { ok: true, messages: msgs.length, unchained, headHash: prev };
    }
    roomDir(id) {
        return path.join(this.dir, id);
    }
    /** Writes room.json. Callers hold the room lock. The file is read again first: if another writer changed it since
     *  this manager last read it, that writer's changes are merged in rather than overwritten by an older view. */
    saveRoom(room, attribution) {
        (0, effects_1.effectStarted)();
        fs.mkdirSync(this.roomDir(room.id), { recursive: true });
        const base = this.bases.get(room.id);
        const disk = this.readSnapshot(room.id, false);
        if (disk && base && disk.raw !== base.raw)
            mergeRoom(room, base.room, disk.room);
        // what the snapshot says about the ledger always comes from the ledger this manager holds, never from a merge
        const msgs = this.messages.get(room.id) || [];
        const last = msgs[msgs.length - 1];
        if (last && last.seq > room.lastSeq) {
            room.lastSeq = last.seq;
            if (last.hash)
                room.headHash = last.hash;
        }
        room.changedAt = new Date().toISOString();
        room.changedBy = attribution?.actor ?? 'engine';
        room.changedByBasis = attribution?.basis ?? 'service';
        this.writeSecrets(room);
        const onDisk = {
            ...room,
            members: room.members.map((m) => {
                const { env, mcpServers, ...rest } = m;
                const kept = mcpServers ? { ...rest, mcpServers: (0, secret_refs_1.maskMcpServers)(mcpServers) } : rest;
                return env && Object.keys(env).length ? { ...kept, envKeys: Object.keys(env) } : kept;
            }),
        };
        const raw = JSON.stringify(onDisk, null, 2);
        atomicWrite(path.join(this.roomDir(room.id), 'room.json'), raw);
        this.bases.set(room.id, { raw, room: structuredClone(room) });
    }
    require(idOrName) {
        const room = this.get(idOrName);
        if (!room)
            throw new Error(`Unknown room: ${idOrName}`);
        return room;
    }
    create(input) {
        const opstead = input.opstead === undefined ? undefined : (0, opstead_coordination_2.validateRoomMetadata)(input.opstead);
        if (opstead) {
            if (opstead.name !== input.name || opstead.topic !== input.topic || (input.members?.length ?? 0) !== opstead.participants.length)
                throw coded('invalid_input', 'Opstead metadata and submitted room members differ');
            for (const seat of opstead.participants) {
                const member = input.members?.find(m => m.name.toLowerCase() === seat.engine_member.name.toLowerCase());
                if (!member || member.provider !== seat.engine_member.provider || member.model !== seat.engine_member.model || member.effort !== seat.engine_member.effort || member.sandbox_level !== seat.engine_member.sandbox || member.confinement !== seat.engine_member.confinement || (member.toolless !== false) !== seat.engine_member.toolless)
                    throw coded('invalid_input', 'Opstead seat mapping differs from the submitted engine member');
            }
        }
        const replySchema = input.replySchema !== undefined && input.replySchema !== null ? (0, reply_schema_1.checkReplySchema)(input.replySchema) : undefined;
        const name = (input.name || '').trim();
        if (!name)
            throw new Error('Room name is required');
        if (input.parentRoomId) {
            // lineage: the root counts as 1, and a room may sit at most MAX_ROOM_DEPTH deep
            let depth = 1;
            let at = this.get(input.parentRoomId);
            const seen = new Set();
            while (at && !seen.has(at.id)) {
                seen.add(at.id);
                depth++;
                at = at.parentRoomId ? this.get(at.parentRoomId) : undefined;
            }
            if (depth > exports.MAX_ROOM_DEPTH) {
                throw coded('depth_exceeded', `Room "${name}" would sit at depth ${depth} (the root is 1); rooms may nest ${exports.MAX_ROOM_DEPTH} deep at most`);
            }
        }
        let principals;
        if (input.principals !== undefined) {
            if (!Array.isArray(input.principals))
                throw new Error('principals must be a list of names');
            principals = [...new Set(input.principals.map((p) => String(p ?? '').trim().toLowerCase()))];
            for (const p of principals) {
                if (!NAME_RE.test(p) || RESERVED.has(p))
                    throw new Error(`Invalid principal name "${p}": use letters, digits, _ or -, starting with a letter (max 32)`);
            }
        }
        // A room id is claimed with an exclusive folder create: two rooms can never share one id.
        let id = '';
        for (let attempt = 0;; attempt++) {
            const suffix = crypto.randomBytes(attempt < 4 ? 2 : 4).toString('hex');
            id = `room-${slug(name)}-${suffix}`;
            try {
                fs.mkdirSync(this.roomDir(id));
                break;
            }
            catch (err) {
                if (err.code !== 'EEXIST' || attempt > 12)
                    throw err;
            }
        }
        const room = {
            id,
            name,
            ...(opstead ? { opstead } : {}),
            topic: input.topic,
            cd: input.cd,
            sharedCwd: input.sharedCwd ? true : undefined,
            parentRoomId: input.parentRoomId,
            createdAt: new Date().toISOString(),
            closed: false,
            maxHops: clampHops(input.maxHops),
            members: [],
            lastSeq: 0,
        };
        if (input.maxCaps)
            room.maxCaps = { ...room_supervisor_1.DEFAULT_MAX_CAPS, ...input.maxCaps };
        if (input.supervisor)
            room.supervisor = input.supervisor;
        if (replySchema)
            room.replySchema = replySchema;
        if (principals)
            room.principals = principals;
        if (input.ownerProof) {
            const p = input.ownerProof, b = input.ownerProofBody;
            if (!(0, provenance_1.isVerifiedOwnerProof)(p) || p.scope.kind !== 'application' || p.scope.id !== 'opstead' || p.operation !== 'room.create' || !b || b.applicationId !== 'opstead' || b.name !== input.name || b.topic !== input.topic || (0, provenance_1.canonicalOwnerJson)(b.opstead) !== (0, provenance_1.canonicalOwnerJson)(input.opstead) || crypto.createHash('sha256').update((0, provenance_1.canonicalOwnerJson)(b)).digest('hex') !== p.bodyDigest)
                throw coded('unauthorized', 'Owner creation requires verified provenance');
            room.createdBy = 'Nik';
            room.createdByBasis = 'verified_owner';
        }
        else if (input.createdBy) {
            room.createdBy = String(input.createdBy).toLowerCase();
            room.createdByBasis = 'token';
        }
        else if (opstead) {
            room.createdBy = opstead.actor;
            room.createdByBasis = 'declared';
        }
        if (input.grants !== undefined && input.grants !== null)
            room.grants = JSON.parse(JSON.stringify(input.grants));
        const made = [];
        try {
            if (opstead && !room.cd) {
                const workspace = path.join(this.roomDir(id), 'workspace');
                fs.mkdirSync(workspace);
                const env = { ...process.env, GIT_CONFIG_NOSYSTEM: '1', GIT_CONFIG_GLOBAL: '/dev/null' };
                for (const key of ['GIT_DIR', 'GIT_WORK_TREE', 'GIT_INDEX_FILE', 'GIT_COMMON_DIR'])
                    delete env[key];
                const run = (args) => (0, node_child_process_1.execFileSync)('git', args, { cwd: workspace, env, stdio: 'ignore', timeout: 30000, windowsHide: true });
                run(['init', '-q']);
                run(['-c', 'user.name=Callmesh', '-c', 'user.email=callmesh@localhost', '-c', 'commit.gpgsign=false', '-c', `core.hooksPath=${path.join(workspace, '.disabled-hooks')}`, 'commit', '--allow-empty', '-q', '-m', 'Initialize room workspace']);
                room.cd = workspace;
            }
            for (const m of input.members || [])
                this.pushMember(room, m, made, undefined, Boolean(input.ownerProof && opstead));
        }
        catch (err) {
            // a refused member (or a sandbox that could not be made) leaves nothing behind: no room, and none of the
            // sandboxes this call made. A folder that was already there (reused from an earlier room) is never removed.
            if (this.defaultSandbox && room.cd) {
                for (const name of made) {
                    try {
                        (0, room_sandbox_1.removeMemberSandbox)(room.cd, name);
                    }
                    catch { /* best effort */ }
                }
            }
            try {
                fs.rmSync(this.roomDir(id), { recursive: true, force: true });
            }
            catch { /* ignore */ }
            throw err;
        }
        // the room's fixed configuration, bound into its hash chain: the ledger can rebuild the room without room.json
        const genesis = {
            v: 4,
            config: JSON.parse(JSON.stringify({
                name: room.name, opstead: room.opstead, topic: room.topic, cd: room.cd, sharedCwd: room.sharedCwd, parentRoomId: room.parentRoomId,
                createdAt: room.createdAt, maxHops: room.maxHops, maxCaps: room.maxCaps, supervisor: room.supervisor,
                replySchema: room.replySchema, principals: room.principals, grants: room.grants, createdBy: room.createdBy, createdByBasis: room.createdByBasis,
                members: room.members.map(memberRecord),
            })),
        };
        (0, effects_1.effectStarted)();
        fs.writeFileSync(path.join(this.roomDir(id), 'genesis.json'), JSON.stringify(genesis), { flag: 'wx' });
        this.genesisCache.set(id, genesis);
        this.rooms.set(id, room);
        this.messages.set(id, []);
        this.saveRoom(room, room.createdBy ? { actor: room.createdBy, basis: room.createdByBasis ?? 'declared' } : undefined);
        fs.writeFileSync(path.join(this.roomDir(id), 'messages.jsonl'), '', { flag: 'a' });
        return room;
    }
    get(idOrName) {
        if (!idOrName)
            return undefined;
        this.loadAll();
        const byId = this.rooms.get(idOrName);
        if (byId)
            return byId;
        const lower = idOrName.toLowerCase();
        for (const room of this.rooms.values()) {
            if (!room.closed && room.name.toLowerCase() === lower)
                return room;
        }
        // no open room by that name: the most recent closed one (its history stays readable by name)
        let closed;
        for (const room of this.rooms.values()) {
            if (room.closed && room.name.toLowerCase() === lower && (!closed || room.createdAt > closed.createdAt))
                closed = room;
        }
        return closed;
    }
    list(includeClosed = false) {
        this.loadAll();
        return [...this.rooms.values()]
            .filter((r) => includeClosed || !r.closed)
            .sort((a, b) => a.createdAt.localeCompare(b.createdAt));
    }
    close(roomId) {
        const room = this.require(roomId);
        const closed = this.withRoom(room, () => {
            room.closed = true;
            for (const member of room.members)
                this.endSession(room, member); // closing hangs up every member's session
            this.append(room, { from: 'room', text: ROOM_CLOSED_TEXT, mentions: [], kind: 'system' });
            return room;
        });
        // the turns running in it stop now; then every room opened from it (its children, theirs, ...) closes the same way
        for (const stopTurn of [...(this.liveTurns.get(room.id) || [])]) {
            try {
                stopTurn('the room was closed');
            }
            catch { /* already stopping */ }
        }
        for (const child of this.list(false)) {
            if (child.parentRoomId === room.id && !child.closed) {
                try {
                    this.close(child.id);
                }
                catch { /* a child that cannot be closed now is closed by its own next write */ }
            }
        }
        return closed;
    }
    pushMember(room, given, made, madeBox, deferGuard = false) {
        const name = String(given.name || '').trim().toLowerCase();
        // A member added by name alone is filled in from the saved names directory; anything given explicitly wins.
        let input = given;
        if (given.kind !== 'external' && !given.provider && this.resolveMember) {
            const saved = this.resolveMember(name);
            if (saved) {
                const explicit = Object.fromEntries(Object.entries(given).filter(([key, v]) => v !== undefined && key !== 'kind'));
                input = { ...saved, ...explicit, name, kind: saved.kind };
                // environment is merged key by key: an explicit value replaces the saved one for that key only
                if (saved.env || given.env)
                    input.env = { ...saved.env, ...given.env };
            }
        }
        if (!NAME_RE.test(name))
            throw new Error(`Invalid member name "${input.name}": use letters, digits, _ or -, starting with a letter (max 32)`);
        if (RESERVED.has(name))
            throw new Error(`Member name "${name}" is reserved`);
        if (room.members.some((m) => m.name === name))
            throw new Error(`Member "${name}" already exists in room "${room.name}"`);
        const kind = input.kind || 'agent';
        if (kind === 'agent' && !input.provider) {
            throw new Error(`Agent member "${name}" needs a provider, or save the name once: callmesh name set ${name} --provider <p> [--model <m>]`);
        }
        // the one resolver, once, now: the member keeps the program's own model and level it resolved to and the receipt
        const words = (0, resolve_1.selectionFrom)({ model: given.model, family: given.family, weight: given.weight, effort: given.effort, nativeEffort: given.nativeEffort }, `@${name}`);
        let resolved;
        if (kind === 'agent' && input.provider) {
            try {
                resolved = (0, resolve_1.resolveSelection)({
                    connector: input.provider,
                    layers: { call: words, savedName: input.savedSelection },
                    catalog: this.selectionCatalog?.(input.provider),
                });
            }
            catch (err) {
                const code = err.code;
                if (code === 'invalid_input' || code === 'capability_unknown' || code === 'model_unavailable')
                    throw coded(code, `@${name}: ${err.message}`);
                throw err;
            }
        }
        else if (!(0, resolve_1.selectionIsEmpty)(words)) {
            throw coded('invalid_input', `@${name}: an external member has no model or effort`);
        }
        const member = {
            name,
            kind,
            provider: input.provider,
            model: resolved?.model,
            effort: resolved && (resolved.effort.binding === 'option' || resolved.effort.binding === 'config') ? resolved.effort.native : undefined,
            ...(resolved ? { selectionContract: 1, selection: resolved.receipt } : {}),
            designation: input.designation,
            systemInstruction: input.systemInstruction,
            toolless: input.toolless,
            isolated: input.isolated,
            env: input.env,
            sandbox_level: input.sandbox_level,
            confinement: input.confinement,
            ...(input.autoGrantPermissions !== undefined ? { autoGrantPermissions: input.autoGrantPermissions } : {}),
            ...(input.mcpServers ? { mcpServers: input.mcpServers } : {}),
            seenSeq: 0,
            joinedAt: new Date().toISOString(),
            membershipId: this.newMembershipId(),
            generation: this.generationFor(room, name),
        };
        if (kind === 'agent') {
            member.caps = (0, room_supervisor_1.clampCaps)({ ...room_supervisor_1.DEFAULT_CAPS, ...(input.caps || {}) }, this.maxCaps(room));
            member.usage = { turns: 0, tries: 0 };
            if (member.confinement && !['os-sandbox', 'folder-only', 'none'].includes(member.confinement)) {
                throw coded('invalid_input', `@${name}: unknown confinement "${member.confinement}"`);
            }
            // a sandbox level narrower than the member's switches is a conflict: the switches are what it would really run with
            if (member.sandbox_level) {
                const needs = member.isolated === false ? 'full-host' : member.toolless === false ? 'workspace-write' : 'read-only';
                const rank = (s) => ['read-only', 'workspace-write', 'full-host'].indexOf(s);
                if (rank(member.sandbox_level) < 0)
                    throw coded('invalid_input', `@${name}: unknown sandbox "${member.sandbox_level}"`);
                const nativeReadOnly = !!room.opstead && (member.provider === 'codex' || deferGuard) && member.confinement === 'os-sandbox' && member.isolated !== false && member.sandbox_level === 'read-only';
                if (rank(member.sandbox_level) < rank(needs) && !nativeReadOnly)
                    throw coded('invalid_input', `@${name}: sandbox "${member.sandbox_level}" conflicts with its switches, which give it ${needs}`);
                if (nativeReadOnly)
                    member.sandboxPolicy = 'read-only';
            }
            member.sandboxPolicy = (0, confinement_1.memberSandboxPolicy)(member);
            if (member.mcpServers && Object.keys(member.mcpServers).length && member.toolless !== false) {
                throw coded('invalid_input', `@${name}: a talk-only member cannot load MCP servers; add it with tools (toolless: false)`);
            }
        }
        if (!deferGuard)
            this.memberGuard?.(member);
        if (kind === 'agent') {
            // the briefing must leave room for a turn on this member's route (R9): refused here, never at its first turn
            const probe = { ...member, cwd: room.cd && !room.sharedCwd ? (0, room_sandbox_1.sandboxRoot)(room.cd, name) : undefined };
            const problem = (0, envelope_1.briefingProblem)(this.briefing({ ...room, members: [...room.members, probe] }, probe), this.limitFor(probe));
            if (problem)
                throw coded('invalid_input', `@${name} cannot be added: ${problem}. Shorten its system instruction or the room's reply schema.`);
        }
        // Each agent works in its own folder under <room cd>/.room/<member>/ unless the room shares one folder.
        if (kind === 'agent' && room.cd && !room.sharedCwd) {
            let existed = true;
            try {
                existed = fs.existsSync((0, room_sandbox_1.sandboxRoot)(room.cd, name));
            }
            catch { /* treat as existing: never removed */ }
            const box = madeBox || this.makeSandbox(room.cd, name);
            if (!existed && !madeBox)
                made?.push(name);
            member.cwd = box.cwd;
            member.sandbox = box.mode;
        }
        room.members.push(member);
        return member;
    }
    validateOpsteadMember(roomId, seat) {
        const room = this.require(roomId);
        this.withRoom(room, () => {
            if (!room.opstead || room.closed)
                throw coded('invalid_input', 'Open Opstead room required');
            const next = (0, opstead_coordination_2.validateRoomMetadata)({ ...room.opstead, participants: [...room.opstead.participants, seat] });
            const pinned = next.participants[next.participants.length - 1];
            if (next.participants.filter(x => x.actor_instance === pinned.actor_instance).length !== 1)
                throw coded('invalid_input', 'Participant instance already exists');
            const probe = { ...room, cd: undefined, members: room.members.map(m => ({ ...m })) };
            this.pushMember(probe, { ...pinned.engine_member, sandbox_level: pinned.engine_member.sandbox }, undefined, undefined, true);
        }, 'membership preflight');
    }
    addOpsteadMember(roomId, seat, operationId, expectedGeneration, seatDigest, requestDigest, operationKey, readiness) {
        const room = this.require(roomId);
        return this.withRoom(room, () => {
            if (!room.opstead || room.closed)
                throw coded('invalid_input', 'Open Opstead room required');
            const next = (0, opstead_coordination_2.validateRoomMetadata)({ ...room.opstead, participants: [...room.opstead.participants, seat] });
            const pinned = next.participants[next.participants.length - 1];
            if (next.participants.filter(x => x.actor_instance === pinned.actor_instance).length !== 1)
                throw coded('invalid_input', 'Participant instance already exists');
            const added = this.pushMember(room, { ...pinned.engine_member, sandbox_level: pinned.engine_member.sandbox }, undefined, undefined, true);
            room.opstead = next;
            const member = { ...memberRecord(added), executionReadiness: readiness(room, added) };
            const receipt = { roomId: room.id, member, generation: expectedGeneration + 1, operationId, operationKey, requestDigest };
            this.append(room, { from: 'room', text: `@${added.name} joined.`, mentions: [], kind: 'system', meta: { member: memberRecord(added), opsteadMembership: next, membershipOperation: { operationId, expectedGeneration, seatDigest, receipt } } });
            return receipt;
        }, 'add');
    }
    membershipEvidence(roomId, operationId) {
        const room = this.require(roomId);
        this.refresh(room.id);
        const ledger = this.readLedger(room.id);
        if (ledger.corrupt)
            return undefined;
        const matches = ledger.messages.filter(m => m.meta?.membershipOperation?.operationId === operationId);
        if (matches.length !== 1)
            return undefined;
        const meta = matches[0].meta, evidence = meta.membershipOperation, member = meta.member;
        try {
            const parsed = (0, opstead_coordination_2.validateRoomMetadata)(meta.opsteadMembership);
            const seats = parsed.participants.filter(s => s.engine_member.name.toLowerCase() === String(member?.name).toLowerCase());
            if (seats.length !== 1 || !member?.membershipId || evidence.receipt?.member?.membershipId !== member.membershipId)
                return undefined;
            const digest = crypto.createHash('sha256').update((0, provenance_1.canonicalOwnerJson)(seats[0])).digest('hex');
            if (digest !== evidence.seatDigest)
                return undefined;
            return evidence;
        }
        catch {
            return undefined;
        }
    }
    addMember(roomId, member) {
        const room = this.require(roomId);
        if (room.opstead)
            throw coded('capability_unavailable', 'Managed rooms require signed membership changes');
        // The member's folder (a git worktree can take a second) is made before the room lock is taken, so a hold of the
        // ledger lock stays short (R6). A separate sandbox lock keeps two adds in one repository apart.
        const name = String(member.name || '').trim().toLowerCase();
        let box;
        let boxIsNew = false;
        if (member.kind !== 'external' && room.cd && !room.sharedCwd && NAME_RE.test(name) && !RESERVED.has(name) && !room.members.some((m) => m.name === name)) {
            const cd = room.cd;
            try {
                boxIsNew = !fs.existsSync((0, room_sandbox_1.sandboxRoot)(cd, name));
            }
            catch {
                boxIsNew = false;
            }
            box = this.withScope(room, '.sandbox', () => this.makeSandbox(cd, name));
        }
        const discardBox = () => {
            if (box && boxIsNew && this.defaultSandbox && room.cd) {
                try {
                    (0, room_sandbox_1.removeMemberSandbox)(room.cd, name);
                }
                catch { /* best effort */ }
            }
        };
        let used = false;
        try {
            return this.withRoom(room, () => {
                const added = this.pushMember(room, member, undefined, box);
                used = Boolean(added.cwd);
                this.append(room, {
                    from: 'room',
                    text: `@${added.name} joined${added.sandbox ? ` (working folder: ${added.sandbox})` : ''}.`,
                    mentions: [],
                    kind: 'system',
                    meta: { member: memberRecord(added) },
                });
                return room;
            }, 'add');
        }
        catch (err) {
            discardBox();
            throw err;
        }
        finally {
            if (!used)
                discardBox();
        }
    }
    removeMember(roomId, name) {
        const room = this.require(roomId);
        if (room.opstead)
            throw coded('capability_unavailable', 'Managed rooms require signed membership changes');
        const left = this.removeMemberLocked(room, name);
        this.coordinateAgents(room.id); // the member is gone: those waiting on it are told, and it is recorded as gone
        return left;
    }
    removeMemberLocked(room, name) {
        return this.withRoom(room, () => {
            const lower = String(name || '').toLowerCase();
            const idx = room.members.findIndex((m) => m.name === lower);
            if (idx < 0)
                throw new Error(`No member "${name}" in room "${room.name}"`);
            const leaving = room.members[idx];
            this.endSession(room, leaving);
            // The member's folder is never deleted: it is moved to <room cd>/.room/.archive/<member>-<timestamp>/.
            let note = '';
            let meta;
            if (leaving.sandbox && room.cd && !room.sharedCwd) {
                try {
                    const kept = (0, room_sandbox_1.archiveMemberSandbox)(room.cd, lower);
                    if (kept?.moved) {
                        note = ` Its working folder was moved to ${kept.path}`;
                        meta = { archive: kept.path, sandbox: kept.mode };
                    }
                    else if (kept) {
                        note = ` Its working folder could not be moved and was left at ${kept.path} (${kept.reason})`;
                        meta = { archiveLeftAt: kept.path, sandbox: kept.mode, archiveError: kept.reason };
                    }
                }
                catch (err) {
                    const why = shortReason(err instanceof Error ? err.message : String(err));
                    note = ` Its working folder was left where it is (${why})`;
                    meta = { archiveLeftAt: leaving.cwd, archiveError: why };
                }
            }
            room.members.splice(idx, 1);
            this.append(room, { from: 'room', text: `@${lower} left.${note}`, mentions: [], kind: 'system', meta: { ...(meta || {}), left: lower, membershipId: leaving.membershipId, generation: leaving.generation } });
            return room;
        });
    }
    read(roomId, opts = {}) {
        const room = this.require(roomId);
        // exact slices: one message by number, or every message from `from` to `to` (both included), oldest first
        if (opts.seq !== undefined)
            return (this.messages.get(room.id) || []).filter((m) => m.seq === opts.seq);
        if (opts.from !== undefined || opts.to !== undefined) {
            const from = opts.from ?? 1;
            const to = opts.to ?? Number.POSITIVE_INFINITY;
            const slice = (this.messages.get(room.id) || []).filter((m) => m.seq >= from && m.seq <= to);
            return opts.limit && opts.limit > 0 && slice.length > opts.limit ? slice.slice(0, Math.floor(opts.limit)) : slice;
        }
        const since = opts.sinceSeq ?? 0;
        const limit = opts.limit && opts.limit > 0 ? Math.floor(opts.limit) : 100;
        const all = (this.messages.get(room.id) || []).filter((m) => m.seq > since);
        return all.length > limit ? all.slice(all.length - limit) : all.slice();
    }
    /**
     * Who a message addresses. Exact names only: "@name" wakes the member whose name is exactly that (any letter case),
     * and "@all" wakes every agent. The "@" must not follow a letter, digit or "_", and the name must be the whole
     * token: nothing is matched by prefix, by likeness, or by provider, model or designation.
     */
    resolveMentions(room, text, from) {
        const sender = String(from || '').toLowerCase();
        const found = [];
        const add = (name) => {
            if (name !== sender && !found.includes(name))
                found.push(name);
        };
        const re = /(?<![A-Za-z0-9_])@([A-Za-z0-9._-]+)/g;
        const scan = stripQuoted(text || '');
        let match;
        while ((match = re.exec(scan)) !== null) {
            // the full stops that end a sentence are not part of the name; everything else is
            const token = match[1].replace(/\.+$/, '').toLowerCase();
            if (!token)
                continue;
            const hit = token === 'all' ? room.members.filter((m) => m.kind === 'agent') : room.members.filter((m) => m.name === token);
            for (const m of hit)
                add(m.name);
        }
        return found;
    }
    /** The room's own principals, else the host's default list. */
    principalsOf(room) {
        const auth = this.authState(room.id, false);
        const base = (room.principals || this.defaultPrincipals).filter((p) => !auth.revoked.has(p));
        return [...new Set([...base, ...[...auth.granted.keys()].filter((p) => !auth.revoked.has(p))])];
    }
    /** A room's genesis record, or undefined for a room made before genesis records existed. */
    genesisOf(id) {
        if (this.genesisCache.has(id))
            return this.genesisCache.get(id) || undefined;
        let g;
        try {
            g = JSON.parse(fs.readFileSync(path.join(this.roomDir(id), 'genesis.json'), 'utf8'));
        }
        catch {
            g = undefined;
        }
        if (g && ((g.v !== 3 && g.v !== 4) || !g.config))
            g = undefined;
        this.genesisCache.set(id, g || null);
        return g;
    }
    /**
     * The room as its ledger says it is: the genesis configuration, then every member join and leave, read position,
     * grant and close on the ledger, in order. room.json is a snapshot of exactly this.
     */
    replayRoom(id, messages) {
        const g = this.genesisOf(id);
        if (!g)
            return undefined;
        const c = g.config;
        const room = {
            id, name: c.name, topic: c.topic, cd: c.cd, sharedCwd: c.sharedCwd, parentRoomId: c.parentRoomId, createdAt: c.createdAt,
            closed: false, maxHops: c.maxHops, members: (c.members || []).map((m) => ({ ...m })), lastSeq: 0,
        };
        for (const k of ['maxCaps', 'supervisor', 'replySchema', 'principals', 'grants', 'createdBy']) {
            if (c[k] !== undefined)
                room[k] = c[k];
        }
        if (c.opstead)
            room.opstead = (0, opstead_coordination_2.validateRoomMetadata)(c.opstead);
        for (const m of messages) {
            const meta = (m.meta || {});
            if (meta.opsteadMembership || meta.opsteadDirection)
                room.opstead = (0, opstead_coordination_2.validateRoomMetadata)(meta.opsteadMembership || meta.opsteadDirection);
            if (meta.member && typeof meta.member === 'object' && !room.members.some((x) => x.name === meta.member.name))
                room.members.push({ ...meta.member });
            if (typeof meta.left === 'string')
                room.members = room.members.filter((x) => x.name !== meta.left);
            if (meta.cursor && typeof meta.cursor === 'object') {
                const who = room.members.find((x) => x.name === meta.cursor.member);
                if (who) {
                    who.seenSeq = typeof meta.cursor.seenSeq === 'number' ? meta.cursor.seenSeq : m.seq;
                    if (typeof meta.cursor.inboxSeq === 'number')
                        who.inboxSeq = meta.cursor.inboxSeq;
                    if (typeof meta.cursor.steerSeq === 'number')
                        who.steerSeq = meta.cursor.steerSeq;
                    if (meta.cursor.usage)
                        who.usage = { ...meta.cursor.usage };
                }
            }
            if (m.kind === 'system' && m.from === 'room' && m.text === ROOM_CLOSED_TEXT)
                room.closed = true;
            room.lastSeq = m.seq;
            if (m.hash)
                room.headHash = m.hash;
        }
        return room;
    }
    /** Every ledger message after `cursor`, oldest first: how a consumer that missed a publish catches up. */
    catchUp(roomId, cursor) {
        const room = this.require(roomId);
        this.refresh(room.id);
        return (this.messages.get(room.id) || []).filter((m) => m.seq > cursor);
    }
    /** The folder this manager keeps its rooms (and its signing key) in */
    get stateDir() {
        return this.dir;
    }
    /** The operation DB is the execution fence; set by the Callmesh surface before jobs are registered. */
    setKernelControl(store) { this.kernelControl = store; }
    getKernelControl() { return this.kernelControl; }
    /**
     * Grants and revokes on the room's ledger (R4), as they stand at the ledger head: the latest word on each principal
     * wins. Read fresh from disk unless `fresh` is false (the caller has just refreshed).
     */
    authState(roomId, fresh = true) {
        if (fresh)
            this.refresh(roomId);
        const granted = new Map();
        const revoked = new Set();
        for (const m of this.messages.get(roomId) || []) {
            const g = m.meta?.grant;
            const r = m.meta?.revoke;
            if (g?.principal) {
                granted.set(g.principal, g.actions || []);
                revoked.delete(g.principal);
            }
            if (r?.principal) {
                revoked.add(r.principal);
                granted.delete(r.principal);
            }
        }
        return { granted, revoked };
    }
    /** Lets a principal act in a room (chained system message meta.grant). */
    grant(roomId, principal, actions) {
        const room = this.require(roomId);
        const who = String(principal || '').trim().toLowerCase();
        if (!NAME_RE.test(who))
            throw coded('invalid_input', `Invalid principal name "${principal}"`);
        return this.withRoom(room, () => this.append(room, {
            from: 'room', text: `@${who} was granted ${(actions || []).join(', ') || 'nothing'}.`, mentions: [], kind: 'system',
            meta: { grant: { principal: who, actions: [...(actions || [])].map(String) } },
        }), 'grant');
    }
    /** Stops a principal acting in a room (chained system message meta.revoke); every door refuses its next call. */
    revoke(roomId, principal) {
        const room = this.require(roomId);
        const who = String(principal || '').trim().toLowerCase();
        return this.withRoom(room, () => this.append(room, {
            from: 'room', text: `@${who}'s access was revoked.`, mentions: [], kind: 'system', meta: { revoke: { principal: who } },
        }), 'revoke');
    }
    /** The names that may write to this room: its members, and its principals (the host's default list unless the
     *  room names its own). */
    allowedSenders(roomId) {
        const room = this.require(roomId);
        return [...new Set([...room.members.map((m) => m.name), ...this.principalsOf(room)])];
    }
    /** Refuses a sender the room does not know, and puts the refused attempt on record. Under the room lock. */
    assertSender(room, from, action) {
        const name = from.toLowerCase();
        if (room.members.some((m) => m.name === name) || this.principalsOf(room).includes(name))
            return;
        const shown = JSON.stringify(from.replace(/\s+/g, ' ').slice(0, 64));
        this.append(room, {
            from: 'room', text: `Refused a ${action} from unknown sender ${shown}: it is not a member or a principal of this room.`,
            mentions: [], kind: 'error', meta: { refused: 'unknown_sender', sender: from.slice(0, 64), action },
        });
        throw coded('unknown_sender', `Unknown sender ${shown} in room "${room.name}". A sender must be a member of the room or one of: ${this.principalsOf(room).join(', ')}.`);
    }
    /** Appends one message. Callers hold the room lock (locked/withRoom) or own the room alone (create). */
    append(room, input) {
        const state = this.ledgerState.get(room.id);
        if (state?.corrupt)
            throw coded('ledger_corrupt', `Room "${room.name}" ledger is damaged (${state.corrupt}); nothing more is written until it is repaired.`);
        const file = path.join(this.roomDir(room.id), 'messages.jsonl');
        (0, effects_1.effectStarted)();
        fs.mkdirSync(this.roomDir(room.id), { recursive: true });
        if (state?.tornTail) {
            // a crash left half a line at the end: cut it away so the next line starts clean
            // (the file is shortened to its last whole line; the lines before it are never rewritten)
            fs.truncateSync(file, fs.readFileSync(file).lastIndexOf(0x0a) + 1);
            state.tornTail = false;
        }
        const message = {
            seq: room.lastSeq + 1,
            id: `msg-${crypto.randomUUID()}`,
            timestamp: new Date().toISOString(),
            sourceInterface: input.kind === 'reply' ? 'engine_turn' : ['post', 'inbox', 'steer'].includes(input.kind || '') ? (0, message_source_1.currentMessageInterface)() : 'engine',
            ...input,
            membersDigest: membersDigest(room.members),
            v: 2,
        };
        message.prevHash = room.headHash || genesisHashOf(room.id, this.genesisOf(room.id));
        message.hash = messageHash(message.prevHash, message);
        fs.appendFileSync(file, JSON.stringify(message) + '\n', 'utf8');
        (0, effects_1.referenceMessage)(message.id);
        room.headHash = message.hash;
        room.lastSeq = message.seq;
        let list = this.messages.get(room.id);
        if (!list) {
            list = [];
            this.messages.set(room.id, list);
        }
        list.push(message);
        const memberActor = room.opstead?.participants.find(p => p.engine_member.name.toLowerCase() === input.from.toLowerCase())?.actor;
        const attribution = input.meta?.ownerProvenance ? { actor: 'Nik', basis: 'verified_owner' } : input.kind === 'reply' && memberActor ? { actor: memberActor, basis: 'engine_turn' } : ['post', 'inbox', 'steer'].includes(input.kind || '') && memberActor ? { actor: memberActor, basis: 'declared' } : undefined;
        this.saveRoom(room, attribution);
        if (this.onMessage) {
            try {
                this.onMessage(room, message);
            }
            catch { /* listener errors never break delivery */ }
        }
        return message;
    }
    appendLocked(room, input, signal) {
        return this.locked(room, () => this.append(room, input), signal);
    }
    briefing(room, member) {
        const lines = [`You are @${member.name} in the room "${room.name}".`];
        if (room.topic)
            lines.push(`Topic: ${room.topic}`);
        lines.push('Members:');
        for (const m of room.members) {
            const label = m.kind === 'external'
                ? `@${m.name} - external (posts and reads through the API)${m.designation ? ' - ' + m.designation : ''}`
                : `@${m.name} - ${m.provider}${m.model ? '/' + m.model : ''}${m.designation ? ' - ' + m.designation : ''}`;
            lines.push(label);
        }
        lines.push('Rules: Write @name to address a member. Address someone only when you need their reply. ' +
            'When you ask another member something, their answer comes back to you and you get the next turn. ' +
            'Your reply is posted to the room exactly as written; do not prefix it with your name. Keep it short. ' +
            'If you have nothing to add, reply with exactly PASS (it is not posted).');
        if (room.replySchema) {
            lines.push('Structured reply: you may end your reply with one fenced ```json block holding an object with any of ' +
                '{ "text": string, "to": [exact member names or "all"], "pass": true|false, "data": object }. ' +
                '"to" then decides who is addressed instead of @names in your prose. "data" must satisfy this schema: ' +
                JSON.stringify(room.replySchema) + '. A field that does not pass is dropped and the room records why.');
        }
        if (room.sharedCwd && room.cd) {
            lines.push(`You share one working folder with the other members: ${room.cd}.`, 'Before you write or change a file there, claim its path (tool callmesh_room_claim, or the command: callmesh room claim --room <room> --member <your name> --glob <path>) and release it when you are done (tool callmesh_room_release, or: callmesh room release --room <room> --claim <claim id>). ' +
                'A claim keeps two members from writing the same file at once; it is not a file permission.');
        }
        else if (member.cwd)
            lines.push(`Your working folder is your own copy of the room folder: ${member.cwd}`);
        let out = lines.join('\n');
        if (member.systemInstruction)
            out += '\n\n' + member.systemInstruction;
        return out;
    }
    /** Direct messages (inbox, and steers that never reached a running turn) not yet delivered to this member. */
    pendingDirect(room, member) {
        const msgs = this.messages.get(room.id) || [];
        const handled = new Set();
        for (const m of msgs) {
            const s = m.meta?.steerSeq;
            if (m.kind === 'system' && typeof s === 'number' && (m.meta?.steer === 'injected' || m.meta?.steer === 'restarted'))
                handled.add(s);
        }
        return msgs.filter((m) => (m.to || []).includes(member.name) && !handled.has(m.seq) &&
            ((m.kind === 'inbox' && m.seq > (member.inboxSeq || 0)) || (m.kind === 'steer' && m.seq > (member.steerSeq || 0))));
    }
    /** The delivery limit of a member's driver; without one from the host, a stdin route on this platform. */
    limitFor(member) {
        const given = this.deliveryLimit ? this.deliveryLimit(member) : undefined;
        return given || { promptRoute: 'stdin', maxArgvChars: (0, long_prompt_1.longPromptLimit)(), systemOnArgv: false, launcherPath: undefined };
    }
    /**
     * The turn a member is sent, packed into its envelope (envelope.ts): the briefing, the framing and the message that
     * addressed it are never cut; steers, then direct messages oldest first, then history newest first fill the rest.
     * A turn whose fixed part does not fit is refused (ok: false) before anything is spawned.
     */
    buildPrompt(room, member, mentionFrom, reason = 'mention', note, triggerSeq, steersFirst) {
        const direct = this.pendingDirect(room, member);
        const unseen = (this.messages.get(room.id) || []).filter((m) => m.seq > member.seenSeq && m.from !== member.name && m.kind !== 'inbox' && m.kind !== 'steer');
        const tail = [
            reason === 'return'
                ? `@${mentionFrom} replied to you (@${member.name}). Carry on: reply to the room, or reply with exactly PASS if you have nothing to add.`
                : `You (@${member.name}) were addressed by @${mentionFrom}. Reply to the room.`,
        ];
        if (note)
            tail.push(note);
        const system = this.briefing(room, member);
        const packed = (0, envelope_1.packTurn)({
            roomName: room.name,
            system,
            limit: this.limitFor(member),
            toolEnabled: member.toolless === false,
            steersFirst,
            direct,
            history: unseen,
            triggerSeq,
            tail,
            messageMaxBytes: exports.PROMPT_MESSAGE_BYTES,
        });
        return { ...packed, system };
    }
    /** The post already recorded under this idempotency key, if any. Without a key nothing is ever a retry. */
    findRetry(room, from, text, operationId) {
        if (!operationId)
            return undefined;
        const hit = (this.messages.get(room.id) || []).find((m) => m.operationId === operationId && m.from === from);
        if (hit && hit.text !== text) {
            throw coded('idempotency_conflict', `Idempotency key ${operationId} was already used for a different message (#${hit.seq}).`);
        }
        return hit;
    }
    maxCaps(room) {
        return { ...room_supervisor_1.DEFAULT_MAX_CAPS, ...(room.maxCaps || {}) };
    }
    /** A member's caps, filled in for members that joined before caps existed. */
    capsOf(room, member) {
        return (0, room_supervisor_1.clampCaps)({ ...room_supervisor_1.DEFAULT_CAPS, ...(member.caps || {}) }, this.maxCaps(room));
    }
    progressFor(room) {
        let p = this.progressByRoom.get(room.id);
        if (!p) {
            p = new room_progress_1.RoomProgress(this.roomDir(room.id), (ev) => {
                this.recordHostPrompt(room, ev);
                if (this.onProgress)
                    this.onProgress(room, ev);
            });
            this.progressByRoom.set(room.id, p);
        }
        return p;
    }
    /** A supervisor for one turn, unless the room turned it off (CALLMESH_SUPERVISOR=off turns it off everywhere). */
    supervisorFor(room, apply) {
        if (room.supervisor?.enabled === false || /^(off|0|false)$/i.test(process.env.CALLMESH_SUPERVISOR || ''))
            return undefined;
        let ask;
        try {
            ask = this.supervisorAsk();
        }
        catch {
            ask = undefined;
        }
        return new room_supervisor_1.RoomSupervisor({
            ask,
            apply,
            everyEvents: room.supervisor?.everyEvents,
            everyMs: this.supervisorEveryMs ?? (room.supervisor?.everyMinutes ? room.supervisor.everyMinutes * 60_000 : undefined),
        });
    }
    /** Sets one member's caps (`room add --caps`, or later). Values are held to the room's maximum. */
    setCaps(roomId, name, caps) {
        const room = this.require(roomId);
        return this.withRoom(room, () => {
            const m = room.members.find((x) => x.name === String(name || '').toLowerCase() && x.kind === 'agent');
            if (!m)
                throw new Error(`No agent member "${name}" in room "${room.name}"`);
            m.caps = (0, room_supervisor_1.clampCaps)({ ...this.capsOf(room, m), ...caps }, this.maxCaps(room));
            this.saveRoom(room);
            return room;
        });
    }
    /** The latest progress line and the budget of each agent member, running ones first. */
    progress(roomId) {
        const room = this.require(roomId);
        const state = (0, room_progress_1.readProgressState)(this.roomDir(room.id));
        const now = Date.now();
        let states;
        try {
            states = this.syncAgentStates(room);
        }
        catch {
            states = undefined;
        } // a busy room never hides the progress view
        const views = room.members.filter((m) => m.kind === 'agent').map((m) => {
            const p = state.members[m.name];
            const lastAt = p?.last ? Date.parse(p.last.at) : p?.startedAt ? Date.parse(p.startedAt) : 0;
            return {
                member: m.name,
                running: Boolean(p?.running),
                stale: Boolean(p?.running) && now - lastAt > room_progress_1.DEAD_AFTER_MS,
                last: p?.last,
                lastWork: p?.lastWork,
                caps: this.capsOf(room, m),
                usage: { turns: m.usage?.turns ?? 0, tries: m.usage?.tries ?? 0 },
                agentState: states?.get(m.membershipId),
            };
        });
        return views.sort((a, b) => Number(b.running) - Number(a.running));
    }
    /** Where this room's files live (progress.json, messages.jsonl). */
    /** Where path and promote leases live, shared by every process that keeps rooms here. */
    get leaseDir() {
        return path.join(this.dir, 'leases');
    }
    /** A member's write claim in a room whose members share one folder: resolves once no other holder's claim on an
     *  overlapping path is live (R3, path-leases.ts). Posts and reads never take one. */
    claim(roomId, member, globs, opts = {}) {
        const room = this.require(roomId);
        if (!room.sharedCwd || !room.cd)
            throw coded('invalid_input', `Room "${room.name}" has no shared folder: each member already writes in its own`);
        const who = String(member).toLowerCase();
        return (0, path_leases_1.pathLeaseTableFor)(room.cd, this.leaseDir).acquire(globs, `${room.id}:${who}`, opts).then(async (lease) => {
            (0, effects_1.effectStarted)(); // the claim is held from here: a failure after this is not a refusal
            // every claim is on the chained ledger, like every message and grant
            await this.appendLocked(room, {
                from: 'room', text: `@${who} claimed ${globs.join(', ')}.`, mentions: [], kind: 'system',
                meta: { claim: { member: who, globs: [...globs], claimId: lease.id } },
            }).catch(() => undefined);
            return lease;
        });
    }
    /** Gives a path claim back by its id, from any process. */
    releaseClaim(roomId, claimId) {
        const room = this.require(roomId);
        (0, effects_1.effectStarted)();
        const released = !!room.cd && (0, path_leases_1.pathLeaseTableFor)(room.cd, this.leaseDir).releaseById(claimId);
        if (released) {
            try {
                this.withRoom(room, () => this.append(room, {
                    from: 'room', text: `Claim ${claimId} was released.`, mentions: [], kind: 'system', meta: { release: { claimId } },
                }), 'release');
            }
            catch { /* the lease is already given back; the record follows the next write */ }
        }
        return released;
    }
    /** Promotes work into the room folder's repository under the per-repository lease (R3, promote.ts), then records it
     *  on the ledger. Lease first, ledger lock after; the work runs outside the ledger lock. */
    promote(roomId, opts = {}) {
        const pauseMs = Number(process.env.CALLMESH_EVAL_PAUSE_PROMOTE_MS) || 0; // read before the first await
        const room = this.require(roomId);
        if (!room.cd)
            return Promise.reject(coded('invalid_input', `Room "${room.name}" has no folder to promote into`));
        const member = opts.member === undefined ? undefined : String(opts.member).toLowerCase();
        if (member !== undefined && !room.members.some((m) => m.name === member)) {
            return Promise.reject(coded('invalid_input', `No member "${opts.member}" in room "${room.name}"`));
        }
        (0, effects_1.effectStarted)();
        return (0, promote_1.promoteUnderLease)(room.cd, { ...opts, member }, pauseMs, (r) => this.appendLocked(room, {
            from: 'room', text: `Promoted${member ? ` @${member}'s work` : ''} under repository lease fence ${r.fence}.`,
            mentions: [], kind: 'system', meta: { promote: { member, repoKey: r.repoKey, fence: r.fence } },
        }), this.leaseDir);
    }
    roomPath(roomId) {
        return this.roomDir(this.require(roomId).id);
    }
    async updateOpsteadDirection(roomId, expectedRevision, changes, guard) {
        const room = this.require(roomId);
        return this.locked(room, () => {
            const apply = () => {
                if (!room.opstead)
                    throw coded('capability_unavailable', 'Room has no Opstead metadata');
                let next;
                try {
                    next = (0, opstead_coordination_2.updateRoomDirection)(room.opstead, expectedRevision, changes);
                }
                catch (e) {
                    throw coded('invalid_input', e instanceof Error ? e.message : String(e));
                }
                this.append(room, { from: 'room', text: 'Room direction updated.', mentions: [], kind: 'system', meta: { opsteadDirection: next } });
                room.opstead = next;
                room.topic = next.topic;
                this.saveRoom(room);
                return next;
            };
            return guard ? guard(apply) : apply();
        });
    }
    post(roomId, input) {
        const room = this.require(roomId);
        return this.doPost(room, input);
    }
    async doPost(room, input) {
        const from = String(input.from || '').trim();
        if (!from)
            throw new Error('post needs a "from" label');
        let verifiedOwnerPost = false;
        if (room.opstead && from.toLowerCase() === 'nik') {
            const proof = input.ownerProof, body = input.ownerProofBody;
            if (!(0, provenance_1.isVerifiedOwnerProof)(proof) || proof.scope.kind !== 'room' || proof.scope.id !== room.id || proof.operation !== 'room.post' || !body || body.roomId !== room.id || body.text !== input.text || crypto.createHash('sha256').update((0, provenance_1.canonicalOwnerJson)(body)).digest('hex') !== proof.bodyDigest)
                throw coded('unauthorized', 'Owner messages require verified provenance bound to this room and message');
            verifiedOwnerPost = true;
        }
        if (!input.text || !String(input.text).trim())
            throw new Error('post needs text');
        if (room.opstead && input.actorInstance && from.toLowerCase() !== 'nik') {
            const seat = room.opstead.participants.find(p => p.engine_member.name.toLowerCase() === from.toLowerCase());
            if (!seat || seat.actor_instance !== input.actorInstance)
                throw coded('invalid_input', 'Actor instance does not match the pinned seat');
        }
        const operationId = String(input.operationId || input.idempotencyKey || '').trim() || undefined;
        let retryOf;
        // the post itself is one short write under the room lock; agent turns run after it, outside the lock
        const posted = await this.locked(room, () => {
            if (room.closed)
                throw new Error(`Room "${room.name}" is closed`);
            if (!verifiedOwnerPost)
                this.assertSender(room, from, 'post');
            retryOf = this.findRetry(room, from, input.text, operationId);
            if (retryOf)
                return retryOf;
            if (input.expectSeq !== undefined && input.expectSeq !== room.lastSeq) {
                throw coded('stale_head', `The room has moved on: you read up to message ${input.expectSeq}, the room is at ${room.lastSeq}. Read the room from ${input.expectSeq} and post again.`);
            }
            const mentions = this.resolveMentions(room, input.text, from);
            // Being addressed by a person (not by another agent, which would let two agents feed each other turns) raises
            // that member's turn cap by one, up to the room's maximum.
            if (!room.members.some((m) => m.name === from.toLowerCase() && m.kind === 'agent')) {
                for (const n of mentions) {
                    const m = room.members.find((x) => x.name === n && x.kind === 'agent');
                    if (m)
                        m.caps = { ...this.capsOf(room, m), turns: Math.min(this.maxCaps(room).turns, this.capsOf(room, m).turns + 1) };
                }
            }
            const answers = this.answerTarget(room, from, mentions, input.answers);
            const attribution = input.ownerProof ? { ownerProvenance: { keyId: input.ownerProof.keyId, messageId: input.ownerProof.messageId, interface: input.ownerProof.interface, forwardedBy: input.ownerProof.forwardedBy } } : {};
            return this.append(room, { from, text: input.text, mentions, kind: 'post', operationId, ...(answers || input.ownerProof || input.actorInstance ? { meta: { ...(answers ? { answers } : {}), ...attribution, ...(input.actorInstance ? { actorInstance: input.actorInstance } : {}) } } : {}) });
        }, input.signal);
        if (retryOf) {
            const replies = (this.messages.get(room.id) || []).filter((m) => m.rootSeq === posted.seq);
            return { message: posted, replies, hopsUsed: 0, deduplicated: true };
        }
        const result = { message: posted, replies: [], hopsUsed: 0 };
        if (input.deliver === false)
            return result;
        const seeds = posted.mentions.map((name) => ({ name, mentionSeq: posted.seq, mentionFrom: from }));
        return this.deliver(room, posted, seeds, result, input);
    }
    /**
     * Runs the turns a recorded post started for the given members, and their follow-ups: the body of one background
     * job per addressed member. A member that already answered this post is not run again (a retried job).
     */
    async deliverFrom(roomId, postSeq, members, opts = {}) {
        const room = this.require(roomId);
        this.refresh(room.id);
        const msgs = this.messages.get(room.id) || [];
        const posted = msgs.find((m) => m.seq === postSeq);
        // a post, or a direct message the engine itself delivers a turn for (a blocking request, a recovery message)
        const direct = posted?.kind === 'inbox' && (posted.meta?.awaitsReply === true || posted.meta?.engineAuthored === true);
        if (!posted || (posted.kind !== 'post' && posted.kind !== 'message' && !direct)) {
            throw new Error(`Message #${postSeq} in room "${room.name}" is not a post`);
        }
        const names = [...new Set(members.map((n) => String(n || '').replace(/^@/, '').toLowerCase()))];
        for (const n of names) {
            if (!posted.mentions.includes(n) && !(direct && (posted.to || []).includes(n)))
                throw new Error(`@${n} was not addressed by message #${postSeq}`);
        }
        const result = { message: posted, replies: [], hopsUsed: 0 };
        if (room.closed) {
            result.stoppedBy = 'closed';
            return result;
        }
        const done = new Set(msgs.filter((m) => m.inReplyTo === postSeq && m.rootSeq === postSeq && (m.kind === 'reply' || m.kind === 'error'))
            .map((m) => (m.kind === 'reply' ? m.from : /^@([a-z][a-z0-9_-]*) /.exec(m.text)?.[1] || '')));
        const seeds = names.filter((n) => !done.has(n)).map((name) => ({ name, mentionSeq: posted.seq, mentionFrom: posted.from }));
        if (!seeds.length) {
            result.replies = msgs.filter((m) => m.rootSeq === postSeq);
            result.deduplicated = true;
            return result;
        }
        return this.deliver(room, posted, seeds, result, opts);
    }
    async conclusionInvitation(roomId, participants) {
        const room = this.require(roomId);
        return this.locked(room, () => { const state = this.kernelControl?.roomConclusion(roomId)?.state; if (!state || state.status !== 'concluding' || Date.now() >= state.deadline_ms)
            throw coded('room_paused', 'Conclusion is no longer accepting final turns'); const prior = (this.messages.get(room.id) || []).find(m => m.meta?.conclusionInvitation === true); if (prior)
            return prior; return this.append(room, { from: 'room', text: 'The room is concluding. Each invited participant may give one final contribution before the deadline. Do not start new topics or request further turns.', mentions: participants, kind: 'post', meta: { conclusionInvitation: true } }); });
    }
    async deliverFinal(roomId, postSeq, member, participant, key, opts = {}) {
        const room = this.require(roomId);
        this.refresh(roomId);
        const invitation = (this.messages.get(room.id) || []).find(m => m.seq === postSeq && m.meta?.conclusionInvitation === true);
        if (!invitation || !invitation.mentions.includes(member))
            throw coded('invalid_input', 'Final invitation is missing');
        return this.runTurn(room, { name: member, mentionSeq: postSeq, mentionFrom: 'room', reason: 'mention' }, postSeq, { ...opts, final: { participant, key, synthesis: opts.synthesis } });
    }
    /**
     * Runs a post's agent turns. Every addressed member starts at once, each in its own turn; a reply is appended as
     * soon as it lands, chained to whatever message is newest at that moment. A member never runs two turns at the same
     * time (its own lock), and the room lock is held only for the instant of each append.
     */
    async deliver(room, posted, seeds, result, input) {
        const isAgent = (n) => room.members.some((m) => m.name === n && m.kind === 'agent');
        const queue = seeds.filter((s) => isAgent(s.name));
        let hops = 0;
        const returned = new Set();
        /** Questions an agent asked in its last reply that are still being answered: it gets one return turn after all */
        const asks = new Map();
        const busy = new Set();
        const running = new Map();
        /** Members whose turn failed in this post: each one's own further delivery stops; nobody else waits on it. */
        const failed = new Set();
        const answered = (asker, answerer, msg, wantsReturn = false) => {
            const batch = asks.get(asker);
            if (!batch) {
                if (wantsReturn && msg)
                    queue.push({ name: asker, mentionSeq: msg.seq, mentionFrom: answerer, reason: 'return' });
                return;
            }
            if (wantsReturn && msg) {
                batch.wantReturn = true;
                batch.lastSeq = msg.seq;
                batch.lastFrom = answerer;
            }
            batch.waiting.delete(answerer);
            if (batch.waiting.size === 0) {
                asks.delete(asker);
                if (batch.wantReturn)
                    queue.push({ name: asker, mentionSeq: batch.lastSeq, mentionFrom: batch.lastFrom, reason: 'return' });
            }
        };
        /** Stops one member's delivery in this post: its queued turns are dropped, and whoever asked it stops waiting. */
        const fail = (name) => {
            failed.add(name);
            for (let i = queue.length - 1; i >= 0; i--) {
                if (queue[i].name !== name)
                    continue;
                const [dropped] = queue.splice(i, 1);
                if (dropped.reason !== 'return' && isAgent(dropped.mentionFrom))
                    answered(dropped.mentionFrom, name);
            }
        };
        const runOne = async (item) => {
            const outcome = await this.runTurn(room, item, posted.seq, input);
            if (outcome.kind === 'reply' && outcome.message) {
                const msg = outcome.message;
                result.replies.push(msg);
                // a member that failed in this post is not run again by it, and nobody waits for its answer
                const replyAgents = msg.mentions.filter((n) => isAgent(n) && !failed.has(n));
                for (const n of replyAgents)
                    queue.push({ name: n, mentionSeq: msg.seq, mentionFrom: item.name, parentFrom: item.mentionFrom });
                if (replyAgents.length) {
                    const batch = asks.get(item.name) || { waiting: new Set(), wantReturn: false, lastSeq: msg.seq, lastFrom: item.name };
                    for (const n of replyAgents)
                        if (n !== item.name)
                            batch.waiting.add(n);
                    asks.set(item.name, batch);
                }
            }
            else if (outcome.message) {
                result.replies.push(outcome.message);
            }
            if (outcome.kind === 'error')
                fail(item.name);
            if (outcome.kind === 'discarded')
                result.stoppedBy = result.stoppedBy || outcome.stoppedBy;
            // An answer goes back to whoever asked. When this member was addressed by another agent and its reply does not
            // address that agent, the asker gets one turn to read the answers and carry on, once every agent it asked has
            // answered. No return is made when: the turn was itself a return; the asker was only answering this member;
            // or this asker already had a return from this member in the same post. So it cannot loop on its own.
            if (item.reason !== 'return') {
                const asker = item.mentionFrom;
                const pair = `${asker}<-${item.name}`;
                const msg = outcome.kind === 'reply' ? outcome.message : undefined;
                const wants = !!msg && asker !== item.name && isAgent(asker) && !msg.mentions.includes(asker) && item.parentFrom !== item.name && !returned.has(pair);
                if (wants)
                    returned.add(pair);
                if (isAgent(asker))
                    answered(asker, item.name, msg, wants);
            }
        };
        const skip = (item) => {
            const member = room.members.find((m) => m.name === item.name && m.kind === 'agent');
            if (!member)
                return true;
            // a returned answer the member has already read (several answers arrived before its turn) needs no turn
            return item.reason === 'return' && member.seenSeq >= room.lastSeq;
        };
        while (!input.signal?.aborted && !room.closed) {
            let i = 0;
            while (i < queue.length) {
                const item = queue[i];
                if (busy.has(item.name)) {
                    i++;
                    continue;
                }
                if (failed.has(item.name) || skip(item)) {
                    queue.splice(i, 1);
                    continue;
                }
                if (hops >= room.maxHops)
                    break;
                queue.splice(i, 1);
                hops++;
                busy.add(item.name);
                const pr = runOne(item)
                    .catch((err) => {
                    fail(item.name);
                    // whoever asked this member is not left waiting for an answer that will not come
                    if (item.reason !== 'return' && isAgent(item.mentionFrom))
                        answered(item.mentionFrom, item.name);
                    result.replies.push({
                        seq: 0, id: 'unrecorded', timestamp: new Date().toISOString(), from: 'room', mentions: [], kind: 'error',
                        text: `@${item.name} could not be run: ${shortReason(err instanceof Error ? err.message : String(err))}`,
                    });
                })
                    .finally(() => { busy.delete(item.name); running.delete(item.name); });
                running.set(item.name, pr);
            }
            if (running.size === 0)
                break;
            await Promise.race(running.values());
        }
        if (running.size)
            await Promise.allSettled(running.values());
        result.hopsUsed = hops;
        const waiting = [...new Set(queue.filter((q) => !failed.has(q.name) && !skip(q)).map((q) => '@' + q.name))];
        if (input.signal?.aborted) {
            result.stoppedBy = 'cancelled';
        }
        else if (room.closed) {
            result.stoppedBy = 'closed';
        }
        else if (waiting.length && hops >= room.maxHops) {
            const sys = await this.appendLocked(room, {
                from: 'room',
                text: `Stopped after ${hops} agent turns. Still waiting: ${waiting.join(', ')}`,
                mentions: [], kind: 'system', rootSeq: posted.seq,
            });
            result.replies.push(sys);
            result.stoppedBy = 'max_hops';
        }
        return result;
    }
    /**
     * One member's turn, as its own unit of work: takes the member's lock (never the room's), runs the agent, watches
     * the ledger for steers addressed to it while it runs, and commits the outcome in one short room-locked write.
     */
    async runTurn(room, item, rootSeq, input = {}) {
        const release = await this.acquire(room, input.signal, item.name);
        const executionId = `turn:${room.id}:${input.jobId || crypto.randomUUID()}:${crypto.randomUUID()}`;
        let reservedGeneration;
        let reservedApplications = {};
        let providerPending = false;
        let lastSpawned;
        let holdEvidence;
        let closeTurnRecord = () => undefined; // set once the turn is recorded; runs after the commit, or when the turn fails
        try {
            this.refresh(room.id);
            if (room.opstead) {
                if (!this.holdSource || !this.kernelControl)
                    throw coded('capability_unavailable', 'Opstead hold and policy admission is unavailable');
                const seat = room.opstead.participants.find(p => p.engine_member.name.toLowerCase() === item.name.toLowerCase());
                if (!seat)
                    throw coded('capability_unavailable', 'No pinned policy for member');
                const configured = room.members.find(m => m.name.toLowerCase() === item.name.toLowerCase());
                if (!configured)
                    throw coded('capability_unavailable', 'Pinned room member is unavailable');
                if ((configured.toolless !== false) !== seat.engine_member.toolless)
                    throw coded('capability_unavailable', 'Pinned room tools differ from the stored member');
                (0, execution_policy_1.resolveExecutionPolicy)(seat.requested_policy, { provider: configured.provider, sandboxPolicy: (0, confinement_1.memberSandboxPolicy)(configured), confinement: configured.confinement, env: configured.env, mcpServers: configured.mcpServers, toolless: configured.toolless !== false });
                const beforeFence = this.kernelControl.workFence(room.opstead.work_ref);
                if (beforeFence.state !== 'settled')
                    throw coded('capability_unavailable', 'Work hold transition is pending');
                const snapshot = await (0, opstead_beads_1.loadHoldSnapshot)(this.holdSource, room.opstead.work_ref);
                const decision = (0, opstead_coordination_1.holdAdmission)(room.opstead.work_ref, snapshot);
                if (!decision.dispatch_allowed)
                    throw coded('capability_unavailable', 'Work hold admission ' + decision.decision + ': ' + decision.reason);
                const fence = this.kernelControl.workFence(room.opstead.work_ref);
                if (fence.state !== 'settled' || fence.generation !== beforeFence.generation)
                    throw coded('stale_generation', 'Work hold changed during admission');
                holdEvidence = { workRef: room.opstead.work_ref, generation: fence.generation, revision: snapshot.revision, consistency: snapshot.consistency };
            }
            const memberNow = () => room.members.find((m) => m.name === item.name && m.kind === 'agent');
            let member = memberNow();
            if (!member || room.closed)
                return { kind: 'skipped' };
            if (item.reason === 'return' && member.seenSeq >= room.lastSeq)
                return { kind: 'skipped' };
            // A steer that landed before this turn took the member's lock is read in the turn's opening inbox; record that,
            // so whoever sent it is not left waiting for an outcome the steer watch (which looks only at newer steers) never writes.
            const openingSteers = this.pendingDirect(room, member).filter((m) => m.kind === 'steer');
            if (openingSteers.length) {
                await this.locked(room, () => {
                    for (const s of openingSteers)
                        this.recordQueuedSteer(room, s.seq, item.name, rootSeq, 'it reads it at the start of the turn now starting');
                });
                member = memberNow();
                if (!member || room.closed)
                    return { kind: 'skipped' };
            }
            // ---- caps: a member at its cap gets no turn until a person addresses it again or its caps are raised ----
            const capped = await this.locked(room, () => {
                const m = memberNow();
                if (!m || room.closed)
                    return { gone: true };
                const c = this.capsOf(room, m);
                const u = (m.usage = { turns: m.usage?.turns ?? 0, tries: m.usage?.tries ?? 0 });
                if (u.turns >= c.turns || u.tries >= c.tries) {
                    const which = u.turns >= c.turns ? `turns ${u.turns}/${c.turns}` : `failed tries ${u.tries}/${c.tries}`;
                    return { gone: false, message: this.append(room, {
                            from: 'room', text: `@${m.name} is at its cap (${which}) and was not run.`, mentions: [], kind: 'system', inReplyTo: item.mentionSeq, rootSeq,
                        }) };
                }
                // Reserve atomically with the cap/dispatch admission. A room pause fences every turn not yet admitted.
                if (this.kernelControl) {
                    const reservation = this.kernelControl.reserveRoomExecution(room.id, executionId, holdEvidence, input.final, input.jobId);
                    reservedGeneration = reservation.generation;
                    reservedApplications = reservation.applicationGenerations;
                }
                u.turns++;
                this.saveRoom(room);
                return undefined;
            });
            if (capped)
                return { kind: 'skipped', message: capped.gone ? undefined : capped.message };
            member = memberNow();
            if (!member)
                return { kind: 'skipped' };
            const turnMember = member;
            const caps = this.capsOf(room, turnMember);
            const usage = { turns: turnMember.usage?.turns ?? 1, tries: turnMember.usage?.tries ?? 0 };
            const note = input.final ? input.final.synthesis ? 'This is your one lead synthesis. Compile the final replies already recorded, including disagreements and open questions; do not invent missing contributions, request more turns, or open new topics.' : 'This is your one final contribution. Conclude the existing topic; do not request additional turns or open new topics.' : usage.turns >= caps.turns
                ? `You are at your turn cap (${usage.turns}/${caps.turns}): this is your last turn in this room. Wrap up now: give your final answer and do not ask anyone for more work.`
                : undefined;
            const shownUpTo = room.lastSeq;
            const built = this.buildPrompt(room, turnMember, item.mentionFrom, item.reason, note, item.mentionSeq);
            if (!built.ok) {
                // ---- framing_too_large: refused before dispatch; no process, no try, no turn, no cursor is spent ----
                const refusal = built;
                const message = await this.locked(room, () => {
                    const m = memberNow();
                    if (m?.usage && m.usage.turns > 0)
                        m.usage.turns--;
                    this.saveRoom(room);
                    return this.append(room, {
                        from: 'room',
                        text: `@${item.name}'s turn was not sent: ${refusal.reason}. The briefing and the message that addressed it are never cut; shorten one of them.`,
                        mentions: [], kind: 'system', inReplyTo: item.mentionSeq, rootSeq,
                        meta: { code: 'framing_too_large', member: item.name, contextReceipt: refusal.receipt },
                    });
                });
                return { kind: 'error', message };
            }
            let pack = built;
            const startedAtSeq = room.lastSeq;
            const started = Date.now();
            const systemInstruction = built.system;
            const generationIsStale = () => reservedGeneration !== undefined && this.kernelControl
                ? this.kernelControl.roomControl(room.id).generation !== reservedGeneration || this.kernelControl.applicationsForRoom(room.id).some(id => { const app = this.kernelControl.applicationControl(id); return app.state !== 'running' || app.generation !== reservedApplications[id]; }) || Boolean(input.final && (this.kernelControl.roomConclusion(room.id)?.state.status !== 'concluding' || Date.now() >= (this.kernelControl.roomConclusion(room.id)?.state.deadline_ms ?? 0)))
                : false;
            // ---- steer watch: a steer addressed to this member while the turn runs is injected or restarts the turn ----
            const handledSteers = new Set();
            let injector;
            let controller = new AbortController();
            // The member's own stop switch: its minutes cap or a supervisor's kill (the post's cancel aborts it too).
            let stopReason;
            // the process the turn started, once it says (onSpawn): a stop ends it directly, not only through the driver
            const spawnedRef = {};
            const stop = (why) => {
                if (stopReason)
                    return;
                stopReason = why;
                controller.abort();
                const proc = spawnedRef.proc;
                if (proc && (0, lock_ticket_1.pidAlive)(proc.pid)) {
                    void (0, stop_contract_1.hardKillTree)(proc.pid);
                }
            };
            const onOuterAbort = () => controller.abort();
            input.signal?.addEventListener('abort', onOuterAbort, { once: true });
            if (input.signal?.aborted)
                controller.abort();
            const liveSet = this.liveTurns.get(room.id) ?? new Set();
            this.liveTurns.set(room.id, liveSet);
            // closing the room ends the turn's process at once; the turn then ends by itself, and its late answer is
            // discarded with its session hung up, as for any turn that outlives its room
            let closing = false;
            const stopForClose = (_why) => {
                closing = true;
                const proc = spawnedRef.proc;
                if (proc && (0, lock_ticket_1.pidAlive)(proc.pid)) {
                    void (0, stop_contract_1.hardKillTree)(proc.pid);
                }
            };
            liveSet.add(stopForClose);
            const minutesTimer = setTimeout(() => stop(`reached its ${caps.minutes}-minute cap`), caps.minutes * 60_000);
            minutesTimer.unref?.();
            const progress = this.progressFor(room);
            // the turn is recorded as it starts and again as it ends: that record, not the caller, is what makes the member work
            const asker = (this.messages.get(room.id) || []).find((m) => m.seq === rootSeq)?.from;
            this.activeTurns.set(`${room.id}:${turnMember.name}`, turnMember.membershipId);
            const turnId = this.agentStore(room).addTurnStart({ member: turnMember.name, membershipId: turnMember.membershipId, postSeq: rootSeq, from: asker, jobId: input.jobId, at: new Date(this.agentNow()).toISOString(), pid: process.pid, host: os.hostname(), startMs: (0, room_progress_1.selfStartMs)() });
            this.settleAgentStates(room.id);
            // the turn record ends after the reply is committed (or when the turn dies before it), so what the turn answered is on the
            // ledger by the time anyone sees it ended
            let turnClosed = false;
            closeTurnRecord = () => {
                if (turnClosed)
                    return;
                turnClosed = true;
                try {
                    this.endAgentTurn(room.id, turnId);
                }
                catch { /* a record failure never breaks a turn */ }
                if (this.activeTurns.get(`${room.id}:${turnMember.name}`) === turnMember.membershipId)
                    this.activeTurns.delete(`${room.id}:${turnMember.name}`);
                this.coordinateAgents(room.id); // a turn ended: what was queued behind it runs, and what it left unanswered is closed
            };
            let supervised;
            const turnProgress = new room_progress_1.MemberTurnProgress(progress, turnMember.name, {
                heartbeatMs: this.heartbeatMs,
                jobId: input.jobId,
                secrets: Object.values(turnMember.env || {}),
                onEvent: (ev) => supervised?.onEvent(ev),
            });
            const supervisor = this.supervisorFor(room, (v) => {
                let text = `${v.verdict}: ${v.reason}`;
                if ((v.verdict === 'tighten' || v.verdict === 'extend') && v.new_caps) {
                    const newCaps = v.new_caps;
                    void this.locked(room, () => {
                        const m = memberNow();
                        if (!m)
                            return;
                        m.caps = (0, room_supervisor_1.clampCaps)({ ...this.capsOf(room, m), ...newCaps }, this.maxCaps(room));
                        this.saveRoom(room);
                    }).catch(() => undefined);
                    const next = (0, room_supervisor_1.clampCaps)({ ...caps, ...newCaps }, this.maxCaps(room));
                    text += ` (caps now turns ${next.turns}, tries ${next.tries})`;
                }
                turnProgress.supervisor(text);
                if (v.verdict === 'kill')
                    stop(`stopped by the supervisor: ${v.reason}`);
            });
            if (supervisor) {
                supervised = supervisor.watch({
                    member: turnMember.name,
                    events: () => turnProgress.events,
                    budget: () => ({
                        turnsUsed: usage.turns, turnsCap: caps.turns, triesUsed: usage.tries, triesCap: caps.tries,
                        minutesUsed: Math.round((Date.now() - started) / 60_000), minutesCap: caps.minutes,
                    }),
                });
            }
            const steerOutcomes = [];
            let checking = false;
            const checkSteers = async () => {
                if (checking)
                    return;
                checking = true;
                try {
                    this.refresh(room.id);
                    const fresh = (this.messages.get(room.id) || []).filter((m) => m.kind === 'steer' && m.seq > startedAtSeq && (m.to || []).includes(item.name) && !handledSteers.has(m.seq));
                    for (const steer of fresh) {
                        handledSteers.add(steer.seq);
                        let injected = false;
                        if (injector) {
                            try {
                                injected = (await injector(`Steer from @${steer.from}: ${steer.text}`)) === true;
                            }
                            catch {
                                injected = false;
                            }
                        }
                        if (injected) {
                            steerOutcomes.push({ steer, mode: 'injected' });
                            await this.appendLocked(room, {
                                from: 'room', text: `Steer #${steer.seq} was injected into @${item.name}'s running turn.`, mentions: [], kind: 'system',
                                inReplyTo: steer.seq, rootSeq, meta: { steer: 'injected', steerSeq: steer.seq, member: item.name },
                            });
                        }
                        else {
                            await this.appendLocked(room, {
                                from: 'room', text: `Steer #${steer.seq}: @${item.name} cannot take input during this turn; it is queued for the next turn.`,
                                mentions: [], kind: 'system', inReplyTo: steer.seq, rootSeq, meta: { steer: 'queued', steerSeq: steer.seq, member: item.name },
                            });
                        }
                    }
                }
                finally {
                    checking = false;
                }
            };
            const watch = setInterval(() => { void checkSteers().catch(() => undefined); }, Math.max(10, this.turnPollMs));
            let failure;
            let reply;
            let sessionId = turnMember.sessionId;
            let prompt = pack.prompt;
            // ---- this turn's token (R4): the member, this room, and what an agent may do inside its turn ----
            let turnToken;
            try {
                turnToken = (0, tokens_1.mintTurnToken)(this.dir, {
                    principal: turnMember.name, rooms: [room.id], actions: ['post', 'send', 'steer', 'invite', 'room:create', 'job:start', ...(room.opstead?.participants.find(p => p.actor === room.opstead.lead)?.engine_member.name.toLowerCase() === turnMember.name.toLowerCase() ? ['room:lead'] : [])],
                    maxSandbox: turnMember.sandbox_level || 'workspace-write', expMs: Date.now() + caps.minutes * 60_000 + 60_000,
                    parentRoom: room.id,
                    controlGeneration: reservedGeneration,
                    applicationGenerations: reservedApplications,
                    ...(holdEvidence ? { workFence: { workRef: holdEvidence.workRef, generation: holdEvidence.generation } } : {}),
                });
            }
            catch {
                turnToken = undefined;
            }
            // ---- liveness (R6): the engine watches the process the turn started; nobody needs to run room watch ----
            let child;
            let deathRecorded = false;
            let attemptSettled = false;
            const containedTurn = Boolean((0, contained_context_1.currentContainedExecution)());
            const recordDeath = async (proc) => {
                if (deathRecorded)
                    return;
                deathRecorded = true;
                try {
                    progress.died(item.name, proc, `process ${proc.pid} is gone`);
                }
                catch { /* progress is a view; the ledger is the record */ }
                await this.appendLocked(room, {
                    from: 'room', text: `@${item.name}'s process (pid ${proc.pid}) died during its turn.`, mentions: [], kind: 'system',
                    inReplyTo: item.mentionSeq, rootSeq, meta: { memberDied: item.name, pid: proc.pid, startMs: proc.startMs },
                }).catch(() => undefined);
            };
            const ownKill = () => Boolean(stopReason || closing || input.signal?.aborted);
            const childWatch = setInterval(() => {
                const proc = child;
                if (containedTurn || !proc || deathRecorded || attemptSettled || ownKill() || (0, lock_ticket_1.pidAlive)(proc.pid))
                    return;
                // gone while the turn has not answered: a short grace for a turn that is just finishing, then it is dead
                setTimeout(() => {
                    if (attemptSettled || deathRecorded || ownKill() || child !== proc)
                        return;
                    void recordDeath(proc).then(() => stop('its process died'));
                }, 60);
            }, 25);
            childWatch.unref?.();
            try {
                for (let attempt = 0;; attempt++) {
                    let res;
                    let thrown;
                    const signal = controller.signal;
                    child = undefined;
                    attemptSettled = false;
                    // a hung driver is abandoned when its stop switch is pulled
                    const killed = new Promise((_, reject) => signal.addEventListener('abort', () => reject(new Error(stopReason || 'stopped')), { once: true }));
                    killed.catch(() => undefined);
                    let providerRun;
                    try {
                        if (generationIsStale())
                            throw new Error('room control generation changed before provider dispatch');
                        const containment = (0, contained_context_1.currentContainedExecution)();
                        const guarded = containment && this.kernelControl && reservedGeneration !== undefined ? { observations: containment.observations, get launched() { return containment.launched; }, set launched(value) { containment.launched = value; }, beforeSpawn: () => this.kernelControl.assertRoomLaunch(room.id, executionId, reservedGeneration, reservedApplications, holdEvidence, Boolean(input.final)) } : undefined;
                        providerPending = true;
                        const invoke = () => this.agentTurn({
                            room, member: { ...turnMember, sessionId }, prompt, firstTurn: !sessionId, systemInstruction,
                            signal, onOutput: input.onOutput,
                            onEvent: (ev) => turnProgress.providerEvent(ev),
                            registerSteer: (fn) => { injector = fn; },
                            onSpawn: (proc) => { child = proc; spawnedRef.proc = proc; lastSpawned = proc; this.kernelControl?.recordRoomExecutionProcess(executionId, proc.pid, proc.startMs, proc.identity); (0, stop_contract_1.warmWindowsProcessTable)(); },
                            token: turnToken,
                        });
                        providerRun = guarded ? (0, contained_context_1.withContainedExecution)(guarded, invoke) : invoke();
                        providerRun.then(() => { providerPending = false; }, () => { providerPending = false; });
                        res = await Promise.race([providerRun, killed]);
                    }
                    catch (err) {
                        thrown = err;
                        if (input.final && signal.aborted && providerRun)
                            await Promise.race([providerRun.then(() => undefined, () => undefined), new Promise(resolve => { const timer = setTimeout(resolve, 20000); timer.unref?.(); })]);
                    }
                    attemptSettled = true;
                    // the turn ended without an answer and its process is gone, not by our hand: the member died
                    const answered = res && (!res.status || res.status === 'ok') && Boolean(res.text && res.text.trim());
                    const spawned = child; // set by onSpawn during the call
                    if (spawned && !answered && res?.status !== 'needs_auth' && !ownKill() && !(0, lock_ticket_1.pidAlive)(spawned.pid))
                        await recordDeath(spawned);
                    if (res?.status === 'needs_auth')
                        turnProgress.waiting(`needs sign-in: ${res.error || 'the provider asked to authenticate'}`);
                    if (res?.sessionId)
                        sessionId = res.sessionId;
                    await checkSteers().catch(() => undefined);
                    if (stopReason)
                        failure = stopReason;
                    else if (thrown !== undefined)
                        failure = thrown instanceof Error ? thrown.message : String(thrown);
                    else if (res && res.status && res.status !== 'ok')
                        failure = res.error || res.status;
                    else if (!res || !res.text || !res.text.trim())
                        failure = res?.error || 'empty reply';
                    else
                        reply = res;
                    // Preserve the reply and report schema errors below. This generic turn path cannot prove tools were disabled.
                    break;
                }
            }
            finally {
                liveSet.delete(stopForClose);
                clearInterval(childWatch);
                clearInterval(watch);
                clearTimeout(minutesTimer);
                input.signal?.removeEventListener('abort', onOuterAbort);
                supervised?.stop();
                turnProgress.end();
            }
            // ---- commit: one short write under the room lock, on fresh state ----
            return await this.locked(room, () => {
                // a steer that arrived after the last check (or could not be used) waits for the member's next turn
                for (const m of this.messages.get(room.id) || []) {
                    if (m.kind === 'steer' && m.seq > startedAtSeq && (m.to || []).includes(item.name)) {
                        this.recordQueuedSteer(room, m.seq, item.name, rootSeq, 'it arrived as the turn ended; it reads it at the start of its next turn');
                    }
                }
                const fresh = memberNow();
                const lateSession = sessionId && sessionId !== turnMember.sessionId ? sessionId : undefined;
                if (input.signal?.aborted || room.closed || !fresh) {
                    // cancelled, closed or removed while the agent worked: its late answer is not accepted
                    if (lateSession)
                        this.endSession(room, fresh || turnMember, lateSession);
                    if (fresh) {
                        fresh.sessionId = room.closed ? undefined : fresh.sessionId;
                    }
                    const why = input.signal?.aborted ? 'the turn was cancelled' : room.closed ? 'the room was closed' : `@${item.name} was removed`;
                    const note = this.append(room, {
                        from: 'room', text: `@${item.name}'s late answer was discarded: ${why}.`, mentions: [], kind: 'system',
                        inReplyTo: item.mentionSeq, rootSeq, meta: { discarded: true },
                    });
                    return { kind: 'discarded', message: undefined, note, stoppedBy: (input.signal?.aborted ? 'cancelled' : 'closed') };
                }
                if (sessionId)
                    fresh.sessionId = sessionId;
                // A reply may end with a structured envelope (reply-schema.ts). Each field is checked; one that fails is
                // dropped and recorded as an error message. A reply with no envelope is read exactly as before.
                const read = reply
                    ? (0, reply_schema_1.readReply)(reply.text, {
                        members: room.members.map((m) => m.name),
                        agents: room.members.filter((m) => m.kind === 'agent').map((m) => m.name),
                        sender: item.name,
                        replySchema: room.replySchema,
                    })
                    : undefined;
                const recordDropped = (inReplyTo) => {
                    for (const issue of read?.issues || []) {
                        this.append(room, {
                            from: 'room', text: `Reply field "${issue.field}" from @${item.name} was dropped: ${shortReason(issue.reason)}`,
                            mentions: [], kind: 'error', inReplyTo, rootSeq, meta: { field: issue.field, reason: issue.reason, member: item.name },
                        });
                    }
                };
                if (reply && read && (read.pass || isPass(read.text))) {
                    // The member has nothing to add: no reply is posted, and it has seen everything shown to it. The pass itself
                    // is recorded, so a turn that ran never leaves the room without a trace (it starts no follow-up turn).
                    if (generationIsStale()) {
                        this.append(room, { from: 'room', text: `@${item.name} completed an older-generation turn while the room was being controlled.`, mentions: [], kind: 'system', inReplyTo: item.mentionSeq, rootSeq, meta: { staleGeneration: reservedGeneration } });
                        return { kind: 'discarded' };
                    }
                    recordDropped(item.mentionSeq);
                    // the read positions are worked out first and carried on the ledger message, so the ledger alone rebuilds them
                    fresh.seenSeq = Math.max(fresh.seenSeq, shownUpTo);
                    fresh.inboxSeq = Math.max(fresh.inboxSeq || 0, pack.inboxUpTo);
                    fresh.steerSeq = Math.max(fresh.steerSeq || 0, pack.steerUpTo);
                    this.append(room, {
                        from: 'room', text: `@${item.name} passed (nothing to add).`, mentions: [], kind: 'system',
                        inReplyTo: item.mentionSeq, rootSeq,
                        meta: { pass: true, member: item.name, contextReceipt: pack.receipt, cursor: cursorOf(fresh, fresh.seenSeq) },
                    });
                    this.saveRoom(room);
                    return { kind: 'pass' };
                }
                if (reply && read) {
                    const text = read.text.trim();
                    const meta = { contextReceipt: pack.receipt };
                    if (steerOutcomes.length)
                        meta.steers = steerOutcomes.map((s) => ({ seq: s.steer.seq, mode: s.mode }));
                    if (read.data)
                        meta.data = read.data;
                    // The member has read up to what its prompt showed, plus its own reply. A message from anyone else that
                    // landed while it worked was never shown to it, so its read position stops before that message.
                    const missedFirst = (this.messages.get(room.id) || []).some((m) => m.seq > shownUpTo && m.from !== item.name && m.kind !== 'inbox' && m.kind !== 'steer');
                    const holder = memberNow();
                    const nextCursor = {
                        ...cursorOf(holder, missedFirst ? Math.max(holder.seenSeq, shownUpTo) : undefined),
                        inboxSeq: Math.max(holder.inboxSeq || 0, pack.inboxUpTo),
                        steerSeq: Math.max(holder.steerSeq || 0, pack.steerUpTo),
                    };
                    meta.cursor = nextCursor;
                    // a reply whose data broke the room's schema (without replay) wakes nobody, whatever it addresses
                    const dataBroken = (read.issues || []).some((i) => i.field === 'data');
                    const replyMentions = dataBroken || input.final ? [] : read.to ?? this.resolveMentions(room, text, item.name);
                    // a turn the engine started for a blocking request answers that request with its reply; any other reply answers by
                    // addressing the waiting member, as before
                    const answered = this.requestStartedFor(room, item) ?? this.answerTarget(room, item.name, replyMentions);
                    if (answered)
                        meta.answers = answered;
                    const stale = generationIsStale();
                    if (stale || input.final) {
                        delete meta.cursor;
                        delete meta.answers;
                        if (stale)
                            meta.staleGeneration = reservedGeneration;
                    }
                    const msg = this.append(room, {
                        from: item.name, text, mentions: stale ? [] : replyMentions, kind: 'reply',
                        inReplyTo: item.mentionSeq, rootSeq, durationMs: Date.now() - started,
                        meta,
                    });
                    if (stale)
                        return { kind: 'discarded', message: msg };
                    if (input.final)
                        return { kind: 'reply', message: msg };
                    recordDropped(msg.seq);
                    const after = memberNow();
                    // The member has read up to what its prompt showed, plus its own reply. A message from anyone else that
                    // landed while it worked was never shown to it, so its read position stops before that message.
                    const missed = (this.messages.get(room.id) || []).some((m) => m.seq > shownUpTo && m.seq < msg.seq && m.from !== item.name && m.kind !== 'inbox' && m.kind !== 'steer');
                    after.seenSeq = missed ? Math.max(after.seenSeq, shownUpTo) : msg.seq;
                    after.inboxSeq = Math.max(after.inboxSeq || 0, pack.inboxUpTo);
                    after.steerSeq = Math.max(after.steerSeq || 0, pack.steerUpTo);
                    this.saveRoom(room);
                    return { kind: 'reply', message: msg };
                }
                // A failed turn leaves the member's read position where it was: its next turn shows the same work again.
                fresh.usage = { turns: fresh.usage?.turns ?? 0, tries: (fresh.usage?.tries ?? 0) + 1 };
                const stoppedHard = Boolean(stopReason);
                const err = this.append(room, {
                    from: 'room',
                    text: stoppedHard
                        ? `@${item.name} was stopped: ${shortReason(stopReason)}`
                        : `@${item.name} did not answer: ${shortReason(failure || 'unknown reason')}`,
                    mentions: [], kind: stoppedHard ? 'system' : 'error', inReplyTo: item.mentionSeq, rootSeq, durationMs: Date.now() - started,
                    meta: { member: item.name, contextReceipt: pack.receipt, cursor: cursorOf(fresh, fresh.seenSeq) },
                });
                return { kind: 'error', message: err };
            });
        }
        finally {
            closeTurnRecord();
            // Promise cancellation is not evidence that a provider or its process exited. Keep uncertain reservations durable.
            const controlled = this.kernelControl?.roomControl(room.id).state;
            const requiresReconciliation = Boolean(input.signal?.aborted || this.kernelControl?.roomApplicationStopped(room.id) || controlled === 'interrupting' || controlled === 'interrupted' || controlled === 'stopping');
            if (reservedGeneration !== undefined && !requiresReconciliation && !providerPending && (!lastSpawned || !(0, lock_ticket_1.pidAlive)(lastSpawned.pid)))
                this.kernelControl?.releaseRoomExecution(executionId);
            release();
        }
    }
    // ---- direct messages ----
    directTarget(room, to) {
        const name = String(to || '').replace(/^@/, '').toLowerCase();
        const member = room.members.find((m) => m.name === name);
        if (!member)
            throw new Error(`No member "${to}" in room "${room.name}"`);
        return member;
    }
    /** The outcome already recorded for a steer, if any. */
    steerOutcome(room, steerSeq) {
        return (this.messages.get(room.id) || []).find((m) => m.kind === 'system' && m.meta?.steerSeq === steerSeq);
    }
    /** Records that a steer waits for the member's next turn, unless an outcome is already on record. Under the room lock. */
    recordQueuedSteer(room, steerSeq, member, rootSeq, why) {
        const existing = this.steerOutcome(room, steerSeq);
        if (existing)
            return existing;
        return this.append(room, {
            from: 'room', text: `Steer #${steerSeq}: @${member} ${why}.`, mentions: [], kind: 'system',
            inReplyTo: steerSeq, rootSeq, meta: { steer: 'queued', steerSeq, member },
        });
    }
    /**
     * Puts a message in a member's inbox without starting a turn; it is read at the start of the member's next turn.
     * With awaitsReply the sender also has a blocking request outstanding until the recipient answers, the request is
     * withdrawn or it expires; the recipient is then a member or a principal of the room (see agent-state.ts).
     */
    async send(roomId, input) {
        const room = this.require(roomId);
        const from = String(input.from || '').trim();
        if (!from)
            throw new Error('send needs a "from" label');
        if (room.opstead && from.toLowerCase() === 'nik')
            throw coded('unauthorized', 'Owner direct messages require signed room.post provenance');
        if (input.awaitsReply !== undefined && typeof input.awaitsReply !== 'boolean')
            throw coded('invalid_input', 'awaitsReply must be true or false');
        const awaits = input.awaitsReply === true;
        if (input.answers !== undefined && (typeof input.answers !== 'string' || !input.answers))
            throw coded('invalid_input', 'answers must name a request');
        if (awaits && input.answers !== undefined)
            throw coded('invalid_input', 'A message cannot both answer a request and open one.');
        if (awaits) {
            // a blocking request carries nonempty text; it keeps the room's ordinary message limits, and only the note taken from it is cut
            const text = typeof input.text === 'string' ? input.text : '';
            if (!text.trim())
                throw coded('invalid_input', 'A blocking request needs request text: awaitsReply with empty text is refused.');
        }
        if (!input.text || !String(input.text).trim())
            throw new Error('send needs text');
        const sent = await this.locked(room, () => {
            if (room.closed)
                throw new Error(`Room "${room.name}" is closed`);
            this.assertSender(room, from, 'send');
            // a write that names a membership is refused unless that membership is the current admission of the handle
            for (const [handle, id] of [[from, input.fromMembershipId], [String(input.to || '').replace(/^@/, ''), input.toMembershipId]]) {
                if (id === undefined)
                    continue;
                const now = room.members.find((m) => m.name === handle.toLowerCase());
                if (!now || now.membershipId !== id)
                    throw coded('stale_membership', `Membership ${String(id).slice(0, 64)} is not the current admission of @${handle.toLowerCase()} in room "${room.name}".`);
            }
            if (!awaits) {
                const member = this.directTarget(room, input.to);
                const answers = this.answerTarget(room, from, [member.name], input.answers);
                return this.append(room, { from, text: input.text, mentions: [], to: [member.name], kind: 'inbox', ...(answers ? { meta: { answers } } : {}) });
            }
            if (!room.members.some((m) => m.name === from.toLowerCase())) {
                throw coded('invalid_input', `Only a member can send a blocking request; "${from}" is not a member of room "${room.name}".`);
            }
            const name = String(input.to || '').replace(/^@/, '').toLowerCase();
            const isMember = room.members.some((m) => m.name === name);
            // narrowest reading: a blocking request goes to a member of the room or one of its principals
            if (!isMember && !this.principalsOf(room).includes(name))
                throw new Error(`No member or principal "${input.to}" in room "${room.name}"`);
            if (name === from.toLowerCase())
                throw coded('invalid_input', 'A member cannot wait on itself.');
            return this.append(room, {
                from, text: input.text, mentions: [], to: [name], kind: 'inbox',
                meta: {
                    awaitsReply: true, waitKind: isMember ? 'membership' : 'principal',
                    ...(this.agentRequestTtlMs ? { expiresAt: new Date(this.agentNow() + this.agentRequestTtlMs).toISOString() } : {}),
                },
            });
        }, input.signal);
        // a request opened, or an answer written: the transition it causes is recorded now
        this.settleAgentStates(room.id);
        if (awaits) {
            this.routeRequest(room, sent); // delivered, not parked: a turn for the recipient, or a close the waiter is told about
            this.coordinateAgents(room.id);
        }
        return sent;
    }
    // ---- agent state: the records the engine keeps about who is waiting on what ----
    //
    // Everything below belongs to a membership (one admission of a member to the room), not to the handle: a handle
    // removed and admitted again is a new membership with its own state, turns, requests and events.
    agentStore(room) {
        let store = this.agentStores.get(room.id);
        if (!store)
            this.agentStores.set(room.id, (store = new agent_state_1.AgentStateStore(this.roomDir(room.id))));
        return store;
    }
    /** Every membership the room has had: the current members, and each one that was removed (the ledger records each leaving). */
    memberships(room, ledger) {
        const lefts = new Map();
        for (const m of ledger) {
            if (typeof m.meta?.left === 'string')
                (lefts.get(m.meta.left) || lefts.set(m.meta.left, []).get(m.meta.left)).push(m);
        }
        const out = [];
        for (const [handle, list] of lefts) {
            list.forEach((m, i) => {
                // a membership removed before identities were issued has no id on record: it gets a label that is never issued again
                const id = typeof m.meta?.membershipId === 'string' ? m.meta.membershipId : `legacy-${handle}-${i + 1}`;
                out.push({
                    id, handle, generation: i + 1, current: false, startAt: i === 0 ? room.createdAt : list[i - 1].timestamp,
                    revoked: { seq: m.seq, at: m.timestamp, recordId: m.id },
                });
            });
        }
        for (const m of room.members) {
            const generation = m.generation ?? (lefts.get(m.name)?.length ?? 0) + 1;
            out.push({ id: m.membershipId || `legacy-${m.name}-${generation}`, handle: m.name, generation, current: true, startAt: m.joinedAt, kind: m.kind });
        }
        return out;
    }
    /** The membership a handle stood for at a ledger position. */
    membershipAt(all, handle, seq) {
        const mine = all.filter((x) => x.handle === handle);
        return mine.find((x) => !x.revoked || x.revoked.seq > seq) && mine.filter((x) => !x.revoked || x.revoked.seq > seq).sort((a, b) => a.generation - b.generation)[0];
    }
    /** A membership by id, or by handle (the current one, else the latest one that was removed). */
    resolveMembership(all, key) {
        const k = String(key || '').replace(/^@/, '');
        const byId = all.find((x) => x.id === k);
        if (byId)
            return byId;
        const mine = all.filter((x) => x.handle === k.toLowerCase()).sort((a, b) => b.generation - a.generation);
        return mine.find((x) => x.current) || mine[0];
    }
    /**
     * The request a message answers, decided when the engine admits the message (and recorded on it as meta.answers).
     * `explicit` names one: it must be open and addressed to the author, or the message is refused (invalid_input). With none
     * named, a message from the party waited on that addresses the waiting member answers the single oldest open request
     * between the two. One message answers one request.
     */
    answerTarget(room, author, addressed, explicit) {
        const ledger = this.messages.get(room.id) || [];
        const all = this.memberships(room, ledger);
        const me = author.toLowerCase();
        const mine = all.find((x) => x.handle === me && x.current);
        const linked = new Set();
        for (const m of ledger)
            if (typeof m.meta?.answers === 'string')
                linked.add(m.meta.answers);
        const recorded = this.agentStore(room).requests();
        const withdrawn = recorded.withdrawn;
        const now = this.agentNow();
        // requests waiting on this author, oldest first, that are still open
        const open = ledger.filter((m) => {
            if (m.meta?.awaitsReply !== true || m.to?.[0] !== me || linked.has(m.id) || withdrawn.has(m.id) || recorded.closes.has(m.id))
                return false;
            if (typeof m.meta.expiresAt === 'string' && Date.parse(m.meta.expiresAt) <= now)
                return false;
            const sender = this.membershipAt(all, m.from, m.seq);
            if (!sender || !sender.current || sender.revoked)
                return false; // its sender was removed: it closed then
            if (m.meta.waitKind === 'principal')
                return !mine; // a principal answers as itself, never as a member
            return Boolean(mine) && this.membershipAt(all, me, m.seq)?.id === mine.id;
        });
        if (explicit !== undefined) {
            if (!open.some((m) => m.id === explicit)) {
                throw coded('invalid_input', `answers: "${String(explicit).slice(0, 64)}" is not an open request waiting on @${me} in room "${room.name}".`);
            }
            return explicit;
        }
        return open.find((m) => addressed.includes(m.from))?.id;
    }
    /** The blocking request a turn was started for: the message that addressed the member is that request, and it is still open. */
    requestStartedFor(room, item) {
        if (item.reason === 'return')
            return undefined;
        const started = (this.messages.get(room.id) || []).find((m) => m.seq === item.mentionSeq);
        if (!started || started.kind !== 'inbox' || started.meta?.awaitsReply !== true || started.to?.[0] !== item.name)
            return undefined;
        try {
            return this.answerTarget(room, item.name, [], started.id);
        }
        catch {
            return undefined; // it is no longer open (answered, withdrawn, closed): nothing to answer
        }
    }
    newMembershipId() {
        return `mem-${crypto.randomUUID()}`;
    }
    /** How many times a handle has left this room: its next admission is generation one more. */
    generationFor(room, handle) {
        return (this.messages.get(room.id) || []).filter((m) => m.meta?.left === handle).length + 1;
    }
    /**
     * Gives every member that has no identity an id and a generation, once and durably (the room file is replaced whole, so
     * a stop in the middle leaves it as it was). Members that already have one keep it; running it again changes nothing.
     */
    ensureMembershipIds(room) {
        if (room.members.every((m) => m.membershipId && m.generation))
            return;
        try {
            this.withRoom(room, () => {
                let changed = false;
                for (const m of room.members) {
                    if (!m.membershipId) {
                        m.membershipId = this.newMembershipId();
                        changed = true;
                    }
                    if (!m.generation) {
                        m.generation = this.generationFor(room, m.name);
                        changed = true;
                    }
                }
                if (changed)
                    this.saveRoom(room);
            }, 'identity');
        }
        catch {
            // the room is busy or the write failed: nothing was changed on disk, and the next load tries again
        }
    }
    migrateMembershipIds() {
        for (const room of this.rooms.values())
            this.ensureMembershipIds(room);
    }
    /** A provider's input or permission prompt (the progress kind `waiting`) is a blocking request from the member. */
    recordHostPrompt(room, ev) {
        const key = `${room.id}:${ev.member}`;
        try {
            if (ev.kind === 'waiting') {
                // the prompt belongs to the membership whose turn is running; with no turn of ours, to the current one
                const id = this.activeTurns.get(key) || room.members.find((m) => m.name === ev.member)?.membershipId;
                if (!id)
                    return;
                this.recordAgentPrompt(room.id, { membershipId: id, text: ev.text, at: ev.at, progressSeq: ev.seq });
                this.openPrompts.add(key);
            }
            else if (ev.kind === 'member_died') {
                this.coordinateAgents(room.id); // a death found: the turn it ended is relaunched (or its waiters told) now
            }
            else if ((ev.kind === 'doing' || ev.kind === 'found') && this.openPrompts.delete(key)) {
                // the member went on after its prompt: the transition back is recorded now
                this.settleAgentStates(room.id);
            }
        }
        catch { /* progress is best effort: it never breaks a turn */ }
    }
    /** Records a provider prompt for a membership. A membership that has been removed cannot write one: stale_membership. */
    recordAgentPrompt(roomId, input) {
        const room = this.require(roomId);
        this.refresh(room.id);
        const ms = this.memberships(room, this.messages.get(room.id) || []).find((x) => x.id === input.membershipId);
        if (!ms || !ms.current)
            throw coded('stale_membership', `Membership ${String(input.membershipId).slice(0, 64)} is not a current member of room "${room.name}".`);
        this.agentStore(room).addHostPrompt({
            membershipId: ms.id, from: ms.handle, text: input.text, at: input.at || new Date(this.agentNow()).toISOString(), progressSeq: input.progressSeq ?? 0,
        });
        this.settleAgentStates(room.id);
    }
    /**
     * Ends a turn the room recorded. A turn that already ended (the removal of its member ended it) or that belongs to a
     * membership that is no longer current is refused: false, and nothing is written.
     */
    endAgentTurn(roomId, turnId, how = 'ended') {
        const room = this.require(roomId);
        const store = this.agentStore(room);
        const written = this.withScope(room, AGENT_STATE_SCOPE, () => {
            const turn = store.turns().find((t) => t.id === turnId);
            if (!turn || turn.end)
                return false;
            this.refresh(room.id);
            const all = this.memberships(room, this.messages.get(room.id) || []);
            const ms = all.find((x) => (turn.membershipId ? x.id === turn.membershipId : x.handle === turn.member && x.generation === 1));
            if (!ms || !ms.current)
                return false;
            store.addTurnEnd(turnId, how, new Date(this.agentNow()).toISOString());
            return true;
        });
        if (written)
            this.settleAgentStates(room.id);
        return written;
    }
    /**
     * Withdraws a blocking request: its sender no longer waits on it. The request is a blocking message or a recorded
     * provider prompt. `by` (when given) must be the sender or a principal of the room; withdrawing twice changes nothing.
     */
    withdrawRequest(roomId, requestId, by) {
        const room = this.require(roomId);
        this.refresh(room.id);
        const store = this.agentStore(room);
        const message = (this.messages.get(room.id) || []).find((m) => m.id === requestId && m.meta?.awaitsReply === true);
        const prompt = message ? undefined : store.requests().requests.find((r) => r.id === requestId);
        const sender = message?.from ?? prompt?.from;
        if (!sender)
            throw coded('invalid_input', `No blocking request "${String(requestId).slice(0, 64)}" in room "${room.name}".`);
        if (by !== undefined) {
            const who = String(by).toLowerCase();
            if (who !== sender.toLowerCase() && !this.principalsOf(room).includes(who)) {
                throw coded('forbidden', `@${who} may not withdraw @${sender}'s request: only its sender or a principal of the room can.`);
            }
        }
        if (!store.requests().withdrawn.has(requestId))
            store.withdraw(requestId, new Date(this.agentNow()).toISOString(), by);
        this.coordinateAgents(room.id);
        return { roomId: room.id, requestId, withdrawn: true, sender };
    }
    /**
     * The facts the derivation reads for one membership, gathered from the engine's own records: the host's job list, the
     * ledger (blocking requests and the answers to them), the prompt records and the runtime adapter's progress record.
     */
    agentFacts(room, ms, all, src, sink) {
        const name = ms.handle;
        const startMs = Date.parse(ms.startAt) || 0;
        const endMs = ms.revoked ? Date.parse(ms.revoked.at) : Infinity;
        // a job targets a membership when it is a room_turn job naming that room and handle, or a room_post job whose text addresses
        // it, and it was admitted while that membership stood
        const targets = (j) => {
            const at = Date.parse(j.createdAt);
            if (at < startMs || at >= endMs)
                return false;
            const p = j.payload;
            if (!p || typeof p !== 'object' || p.roomId !== room.id)
                return false;
            if (j.kind === 'room_turn')
                return p.member === name;
            if (j.kind === 'room_post' && typeof p.text === 'string' && typeof p.from === 'string') {
                try {
                    return this.resolveMentions(room, p.text, p.from).includes(name);
                }
                catch {
                    return false;
                }
            }
            return false;
        };
        const ownedBy = (rec, handleOf) => rec.membershipId ? rec.membershipId === ms.id : (handleOf === 'member' ? rec.member : rec.from) === name && ms.generation === 1;
        const myTurns = src.turns.filter((t) => ownedBy(t, 'member'));
        const mine = ms.revoked ? [] : src.jobs.filter(targets); // a removed membership is owed nothing
        const jobs = mine.map((j) => {
            const fact = {
                id: j.id, operationId: j.idempotencyKey, requestedBy: typeof j.payload.from === 'string' ? String(j.payload.from) : undefined,
                state: j.state, admittedAt: j.createdAt, finishedAt: j.finishedAt, lastOutputAt: j.lastOutputAt,
            };
            // every turn of this member inside the job has ended: its part of the job is over, whatever the job still does for others
            const inside = myTurns.filter((t) => t.jobId === j.id);
            if (inside.length && inside.every((t) => t.end)) {
                const last = inside.map((t) => t.end).sort((a, b) => Date.parse(a.at) - Date.parse(b.at)).pop();
                fact.state = last.how === 'interrupted' ? 'interrupted' : 'done';
                fact.finishedAt = last.at;
            }
            return fact;
        });
        // turns the room recorded itself that no listed job accounts for (a post that ran in the posting process)
        const listed = new Set(mine.map((j) => j.id));
        for (const t of myTurns) {
            if (t.jobId && listed.has(t.jobId))
                continue;
            jobs.push({ id: t.id, turn: true, requestedBy: t.from, state: t.end ? (t.end.how === 'interrupted' ? 'interrupted' : 'done') : 'running', admittedAt: t.at, finishedAt: t.end?.at });
        }
        // progress.json is keyed by handle: only what happened while this membership stood is its own
        const raw = ms.current ? src.progress.members[name] : undefined;
        const after = (iso) => iso !== undefined && Date.parse(iso) >= startMs;
        const p = raw && after(raw.startedAt) ? raw : undefined;
        const requests = [];
        for (const m of src.ledger) {
            if (m.from !== name || m.meta?.awaitsReply !== true || !m.to?.length)
                continue;
            if (this.membershipAt(all, name, m.seq)?.id !== ms.id)
                continue;
            const to = m.to[0];
            const toMs = m.meta.waitKind === 'principal' ? undefined : this.membershipAt(all, to, m.seq);
            const fact = {
                id: m.id, kind: m.meta.waitKind === 'principal' ? 'principal' : 'membership', to, ...(toMs ? { toMembershipId: toMs.id } : {}), text: m.text, at: m.timestamp,
                expiresAt: typeof m.meta.expiresAt === 'string' ? m.meta.expiresAt : undefined,
            };
            // what ends it, earliest first: the answering message (the link the engine recorded on it when it admitted it), a
            // withdrawal, or either membership being removed
            const ends = [];
            const answer = src.answers.get(m.id);
            if (answer)
                ends.push({ how: 'answered', at: answer.timestamp, recordId: answer.id });
            const out = src.withdrawn.get(m.id);
            if (out)
                ends.push({ how: 'withdrawn', at: out.at });
            const shut = src.closes.get(m.id);
            if (shut)
                ends.push({ how: 'closed', at: shut.at, recordId: shut.id, cause: shut.cause, ...(shut.effectsUnknown ? { effectsUnknown: true } : {}) });
            if (ms.revoked)
                ends.push({ how: 'revoked', at: ms.revoked.at, recordId: ms.revoked.recordId, cause: 'membership_revoked' });
            if (toMs?.revoked)
                ends.push({ how: 'revoked', at: toMs.revoked.at, recordId: toMs.revoked.recordId, cause: 'recipient_revoked' });
            ends.sort((x, y) => Date.parse(x.at) - Date.parse(y.at));
            if (ends.length)
                fact.closed = ends[0];
            requests.push(fact);
            sink?.push({ ms, fact, sender: name });
        }
        for (const h of src.prompts) {
            if (!ownedBy(h, 'from'))
                continue;
            const fact = { id: h.id, kind: 'host_prompt', text: h.text, at: h.at };
            const turnLive = Boolean(p?.running) && !p?.died && Date.parse(p?.startedAt || '') <= Date.parse(h.at);
            const out = src.withdrawn.get(h.id);
            if (out)
                fact.closed = { how: 'withdrawn', at: out.at };
            else if (ms.revoked)
                fact.closed = { how: 'revoked', at: ms.revoked.at, recordId: ms.revoked.recordId, cause: 'membership_revoked' };
            // the turn went on (a later line of its own) or ended: the prompt is over
            else if (p?.lastNote && p.lastNote.seq > h.progressSeq)
                fact.closed = { how: 'continued', at: p.lastNote.at, recordId: `progress:${p.lastNote.seq}` };
            else if (!turnLive)
                fact.closed = { how: 'turn_ended', at: p?.endedAt || p?.died?.at || h.at };
            requests.push(fact);
        }
        let previous;
        for (const e of src.events) {
            if (e.type !== 'agent.state_changed')
                continue;
            // an event written before memberships were issued names the handle: it belongs to the first admission
            const mine = e.member !== undefined ? e.membershipId === ms.id : e.membershipId === name && ms.generation === 1;
            if (mine)
                previous = { state: e.current, since: e.at, stateRevision: e.stateRevision };
        }
        return {
            member: name, membershipId: ms.id, generation: ms.generation, present: ms.current, joinedAt: ms.startAt, jobs, requests, previous,
            ...(ms.revoked ? { revoked: { at: ms.revoked.at, recordId: ms.revoked.recordId } } : {}),
            progress: p ? {
                running: Boolean(p.running), startedAt: p.startedAt, died: Boolean(p.died) && after(p.died?.at),
                lastNote: p.lastNote && after(p.lastNote.at) ? { seq: p.lastNote.seq, at: p.lastNote.at, text: p.lastNote.text } : undefined,
                lastEventAt: p.lastOwn && after(p.lastOwn.at) ? p.lastOwn.at : undefined,
            } : undefined,
        };
    }
    /**
     * Works out every membership's agent state from the records and, for each one whose state differs from its newest
     * transition on record, appends one agent.state_changed event. The records are the whole input: the state is the
     * same from any door and after a restart. One writer at a time per room, across processes. `also` names memberships
     * that were removed but are asked about.
     */
    syncAgentStates(room, also = [], dispatch = false) {
        this.ensureMembershipIds(room);
        this.refresh(room.id);
        const store = this.agentStore(room);
        return this.withScope(room, AGENT_STATE_SCOPE, () => {
            const nowMs = this.agentNow();
            const events = store.events();
            const ledger = this.messages.get(room.id) || [];
            const all = this.memberships(room, ledger);
            const owner = (t) => all.find((x) => (t.membershipId ? x.id === t.membershipId : x.handle === t.member && x.generation === 1));
            // a turn of a membership that was removed ends as interrupted; one whose process is gone (a crash, a restart) does too:
            // each through a record, so nothing stays working
            const host = os.hostname();
            const turns = store.turns();
            const progressNow = (0, room_progress_1.readProgressState)(this.roomDir(room.id));
            for (const t of turns) {
                if (t.end)
                    continue;
                const ms = owner(t);
                const died = ms?.current ? progressNow.members[ms.handle]?.died : undefined;
                if (ms?.revoked) {
                    t.end = { how: 'interrupted', at: ms.revoked.at, cause: 'membership_revoked' };
                    store.addTurnEnd(t.id, 'interrupted', t.end.at, 'membership_revoked');
                }
                else if (died && Date.parse(t.at) <= Date.parse(died.at)) {
                    // the adapter's record says the process running the member died after this turn began
                    const effects = this.effectsUnknown(room, ms, t);
                    t.end = { how: 'interrupted', at: died.at, cause: 'process_died', ...(effects ? { effects } : {}) };
                    store.addTurnEnd(t.id, 'interrupted', died.at, 'process_died', effects);
                }
                else if (t.host === host && !(0, member_liveness_1.pidExists)(t.pid)) {
                    const effects = this.effectsUnknown(room, ms, t);
                    t.end = { how: 'interrupted', at: new Date(nowMs).toISOString(), cause: 'process_gone', ...(effects ? { effects } : {}) };
                    store.addTurnEnd(t.id, 'interrupted', t.end.at, 'process_gone', effects);
                }
                else if (t.host === host && t.startMs !== undefined) {
                    this.verifyTurnProcess(room, t); // the number is alive: whether it is the same process is checked beside this read
                }
            }
            const answers = new Map();
            for (const m of ledger)
                if (typeof m.meta?.answers === 'string' && !answers.has(m.meta.answers))
                    answers.set(m.meta.answers, m);
            const jobsNow = this.agentJobs ? this.agentJobs() : [];
            const gather = () => {
                const rec = store.requests();
                return { ledger, jobs: jobsNow, prompts: rec.requests, withdrawn: rec.withdrawn, progress: progressNow, events, turns, answers, closes: rec.closes };
            };
            // what the engine does about the records it just read: start again a turn that was cut off, and deliver what was queued
            // Only the coordinator does this (never a read): a read records what the records already show and starts nothing.
            if (dispatch && this.startTurnHost) {
                this.relaunchInterruptedTurns(room, store, turns, all, nowMs, () => gather(), jobsNow);
                this.runFollowUps(room, store, all, nowMs, () => gather());
                this.closeUnansweredDeliveries(room, store, turns, jobsNow, all, nowMs);
            }
            const src = gather();
            const sink = [];
            // every current membership, and each removed one that has a transition on record or is asked about
            const wanted = new Set(also);
            for (const e of events) {
                if (e.type !== 'agent.state_changed')
                    continue;
                const ms = e.member !== undefined ? all.find((x) => x.id === e.membershipId) : all.find((x) => x.handle === e.membershipId && x.generation === 1);
                if (ms)
                    wanted.add(ms.id);
            }
            const subjects = all.filter((x) => x.current || wanted.has(x.id)).sort((a, b) => (a.handle === b.handle ? a.generation - b.generation : a.handle < b.handle ? -1 : 1));
            const handleOf = new Map(subjects.map((x) => [x.id, x.handle]));
            const views = new Map();
            // one edge per pair of memberships: the oldest open request (the open list is oldest first)
            const edgeMap = new Map();
            for (const ms of subjects) {
                const result = (0, agent_state_1.deriveAgentState)(this.agentFacts(room, ms, all, src, sink), nowMs, this.agentCfg);
                for (const r of result.open) {
                    if (r.kind === 'membership' && r.toMembershipId && handleOf.has(r.toMembershipId) && !edgeMap.has(`${ms.id}\u0000${r.toMembershipId}`)) {
                        edgeMap.set(`${ms.id}\u0000${r.toMembershipId}`, { from: ms.id, to: r.toMembershipId, request: r.id, order: `${ms.handle}\u0000${handleOf.get(r.toMembershipId)}` });
                    }
                }
                if (result.changed) {
                    const event = store.appendEvent({
                        at: result.causeAt ?? new Date(nowMs).toISOString(), roomId: room.id, type: 'agent.state_changed', membershipId: ms.id, member: ms.handle, generation: ms.generation,
                        previous: result.previousState, current: result.state, reason: result.reason, stateRevision: result.stateRevision, causeId: result.causeId,
                        ...(result.cause ? { cause: result.cause } : {}),
                    }, events);
                    events.push(event);
                    this.emitAgentEvent(room, event);
                }
                views.set(ms.id, {
                    roomId: room.id, membershipId: ms.id, member: ms.handle, generation: ms.generation, state: result.state, since: result.since, stateRevision: result.stateRevision,
                    reason: result.reason, ...(result.note ? { note: result.note } : {}), health: result.health,
                });
            }
            // A request the engine closed for a cause that leaves the waiter without an answer: one recovery message, from the catalog
            if (dispatch && this.startTurnHost)
                this.issueRecoveries(room, store, sink, all, nowMs, () => gather());
            // Members waiting on each other in a loop: one warning to the room principals per distinct set of memberships, until the
            // loop is broken. The check is bounded (edges, search steps, warnings per settle); when a cap is hit one event says so.
            const lim = this.cycleLimits;
            const prev = store.cycles();
            let cut;
            let edges = [...edgeMap.values()].sort((x, y) => (x.order < y.order ? -1 : x.order > y.order ? 1 : 0)).map(({ from, to, request }) => ({ from, to, request })); // the same order whatever the ids are
            if (edges.length > lim.maxEdges) {
                edges = edges.slice(0, lim.maxEdges);
                cut = 'edges';
            }
            const found = (0, agent_state_1.searchWaitCycles)(edges, lim.maxSearchSteps);
            if (found.cut && !cut)
                cut = found.cut;
            const active = new Set();
            const warnedNow = new Set(prev.active);
            let written = 0;
            for (const cycle of found.cycles) {
                const key = cycle.members.join('|');
                if (warnedNow.has(key)) {
                    active.add(key);
                    continue;
                }
                if (written >= lim.maxWarnings) {
                    cut = cut || 'warnings';
                    continue; // left for the next settle, which warns about it then
                }
                active.add(key);
                const ordered = cycle.members.map((id) => ({ id, handle: handleOf.get(id) })).sort((x, y) => (x.handle < y.handle ? -1 : 1));
                const event = store.appendEvent({
                    at: new Date(nowMs).toISOString(), roomId: room.id, type: 'wait_cycle', members: ordered.map((x) => x.handle), membershipIds: ordered.map((x) => x.id), requests: cycle.requests,
                    principals: [...this.principalsOf(room)],
                }, events);
                events.push(event);
                warnedNow.add(key);
                written++;
                this.emitAgentEvent(room, event);
            }
            if (cut && prev.cut !== cut) {
                const value = cut === 'edges' ? lim.maxEdges : cut === 'search_steps' ? lim.maxSearchSteps : lim.maxWarnings;
                const event = store.appendEvent({ at: new Date(nowMs).toISOString(), roomId: room.id, type: 'wait_cycle_check_cut_short', limit: cut, limitValue: value, principals: [...this.principalsOf(room)] }, events);
                events.push(event);
                this.emitAgentEvent(room, event);
            }
            // loops that were found stay warned; loops no longer found are broken (kept while the check is cut short, since it cannot tell)
            const keep = cut ? [...new Set([...prev.active, ...active])] : [...active];
            const next = { active: keep.sort(), cut };
            if (JSON.stringify(next) !== JSON.stringify({ active: [...prev.active].sort(), cut: prev.cut }))
                store.saveCycles(next);
            return views;
        });
    }
    // ---- delivery, relaunch and recovery: the one authority that starts a turn is the host's starter, called only from here ----
    turnBudgetSpent(room, member) {
        const caps = this.capsOf(room, member);
        return (member.usage?.turns ?? 0) >= caps.turns || (member.usage?.tries ?? 0) >= caps.tries;
    }
    hasOwedWork(room, ms, all, src) {
        return this.agentFacts(room, ms, all, src).jobs.some(agent_state_1.jobIsOwed);
    }
    /**
     * Gives an agent member a turn for a message that needs one. With no running or queued turn, one is started now;
     * mid-turn, one follow-up is queued (it runs when the turn ends, if the message still needs it). A member whose budget
     * is spent, in a closed room, or that the host cannot start, is unavailable.
     */
    routeTurn(room, ms, all, src, store, nowIso, msg, reason, key) {
        const member = room.members.find((m) => m.membershipId === ms.id && m.kind === 'agent');
        if (!member || !this.startTurnHost)
            return 'unavailable';
        if (room.closed || this.turnBudgetSpent(room, member) || (this.kernelControl && (this.kernelControl.roomControl(room.id).state !== 'running' || this.kernelControl.roomApplicationStopped(room.id))))
            return 'unavailable';
        if (reason !== 'followup' && reason !== 'relaunch') {
            const owed = this.agentFacts(room, ms, all, src).jobs.filter(agent_state_1.jobIsOwed);
            // a turn already admitted but not yet started reads the inbox when it starts: it will carry this message
            const pending = owed.find((j) => j.state === 'queued');
            if (pending) {
                store.addDelivery(msg.id, 'started', nowIso, pending.id);
                return 'started';
            }
            // mid-turn: one follow-up waits for the end of the turn
            if (owed.length) {
                store.addDelivery(msg.id, 'queued', nowIso);
                return 'queued';
            }
        }
        let job;
        try {
            (0, effects_1.effectStarted)();
            job = this.startTurnHost(room, { member: ms.handle, seq: msg.seq, from: msg.from, reason, label: `room ${room.name} @${ms.handle} (${reason})`, ...(key ? { key } : {}) });
        }
        catch {
            job = undefined;
        }
        if (!job)
            return 'unavailable';
        (0, effects_1.referenceJob)(job.id);
        store.addDelivery(msg.id, 'started', nowIso, job.id);
        this.startedInSettle = true;
        this.lastStartedJob = job.id;
        this.coordReport?.started.push({ member: ms.handle, seq: msg.seq, reason, jobId: job.id });
        return 'started';
    }
    /** The blocking requests still open that wait on a membership (oldest first). */
    openRequestsTo(room, ms, all, ledger, rec, nowMs) {
        const linked = new Set();
        for (const m of ledger)
            if (typeof m.meta?.answers === 'string')
                linked.add(m.meta.answers);
        return ledger.filter((m) => {
            if (m.meta?.awaitsReply !== true || m.to?.[0] !== ms.handle || m.meta.waitKind === 'principal')
                return false;
            if (linked.has(m.id) || rec.withdrawn.has(m.id) || rec.closes.has(m.id))
                return false;
            if (typeof m.meta.expiresAt === 'string' && Date.parse(m.meta.expiresAt) <= nowMs)
                return false;
            if (this.membershipAt(all, ms.handle, m.seq)?.id !== ms.id)
                return false;
            const sender = this.membershipAt(all, m.from, m.seq);
            return Boolean(sender && sender.current && !sender.revoked);
        });
    }
    /** Closes a request for a cause of the engine's own, and says so in the coordinator report. */
    engineClose(store, requestId, cause, nowIso, detail = {}) {
        store.addEngineClose(requestId, cause, nowIso, detail);
        this.coordReport?.closed.push({ requestId, cause });
    }
    /** Whether an interrupted turn may be started again: the member runs without tools, or the host says it is safe to repeat. */
    replayEligible(room, member, turn) {
        if (!member)
            return false;
        if (member.toolless !== false)
            return true;
        try {
            return this.replaySafe ? this.replaySafe(room, member, turn) === true : false;
        }
        catch {
            return false;
        }
    }
    /** What an interrupted turn's end record says about its effects: unknown, unless it ran without tools or the host vouched for it. */
    effectsUnknown(room, ms, turn) {
        if (!ms || !ms.current)
            return undefined;
        const member = room.members.find((m) => m.membershipId === ms.id);
        return member && !this.replayEligible(room, member, turn) ? 'unknown' : undefined;
    }
    /**
     * Whether a listed job is the replacement a reservation made: a room_turn job of this room, for the member and the post the
     * interrupted turn was running. A job key is chosen by whoever starts the job, so the key alone proves nothing.
     */
    jobIsReplacement(room, turn, job) {
        const p = job.payload;
        return job.kind === 'room_turn' && Boolean(p) && typeof p === 'object' && p.roomId === room.id && p.member === turn.member && p.postSeq === turn.postSeq;
    }
    /**
     * The root turn and attempt ordinal a turn belongs to. Read only from reservation records the engine wrote: the one whose
     * key the turn's job carries and whose interrupted turn that job is a real replacement for. A key that merely looks like a
     * relaunch key, on a job no reservation accounts for, says nothing.
     */
    lineageOf(room, turn, turns, jobs, store) {
        const job = turn.jobId ? jobs.find((j) => j.id === turn.jobId) : undefined;
        if (job?.idempotencyKey) {
            for (const r of store.allRelaunches()) {
                if (r.key !== job.idempotencyKey || r.state === 'closed')
                    continue;
                const origin = turns.find((x) => x.id === r.turnId);
                if (origin && this.jobIsReplacement(room, origin, job))
                    return { root: r.root, ordinal: r.ordinal };
            }
        }
        const linked = store.relaunchOfJob(turn.jobId);
        if (linked)
            return { root: linked.root, ordinal: linked.ordinal };
        return { root: turn.id, ordinal: 0 };
    }
    closeWaiters(room, store, ms, all, nowMs, nowIso, effectsUnknown, turnId) {
        const rec = store.requests();
        for (const m of this.openRequestsTo(room, ms, all, this.messages.get(room.id) || [], rec, nowMs)) {
            this.engineClose(store, m.id, 'recipient_turn_interrupted', nowIso, { effectsUnknown, turnId });
        }
    }
    /**
     * A turn recorded as interrupted that still had owed work is started again when both the budget and the eligibility allow.
     * Two steps, each durable: first the relaunch is reserved (root turn, attempt ordinal, the replacement stable key), then it is
     * dispatched under that key and the job is written down. A stop between the steps is finished by the next coordinator pass: it
     * finds the job by its key (and confirms it) or starts it again under the same key, so there is never a second replacement
     * and never an orphaned wait. The budget counts attempts of the root turn, not links between jobs. When the budget is spent, or
     * the turn is not safe to repeat, every request waiting on that member is closed with recipient_turn_interrupted.
     */
    relaunchInterruptedTurns(room, store, turns, all, nowMs, gather, jobs) {
        const nowIso = new Date(nowMs).toISOString();
        for (const t of turns) {
            if (!t.end || t.end.how !== 'interrupted' || !t.end.cause?.startsWith('process_'))
                continue;
            const known = store.getRelaunch(t.id);
            if (known) {
                if (known.state === 'reserved')
                    this.dispatchRelaunch(room, store, t, known, all, jobs, gather, nowMs, nowIso, turns);
                continue;
            }
            const ms = all.find((x) => (t.membershipId ? x.id === t.membershipId : x.handle === t.member && x.generation === 1));
            const lineage = this.lineageOf(room, t, turns, jobs, store);
            if (!ms || !ms.current || ms.revoked || room.closed) {
                store.closeRelaunch(t.id, 'skipped', { ...lineage, at: nowIso });
                continue;
            }
            const member = room.members.find((m) => m.membershipId === ms.id);
            const eligible = this.replayEligible(room, member, t);
            const ordinal = lineage.ordinal + 1;
            if (!eligible || ordinal > this.relaunchLimit || t.postSeq === undefined) {
                if (!store.closeRelaunch(t.id, eligible ? 'spent' : 'ineligible', { ...lineage, at: nowIso }))
                    continue;
                this.closeWaiters(room, store, ms, all, nowMs, nowIso, !eligible, t.id);
                continue;
            }
            const key = `relaunch:${room.id}:${lineage.root}:${ordinal}`; // bound to the room (records written before name no room and are still read)
            if (!store.reserveRelaunch(t.id, { root: lineage.root, ordinal, key, at: nowIso }))
                continue;
            this.dispatchRelaunch(room, store, t, store.getRelaunch(t.id), all, jobs, gather, nowMs, nowIso, turns);
        }
    }
    /** Step two of a relaunch: confirm the replacement under its key, or start it (again) under that key; then write it down. */
    dispatchRelaunch(room, store, t, rec, all, jobs, gather, nowMs, nowIso, turns) {
        const ms = all.find((x) => (t.membershipId ? x.id === t.membershipId : x.handle === t.member && x.generation === 1));
        if (!ms || !ms.current || ms.revoked || room.closed || t.postSeq === undefined) {
            store.updateRelaunch(t.id, { state: 'closed', outcome: 'skipped' });
            return;
        }
        // the replacement may already exist (a stop after the start): adopt a job under the key only if it really is this relaunch
        const keyed = jobs.filter((j) => j.idempotencyKey === rec.key);
        const own = keyed.find((j) => this.jobIsReplacement(room, t, j));
        if (keyed.length && !own) {
            // the key is taken by a job that is not this relaunch: starting under it would return that job, so nothing is started
            store.updateRelaunch(t.id, { state: 'closed', outcome: 'unavailable' });
            this.failedSettle(room, Object.assign(new Error(`The relaunch key ${rec.key} is already taken by a job that is not this relaunch (${keyed.map((j) => j.id).join(', ')}); it was not adopted and nothing was started under it.`), { code: 'key_collision' }));
            this.closeWaiters(room, store, ms, all, nowMs, nowIso, false, t.id);
            return;
        }
        let jobId = own?.id;
        if (!jobId) {
            const post = (this.messages.get(room.id) || []).find((m) => m.seq === t.postSeq);
            this.lastStartedJob = undefined;
            const outcome = this.routeTurn(room, ms, all, gather(), store, nowIso, { id: `relaunch:${t.id}`, seq: t.postSeq, from: t.from || post?.from || 'room' }, 'relaunch', rec.key);
            if (outcome !== 'started' || !this.lastStartedJob) {
                store.updateRelaunch(t.id, { state: 'closed', outcome: 'unavailable' });
                this.closeWaiters(room, store, ms, all, nowMs, nowIso, false, t.id);
                return;
            }
            jobId = this.lastStartedJob;
        }
        store.updateRelaunch(t.id, { state: 'dispatched', jobId });
        // the waiters on this member wait on the replacement now: each request that has no pending turn is linked to it
        const recorded = store.requests();
        const stillPending = (id) => { const j = id ? jobs.find((x) => x.id === id) : undefined; return Boolean(j && !['done', 'failed', 'cancelled', 'interrupted'].includes(j.state)); };
        for (const m of this.openRequestsTo(room, ms, all, this.messages.get(room.id) || [], recorded, nowMs)) {
            const d = recorded.deliveries.get(m.id);
            if (d?.jobId !== jobId && !(d?.how === 'started' && stillPending(d.jobId)))
                store.addDelivery(m.id, 'started', nowIso, jobId);
        }
    }
    /** Delivers what was queued mid-turn: one follow-up turn per recipient, only for messages that still need one. */
    runFollowUps(room, store, all, nowMs, gather) {
        const nowIso = new Date(nowMs).toISOString();
        const rec = store.requests();
        const ledger = this.messages.get(room.id) || [];
        const queued = [...rec.deliveries.values()].filter((d) => d.how === 'queued');
        if (!queued.length)
            return;
        const byRecipient = new Map();
        for (const d of queued) {
            const m = ledger.find((x) => x.id === d.requestId);
            const to = m?.to?.[0];
            if (!m || !to)
                continue;
            (byRecipient.get(to) || byRecipient.set(to, []).get(to)).push(m);
        }
        for (const [handle, msgs] of byRecipient) {
            const ms = all.find((x) => x.handle === handle && x.current);
            if (!ms) {
                for (const m of msgs)
                    store.addDelivery(m.id, 'skipped', nowIso);
                continue;
            }
            const member = room.members.find((x) => x.membershipId === ms.id);
            const stillOpen = (m) => (m.meta?.awaitsReply === true
                ? this.openRequestsTo(room, ms, all, ledger, store.requests(), nowMs).some((o) => o.id === m.id)
                : Boolean(member && this.pendingDirect(room, member).some((p) => p.id === m.id)));
            const open = msgs.filter(stillOpen);
            for (const m of msgs)
                if (!open.includes(m))
                    store.addDelivery(m.id, 'skipped', nowIso); // answered, withdrawn or read meanwhile
            if (!open.length)
                continue;
            const src = gather();
            if (this.hasOwedWork(room, ms, all, src))
                continue; // still mid-turn: the follow-up waits for its end
            open.sort((a, b) => a.seq - b.seq);
            const first = open[0];
            const outcome = this.routeTurn(room, ms, all, src, store, nowIso, { id: first.id, seq: first.seq, from: first.from }, 'followup');
            if (outcome === 'started') {
                const job = store.requests().deliveries.get(first.id)?.jobId;
                for (const m of open.slice(1))
                    store.addDelivery(m.id, 'started', nowIso, job);
            }
            else {
                // it cannot be given a turn: the requests close for that, and each waiter is told below
                for (const m of open) {
                    store.addDelivery(m.id, 'skipped', nowIso);
                    if (m.meta?.awaitsReply === true)
                        this.engineClose(store, m.id, 'recipient_unavailable', nowIso);
                }
            }
        }
    }
    /**
     * A turn the engine started (or carried a request in) that has ended without answering it: the request is closed with
     * recipient_did_not_answer, and the waiter is told through the recovery catalog. A turn that was interrupted by its process
     * is not this: the relaunch rule owns it. Nothing is left waiting with no turn pending anywhere.
     */
    closeUnansweredDeliveries(room, store, turns, jobs, all, nowMs) {
        const rec = store.requests();
        const delivered = [...rec.deliveries.values()].filter((d) => d.how === 'started' && d.jobId && !d.requestId.startsWith('relaunch:'));
        if (!delivered.length)
            return;
        const nowIso = new Date(nowMs).toISOString();
        const ledger = this.messages.get(room.id) || [];
        for (const d of delivered) {
            const m = ledger.find((x) => x.id === d.requestId);
            const to = m?.to?.[0];
            if (!m || m.meta?.awaitsReply !== true || m.meta.waitKind === 'principal' || !to)
                continue;
            const ms = all.find((x) => x.handle === to && x.current);
            if (!ms)
                continue; // removed: the revocation closes it
            if (!this.openRequestsTo(room, ms, all, ledger, store.requests(), nowMs).some((o) => o.id === m.id))
                continue; // already answered or closed
            const mine = turns.filter((t) => t.jobId === d.jobId && (t.membershipId ? t.membershipId === ms.id : t.member === ms.handle));
            const job = jobs.find((j) => j.id === d.jobId);
            const jobOver = Boolean(job && ['done', 'failed', 'cancelled', 'interrupted'].includes(job.state));
            // its turns inside the job all ended on their own (not cut off by a dead process), or the job ended without ever running one
            const over = mine.length ? mine.every((t) => t.end && t.end.how === 'ended') : jobOver;
            if (over)
                this.engineClose(store, m.id, 'recipient_did_not_answer', nowIso);
        }
    }
    /**
     * Whenever the engine closes a request for a recovery cause, the waiting member gets one message from the recovery
     * catalog (recorded facts only, marked engine-authored) and, if it is an agent, a turn to read it. The ledger itself says
     * whether a request was already told, so this is once however often and from wherever it is noticed.
     */
    issueRecoveries(room, store, sink, all, nowMs, gather) {
        const nowIso = new Date(nowMs).toISOString();
        for (const { ms, fact } of sink) {
            const cause = fact.closed?.cause;
            if (!cause || !agent_state_1.RECOVERY_CAUSES.includes(cause) || !ms.current)
                continue;
            if ((this.messages.get(room.id) || []).some((m) => m.meta?.recovery?.requestRef === fact.id))
                continue;
            const catalog = (0, agent_state_1.recoveryMessage)({ cause, requestRef: fact.id, recipient: String(fact.to), sender: ms.handle, since: fact.at, principals: [...this.principalsOf(room)], ...(fact.closed?.effectsUnknown ? { effectsUnknown: true } : {}) });
            const written = this.withRoom(room, () => this.append(room, {
                from: 'room', text: catalog.text, mentions: [], to: [ms.handle], kind: 'inbox',
                meta: { engineAuthored: true, recovery: { cause, requestRef: fact.id, recipient: fact.to, since: fact.at }, nextOperations: catalog.nextOperations },
            }), 'recovery');
            const member = room.members.find((m) => m.membershipId === ms.id);
            if (member?.kind === 'agent') {
                const outcome = this.routeTurn(room, ms, all, gather(), store, nowIso, { id: written.id, seq: written.seq, from: 'room' }, 'recovery');
                void outcome; // an unavailable waiter keeps the message in its inbox; nothing further is closed because of it
            }
        }
    }
    /** Delivers a blocking request to an agent recipient: a turn now, a follow-up if it is mid-turn, or a close if it cannot be given one. */
    routeRequest(room, request) {
        if (!this.startTurnHost)
            return;
        try {
            this.ensureMembershipIds(room);
            this.refresh(room.id);
            const store = this.agentStore(room);
            this.withScope(room, AGENT_STATE_SCOPE, () => {
                const ledger = this.messages.get(room.id) || [];
                const all = this.memberships(room, ledger);
                const ms = request.to?.[0] ? all.find((x) => x.handle === request.to[0] && x.current) : undefined;
                if (!ms || ms.kind !== 'agent')
                    return; // principals and external members are never started
                const src = (() => {
                    const rec = store.requests();
                    const answers = new Map();
                    for (const m of ledger)
                        if (typeof m.meta?.answers === 'string' && !answers.has(m.meta.answers))
                            answers.set(m.meta.answers, m);
                    return { ledger, jobs: this.agentJobs ? this.agentJobs() : [], prompts: rec.requests, withdrawn: rec.withdrawn, progress: (0, room_progress_1.readProgressState)(this.roomDir(room.id)), events: store.events(), turns: store.turns(), answers, closes: rec.closes };
                })();
                const nowIso = new Date(this.agentNow()).toISOString();
                const outcome = this.routeTurn(room, ms, all, src, store, nowIso, { id: request.id, seq: request.seq, from: request.from }, 'request');
                if (outcome === 'unavailable')
                    this.engineClose(store, request.id, 'recipient_unavailable', nowIso);
            });
        }
        catch (err) {
            this.settleFailureCounts.set(room.id, (this.settleFailureCounts.get(room.id) ?? 0) + 1);
            try {
                this.onSettleError?.(room, err);
            }
            catch { /* a listener never breaks a write */ }
        }
    }
    /**
     * Checks, without making any read wait, that a live process number still belongs to the process that ran the turn:
     * the start time must match the one recorded when the turn began. A mismatch means the number was handed to another
     * program, so the turn is closed as interrupted through a record (cause process_replaced) and the state is settled.
     * A turn recorded without a start time is not checked: the process number alone decides, as before.
     */
    verifyTurnProcess(room, turn) {
        if (this.verifying.has(turn.id))
            return;
        if (Date.now() - (this.verifiedAt.get(turn.id) ?? 0) < member_liveness_1.LIVENESS_VERIFY_MS)
            return;
        this.verifiedAt.set(turn.id, Date.now());
        const run = (async () => {
            const started = await this.verifyProcess(turn.pid);
            if (started === undefined || Math.abs(started - turn.startMs) <= member_liveness_1.START_TOLERANCE_MS)
                return;
            const closed = this.withScope(room, AGENT_STATE_SCOPE, () => {
                const fresh = this.agentStore(room).turns().find((x) => x.id === turn.id);
                if (!fresh || fresh.end)
                    return false;
                this.agentStore(room).addTurnEnd(turn.id, 'interrupted', new Date(this.agentNow()).toISOString(), 'process_replaced');
                return true;
            });
            if (closed)
                this.settleAgentStates(room.id);
        })().catch(() => undefined).finally(() => { this.verifying.delete(turn.id); });
        this.verifying.set(turn.id, run);
    }
    /** Resolves when every start-time check begun so far has finished (tests, and a clean stop). */
    async pendingAgentVerifications() {
        while (this.verifying.size)
            await Promise.all([...this.verifying.values()]);
    }
    emitAgentEvent(room, event) {
        if (!this.onAgentEvent)
            return;
        try {
            this.onAgentEvent(room, event);
        }
        catch { /* a listener never breaks a read */ }
    }
    /**
     * Records any transition the records already show. Observation only: it never starts, queues or relaunches a turn, never
     * delivers a recovery turn and never closes a request for a dispatch cause. Never throws.
     */
    settleAgentStates(roomId) {
        const room = this.get(roomId);
        if (!room)
            return;
        try {
            this.syncAgentStates(room);
        }
        catch (err) {
            this.failedSettle(room, err);
        }
    }
    failedSettle(room, err) {
        // a busy or damaged state record never breaks the write that called this, but it is counted and reported
        this.settleFailureCounts.set(room.id, (this.settleFailureCounts.get(room.id) ?? 0) + 1);
        try {
            this.onSettleError?.(room, err);
        }
        catch { /* a listener never breaks a write */ }
    }
    /**
     * The coordinator: the one step that starts, queues and relaunches turns, delivers recovery notices and closes requests for
     * dispatch causes. It runs at the writes that create an obligation (a blocking request admitted, a turn ended or found
     * interrupted, a member removed, a death found, a withdrawal) and through room.reconcile, never from a read. Returns what it
     * started and closed. Never throws.
     */
    coordinateAgents(roomId) {
        const report = { started: [], closed: [], recoveries: [] };
        const room = this.get(roomId);
        if (!room)
            return { roomId, ...report };
        const outer = this.coordReport;
        this.coordReport = report;
        try {
            for (let pass = 0; pass < 3; pass++) {
                this.startedInSettle = false;
                this.syncAgentStates(room, [], true);
                if (!this.startedInSettle)
                    break; // a turn was admitted by that pass: the member working is settled too
            }
        }
        catch (err) {
            this.failedSettle(room, err);
        }
        finally {
            this.coordReport = outer;
        }
        return { roomId: room.id, ...report };
    }
    /** How many settles of this room failed in this process. */
    settleFailures(roomId) {
        return this.settleFailureCounts.get(roomId) ?? 0;
    }
    /** One membership's agent state: state, reason, note and health, from the engine's records. Takes the membership id or the handle. */
    agentState(roomId, key) {
        const room = this.require(roomId);
        this.ensureMembershipIds(room);
        this.refresh(room.id);
        const ms = this.resolveMembership(this.memberships(room, this.messages.get(room.id) || []), key);
        if (!ms)
            throw new Error(`No member "${key}" in room "${room.name}"`);
        const view = this.syncAgentStates(room, [ms.id]).get(ms.id);
        if (!view)
            throw new Error(`No member "${key}" in room "${room.name}"`);
        return view;
    }
    /** Every current member's agent state, in member order. */
    agentStates(roomId) {
        const room = this.require(roomId);
        const views = this.syncAgentStates(room);
        return room.members.map((m) => views.get(m.membershipId)).filter((v) => Boolean(v));
    }
    /** Agent members that can take new work: their health is available (idle describes owed work, not availability). */
    availableAgents(roomId) {
        const room = this.require(roomId);
        const views = this.syncAgentStates(room);
        return room.members.filter((m) => m.kind === 'agent' && views.get(m.membershipId)?.health === 'available').map((m) => m.name);
    }
    /** The room's agent event stream (agent.state_changed and wait_cycle), oldest first, after `sinceSeq`. */
    agentEvents(roomId, sinceSeq = 0) {
        const room = this.require(roomId);
        return this.agentStore(room).events().filter((e) => e.seq > sinceSeq);
    }
    /** A member's inbox: direct messages not yet delivered (all of them with includeDelivered). */
    inbox(roomId, memberName, opts = {}) {
        const room = this.require(roomId);
        this.refresh(room.id);
        const member = this.directTarget(room, memberName);
        if (opts.includeDelivered) {
            return (this.messages.get(room.id) || []).filter((m) => (m.kind === 'inbox' || m.kind === 'steer') && (m.to || []).includes(member.name));
        }
        return this.pendingDirect(room, member);
    }
    /**
     * Interrupts a member's running turn. The steer is recorded as a room message (kind "steer"); the process running
     * the turn sees it within one poll and either writes it into the live session or queues it for the next turn.
     */
    async steer(roomId, input) {
        const room = this.require(roomId);
        const from = String(input.from || '').trim();
        if (!from)
            throw new Error('steer needs a "from" label');
        if (room.opstead && from.toLowerCase() === 'nik')
            throw coded('unauthorized', 'Owner steering requires verified provenance');
        if (!input.text || !String(input.text).trim())
            throw new Error('steer needs text');
        const message = await this.locked(room, () => {
            if (room.closed)
                throw new Error(`Room "${room.name}" is closed`);
            this.assertSender(room, from, 'steer');
            const member = this.directTarget(room, input.to);
            if (member.kind !== 'agent')
                throw new Error(`@${member.name} is external: it has no turn to steer`);
            return this.append(room, { from, text: input.text, mentions: [], to: [member.name], kind: 'steer' });
        }, input.signal);
        const target = message.to[0];
        const findOutcome = () => this.steerOutcome(room, message.seq);
        if (!this.memberTurnRunning(room.id, target)) {
            const note = await this.locked(room, () => this.recordQueuedSteer(room, message.seq, target, undefined, 'is not in a turn; it reads it at the start of its next turn'));
            return { message, outcome: note.meta.steer, outcomeMessage: note };
        }
        const deadline = Date.now() + (input.waitMs ?? 15_000);
        for (;;) {
            this.refresh(room.id);
            const found = findOutcome();
            if (found)
                return { message, outcome: found.meta.steer, outcomeMessage: found };
            if (Date.now() > deadline || input.signal?.aborted)
                return { message, outcome: 'pending' };
            await sleep(Math.max(10, Math.min(this.turnPollMs, 100)));
        }
    }
}
exports.RoomManager = RoomManager;
function createOperatorAgentTurn(operator) {
    if (operator.router && operator.sessionStore) {
        const { createRoomAgentTurn } = require('../surface');
        return createRoomAgentTurn(operator.router, operator.sessionStore);
    }
    return async ({ room, member, prompt, firstTurn, systemInstruction }) => {
        if (!member.provider)
            throw new Error(`Member "${member.name}" has no provider`);
        const cd = member.cwd || room.cd;
        if (firstTurn || !member.sessionId) {
            const opened = await operator.openSession({
                provider: member.provider,
                model: member.model,
                nativeEffort: member.effort,
                systemInstruction,
                cd,
                toolless: member.toolless,
                isolated: member.isolated,
                sandboxPolicy: (0, confinement_1.memberSandboxPolicy)(member),
                confinement: member.confinement,
                ...(member.autoGrantPermissions !== undefined ? { autoGrantPermissions: member.autoGrantPermissions } : {}),
                ...(member.mcpServers ? { mcpServers: member.mcpServers } : {}),
                env: (0, child_env_1.stampSessionMarker)(member.env, `${room.id}:${member.name}`),
                initialPrompt: prompt,
            });
            const r = opened.firstTurnResult;
            if (!r)
                return { text: '', sessionId: opened.sessionId, status: 'error', error: 'no first-turn result' };
            return { text: r.text, sessionId: opened.sessionId, status: r.status, error: r.error?.message };
        }
        const sent = await operator.sendSessionTurn({ sessionId: member.sessionId, userInput: prompt, cd });
        return {
            text: sent.result.text,
            sessionId: sent.sessionId,
            status: sent.result.status,
            error: sent.result.error?.message,
        };
    };
}
//# sourceMappingURL=room-manager.js.map