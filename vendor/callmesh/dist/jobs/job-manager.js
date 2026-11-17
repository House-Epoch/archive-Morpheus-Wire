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
exports.JobManager = exports.JOB_STATES = exports.PreSubmissionJobError = void 0;
exports.jobAdmissionDir = jobAdmissionDir;
exports.isTerminalState = isTerminalState;
const state_root_1 = require("../process/state-root");
const legacy_name_1 = require("../migration/legacy-name");
const crypto = __importStar(require("crypto"));
const fs = __importStar(require("fs"));
const path = __importStar(require("path"));
const child_process_1 = require("child_process");
const verified_process_1 = require("../process/verified-process");
const contained_context_1 = require("../process/contained-context");
const policy_evidence_1 = require("../process/policy-evidence");
const codex_1 = require("../providers/codex");
const admission_1 = require("../ops/admission");
const room_progress_1 = require("../rooms/room-progress");
const session_store_1 = require("../operators/session-store");
/** Trusted executor wrapper for a failure proved to precede provider submission. */
class PreSubmissionJobError extends Error {
    cause;
    constructor(cause) {
        super(cause instanceof Error ? cause.message : String(cause));
        this.cause = cause;
        this.name = 'PreSubmissionJobError';
    }
}
exports.PreSubmissionJobError = PreSubmissionJobError;
/**
 * How a job's failure is recorded. A conversation store error (a stale revision, a damaged record, a busy lock, a bad id) keeps
 * its own code and facts, so a job that sends into a conversation fails with the same code the command and MCP answer; any other
 * failure is an executor_error.
 */
