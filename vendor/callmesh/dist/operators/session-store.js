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
exports.PersistentSessionStore = exports.ConversationUnreadableError = exports.ConversationDamagedError = exports.ConversationBusyError = exports.StaleSessionRevisionError = exports.InvalidConversationIdError = exports.ConversationStoreError = void 0;
exports.computeSessionBinding = computeSessionBinding;
exports.bindingsMatch = bindingsMatch;
exports.conversationFileStem = conversationFileStem;
const access_1 = require("../process/access");
const state_root_1 = require("../process/state-root");
const legacy_name_1 = require("../migration/legacy-name");
const crypto = __importStar(require("crypto"));
const fs = __importStar(require("fs"));
const path = __importStar(require("path"));
const child_env_1 = require("../process/child-env");
const lock_ticket_1 = require("../rooms/lock-ticket");
const registry_1 = require("../ops/registry");
const secret_refs_1 = require("../process/secret-refs");
const OPTIONAL_REVISION_KEYS = [
    'authorityId',
    'applicationId',
    'credentialMode',
    'principalId',
    'roomId',
    'memberId',
    'membershipGeneration',
    'profileId',
    'profileRevision',
    'grantRevision',
    'boundaryRevision',
    'driverRevision',
    'providerAccountRefRevision',
    'enforcementRevision',
    'envRevision',
    'sandboxPolicy',
    'confinement',
    'secretRefVersions',
];
function canonicalPath(targetPath) {
    const resolved = path.resolve(targetPath);
    try {
        return fs.realpathSync.native(resolved);
    }
    catch {
        return resolved;
    }
}
function stableSortValue(value) {
    if (Array.isArray(value))
        return value.map(stableSortValue);
    if (!value || typeof value !== 'object')
        return value;
    const sorted = {};
    for (const key of Object.keys(value).sort()) {
        const v = value[key];
        if (v !== undefined)
            sorted[key] = stableSortValue(v);
    }
    return sorted;
}
function computeSessionBinding(build, router) {
    const rawWorkspace = build.cd || build.cwd || process.cwd();
    const workspace = canonicalPath(rawWorkspace);
    const allowedDirs = (build.allowedDirs || []).map(canonicalPath).sort();
    const envKeys = Object.keys(build.env || {})
        .filter((k) => k !== child_env_1.SESSION_MARKER_ENV && k !== 'CALLMESH_TOKEN')
        .sort();
    const mcpServers = {};
    for (const name of Object.keys(build.mcpServers || {}).sort()) {
        const spec = build.mcpServers[name];
        if (!spec)
            continue;
        mcpServers[name] = {
            command: spec.command,
            args: [...(spec.args || [])],
            envKeys: Object.keys(spec.env || {}).sort(),
        };
    }
    const providerOptions = {};
    for (const key of Object.keys(build.providerOptions || {}).sort()) {
        if (key === 'noHooks')
            continue;
        const val = build.providerOptions[key];
        if (val !== undefined)
            providerOptions[key] = stableSortValue(val);
    }
    const metadata = {};
    const extra = build;
    for (const key of OPTIONAL_REVISION_KEYS) {
        if (extra[key] !== undefined) {
            metadata[key] = stableSortValue(extra[key]);
        }
    }
    if (extra.executionPolicy !== undefined) {
        metadata.executionPolicyDigest = crypto.createHash('sha256').update(JSON.stringify(stableSortValue(extra.executionPolicy))).digest('hex');
    }
    const effortSupported = typeof router?.supportsEffort === 'function' ? router.supportsEffort(build.provider) : true;
    const reasoningEffort = effortSupported ? (build.reasoningEffort ?? null) : null;
    return {
        provider: build.provider,
        model: build.model ?? null,
        reasoningEffort,
        mode: build.mode || 'conversational',
        workspace: process.platform === 'win32' ? workspace.toLowerCase() : workspace,
        allowedDirs: allowedDirs.map((d) => (process.platform === 'win32' ? d.toLowerCase() : d)),
        toolless: Boolean(build.toolless),
        isolated: build.isolated !== false,
        noHooks: build.noHooks ?? build.providerOptions?.noHooks ?? true,
        autoGrantPermissions: (0, access_1.bypassAllowed)(build),
        envKeys,
        mcpServers,
        extraArgs: [...(build.extraArgs || [])],
        binaryPath: build.binaryPath ?? null,
        providerOptions,
        metadata,
    };
}
function bindingsMatch(a, b) {
    return JSON.stringify(a) === JSON.stringify(b);
}
/**
 * A turn as it is stored: the reply text and outcome, without the provider's raw stdout/stderr or the
 * events parsed from them. Raw streams stay in memory and are never written to disk.
 */