function executorFailure(err) {
    if (err instanceof session_store_1.ConversationStoreError)
        return { code: err.code, message: err.message, ...(err.details ? { details: err.details } : {}) };
    return { code: 'executor_error', message: err instanceof Error ? err.message : String(err) };
}
/** Every state a job can be in; the last four are terminal. */
exports.JOB_STATES = ['queued', 'running', 'done', 'failed', 'cancelled', 'interrupted'];
/** Keep the standard room/job kernel shared, while isolating explicitly named job directories. */
function jobAdmissionDir(stateDir) {
    const directory = path.resolve(stateDir);
    return path.basename(directory).toLowerCase() === 'jobs'
        ? path.join(path.dirname(directory), 'rooms', 'admissions')
        : path.join(directory, '.admissions');
}
const TAKEOVER_LOCK_STALE_MS = 10_000;
const TERMINAL = ['done', 'failed', 'cancelled', 'interrupted'];
const TAIL_CHARS = 2000;
/** Raw output held in memory per running job, for a live `job log` in the process that runs it */
const LIVE_TAIL_CHARS = 64 * 1024;
const PROGRESS_MAX_LINES = 200;
const PROGRESS_LINE_CHARS = 200;
/** A line is redacted whole, so it is held until its line break; past this length the rest is dropped */
const PENDING_LINE_MAX = 8000;
function payloadSecrets(payload) {
    const p = payload && typeof payload === 'object' ? payload : undefined;
    const maps = [p?.env];
    // the environment of each MCP server the job loads is a secret too
    if (p?.mcpServers && typeof p.mcpServers === 'object')
        for (const spec of Object.values(p.mcpServers))
            maps.push(spec?.env);
    return maps.flatMap((env) => env && typeof env === 'object' ? Object.values(env).filter((v) => typeof v === 'string' && v.length >= 6) : []);
}
function tailOf(text, tailBytes) {
    const buf = Buffer.from(text, 'utf8');
    const len = Math.min(buf.length, Math.max(0, Number.isFinite(tailBytes) ? tailBytes : 0));
    return buf.subarray(buf.length - len).toString('utf8');
}
const RECORD_THROTTLE_MS = 500;
const DEFAULT_IDLE_MS = 10 * 60 * 1000;
const DEFAULT_MAX_MS = 2 * 60 * 60 * 1000;
function isTerminalState(state) {
    return TERMINAL.includes(state);
}
function sleepSync(ms) {
    Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, ms);
}
function sleep(ms) {
    return new Promise((resolve) => setTimeout(resolve, ms));
}
function pidAlive(pid) {
    if (!pid || pid <= 0)
        return false;
    try {
        process.kill(pid, 0);
        return true;
    }
    catch (err) {
        return err.code === 'EPERM';
    }
}
function makeJobId() {
    const d = new Date();
    const p = (n) => String(n).padStart(2, '0');
    const stamp = `${d.getUTCFullYear()}${p(d.getUTCMonth() + 1)}${p(d.getUTCDate())}` +
        `${p(d.getUTCHours())}${p(d.getUTCMinutes())}${p(d.getUTCSeconds())}`;
    return `job-${stamp}-${crypto.randomBytes(3).toString('hex')}`;
}
function stableJson(value) {
    if (value === null || typeof value !== 'object')
        return JSON.stringify(value ?? null);
    if (Array.isArray(value))
        return '[' + value.map(stableJson).join(',') + ']';
    const obj = value;
    return '{' + Object.keys(obj).filter((k) => obj[k] !== undefined).sort().map((k) => JSON.stringify(k) + ':' + stableJson(obj[k])).join(',') + '}';
}
function sha256Hex(text) {
    return crypto.createHash('sha256').update(text, 'utf8').digest('hex');
}
function idempotencyError(key, jobId) {
    return Object.assign(new Error(`Idempotency key ${key} was already used for a different job (${jobId}).`), { code: 'idempotency_conflict' });
}
class JobManager {
    stateDir;
    spawnWorker;
    heartbeatMs;
    staleAfterMs;
    stopGraceMs;
    executors = new Map();
    validators = new Map();
    liveOutput = new Map();
    constructor(opts = {}) {
        this.stateDir =
            opts.stateDir ||
                path.join((0, state_root_1.defaultStateRoot)(), 'jobs');
        this.heartbeatMs = opts.heartbeatMs ?? 2000;
        this.staleAfterMs = opts.staleAfterMs ?? 15000;
        this.stopGraceMs =
            opts.stopGraceMs !== undefined && Number.isFinite(opts.stopGraceMs) && opts.stopGraceMs >= 0
                ? opts.stopGraceMs
                : Math.max(2000, this.heartbeatMs);
        this.spawnWorker =
            opts.spawnWorker ||
                ((jobId) => {
                    const child = (0, child_process_1.spawn)(process.execPath, [path.resolve(__dirname, '..', 'cli', 'index.js'), 'job', 'run', jobId], { detached: true, stdio: 'ignore', windowsHide: true, env: (0, legacy_name_1.withoutFormerVariables)(process.env) });
                    child.on('error', () => undefined);
                    child.unref();
                });
    }
    /**
     * `validate`, when given, checks a payload at start (before anything is stored or launched) and throws to refuse it:
     * the library door of a job is held to the same checks as the command, HTTP and MCP.
     */
    registerKind(kind, executor, validate) {
        this.executors.set(kind, executor);
        if (validate)
            this.validators.set(kind, validate);
        else
            this.validators.delete(kind);
    }
    kinds() {
        return [...this.executors.keys()];
    }
    start(input) {
        if (!this.executors.has(input.kind)) {
            throw new Error(`Unknown job kind '${input.kind}'. Known kinds: ${this.kinds().join(', ') || '(none)'}`);
        }
        this.validators.get(input.kind)?.(input.payload);
        fs.mkdirSync(this.stateDir, { recursive: true });
        const jobId = makeJobId();
        const idempotencyKey = typeof input.idempotencyKey === 'string' && input.idempotencyKey.trim() ? input.idempotencyKey.trim() : undefined;
        const idempotencyDigest = idempotencyKey ? sha256Hex(stableJson(input.payload)) : undefined;
        if (idempotencyKey) {
            const first = this.claimIdempotencyKey(idempotencyKey, { jobId, kind: input.kind, digest: idempotencyDigest });
            // a retry under the same key is answered with the first job's record, marked as such (R10)
            if (first)
                return { ...first, deduplicated: true };
        }
        const record = {
            id: jobId,
            kind: input.kind,
            label: input.label,
            payload: input.payload,
            state: 'queued',
            createdAt: new Date().toISOString(),
            outputBytes: 0,
            outputTail: '',
            idleTimeoutMs: input.idleTimeoutMs && input.idleTimeoutMs > 0 ? input.idleTimeoutMs : DEFAULT_IDLE_MS,
            maxDurationMs: input.maxDurationMs && input.maxDurationMs > 0 ? input.maxDurationMs : DEFAULT_MAX_MS,
        };
        if (idempotencyKey) {
            record.idempotencyKey = idempotencyKey;
            record.idempotencyDigest = idempotencyDigest;
        }
        this.writeRecord(record);
        input.onRecord?.(record.id);
        try {
            this.spawnWorker(record.id);
        }
        catch (err) {
            record.state = 'failed';
            record.finishedAt = new Date().toISOString();
            record.error = { code: 'spawn_failed', message: err instanceof Error ? err.message : String(err) };
            this.writeRecord(record);
        }
        return record;
    }
    /**
     * Claims an idempotency key for a new job. Returns undefined when the key is now this job's; returns the first
     * job's record when the key was already used for the same kind and payload; throws idempotency_conflict when it
     * was used for something else. The index is on disk, so the key holds across processes and restarts.
     */
    claimIdempotencyKey(key, mine) {
        const file = path.join(this.stateDir, `idem-${sha256Hex(key)}.json`);
        const deadline = Date.now() + 5000;
        while (Date.now() < deadline) {
            if (this.createExclusive(file, JSON.stringify(mine)))
                return undefined;
            let index;
            let ageMs = 0;
            try {
                ageMs = Date.now() - fs.statSync(file).mtimeMs;
                index = JSON.parse(fs.readFileSync(file, 'utf8'));
            }
            catch {
                index = undefined; // being written this instant, or removed
            }
            const first = index && typeof index.jobId === 'string' ? this.get(index.jobId) : undefined;
            if (index && first) {
                if (index.kind !== mine.kind || index.digest !== mine.digest)
                    throw idempotencyError(key, first.id);
                return first;
            }
            // A missing record is ambiguous: the creator may be delayed or may have crashed.
            // Never recycle its key merely because time passed; that can launch a duplicate.
            if (ageMs > 2000)
                throw Object.assign(new Error('Job start was admitted but its job record is not available; do not retry under a new key until reconciled'), { code: 'outcome_unknown' });
            sleepSync(25);
        }
        throw new Error(`Could not claim idempotency key ${key}; try again.`);
    }
    get(id) {
        const record = this.readRecord(id);
        if (!record)
            return undefined;
        return this.reconcile(record);
    }
    list(opts = {}) {
        let names;
        try {
            names = fs.readdirSync(this.stateDir);
        }
        catch {
            return [];
        }
        const jobs = [];
        for (const name of names) {
            if (!/^job-.*\.json$/.test(name))
                continue;
            const job = this.get(name.slice(0, -'.json'.length));
            if (job && (!opts.state || job.state === opts.state))
                jobs.push(job);
        }
        jobs.sort((a, b) => (a.createdAt === b.createdAt ? (a.id < b.id ? 1 : -1) : a.createdAt < b.createdAt ? 1 : -1));
        return opts.limit && opts.limit > 0 ? jobs.slice(0, opts.limit) : jobs;
    }
    async wait(id, timeoutMs = 25000) {
        const clamped = Math.min(Math.max(Number.isFinite(timeoutMs) ? timeoutMs : 25000, 0), 50000);
        const deadline = Date.now() + clamped;
        let job = this.get(id);
        if (!job)
            throw new Error(`Unknown job '${id}'`);
        while (!isTerminalState(job.state) && Date.now() < deadline) {
            await sleep(Math.min(250, Math.max(1, deadline - Date.now())));
            const next = this.get(id);
            if (!next)
                throw new Error(`Unknown job '${id}'`);
            job = next;
        }
        return { job, finished: isTerminalState(job.state) };
    }
    async requestOwnedTreeStop(id) {
        const record = this.readRecord(id);
        if (!record?.workerPid || record.workerPid === process.pid || !record.workerIdentity)
            return { treeExit: 'unknown', ...(record?.workerPid ? { pid: record.workerPid } : {}) };
        const treeExit = await (0, verified_process_1.terminateVerifiedWindowsTree)(record.workerPid, record.workerIdentity);
        return { treeExit, pid: record.workerPid };
    }
    async cancel(id) {
        let job = this.get(id);
        if (!job)
            throw new Error(`Unknown job '${id}'`);
        if (isTerminalState(job.state))
            return job;
        fs.mkdirSync(this.stateDir, { recursive: true });
        fs.writeFileSync(this.cancelPath(id), new Date().toISOString());
        const deadline = Date.now() + (job.payload?.executionPolicy ? 25000 : 5000);
        while (Date.now() < deadline) {
            await sleep(50);
            const next = this.get(id);
            if (!next)
                break;
            job = next;
            if (isTerminalState(job.state))
                return job;
        }
        const current = this.readRecord(id) || job;
        if (isTerminalState(current.state))
            return current;
        await this.requestOwnedTreeStop(id);
        // A process snapshot does not prove whole-tree exit or workspace reconciliation.
        return { ...current, stopObserved: false };
    }
    /**
     * A job's log. While the job runs in this process: the last 64 KB of its raw output, from memory.
     * Otherwise what is stored: its redacted progress lines and, once it has finished, its result.
     */
    log(id, tailBytes = 20000) {
        const live = this.liveOutput.get(id);
        if (live)
            return tailOf(live.tail, tailBytes);
        const rec = this.readRecord(id);
        if (!rec)
            return '';
        let text = (rec.progressLines || []).map((line) => line + '\n').join('');
        if (isTerminalState(rec.state)) {
            if (rec.error)
                text += `[${rec.state}] ${rec.error.code}: ${rec.error.message}\n`;
            if (rec.result !== undefined) {
                const result = typeof rec.result === 'string' ? rec.result : JSON.stringify(rec.result, null, 2);
                text += `[${rec.state}] result:\n${result}\n`;
            }
        }
        return tailOf(text, tailBytes);
    }
    /** Turns finished lines of raw output into stored progress lines: whole line redacted, then cut short. */
    takeProgress(rec, live, chunk, final = false) {
        let text = chunk;
        if (live.skipping) {
            const at = text.search(/[\r\n]/);
            if (at < 0)
                return;
            text = text.slice(at);
            live.skipping = false;
        }
        live.pending += text;
        const lastBreak = Math.max(live.pending.lastIndexOf('\n'), live.pending.lastIndexOf('\r'));
        let ready = final ? live.pending : lastBreak >= 0 ? live.pending.slice(0, lastBreak) : '';
        live.pending = final ? '' : lastBreak >= 0 ? live.pending.slice(lastBreak + 1) : live.pending;
        if (live.pending.length > PENDING_LINE_MAX) {
            // No line break in sight. Keep the start up to its last whole word, so nothing is redacted in halves.
            const head = live.pending.slice(0, PENDING_LINE_MAX);
            const cut = head.search(/\s\S*$/);
            ready += '\n' + (cut > 0 ? head.slice(0, cut) : `[${PENDING_LINE_MAX}+ characters without a line break]`);
            live.pending = '';
            live.skipping = true;
        }
        const lines = rec.progressLines || (rec.progressLines = []);
        for (const raw of ready.split(/[\r\n]+/)) {
            const line = (0, room_progress_1.oneLine)((0, room_progress_1.redactSecrets)(raw, live.secrets), PROGRESS_LINE_CHARS);
            if (line)
                lines.push(line);
        }
        if (lines.length > PROGRESS_MAX_LINES)
            lines.splice(0, lines.length - PROGRESS_MAX_LINES);
        rec.outputTail = lines.map((line) => line + '\n').join('').slice(-TAIL_CHARS);
    }
    async runWorker(id) {
        const loaded = this.readRecord(id);
        if (!loaded)
            throw new Error(`Unknown job '${id}'`);
        if (isTerminalState(loaded.state))
            return loaded;
        // Only one worker may run a job, across every JobManager and process sharing this stateDir.
        const claimToken = this.claimJob(id);
        if (!claimToken)
            return this.readRecord(id) || loaded;
        try {
            // Re-read under the claim: the previous holder may have finished between our read and our claim.
            const rec = this.readRecord(id);
            if (!rec)
                throw new Error(`Unknown job '${id}'`);
            if (isTerminalState(rec.state))
                return rec;
            if (rec.state === 'running')
                return this.finish(rec, 'interrupted', undefined, { code: 'outcome_unknown', message: 'Worker was lost after execution began; do not replay without reconciliation' });
            return await this.runClaimed(rec);
        }
        finally {
            this.releaseClaim(id, claimToken);
        }
    }
    async runClaimed(rec) {
        const id = rec.id;
        const executor = this.executors.get(rec.kind);
        const startMs = Date.now();
        rec.state = 'running';
        rec.startedAt = new Date(startMs).toISOString();
        rec.heartbeatAt = rec.startedAt;
        rec.workerPid = process.pid;
        this.writeRecord(rec);
        const identityPromise = (0, verified_process_1.captureSelfWindowsIdentity)().then(identity => { rec.workerIdentity = identity; return identity; });
        const live = { tail: '', pending: '', skipping: false, secrets: payloadSecrets(rec.payload) };
        this.liveOutput.set(id, live);
        if (!executor) {
            return this.finish(rec, 'failed', undefined, {
                code: 'executor_error',
                message: `No executor registered for job kind '${rec.kind}'`,
            });
        }
        const controller = new AbortController();
        let abortReason;
        let lastOutputMs = startMs;
        let lastWriteMs = 0;
        let lastHeartbeatMs = startMs;
        let dirty = false;
        let stopped = false;
        let rejectAbort;
        const abortPromise = new Promise((_, reject) => {
            rejectAbort = reject;
        });
        abortPromise.catch(() => undefined);
        const abortWith = (state, code, message) => {
            if (abortReason)
                return;
            abortReason = { state, error: { code, message } };
            controller.abort();
            rejectAbort?.(abortReason);
        };
        const flush = () => {
            if (!dirty)
                return;
            dirty = false;
            lastWriteMs = Date.now();
            this.writeRecord(rec);
        };
        const onOutput = (chunk) => {
            if (stopped || !chunk)
                return;
            const now = Date.now();
            // The raw chunk stays in memory; only redacted progress lines reach the record on disk.
            live.tail = (live.tail + chunk).slice(-LIVE_TAIL_CHARS);
            this.takeProgress(rec, live, chunk);
            rec.outputBytes += Buffer.byteLength(chunk);
            rec.lastOutputAt = new Date(now).toISOString();
            lastOutputMs = now;
            dirty = true;
            if (now - lastWriteMs >= RECORD_THROTTLE_MS)
                flush();
        };
        const tickMs = Math.max(5, Math.min(this.heartbeatMs, 100));
        const timer = setInterval(() => {
            if (stopped)
                return;
            const now = Date.now();
            // Once a stop is under way only the heartbeat keeps going, until the executor settles.
            if (!abortReason) {
                if (fs.existsSync(this.cancelPath(id))) {
                    abortWith('cancelled', 'cancelled', 'Job cancelled');
                    return;
                }
                if (now - startMs >= rec.maxDurationMs) {
                    abortWith('failed', 'max_duration', `Job ran longer than ${rec.maxDurationMs} ms`);
                    return;
                }
                if (now - lastOutputMs >= rec.idleTimeoutMs) {
                    abortWith('failed', 'idle_timeout', `No output for ${rec.idleTimeoutMs} ms`);
                    return;
                }
            }
            if (now - lastHeartbeatMs >= this.heartbeatMs) {
                lastHeartbeatMs = now;
                rec.heartbeatAt = new Date(now).toISOString();
                dirty = true;
                flush();
            }
        }, tickMs);
        try {
            const policy = rec.payload?.executionPolicy;
            if (rec.payload?.opstead) {
                const observed = await (0, policy_evidence_1.policyEvidence)(() => new codex_1.CodexProviderDriver().discover());
                if (!observed.available || observed.evidenceRef !== policy?.evidence?.evidenceRef)
                    throw Object.assign(new Error('Policy evidence changed before execution'), { code: 'capability_unavailable' });
            }
            const contained = policy && (rec.kind === 'call' || rec.kind === 'room_turn' || rec.kind === 'room_final_turn') ? { observations: [], launched: 0 } : undefined;
            if (contained && rec.payload?.opstead) {
                const payload = rec.payload;
                contained.beforeSpawn = () => { const app = payload.applicationFence, work = payload.holdEvidence; if (!app || !work)
                    throw new Error('Scoped job launch evidence is missing'); new admission_1.AdmissionStore(jobAdmissionDir(this.stateDir)).assertJobLaunch(id, app.applicationId, app.generation, work, app.parent); };
            }
            rec.delivery = 'may_have_been_sent';
            this.writeRecord(rec);
            const invoke = () => Promise.resolve(executor(rec.payload, { jobId: id, signal: controller.signal, onOutput }));
            const run = contained ? (0, contained_context_1.withContainedExecution)(contained, invoke) : invoke();
            const persistContained = () => {
                if (contained && contained.launched > 0 && contained.observations.length === contained.launched && contained.observations.every(o => o.status === 'empty') && rec.workerIdentity) {
                    const store = new admission_1.AdmissionStore(jobAdmissionDir(this.stateDir));
                    store.recordContainedJobProof(id, contained.observations, process.pid, rec.workerIdentity, contained.launched);
                }
            };
            const settled = run.then(() => true, () => true);
            let result;
            try {
                result = await Promise.race([run, abortPromise]);
            }
            catch (err) {
                if (!abortReason) {
                    return this.finish(rec, 'failed', undefined, err instanceof PreSubmissionJobError ? executorFailure(err.cause) : { code: 'outcome_unknown', message: `Executor failed after delivery may have begun: ${executorFailure(err).message}` });
                }
                // Stopped by a timeout or cancel. The signal is aborted; wait for the executor to actually
                // settle before reporting a terminal state, so nothing it does lands after that report.
                // Whatever it returns from here on is discarded.
                const stop = abortReason;
                const observed = await this.settledWithin(settled, contained ? Math.max(this.stopGraceMs, 20000) : this.stopGraceMs);
                rec.stopObserved = observed;
                if (observed && contained) {
                    await identityPromise;
                    persistContained();
                }
                return this.finish(rec, stop.state, undefined, observed
                    ? stop.error
                    : {
                        code: stop.error.code,
                        message: `${stop.error.message}; the executor had not stopped after ${this.stopGraceMs} ms ` +
                            '(stop was not observed, it may still be running)',
                    });
            }
            if (contained) {
                await identityPromise;
                persistContained();
            }
            rec.delivery = 'terminal_committed';
            return this.finish(rec, 'done', result);
        }
        catch (err) {
            // executor threw synchronously
            return this.finish(rec, 'failed', undefined, rec.delivery === 'may_have_been_sent' ? { code: 'outcome_unknown', message: `Executor failed after delivery may have begun: ${executorFailure(err).message}` } : executorFailure(err));
        }
        finally {
            stopped = true;
            clearInterval(timer);
        }
    }
    // ---- internals ----
    finish(rec, state, result, error) {
        const live = this.liveOutput.get(rec.id);
        if (live) {
            this.takeProgress(rec, live, '', true);
            this.liveOutput.delete(rec.id);
        }
        rec.state = state;
        rec.finishedAt = new Date().toISOString();
        rec.heartbeatAt = rec.finishedAt;
        if (result !== undefined)
            rec.result = result;
        if (error)
            rec.error = error;
        this.writeRecord(rec);
        try {
            fs.unlinkSync(this.cancelPath(rec.id));
        }
        catch {
            // no cancel file
        }
        return rec;
    }
    reconcile(record) {
        if (record.state !== 'queued' && record.state !== 'running')
            return record;
        const now = Date.now();
        let lost = false;
        if (record.workerPid) {
            const beat = Date.parse(record.heartbeatAt || record.startedAt || record.createdAt);
            lost = now - beat > this.staleAfterMs && !pidAlive(record.workerPid);
        }
        else if (record.state === 'queued') {
            lost = now - Date.parse(record.createdAt) > this.staleAfterMs * 2;
        }
        else {
            lost = now - Date.parse(record.heartbeatAt || record.createdAt) > this.staleAfterMs;
        }
        if (!lost)
            return record;
        // Re-read: the worker may have finished between our read and now.
        const fresh = this.readRecord(record.id) || record;
        if (fresh.state !== 'queued' && fresh.state !== 'running')
            return fresh;
        fresh.state = 'interrupted';
        fresh.finishedAt = new Date().toISOString();
        fresh.error = fresh.startedAt ? { code: 'outcome_unknown', message: 'Worker was lost after execution began; do not replay without reconciliation' } : { code: 'worker_lost', message: 'The worker process stopped before the job began' };
        this.writeRecord(fresh);
        return fresh;
    }
    recordPath(id) {
        return path.join(this.stateDir, `${id}.json`);
    }
    cancelPath(id) {
        return path.join(this.stateDir, `${id}.cancel`);
    }
    claimPath(id) {
        return path.join(this.stateDir, `${id}.claim`);
    }
    /** Resolves true when `settled` resolves within `ms`, false when the wait runs out first. */
    settledWithin(settled, ms) {
        return new Promise((resolve) => {
            const timer = setTimeout(() => resolve(false), ms);
            void settled.then(() => {
                clearTimeout(timer);
                resolve(true);
            });
        });
    }
    createExclusive(file, body) {
        try {
            fs.writeFileSync(file, body, { flag: 'wx' });
            return true;
        }
        catch (err) {
            if (err.code === 'EEXIST')
                return false;
            throw err;
        }
    }
    /** 'missing' = no claim file; 'stale' = its holder is gone; 'live' = held by a running process. */
    claimStatus(file) {
        let raw;
        let mtimeMs;
        try {
            mtimeMs = fs.statSync(file).mtimeMs;
            raw = fs.readFileSync(file, 'utf8');
        }
        catch (err) {
            return err.code === 'ENOENT' ? 'missing' : 'live';
        }
        try {
            const claim = JSON.parse(raw);
            if (claim && typeof claim.pid === 'number')
                return pidAlive(claim.pid) ? 'live' : 'stale';
        }
        catch {
            // not valid JSON: either being written right now, or left broken by a crash
        }
        return Date.now() - mtimeMs > TAKEOVER_LOCK_STALE_MS ? 'stale' : 'live';
    }
    /**
     * Takes the exclusive right to run a job. Returns the claim token, or undefined when another
     * live worker already holds the job. A claim whose process is dead is stale and is taken over.
     */
    claimJob(id) {
        fs.mkdirSync(this.stateDir, { recursive: true });
        const file = this.claimPath(id);
        const token = crypto.randomBytes(12).toString('hex');
        const claim = { pid: process.pid, token, at: new Date().toISOString() };
        const body = JSON.stringify(claim);
        if (this.createExclusive(file, body))
            return token;
        let status = this.claimStatus(file);
        if (status === 'missing') {
            // released between our two calls
            return this.createExclusive(file, body) ? token : undefined;
        }
        if (status === 'live')
            return undefined;
        // Stale claim. Only one taker may replace it, so the swap happens under its own exclusive lock.
        const lock = `${file}.takeover`;
        if (!this.createExclusive(lock, String(process.pid))) {
            let age = 0;
            try {
                age = Date.now() - fs.statSync(lock).mtimeMs;
            }
            catch {
                age = Number.POSITIVE_INFINITY; // lock vanished: try for it again
            }
            if (age <= TAKEOVER_LOCK_STALE_MS)
                return undefined;
            try {
                fs.unlinkSync(lock);
            }
            catch {
                // someone else removed it
            }
            if (!this.createExclusive(lock, String(process.pid)))
                return undefined;
        }
        try {
            status = this.claimStatus(file);
            if (status === 'live')
                return undefined; // another taker got there first
            if (status === 'stale') {
                try {
                    fs.unlinkSync(file);
                }
                catch {
                    // already gone
                }
            }
            return this.createExclusive(file, body) ? token : undefined;
        }
        finally {
            try {
                fs.unlinkSync(lock);
            }
            catch {
                // ignore
            }
        }
    }
    releaseClaim(id, token) {
        const file = this.claimPath(id);
        try {
            const claim = JSON.parse(fs.readFileSync(file, 'utf8'));
            if (claim.token === token)
                fs.unlinkSync(file);
        }
        catch {
            // no claim file, or not ours to remove
        }
    }
    readRecord(id) {
        if (!/^[\w.-]+$/.test(id))
            return undefined;
        const file = this.recordPath(id);
        for (let attempt = 0; attempt < 6; attempt++) {
            try {
                const rec = JSON.parse(fs.readFileSync(file, 'utf8'));
                // a job saved under the engine's former name: its payload is read with the new variable names and state paths
                if (rec.payload && typeof rec.payload === 'object')
                    rec.payload = (0, legacy_name_1.convertLegacyRecord)(rec.payload);
                return rec;
            }
            catch (err) {
                const code = err.code;
                if (code === 'ENOENT' && attempt >= 2 && !fs.existsSync(file))
                    return undefined;
                sleepSync(10 * (attempt + 1));
            }
        }
        return undefined;
    }
    writeRecord(record) {
        fs.mkdirSync(this.stateDir, { recursive: true });
        const file = this.recordPath(record.id);
        const tmp = `${file}.tmp-${process.pid}`;
        fs.writeFileSync(tmp, JSON.stringify(record, null, 2));
        for (let attempt = 0;; attempt++) {
            try {
                fs.renameSync(tmp, file);
                return;
            }
            catch (err) {
                const code = err.code;
                if ((code === 'EPERM' || code === 'EBUSY' || code === 'EACCES') && attempt < 8) {
                    sleepSync(15 * (attempt + 1));
                    continue;
                }
                try {
                    fs.unlinkSync(tmp);
                }
                catch {
                    // ignore
                }
                throw err;
            }
        }
    }
}
exports.JobManager = JobManager;
//# sourceMappingURL=job-manager.js.map