function withoutRawStreams(turn, secrets = []) {
    const spec = turn.result.commandSpec;
    // the command a turn ran can carry an MCP server's environment (claude's --mcp-config, codex's -c mcp_servers...env=): a value is never stored
    const commandSpec = spec && secrets.length
        ? { ...spec, args: spec.args.map((a) => secrets.reduce((text, v) => text.split(v).join('[hidden]').split(JSON.stringify(v).slice(1, -1)).join('[hidden]'), a)) }
        : spec;
    return { ...turn, result: { ...turn.result, rawStdout: '', rawStderr: '', events: [], ...(commandSpec ? { commandSpec } : {}) } };
}
/** The environment values of the MCP servers a build loads. */
function mcpEnvValues(build) {
    return Object.values(build?.mcpServers ?? {}).flatMap((s) => Object.values(s.env ?? {})).filter((v) => typeof v === 'string' && v.length >= 3);
}
function encodeBuildEnvForDisk(build) {
    // the environment of each MCP server the build loads is kept apart the same way as the build's own
    let out = build;
    if (build.mcpServers) {
        const servers = {};
        for (const [name, spec] of Object.entries(build.mcpServers)) {
            servers[name] = spec.env && Object.keys(spec.env).length
                ? { ...spec, env: Object.fromEntries(Object.entries((0, secret_refs_1.encodeEnvRefs)(spec.env)).map(([k, e]) => [k, e.ref])) }
                : spec;
        }
        out = { ...out, mcpServers: servers };
    }
    const rawEnv = build.env;
    if (!rawEnv || !Object.keys(rawEnv).length)
        return out;
    const encoded = (0, secret_refs_1.encodeEnvRefs)(rawEnv);
    const envForDisk = {};
    for (const [k, v] of Object.entries(rawEnv)) {
        envForDisk[k] = k === child_env_1.SESSION_MARKER_ENV ? v : encoded[k]?.ref ?? '';
    }
    return { ...out, env: envForDisk };
}
/** The inverse for MCP servers: each environment value comes back from its reference (a literal value written before is returned as it is). */
function decodeMcpEnvFromDisk(build) {
    if (!build.mcpServers)
        return build;
    const servers = {};
    for (const [name, spec] of Object.entries(build.mcpServers)) {
        servers[name] = spec.env && Object.keys(spec.env).length ? { ...spec, env: (0, secret_refs_1.decodeEnvRefs)(spec.env, Object.keys(spec.env)) } : spec;
    }
    return { ...build, mcpServers: servers };
}
function atomicWriteSessionFile(storeDir, filePath, value) {
    fs.mkdirSync(storeDir, { recursive: true });
    const tmpPath = `${filePath}.${process.pid}.${crypto.randomBytes(4).toString('hex')}.tmp`;
    try {
        fs.writeFileSync(tmpPath, JSON.stringify(value, null, 2), 'utf8');
    }
    catch (err) {
        try {
            fs.unlinkSync(tmpPath);
        }
        catch {
            // Ignore missing temp file cleanup error
        }
        throw err;
    }
    for (let attempt = 0;; attempt++) {
        try {
            fs.renameSync(tmpPath, filePath);
            return;
        }
        catch (err) {
            const code = err.code;
            if ((code === 'EPERM' || code === 'EBUSY' || code === 'EACCES') && attempt < 8) {
                Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 15 * (attempt + 1));
                continue;
            }
            try {
                fs.unlinkSync(tmpPath);
            }
            catch {
                // Ignore cleanup failure
            }
            throw err;
        }
    }
}
function sleepSync(ms) {
    Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, ms);
}
/**
 * The one base of every error the conversation store raises, so a door (command, HTTP, MCP) recognises them all the same way:
 * `code` (the engine's OperationError code), `message`, `details` (machine-readable facts, such as the current revision) and
 * the HTTP status the code is served with.
 */
class ConversationStoreError extends registry_1.OperationError {
    httpStatus;
    constructor(code, message, httpStatus) {
        super(code, message);
        this.httpStatus = httpStatus;
        this.name = 'ConversationStoreError';
    }
    get details() {
        return undefined;
    }
}
exports.ConversationStoreError = ConversationStoreError;
/** The id is not one a conversation can have (empty, ".", "..", a reserved device name, malformed text, too long, not a string). */
class InvalidConversationIdError extends ConversationStoreError {
    constructor(message) {
        super('invalid_input', message, 400);
        this.name = 'InvalidConversationIdError';
    }
}
exports.InvalidConversationIdError = InvalidConversationIdError;
/**
 * Another writer changed the conversation after this writer read it. Nothing was written. The conversation's current
 * revision is in `currentRevision` (0 = the record is gone): re-read the conversation and carry on from there. The turn
 * that was already answered is not to be run again.
 */
class StaleSessionRevisionError extends ConversationStoreError {
    conversationId;
    expectedRevision;
    currentRevision;
    constructor(sessionId, expected, actual) {
        super('stale_session_revision', `Stale session write fenced for '${sessionId}': writer held revision ${expected}, store is at revision ${actual}. ` +
            'Nothing was written; re-read the conversation and continue from its current revision.', 409);
        this.name = 'StaleSessionRevisionError';
        this.conversationId = sessionId;
        this.expectedRevision = expected;
        this.currentRevision = actual;
    }
    /** What a door sends along with the code */
    get details() {
        return { conversationId: this.conversationId, expectedRevision: this.expectedRevision, currentRevision: this.currentRevision };
    }
}
exports.StaleSessionRevisionError = StaleSessionRevisionError;
/** The conversation's lock was held by a live process for the whole wait. Nothing was written; try again shortly. */
class ConversationBusyError extends ConversationStoreError {
    conversationId;
    constructor(sessionId, waitedMs) {
        super('conversation_busy', `Conversation '${sessionId}' is being written by another process (waited ${waitedMs} ms). Nothing was written; try again shortly.`, 503);
        this.name = 'ConversationBusyError';
        this.conversationId = sessionId;
    }
    get details() {
        return { conversationId: this.conversationId };
    }
}
exports.ConversationBusyError = ConversationBusyError;
/**
 * The record of a conversation is there but cannot be used: it does not parse, it fails its shape check, or it names another
 * conversation than its file name claims. The file is kept exactly as it is. Repair it by hand, or save over it with
 * `replaceDamaged`, which first moves it aside under a timestamped name.
 */
class ConversationDamagedError extends ConversationStoreError {
    conversationId;
    file;
    reason;
    constructor(sessionId, file, reason) {
        super('conversation_damaged', `Conversation '${sessionId}' is damaged (${reason}). Its file ${file} was left exactly as it is; repair it by hand, or save over it with replaceDamaged, which first moves it aside.`, 422);
        this.name = 'ConversationDamagedError';
        this.conversationId = sessionId;
        this.file = file;
        this.reason = reason;
    }
    get details() {
        return { conversationId: this.conversationId, file: this.file, reason: this.reason };
    }
}
exports.ConversationDamagedError = ConversationDamagedError;
/** The file system refused to read the record of a conversation (not a missing file, not bad content). Nothing was changed. */
class ConversationUnreadableError extends ConversationStoreError {
    conversationId;
    file;
    reason;
    constructor(sessionId, file, reason) {
        super('conversation_unreadable', `Conversation '${sessionId}' could not be read (${reason}). Its file ${file} was not changed; fix the access and try again.`, 500);
        this.name = 'ConversationUnreadableError';
        this.conversationId = sessionId;
        this.file = file;
        this.reason = reason;
    }
    get details() {
        return { conversationId: this.conversationId, file: this.file, reason: this.reason };
    }
}
exports.ConversationUnreadableError = ConversationUnreadableError;
const WINDOWS_RESERVED = /^(con|prn|aux|nul|com[1-9]|lpt[1-9])$/i;
const MAX_STEM_LENGTH = 200;
const UNPAIRED_SURROGATE = /[\uD800-\uDBFF](?![\uDC00-\uDFFF])|(?<![\uD800-\uDBFF])[\uDC00-\uDFFF]/;
/**
 * The file name stem of a conversation id: every byte of the id (as UTF-8) outside [A-Za-z0-9._-] is written as %XX, so two
 * different ids never name one file ("alias/a" is "alias%2Fa", "alias?a" is "alias%3Fa"). An id made only of [A-Za-z0-9_-]
 * keeps the name it always had. Refused as invalid_input: an id that is not a string, is empty, is "." or "..", has an unpaired
 * surrogate (it would not survive as UTF-8), names a Windows reserved device (CON, NUL, COM1 ...), or is longer than a file
 * name can carry.
 */
function conversationFileStem(sessionId) {
    if (typeof sessionId !== 'string')
        throw new InvalidConversationIdError('A conversation id must be a string.');
    if (sessionId === '')
        throw new InvalidConversationIdError('A conversation id must not be empty.');
    if (sessionId === '.' || sessionId === '..')
        throw new InvalidConversationIdError(`'${sessionId}' is not a usable conversation id.`);
    if (UNPAIRED_SURROGATE.test(sessionId))
        throw new InvalidConversationIdError('A conversation id must be well-formed text.');
    let stem = '';
    for (const byte of Buffer.from(sessionId, 'utf8')) {
        const ch = String.fromCharCode(byte);
        stem += byte < 0x80 && /[A-Za-z0-9._-]/.test(ch) ? ch : `%${byte.toString(16).toUpperCase().padStart(2, '0')}`;
    }
    if (WINDOWS_RESERVED.test(stem.split('.')[0]))
        throw new InvalidConversationIdError(`'${sessionId}' is a reserved device name and cannot be a conversation id.`);
    if (stem.length > MAX_STEM_LENGTH)
        throw new InvalidConversationIdError(`A conversation id may be at most ${MAX_STEM_LENGTH} characters once encoded; this one is ${stem.length}.`);
    return stem;
}
/**
 * Disk-backed session store allowing External CLI Operator invocations
 * (`callmesh session open` -> `callmesh session send` -> `callmesh session close`)
 * to sustain multi-turn conversational state across separate terminal processes.
 */
class PersistentSessionStore {
    storeDir;
    trackedRevisions = new WeakMap();
    lockWaitMs;
    fences = new Map();
    constructor(storeDir, options = {}) {
        this.storeDir =
            storeDir ||
                path.join((0, state_root_1.defaultStateRoot)(), 'sessions');
        this.lockWaitMs = options.lockWaitMs ?? lock_ticket_1.LOCK_LEASE_MS + 5_000;
        fs.mkdirSync(this.storeDir, { recursive: true });
    }
    getStoreDir() {
        return this.storeDir;
    }
    /** The lock file that guards one conversation's record (the same ticket every engine lock writes: lock-ticket.ts). */
    lockPathOf(sessionId) {
        conversationFileStem(sessionId); // an id that cannot be a conversation id has no lock either
        return path.join(this.storeDir, `${legacyBaseName(sessionId)}.lock`);
    }
    /**
     * Runs `fn` while this process holds the conversation's lock, so that reading the stored revision, checking it and writing
     * the file are one step across processes (save, close and delete of one conversation never interleave). The lock is the
     * engine's own ticket ({pid, startMs, lease, fence}): a ticket whose process is gone, whose lease ran out or whose pid was
     * reused is taken over at once. `fn` is short and synchronous, so the lease is never renewed.
     */
    withLock(sessionId, fn) {
        const lock = this.lockPathOf(sessionId);
        const token = crypto.randomBytes(6).toString('hex');
        const startedMs = Date.now();
        while (!this.tryTakeLock(lock, token)) {
            if (Date.now() - startedMs > this.lockWaitMs)
                throw new ConversationBusyError(sessionId, Date.now() - startedMs);
            sleepSync(15);
        }
        try {
            return fn();
        }
        finally {
            (0, lock_ticket_1.releaseTicket)(lock, token);
        }
    }
    /** The lock take of RoomManager.tryTakeLock, for a file of this store. */
    tryTakeLock(lock, token) {
        for (let attempt = 0; attempt < 2; attempt++) {
            const now = Date.now();
            const fence = (this.fences.get(lock) ?? 0) + 1;
            const ticket = { pid: process.pid, startMs: lock_ticket_1.PROCESS_START_MS, leaseUntilMs: now + lock_ticket_1.LOCK_LEASE_MS, fence, token, since: new Date(now).toISOString() };
            const wrote = (0, lock_ticket_1.writeTicketExclusive)(lock, ticket);
            if (wrote === 'busy')
                return false; // Windows is still letting go of an old file: try again
            if (wrote === 'ok') {
                this.fences.set(lock, fence);
                return true;
            }
            const read = (0, lock_ticket_1.readTicket)(lock);
            if (read === undefined || read === 'unreadable')
                return false; // gone this instant, or being written: next pass
            const held = Object.keys(read).length ? read : undefined;
            if (held && !(0, lock_ticket_1.staleTicket)(held))
                return false;
            if (held && typeof held.fence === 'number')
                this.fences.set(lock, Math.max(this.fences.get(lock) ?? 0, held.fence));
            // clear only the ticket judged abandoned: if another process took the lock in between, leave it alone
            const again = (0, lock_ticket_1.readTicket)(lock);
            if (again === 'unreadable' || (again && held && again.token !== held.token))
                return false;
            try {
                fs.unlinkSync(lock);
            }
            catch {
                return false; /* someone else cleared it, or Windows still holds it */
            }
        }
        return false;
    }
    /** Journal every turn before dispatch and after its result is recorded. */
    trackSession(session) {
        if (typeof session.setDeliveryJournal !== 'function' && process.env.CALLMESH_FORBID_DEFAULT_STATE === '1')
            return; // legacy test doubles only
        session.setDeliveryJournal(() => { this.saveSession(session); });
    }
    saveSession(session, createdAtOrOptions) {
        const opts = typeof createdAtOrOptions === 'string' ? { createdAt: createdAtOrOptions } : createdAtOrOptions || {};
        return this.withLock(session.sessionId, () => {
            const id = session.sessionId;
            const filePath = this.getFilePath(id);
            const probe = this.probe(id);
            let prev;
            let oldNameFile;
            let replacing = false;
            if (probe.state === 'ok') {
                prev = probe.data;
                if (probe.file !== filePath)
                    oldNameFile = probe.file; // written under the old file name: moved to the new one now
            }
            else if (probe.state === 'damaged') {
                // a damaged record is never overwritten unless the caller says so, and then it is moved aside first, not lost
                if (!opts.replaceDamaged)
                    throw new ConversationDamagedError(id, path.basename(probe.file), probe.reason);
                this.moveAside(probe.file);
                replacing = true;
            }
            else if (probe.state === 'unreadable') {
                throw new ConversationUnreadableError(id, path.basename(probe.file), probe.reason);
            }
            this.clearOtherIdsOldNameFile(filePath, id);
            const expectedRev = opts.expectedRevision ?? this.trackedRevisions.get(session);
            const prevRev = prev?.revision ?? 0;
            // a writer that held a saved revision finds a newer one, or finds the record gone (deleted since it read it); a
            // replacement of a damaged record starts the record over, so there is no revision to hold
            if (!replacing && expectedRev !== undefined && (prevRev > expectedRev || (prev === undefined && expectedRev > 0))) {
                throw new StaleSessionRevisionError(id, expectedRev, prevRev);
            }
            const nextRevision = prevRev + 1;
            const now = new Date().toISOString();
            const persistedBuild = encodeBuildEnvForDisk(session.build);
            const data = {
                sessionId: session.sessionId,
                provider: session.provider,
                providerSessionId: session.getProviderSessionId(),
                deliveryUncertain: typeof session.isDeliveryUncertain === 'function' ? session.isDeliveryUncertain() : (process.env.CALLMESH_FORBID_DEFAULT_STATE === '1' ? false : (() => { throw new Error('Session delivery journal unavailable'); })()),
                build: persistedBuild,
                binding: computeSessionBinding(session.build),
                revision: nextRevision,
                createdAt: opts.createdAt || prev?.createdAt || now,
                updatedAt: now,
                closed: session.isClosed(),
                history: session.getHistory().map((t) => withoutRawStreams(t, mcpEnvValues(session.build))),
            };
            atomicWriteSessionFile(this.storeDir, filePath, data);
            if (oldNameFile)
                try {
                    fs.unlinkSync(oldNameFile);
                }
                catch { /* it is only a stale copy now: the new name is looked up first */ }
            this.trackedRevisions.set(session, nextRevision);
            return data;
        });
    }
    /**
     * Moves a damaged record aside as <file>.damaged-<timestamp> (never deleted) and returns the name it was given. Takes the
     * conversation's lock. The record's own name is free afterwards: the conversation reads as absent.
     */
    quarantineDamaged(sessionId) {
        return this.withLock(sessionId, () => {
            const probe = this.probe(sessionId);
            if (probe.state === 'unreadable')
                throw new ConversationUnreadableError(sessionId, path.basename(probe.file), probe.reason);
            return probe.state === 'damaged' ? path.basename(this.moveAside(probe.file)) : undefined;
        });
    }
    moveAside(file) {
        const stamp = new Date().toISOString().replace(/[-:.]/g, '');
        for (let n = 0;; n++) {
            const target = `${file}.damaged-${stamp}${n ? `-${n}` : ''}`;
            if (fs.existsSync(target))
                continue;
            for (let attempt = 0;; attempt++) {
                try {
                    fs.renameSync(file, target);
                    return target;
                }
                catch (err) {
                    const code = err.code;
                    if ((code === 'EPERM' || code === 'EBUSY' || code === 'EACCES') && attempt < 8) {
                        sleepSync(15 * (attempt + 1));
                        continue;
                    }
                    throw err;
                }
            }
        }
    }
    /**
     * A plain id (only [A-Za-z0-9_-]) is filed under the very name an old-mapping id used for its record ("alias/a" was filed as
     * alias_a.json, and so is the id "alias_a"). When the file at this id's own name holds the old-mapping record of another id,
     * that record is moved to the other id's own name first (or, when that name is taken, aside), so saving never overwrites it.
     */
    clearOtherIdsOldNameFile(filePath, sessionId) {
        const read = this.readText(filePath);
        if (read.kind !== 'text')
            return;
        let other;
        try {
            other = JSON.parse(read.text)?.sessionId;
        }
        catch {
            return;
        }
        if (typeof other !== 'string' || other === sessionId)
            return;
        let ownName;
        try {
            ownName = path.join(this.storeDir, `${conversationFileStem(other)}.json`);
        }
        catch {
            return;
        }
        if (ownName === filePath)
            return;
        if (fs.existsSync(ownName))
            fs.renameSync(filePath, `${filePath}.superseded-${new Date().toISOString().replace(/[-:.]/g, '')}`);
        else
            fs.renameSync(filePath, ownName);
    }
    /** Reads one file: missing, refused by the file system (after a few tries when it is only busy), or its text. */
    readText(file) {
        for (let attempt = 0;; attempt++) {
            try {
                return { kind: 'text', text: fs.readFileSync(file, 'utf8') };
            }
            catch (err) {
                const code = err.code;
                if (code === 'ENOENT' || code === 'ENOTDIR')
                    return { kind: 'absent' };
                if ((code === 'EPERM' || code === 'EBUSY' || code === 'EACCES') && attempt < 8) {
                    sleepSync(15 * (attempt + 1));
                    continue;
                }
                return { kind: 'unreadable', reason: `${code || 'error'}: ${err.message}` };
            }
        }
    }
    /**
     * What is on disk for one id: absent, ok, damaged (there, but it does not parse, fails the shape check, or names another id
     * than its file name claims) or unreadable (the file system refused). The new file name is looked up first, then the one the
     * store used before ids were encoded. A record found under the old name that belongs to another id is not this id's.
     */
    probe(sessionId) {
        const stem = conversationFileStem(sessionId);
        const oldStem = legacyBaseName(sessionId);
        const files = [path.join(this.storeDir, `${stem}.json`)];
        if (oldStem !== stem)
            files.push(path.join(this.storeDir, `${oldStem}.json`));
        for (const file of files) {
            const read = this.readText(file);
            if (read.kind === 'absent')
                continue;
            if (read.kind === 'unreadable')
                return { state: 'unreadable', file, reason: read.reason };
            const parsed = this.parseRecord(read.text);
            if ('damaged' in parsed)
                return { state: 'damaged', file, reason: parsed.damaged };
            if (parsed.data.sessionId === sessionId)
                return { state: 'ok', data: parsed.data, file };
            // the record of another id that this file name rightfully belongs to (an old-mapping name is shared by several ids):
            // no concern of this id
            if (this.namesFile(parsed.data.sessionId, file))
                continue;
            return {
                state: 'damaged',
                file,
                reason: `the record names conversation '${parsed.data.sessionId}', which does not own this file name (on a file system that ignores letter case, ids that differ only in case share a file)`,
            };
        }
        return { state: 'absent' };
    }
    /** How a record's own id relates to the file it is in: its new name, its old-mapping name, or neither. */
    namesFile(recordId, file) {
        const name = path.basename(file);
        try {
            if (`${conversationFileStem(recordId)}.json` === name)
                return 'new';
        }
        catch { /* an id that is not allowed cannot own a file name */ }
        return `${legacyBaseName(recordId)}.json` === name ? 'old' : undefined;
    }
    /** The text of a record as a record: parsed, shape-checked, its variable references decoded. Or why it is damaged. */
    parseRecord(text) {
        let parsed;
        try {
            parsed = JSON.parse(text);
        }
        catch (err) {
            return { damaged: `it is not valid JSON: ${err.message}` };
        }
        const problem = recordShapeProblem(parsed);
        if (problem)
            return { damaged: problem };
        const data = parsed;
        try {
            if (data.build?.env) {
                data.build = {
                    ...data.build,
                    env: (0, secret_refs_1.decodeEnvRefs)(data.build.env, Object.keys(data.build.env)),
                };
            }
            if (data.build)
                data.build = decodeMcpEnvFromDisk(data.build);
            // a record saved under the engine's former name: its variable names and state paths are read in the new ones
            if (data.build)
                data.build = (0, legacy_name_1.convertLegacyRecord)(data.build);
            if (data.binding)
                data.binding = (0, legacy_name_1.convertLegacyRecord)(data.binding);
        }
        catch (err) {
            return { damaged: `its stored settings cannot be read: ${err.message}` };
        }
        return { data };
    }
    /**
     * One id, three outcomes: undefined (absent), the record, or a thrown error. A record that is there but cannot be used throws
     * ConversationDamagedError (conversation_damaged; the file is left exactly as it is) and one the file system refused throws
     * ConversationUnreadableError (conversation_unreadable). An id that cannot be a conversation id throws invalid_input.
     */
    loadSessionData(sessionId) {
        const found = this.probe(sessionId);
        if (found.state === 'ok')
            return found.data;
        if (found.state === 'damaged')
            throw new ConversationDamagedError(sessionId, path.basename(found.file), found.reason);
        if (found.state === 'unreadable')
            throw new ConversationUnreadableError(sessionId, path.basename(found.file), found.reason);
        return undefined;
    }
    async restoreSession(router, sessionId, current) {
        const inMemory = router.getSession(sessionId);
        if (inMemory) {
            const disk = this.loadSessionData(sessionId);
            if (disk?.closed) {
                await router.closeSession(sessionId);
                throw new Error(`Conversational session '${sessionId}' is already closed.`);
            }
            if (!current) {
                this.trackSession(inMemory);
                return inMemory;
            }
            const existingBinding = computeSessionBinding(inMemory.build, router);
            const desiredBinding = computeSessionBinding(current.build, router);
            if (bindingsMatch(existingBinding, desiredBinding)) {
                if (current.build.env) {
                    const marker = inMemory.build.env?.[child_env_1.SESSION_MARKER_ENV];
                    inMemory.build.env = {
                        ...(marker ? { [child_env_1.SESSION_MARKER_ENV]: marker } : {}),
                        ...current.build.env,
                    };
                }
                this.trackSession(inMemory);
                return inMemory;
            }
            throw Object.assign(new Error('Conversation binding changed; exact continuation is unavailable'), { code: 'exact_session_unavailable' });
        }
        const data = this.loadSessionData(sessionId);
        if (!data) {
            throw new Error(`Conversational session '${sessionId}' was not found in session store.`);
        }
        if (data.closed) {
            throw new Error(`Conversational session '${sessionId}' is already closed.`);
        }
        if (current) {
            const savedBinding = computeSessionBinding(data.build, router);
            if (data.binding?.metadata && Object.keys(savedBinding.metadata).length === 0) {
                savedBinding.metadata = data.binding.metadata;
            }
            const desiredBinding = computeSessionBinding(current.build, router);
            if (!bindingsMatch(savedBinding, desiredBinding)) {
                throw Object.assign(new Error('Conversation binding changed; exact continuation is unavailable'), { code: 'exact_session_unavailable' });
            }
        }
        const effectiveBuild = current?.build?.env !== undefined
            ? {
                ...data.build,
                env: {
                    ...(data.build.env?.[child_env_1.SESSION_MARKER_ENV]
                        ? { [child_env_1.SESSION_MARKER_ENV]: data.build.env[child_env_1.SESSION_MARKER_ENV] }
                        : {}),
                    ...current.build.env,
                },
            }
            : data.build;
        const session = await router.openSession(effectiveBuild);
        session.restorePersistedState(data.sessionId, data.providerSessionId, data.history, data.deliveryUncertain === true);
        this.trackedRevisions.set(session, data.revision ?? 1);
        this.trackSession(session);
        return session;
    }
    /**
     * Every record in the store, in two lists: the healthy ones (newest first) and the ones that cannot be listed as a
     * conversation, each with its file and the reason. A damaged or unreadable file is never skipped silently, never changed and
     * never deleted by listing.
     */
    inventory(includeClosed = false) {
        const result = { sessions: [], damaged: [] };
        if (!fs.existsSync(this.storeDir))
            return result;
        const byId = new Map();
        for (const file of fs.readdirSync(this.storeDir).filter((f) => f.endsWith('.json')).sort()) {
            const full = path.join(this.storeDir, file);
            const read = this.readText(full);
            if (read.kind === 'absent')
                continue; // gone since the directory was read
            if (read.kind === 'unreadable') {
                result.damaged.push({ state: 'unreadable', file, reason: read.reason });
                continue;
            }
            let parsed;
            let problem;
            try {
                parsed = JSON.parse(read.text);
                problem = recordShapeProblem(parsed);
            }
            catch (err) {
                problem = `it is not valid JSON: ${err.message}`;
            }
            if (problem) {
                result.damaged.push({ state: 'damaged', file, reason: problem });
                continue;
            }
            const data = parsed;
            const owner = this.namesFile(data.sessionId, full);
            if (!owner) {
                result.damaged.push({
                    state: 'damaged',
                    file,
                    conversationId: data.sessionId,
                    reason: `the record names conversation '${data.sessionId}', which does not own this file name`,
                });
                continue;
            }
            // one conversation filed under both its new and its old name: the new name is the record
            const seen = byId.get(data.sessionId);
            if (!seen || (owner === 'new' && !seen.ownName))
                byId.set(data.sessionId, { data, ownName: owner === 'new' });
        }
        for (const { data } of byId.values())
            if (includeClosed || !data.closed)
                result.sessions.push(data);
        result.sessions.sort((a, b) => String(b.updatedAt || '').localeCompare(String(a.updatedAt || '')));
        return result;
    }
    /** The healthy records only (see inventory for the ones that cannot be listed). */
    listSessions(includeClosed = false) {
        return this.inventory(includeClosed).sessions;
    }
    markClosed(sessionId) {
        return this.withLock(sessionId, () => {
            const found = this.probe(sessionId);
            if (found.state === 'damaged')
                throw new ConversationDamagedError(sessionId, path.basename(found.file), found.reason);
            if (found.state === 'unreadable')
                throw new ConversationUnreadableError(sessionId, path.basename(found.file), found.reason);
            if (found.state === 'absent')
                return false;
            const data = found.data;
            const filePath = this.getFilePath(sessionId);
            if (data.closed && found.file === filePath)
                return true;
            this.clearOtherIdsOldNameFile(filePath, sessionId);
            data.build = encodeBuildEnvForDisk(data.build);
            data.closed = true;
            data.revision = (data.revision ?? 0) + 1;
            data.updatedAt = new Date().toISOString();
            atomicWriteSessionFile(this.storeDir, filePath, data);
            if (found.file !== filePath)
                try {
                    fs.unlinkSync(found.file);
                }
                catch { /* a stale copy under the old name */ }
            return true;
        });
    }
    /**
     * Removes the record. A damaged record is not deleted but moved aside (as <file>.damaged-<timestamp>), so a repair is
     * still possible; either way the conversation is gone from the store and this returns true.
     */
    deleteSessionFile(sessionId) {
        return this.withLock(sessionId, () => {
            let removed = false;
            for (let pass = 0; pass < 2; pass++) {
                const found = this.probe(sessionId);
                if (found.state === 'absent')
                    break;
                if (found.state === 'unreadable')
                    throw new ConversationUnreadableError(sessionId, path.basename(found.file), found.reason);
                if (found.state === 'damaged')
                    this.moveAside(found.file);
                else
                    fs.unlinkSync(found.file);
                removed = true;
            }
            return removed;
        });
    }
    getFilePath(sessionId) {
        return path.join(this.storeDir, `${conversationFileStem(sessionId)}.json`);
    }
}
exports.PersistentSessionStore = PersistentSessionStore;
/** Why a parsed record is not a conversation record, or undefined when it is. Only what the store itself relies on is checked. */
function recordShapeProblem(parsed) {
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed))
        return 'it is not a JSON object';
    const r = parsed;
    if (typeof r.sessionId !== 'string' || r.sessionId === '')
        return 'it has no conversation id';
    if (typeof r.provider !== 'string')
        return 'it has no provider';
    if (!r.build || typeof r.build !== 'object' || Array.isArray(r.build))
        return 'it has no build';
    if (!Array.isArray(r.history))
        return 'its history is not a list';
    if (r.revision !== undefined && !(Number.isInteger(r.revision) && r.revision >= 1))
        return 'its revision is not a whole number from 1';
    if (r.deliveryUncertain !== undefined && typeof r.deliveryUncertain !== 'boolean')
        return 'its delivery uncertainty flag is not true or false';
    if (r.closed !== undefined && typeof r.closed !== 'boolean')
        return 'its closed flag is not true or false';
    for (const key of ['createdAt', 'updatedAt'])
        if (r[key] !== undefined && typeof r[key] !== 'string')
            return `its ${key} is not text`;
    return undefined;
}
/** The file name stem the store has always used: every byte outside [A-Za-z0-9_-] becomes "_". Also names the lock. */
function legacyBaseName(sessionId) {
    return sessionId.replace(/[^a-zA-Z0-9_-]/g, '_');
}
//# sourceMappingURL=session-store.js.map