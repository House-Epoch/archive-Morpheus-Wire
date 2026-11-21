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
var __importDefault = (this && this.__importDefault) || function (mod) {
    return (mod && mod.__esModule) ? mod : { "default": mod };
};
Object.defineProperty(exports, "__esModule", { value: true });
exports.START_ENVELOPE = exports.START_PROPERTIES = exports.DEFAULT_PUBLIC_JOB_KINDS = void 0;
exports.createJobSurface = createJobSurface;
const crypto = __importStar(require("crypto"));
const path = __importStar(require("path"));
const fs = __importStar(require("fs"));
const admission_1 = require("../ops/admission");
const provenance_1 = require("../ops/provenance");
const session_store_1 = require("../operators/session-store");
const feature_surface_1 = require("../surface/feature-surface");
const inputs_1 = require("../surface/inputs");
const resolve_1 = require("../selection/resolve");
const conversation_1 = require("../surface/conversation");
const name_directory_1 = require("../names/name-directory");
const registry_1 = require("../ops/registry");
const job_manager_1 = require("./job-manager");
const child_env_1 = require("../process/child-env");
const access_1 = require("../process/access");
const execution_policy_1 = require("../process/execution-policy");
const execution_context_schema_json_1 = __importDefault(require("../process/execution-context.schema.json"));
const workspace_reconcile_1 = require("./workspace-reconcile");
const tokens_1 = require("../auth/tokens");
const opstead_beads_1 = require("../rooms/opstead-beads");
const opstead_coordination_1 = require("../rooms/opstead-coordination");
const policy_evidence_1 = require("../process/policy-evidence");
const PATTERN = 'Start returns at once with a job id. Then call callmesh_job_wait with that id again and again (each wait returns ' +
    'within 50 seconds) until "finished" is true; the result is on the job. A job is stopped only if it prints nothing ' +
    'for the idle limit or runs past the hard limit; a job that keeps producing output keeps running.';
const JOB_STATES = ['queued', 'running', 'done', 'failed', 'cancelled', 'interrupted'];
const USAGE = {
    start: 'Usage: callmesh job start (--provider <p> | --name <alias>) (--prompt "<text>" | --prompt-file <path>) [--system s] ' +
        inputs_1.SELECTION_USAGE + ' [--cd dir] [--media path]... ' + inputs_1.ACCESS_USAGE + ' [--env KEY=VALUE]... ' +
        '[--conversation <conversationId>] [--label l] [--idempotency-key <key>] [--idle-timeout <seconds>] [--max-duration <seconds>]',
    status: 'Usage: callmesh job status --id <id>',
    wait: 'Usage: callmesh job wait --id <id> [--timeout <seconds>]',
    cancel: 'Usage: callmesh job cancel --id <id>',
    list: 'Usage: callmesh job list [--state s] [--limit n]',
    log: 'Usage: callmesh job log --id <id>',
    run: 'Usage: callmesh job run <id>',
    all: 'Usage: callmesh job <start|status|wait|cancel|list|log> ...',
};
function str(v) {
    return typeof v === 'string' && v.length > 0 ? v : undefined;
}
function num(v) {
    if (v === undefined || v === null || v === '')
        return undefined;
    const n = Number(v);
    return Number.isFinite(n) ? n : undefined;
}
function strList(v) {
    if (Array.isArray(v)) {
        const out = v.filter((x) => typeof x === 'string' && x.length > 0);
        return out.length ? out : undefined;
    }
    return typeof v === 'string' && v ? [v] : undefined;
}
/** Job kinds a caller may start directly. Every other kind belongs to a feature and is started only by that feature. */
exports.DEFAULT_PUBLIC_JOB_KINDS = ['call', 'conversation_send', 'session_send'];
/**
 * A job record as shown to a caller. Environment values are the operator's own data for the child process: the
 * record on disk keeps them (the worker reads them there), but nothing callmesh prints or returns shows them.
 */
function hideEnv(job) {
    const payload = job.payload;
    if (!payload || typeof payload !== 'object')
        return job;
    const hide = (env) => Object.fromEntries(Object.keys(env).map((k) => [k, '[hidden]']));
    const out = { ...payload };
    let changed = false;
    if (payload.env && typeof payload.env === 'object') {
        out.env = hide(payload.env);
        changed = true;
    }
    if (payload.mcpServers && typeof payload.mcpServers === 'object') {
        out.mcpServers = Object.fromEntries(Object.entries(payload.mcpServers).map(([n, spec]) => [n, spec && typeof spec === 'object' && spec.env && typeof spec.env === 'object' ? { ...spec, env: hide(spec.env) } : spec]));
        changed = true;
    }
    return changed ? { ...job, payload: out } : job;
}
/** The access controls a stored payload carries (none for a payload written before they existed). */
function pickAccess(payload) {
    return Object.fromEntries(access_1.ACCESS_FIELDS.filter((f) => payload[f] !== undefined).map((f) => [f, payload[f]]));
}
/** Isolation as asked for on a job: true / "true" and false / "false" are honoured, anything else is "not asked". */
function isolatedArg(v) {
    if (v === true || v === 'true')
        return true;
    if (v === false || v === 'false')
        return false;
    return undefined;
}
/**
 * Fills a call job's provider, model, effort, persona (as the system instruction), isolation and environment from a
 * saved name. Anything given explicitly wins; environment is merged key by key.
 */
function applySavedName(args, names) {
    const alias = str(args.name);
    if (!alias)
        return { args };
    if (!names)
        throw new Error('Saved names are not available here, so a job cannot be started by name');
    const entry = names.get(alias);
    if (!entry)
        throw new Error(`Unknown name: ${alias}`);
    if (entry.kind !== 'agent' || !entry.provider) {
        throw new Error(`Name "${entry.alias}" is not an agent that callmesh runs, so it cannot run a job`);
    }
    const explicitEnv = (0, inputs_1.parseEnvObject)(args.env);
    const env = entry.env || explicitEnv ? { ...entry.env, ...explicitEnv } : undefined;
    // the name's model and effort words are the lowest layer of the resolution; what the call gives wins field by field
    return {
        args: {
            ...args,
            provider: str(args.provider) ?? entry.provider,
            systemInstruction: str(args.systemInstruction) ?? entry.persona,
            isolated: isolatedArg(args.isolated) ?? (entry.isolated === false ? false : undefined),
            env,
        },
        savedSelection: (0, name_directory_1.selectionLayer)(entry),
    };
}
/**
 * What a job start takes, once, for every door: the MCP tool lists these, and the command, HTTP and MCP doors refuse any
 * other field (invalid_input). The envelope fields below are accepted besides: the retry key under its other names, the old
 * spelling of the conversation id, and the MCP access token.
 */
const OPSTEAD_JOB_CONTEXT = JSON.parse(JSON.stringify(execution_context_schema_json_1.default));
OPSTEAD_JOB_CONTEXT.properties.effort.description = 'The pinned effort: low, normal, high.';
exports.START_PROPERTIES = {
    applicationId: { type: 'string', minLength: 1, description: 'Application whose dispatch fence controls this job.' },
    opstead: OPSTEAD_JOB_CONTEXT,
    executionPolicy: execution_policy_1.EXECUTION_POLICY_SCHEMA,
    kind: { type: 'string', description: "Job kind: 'call' (default), 'conversation_send', or another registered kind" },
    provider: { type: 'string', description: 'Provider for a call job (claude, codex, agy, grok, kimi)' },
    userInput: { type: 'string', description: 'The prompt' },
    name: { type: 'string', description: 'A saved name (callmesh_name_set): fills provider, model, effort, persona (as the system instruction), isolated and env. Anything given here wins.' },
    systemInstruction: { type: 'string' },
    ...(0, inputs_1.selectionProperties)(),
    cd: { type: 'string', description: 'Working directory' },
    media: { type: 'array', items: { type: 'string' }, description: 'File paths to attach' },
    ...(0, access_1.accessProperties)(),
    env: { type: 'object', additionalProperties: { type: 'string' }, description: 'Extra environment variables for the tool\'s process, as { NAME: "value" }. Values go to the child process only and are never shown back.' },
    conversationId: { type: 'string', description: 'Send into this saved conversation (conversation_send job)' },
    label: { type: 'string', description: 'Short human label' },
    idempotencyKey: { type: 'string', description: 'Your key for this start: a second start with the same key returns the first job\'s record instead of starting another; the same key with a different kind or payload is refused (idempotency_conflict). operationId is accepted as another name for it.' },
    idleTimeoutSeconds: { type: 'number', description: 'Stop the job after this many seconds with no output (default 600)' },
    maxDurationSeconds: { type: 'number', description: 'Hard limit in seconds (default 7200)' },
    payload: { type: 'object', description: 'Raw payload for other job kinds' },
    operationType: { type: 'string', description: 'Operation framing type' },
    operationInstructions: { type: 'string', description: 'Operational rules for the call' },
};
/** Fields every door may send besides the job's own: the retry key's other names, the old conversation id, the MCP token. */
exports.START_ENVELOPE = ['operationKey', 'operationId', 'sessionId', '_token'];
/** What a call job's stored payload holds. The library door (JobManager.start) is held to it at start; a payload read back from disk is not. */
const CALL_PAYLOAD_PROPERTIES = {
    opstead: OPSTEAD_JOB_CONTEXT,
    holdEvidence: { type: 'object', additionalProperties: true },
    applicationFence: { type: 'object', additionalProperties: true },
    executionPolicy: { type: 'object', additionalProperties: true },
    provider: { type: 'string' }, userInput: { type: 'string' }, systemInstruction: { type: 'string' },
    operationType: { type: 'string' }, operationInstructions: { type: 'string' },
    model: { type: 'string' }, effort: { type: 'string' }, selectionContract: { type: 'integer' }, selection: { type: 'object' }, access: { type: 'object' },
    cd: { type: 'string' }, media: { type: 'array', items: { type: 'string' } }, env: { type: 'object', additionalProperties: { type: 'string' } },
    ...(0, access_1.accessProperties)(),
};
function checkCallPayload(payload) {
    const reason = (0, registry_1.checkSchema)(payload, { type: 'object', properties: CALL_PAYLOAD_PROPERTIES }, 'payload');
    if (reason)
        throw new registry_1.OperationError('invalid_input', `job start: ${reason}`);
    (0, access_1.accessFrom)(payload, 'payload');
}
/** Refuses an input field a job start does not define, or a wrong type, with invalid_input naming the field. */
function checkStartInput(input) {
    const envelope = Object.fromEntries(exports.START_ENVELOPE.map((k) => [k, {}]));
    const reason = (0, registry_1.checkSchema)(input, { type: 'object', properties: { ...exports.START_PROPERTIES, ...envelope } }, 'input');
    if (reason)
        throw new registry_1.OperationError('invalid_input', `job start: ${reason}`);
}
async function buildStartInput(rawArgs, publicKinds = exports.DEFAULT_PUBLIC_JOB_KINDS, names, router) {
    // an input field the job start does not define is refused before anything is read or admitted
    checkStartInput(rawArgs);
    const { args, savedSelection } = applySavedName(rawArgs, names);
    // the five selection words, checked by the one reader before anything else happens
    const call = (0, inputs_1.argSelection)(args);
    // the conversation to send into: conversationId, or its old name sessionId (which starts the old kind, session_send)
    const conversationId = (0, conversation_1.pickIdSpelling)(str(args.conversationId), str(args.sessionId), 'conversationId', 'sessionId');
    const kind = str(args.kind) || (conversationId ? (str(args.conversationId) ? 'conversation_send' : 'session_send') : 'call');
    if (!publicKinds.includes(kind)) {
        // e.g. 'room_post' / 'room_turn': started by the room tools, which stamp the sender; a raw payload here would bypass that
        throw new Error(`Job kind '${kind}' cannot be started directly; it is started by its own feature (for a room post use the room tools with background: true).`);
    }
    // the access controls, read by the one reader every door uses, before anything is admitted
    const policy = (0, execution_policy_1.resolveExecutionPolicy)(args.executionPolicy, args);
    if (policy) {
        if (kind !== 'call')
            throw new registry_1.OperationError('capability_unavailable', 'executionPolicy requires a new call job');
        const effective = policy.effective;
        args.sandboxPolicy = effective.sandboxPolicy;
        args.confinement = effective.confinement;
        args.isolated = true;
        args.autoGrantPermissions = false;
        if (effective.processLimits)
            args.maxDurationSeconds = effective.processLimits.maxDurationSeconds;
    }
    const access = (0, access_1.accessFrom)(args, 'job');
    let payload;
    if (kind === 'call') {
        const provider = str(args.provider);
        const userInput = str(args.userInput);
        if (!provider)
            throw new Error('provider is required for a call job');
        if (!userInput)
            throw new Error('userInput is required for a call job');
        // the one resolver, once, now: the job keeps the program's own model and level it resolved to and its receipt, so a retry
        // or a later run launches exactly this even if the model list changes
        // an access request the provider cannot hold exactly is refused now, not when the job runs
        if ((access.toolless || access.sandboxPolicy || access.confinement) && typeof router.assertAccessHonoured === 'function')
            router.assertAccessHonoured((0, access_1.withAccess)({ id: 'job-admission', provider: provider, mode: 'single-call' }, access, 'job'));
        const resolved = await (0, resolve_1.resolveVia)(router, provider, { call, savedName: savedSelection });
        const nativeEffort = resolved.effort.binding === 'option' || resolved.effort.binding === 'config' ? resolved.effort.native : undefined;
        payload = {
            provider,
            ...(args.opstead ? { opstead: JSON.parse(JSON.stringify(args.opstead)) } : {}),
            ...(policy ? { executionPolicy: policy } : {}),
            userInput,
            systemInstruction: str(args.systemInstruction),
            operationType: str(args.operationType),
            operationInstructions: str(args.operationInstructions),
            model: resolved.model,
            effort: nativeEffort,
            selectionContract: 1,
            selection: resolved.receipt,
            // the access the job was admitted with, as the worker will launch it
            ...(typeof router.describeAccess === 'function' ? { access: router.describeAccess((0, access_1.withAccess)({ id: 'job-admission', provider: provider, mode: 'single-call' }, access, 'job')) } : {}),
            cd: str(args.cd),
            media: strList(args.media),
            ...access,
            env: (0, inputs_1.parseEnvObject)(args.env),
        };
    }
    else if (kind === 'conversation_send' || kind === 'session_send') {
        const userInput = str(args.userInput);
        if (!conversationId)
            throw new Error(`conversationId is required for a ${kind} job`);
        if (!userInput)
            throw new Error(`userInput is required for a ${kind} job`);
        if (!(0, resolve_1.selectionIsEmpty)(call) || savedSelection) {
            throw new registry_1.OperationError('invalid_input', 'a conversation keeps the model and level it was opened with; model, weight, family and effort cannot be given when sending into one');
        }
        if (Object.keys(access).length) {
            throw new registry_1.OperationError('invalid_input', `a conversation keeps the access it was opened with; ${Object.keys(access).join(', ')} cannot be given when sending into one`);
        }
        payload = kind === 'session_send'
            ? { sessionId: conversationId, userInput, media: strList(args.media), cd: str(args.cd) }
            : { conversationId, userInput, media: strList(args.media), cd: str(args.cd) };
    }
    else {
        payload = args.payload ?? {};
    }
    const idleS = num(args.idleTimeoutSeconds);
    const maxS = num(args.maxDurationSeconds);
    return {
        kind,
        payload,
        label: str(args.label),
        // one key, three names: idempotencyKey, operationId and operationKey (R10)
        idempotencyKey: str(args.idempotencyKey) || str(args.operationId) || str(args.operationKey),
        idleTimeoutMs: idleS && idleS > 0 ? Math.round(idleS * 1000) : undefined,
        maxDurationMs: maxS && maxS > 0 ? Math.round(maxS * 1000) : undefined,
    };
}
function createJobSurface(router, jobs = new job_manager_1.JobManager(), opts = {}) {
    const admissions = opts.admissions || new admission_1.AdmissionStore((0, job_manager_1.jobAdmissionDir)(jobs.stateDir));
    const beadsSource = opts.beadsSource || new opstead_beads_1.BeadsCliSource(process.env.OPSTEAD_BEADS_EXECUTABLE || 'bd', process.env.OPSTEAD_BEADS_CWD || 'D:/Luna Portal/Luna');
    const evidence = opts.policyEvidence || (() => (0, policy_evidence_1.policyEvidence)(async () => { const driver = router.getProvider('codex'); return driver.discover(); }));
    const start = async (args) => {
        const token = str(args._token) || process.env.CALLMESH_TOKEN;
        let claims;
        if (token)
            claims = (0, tokens_1.verifyToken)(path.join(path.dirname(jobs.stateDir), 'rooms'), token);
        let parent;
        let applicationId = str(args.applicationId);
        if (claims?.parentRoom) {
            if (!claims.actions.includes('job:start') && !claims.actions.includes('*'))
                throw Object.assign(new Error('Turn token does not allow job start'), { code: 'forbidden' });
            const apps = admissions.applicationsForRoom(claims.parentRoom);
            if (apps.length) {
                if (apps.length !== 1 || (applicationId && applicationId !== apps[0]))
                    throw new registry_1.OperationError('invalid_input', 'Child application must match its parent');
                if (!Number.isSafeInteger(claims.controlGeneration) || !claims.applicationGenerations)
                    throw new registry_1.OperationError('capability_unavailable', 'Scoped child needs a generation-bound turn token');
                applicationId = apps[0];
                parent = { roomId: claims.parentRoom, generation: claims.controlGeneration, apps: claims.applicationGenerations, work: claims.workFence };
                admissions.withParentRoomDispatch(parent.roomId, parent.generation, parent.apps, () => admissions.withParentWorkDispatch(parent.roomId, parent.work, () => undefined));
                const policy = args.executionPolicy;
                if (!policy)
                    throw new registry_1.OperationError('capability_unavailable', 'Scoped child job requires an explicit execution policy');
                if (claims.maxSandbox === 'read-only' && policy.sandboxPolicy !== 'read-only')
                    throw Object.assign(new Error('Child policy exceeds parent sandbox'), { code: 'forbidden' });
            }
        }
        if (applicationId === 'opstead') {
            const context = args.opstead, requested = args.executionPolicy;
            if (!context || !requested)
                throw new registry_1.OperationError('invalid_input', 'Opstead jobs require pinned context and execution policy');
            if (!str(args.cd) || !path.isAbsolute(str(args.cd)))
                throw new registry_1.OperationError('invalid_input', 'Opstead jobs require an absolute workspace directory');
            if (requested.processLimits !== undefined)
                throw new registry_1.OperationError('capability_unavailable', 'Scoped process limits are not yet established by policy evidence');
            if (args.toolless !== false)
                throw new registry_1.OperationError('invalid_input', 'Opstead native policy requires an explicit tools selection');
            if (!str(args.operationKey) && !str(args.operationId) && !str(args.idempotencyKey))
                throw new registry_1.OperationError('invalid_input', 'Opstead jobs require an operation key');
            if (context.execution_policy_ref !== requested.policyRef || context.execution_policy_revision !== requested.revision)
                throw new registry_1.OperationError('invalid_input', 'Opstead job context conflicts with its policy');
        }
        const built = await buildStartInput(args, opts.publicKinds ?? exports.DEFAULT_PUBLIC_JOB_KINDS, opts.names, router);
        if (applicationId === 'opstead') {
            const matched = await evidence(), selected = args.executionPolicy;
            if (!matched.available || !matched.profiles?.includes(selected.sandboxPolicy))
                throw new registry_1.OperationError('capability_unavailable', 'Selected native policy evidence does not match this runtime');
            const receipt = built.payload.executionPolicy;
            receipt.evidence = { ...receipt.evidence, configuration: 'validated-matching-tested-adapter', source: 'host-policy-conformance', evidenceRef: matched.evidenceRef, providerVersion: matched.providerVersion, perEffect: 'not-attested' };
        }
        const key = built.idempotencyKey || crypto.randomUUID();
        const { idempotencyKey: _key, ...effect } = built;
        const digest = crypto.createHash('sha256').update((0, provenance_1.canonicalOwnerJson)(JSON.parse(JSON.stringify({ ...effect, applicationId, parent })))).digest('hex');
        return admissions.run({ principal: 'operator', op: 'job.start', key, digest, applicationId }, async (ctx) => {
            let holdEvidence;
            if (applicationId === 'opstead') {
                const workRef = String(args.opstead.work_ref);
                const beforeFence = admissions.workFence(workRef);
                if (beforeFence.state !== 'settled')
                    throw new registry_1.OperationError('capability_unavailable', 'Work hold transition is pending');
                const snapshot = await (0, opstead_beads_1.loadHoldSnapshot)(beadsSource, workRef);
                const decision = (0, opstead_coordination_1.holdAdmission)(workRef, snapshot);
                if (!decision.dispatch_allowed)
                    throw new registry_1.OperationError('capability_unavailable', 'Work hold admission ' + decision.decision + ': ' + decision.reason);
                const fence = admissions.workFence(workRef);
                if (fence.state !== 'settled' || fence.generation !== beforeFence.generation)
                    throw Object.assign(new Error('Work hold changed during admission'), { code: 'stale_generation' });
                holdEvidence = { workRef, generation: fence.generation, revision: snapshot.revision, consistency: snapshot.consistency };
                built.payload.holdEvidence = holdEvidence;
            }
            const dispatch = () => { if (applicationId === 'opstead')
                built.payload.applicationFence = { applicationId, generation: admissions.applicationControl(applicationId).generation, ...(parent ? { parent } : {}) }; ctx.effectStarted(); return jobs.start({ ...built, onRecord: (id) => { ctx.referenceJob(id); admissions.recordJobReference(ctx.operationId, id); } }); };
            const scopedDispatch = () => applicationId ? admissions.withApplicationDispatch(applicationId, dispatch) : dispatch();
            const workDispatch = () => holdEvidence ? admissions.withWorkDispatch(holdEvidence.workRef, holdEvidence.generation, scopedDispatch) : scopedDispatch();
            const job = parent ? admissions.withParentRoomDispatch(parent.roomId, parent.generation, parent.apps, () => admissions.withParentWorkDispatch(parent.roomId, parent.work, workDispatch)) : workDispatch();
            ctx.referenceJob(job.id);
            return { ...hideEnv(job), operationId: ctx.operationId };
        });
    };
    const publicKinds = opts.publicKinds ?? exports.DEFAULT_PUBLIC_JOB_KINDS;
    const names = opts.names;
    let sessionStore;
    const store = () => (sessionStore ||= new session_store_1.PersistentSessionStore());
    jobs.registerKind('call', async (payload, ctx) => {
        const targetCd = payload.cd;
        const build = {
            id: `job-call-${payload.provider}-${crypto.randomUUID().slice(0, 8)}`,
            provider: payload.provider,
            mode: 'single-call',
            systemInstruction: payload.systemInstruction,
            operation: payload.operationType || payload.operationInstructions
                ? { operationType: payload.operationType, instructions: payload.operationInstructions }
                : undefined,
            model: payload.model,
            reasoningEffort: payload.effort,
            // a payload written under the selection contract carries its receipt; one written before it does not, and its level is the program's own
            ...(payload.selectionContract === 1 ? { selectionContract: 1, selectionReceipt: payload.selection } : {}),
            env: (0, child_env_1.stampSessionMarker)(payload.env, `${ctx.jobId}:${payload.provider}`),
            cd: targetCd,
            cwd: targetCd,
        };
        // the access the job was admitted with; a payload written before access existed names none
        const launched = (0, access_1.withAccess)(build, pickAccess(payload), 'job');
        const input = {
            userInput: payload.userInput,
            cd: targetCd,
            media: payload.media,
            signal: ctx.signal,
            onStdoutChunk: ctx.onOutput,
            onStderrChunk: ctx.onOutput,
        };
        const r = await router.call(launched, input);
        return {
            provider: r.provider,
            text: r.text,
            status: r.status,
            error: r.error,
            exitCode: r.exitCode,
            durationMs: r.durationMs,
            providerSessionId: r.providerSessionId,
            ...(r.selection ? { selection: r.selection } : {}),
            ...(r.access ? { access: r.access } : {}),
        };
    }, checkCallPayload);
    // one executor for both kinds: a job saved under the old kind (session_send, payload.sessionId) still runs
    const sendIntoConversation = (legacy) => async (payload, ctx) => {
        let session;
        try {
            session = await store().restoreSession(router, payload.conversationId ?? payload.sessionId);
            if (payload.cd)
                session.setCwd(payload.cd);
        }
        catch (error) {
            throw new job_manager_1.PreSubmissionJobError(error);
        }
        const result = await session.send({
            userInput: payload.userInput,
            cd: payload.cd,
            media: payload.media,
            signal: ctx.signal,
            onStdoutChunk: ctx.onOutput,
            onStderrChunk: ctx.onOutput,
        });
        const saved = store().saveSession(session);
        return {
            conversationId: saved.sessionId,
            ...(legacy ? { sessionId: saved.sessionId } : {}),
            provider: saved.provider,
            turnNumber: result.turnNumber,
            text: result.text,
            status: result.status,
            error: result.error,
            durationMs: result.durationMs,
        };
    };
    jobs.registerKind('conversation_send', sendIntoConversation(false));
    jobs.registerKind('session_send', sendIntoConversation(true));
    const needJob = (v) => {
        const id = str(v);
        if (!id)
            throw new Error('jobId is required');
        return id;
    };
    const requireJob = (id) => {
        const job = jobs.get(id);
        if (!job)
            throw new Error(`Unknown job '${id}'`);
        return job;
    };
    const workspace = async (jobId) => {
        const job = requireJob(jobId), payload = job.payload, cwd = payload?.cd;
        const proof = admissions.jobExecutionProof(jobId);
        const base = { executionId: jobId, declaredWorkspace: typeof cwd === 'string' ? cwd : null, exitProof: proof.proof ?? null, executionPolicy: payload?.executionPolicy ?? null, leaseReleased: false };
        if (proof.status !== 'exited' || proof.executionId !== jobId)
            return { ...base, status: 'unavailable', workspaceReconciliation: 'unknown', residuals: [{ code: 'exit_unverified', scope: 'execution', message: 'Contained execution exit is not verified.' }] };
        if (typeof cwd !== 'string' || !cwd)
            return { ...base, status: 'unavailable', workspaceReconciliation: 'unknown', residuals: [{ code: 'workspace_undeclared', scope: 'workspace', message: 'Job has no declared workspace.' }] };
        try {
            return { ...await (0, workspace_reconcile_1.observeWorkspace)(cwd), ...base, status: 'observed', residuals: [] };
        }
        catch (error) {
            return { ...base, status: 'unavailable', workspaceReconciliation: 'unknown', residuals: [{ code: error.code || 'workspace_uninspected', scope: 'workspace', message: error.message || 'Workspace could not be inspected.' }] };
        }
    };
    const reconcile = async (jobId, expectedRevision, key) => {
        if (!key || !expectedRevision)
            throw new registry_1.OperationError('invalid_input', 'Reconciliation requires operationKey and expectedRevision');
        const digest = crypto.createHash('sha256').update((0, provenance_1.canonicalOwnerJson)({ jobId, expectedRevision })).digest('hex');
        return admissions.run({ principal: 'operator', op: 'job.reconcile', key, digest }, async (ctx) => {
            const observed = await workspace(jobId);
            if (observed.status !== 'observed')
                throw Object.assign(new Error('Execution or workspace inspection is incomplete'), { code: 'reconciliation_required', residuals: observed.residuals });
            if (observed.revision !== expectedRevision)
                throw Object.assign(new Error('Workspace revision changed'), { code: 'stale_workspace' });
            ctx.effectStarted();
            admissions.recordJobReconciliation(jobId, ctx.operationId, observed);
            return { operationId: ctx.operationId, executionId: jobId, workspaceReconciliation: 'inspected', leaseReleased: false, externalEffects: 'unknown', observation: observed, residuals: [] };
        });
    };
    const reconciliation = (jobId, query) => {
        const found = admissions.lookupJobReconciliation(query);
        if (found.found && found.executionId !== null && found.executionId !== jobId)
            throw new registry_1.OperationError('invalid_input', 'Reconciliation belongs to another execution');
        return { ...found, requestedExecutionId: jobId };
    };
    const policyCapabilities = async () => {
        const matched = await evidence();
        return ({
            version: 'opstead.policy-capabilities/1',
            enforced: matched.available,
            fields: { policyRef: matched.available, revision: matched.available, tools: false, bindings: false, filesystemReadRoots: false, filesystemWriteRoots: false, network: false, processLimits: false, sandboxMode: matched.available, sandboxConfinement: matched.available },
            environmentBindings: { available: matched.available, contracts: matched.available ? ['atelier.environment.v1'] : [], accessGranted: false },
            profiles: { codex: { platform: 'win32', available: matched.available, sandboxModes: matched.profiles ?? [], providerVersion: matched.providerVersion, evidenceRef: matched.evidenceRef, evidence: { nativeEdit: 'observed-in-isolated-fixture', workspaceBoundary: 'observed-in-isolated-fixture', shell: 'observed-in-isolated-fixture', mcpBindings: 'unsupported', outOfJobProcesses: 'unknown' } } },
            note: 'Available only for the matching tested runtime and isolated configuration; custom tools, roots, network and out-of-job effects are not established.'
        });
    };
    const jobOperation = (key) => { const receipt = admissions.lookupJobOperation(key); const refs = receipt.references; const ids = refs?.jobIds; const job = ids?.length === 1 ? jobs.get(ids[0]) : undefined; const payload = job?.payload; return { ...receipt, ...(payload?.opstead ? { opstead: payload.opstead } : {}), ...(payload?.executionPolicy ? { executionPolicy: payload.executionPolicy } : {}) }; };
    const tools = [
        { name: 'callmesh_job_reconciliation', description: 'Read a persisted inspection receipt by operation key or id without rerunning inspection.', inputSchema: { type: 'object', properties: { jobId: { type: 'string' }, operationKey: { type: 'string' }, operationId: { type: 'string' } }, required: ['jobId'] } },
        { name: 'callmesh_job_workspace', description: 'Inspect the declared worktree after verified exit.', inputSchema: { type: 'object', properties: { jobId: { type: 'string' } }, required: ['jobId'] } },
        { name: 'callmesh_job_reconcile', description: 'Record a revision-checked worktree inspection without resetting files.', inputSchema: { type: 'object', properties: { jobId: { type: 'string' }, expectedRevision: { type: 'string' }, operationKey: { type: 'string' } }, required: ['jobId', 'expectedRevision', 'operationKey'] } },
        { name: 'callmesh_job_execution_proof', description: 'Read verified execution exit evidence; a terminal job record alone remains unknown.', inputSchema: { type: 'object', properties: { jobId: { type: 'string' } }, required: ['jobId'] } },
        { name: 'callmesh_job_policy_capabilities', description: 'Inspect which Opstead job policy fields are enforced.', inputSchema: { type: 'object', properties: {} } },
        { name: 'callmesh_job_operation', description: 'Look up the durable admission of a job start by its operation key.', inputSchema: { type: 'object', properties: { operationKey: { type: 'string' } }, required: ['operationKey'] } },
        {
            name: 'callmesh_job_start',
            description: 'Start a background job (default: run an agent CLI call) that keeps running even if you stop. Takes the access controls of a call (sandboxPolicy, confinement, autoGrantPermissions, mcpServers, toolless, isolated): a level the provider cannot hold is refused with unsupported_confinement, and an unknown field with invalid_input. ' + PATTERN,
            inputSchema: { type: 'object', properties: exports.START_PROPERTIES },
        },
        {
            name: 'callmesh_job_status',
            description: 'Get a job record (state, output tail, result or error) without waiting. ' + PATTERN,
            inputSchema: { type: 'object', properties: { jobId: { type: 'string' } }, required: ['jobId'] },
        },
        {
            name: 'callmesh_job_wait',
            description: 'Wait up to timeoutSeconds (max 50) for a job to finish. Returns { job, finished }. If finished is false, call ' +
                'this again. ' + PATTERN,
            inputSchema: {
                type: 'object',
                properties: { jobId: { type: 'string' }, timeoutSeconds: { type: 'number', description: 'Max 50, default 25' } },
                required: ['jobId'],
            },
        },
        {
            name: 'callmesh_job_cancel',
            description: 'Cancel a running job. Finished jobs are returned unchanged.',
            inputSchema: { type: 'object', properties: { jobId: { type: 'string' } }, required: ['jobId'] },
        },
        {
            name: 'callmesh_job_list',
            description: 'List jobs, newest first, optionally filtered by state.',
            inputSchema: {
                type: 'object',
                properties: { state: { type: 'string', enum: JOB_STATES }, limit: { type: 'number' } },
            },
        },
        {
            name: 'callmesh_job_log',
            description: 'Read a job\'s log: its stored progress lines (secrets redacted, raw output is not kept) and, once finished, its result.',
            inputSchema: {
                type: 'object',
                properties: { jobId: { type: 'string' }, tailBytes: { type: 'number' } },
                required: ['jobId'],
            },
        },
    ];
    const waitFor = async (id, seconds) => {
        const s = num(seconds);
        return jobs.wait(id, s === undefined ? undefined : s * 1000);
    };
    const hideWait = (r) => ({ ...r, job: hideEnv(r.job) });
    const parseState = (v) => {
        const s = str(v);
        if (!s)
            return undefined;
        if (!JOB_STATES.includes(s))
            throw new Error(`state must be one of ${JOB_STATES.join(', ')}`);
        return s;
    };
    const notFound = (id) => ({ status: 404, body: { error: `Unknown job '${id}'` } });
    return {
        name: 'jobs',
        jobs,
        mcpTools: () => tools,
        async callMcpTool(name, args) {
            switch (name) {
                case 'callmesh_job_workspace': return workspace(needJob(args.jobId));
                case 'callmesh_job_reconcile': return reconcile(needJob(args.jobId), str(args.expectedRevision) || '', str(args.operationKey) || '');
                case 'callmesh_job_reconciliation': return reconciliation(needJob(args.jobId), { operationId: str(args.operationId), operationKey: str(args.operationKey) });
                case 'callmesh_job_execution_proof': return admissions.jobExecutionProof(needJob(args.jobId));
                case 'callmesh_job_policy_capabilities': return policyCapabilities();
                case 'callmesh_job_start':
                    return start(args);
                case 'callmesh_job_operation': {
                    const key = str(args.operationKey);
                    if (!key)
                        throw new Error('operationKey is required');
                    return jobOperation(key);
                }
                case 'callmesh_job_status':
                    return hideEnv(requireJob(needJob(args.jobId)));
                case 'callmesh_job_wait': {
                    const id = needJob(args.jobId);
                    requireJob(id);
                    return hideWait(await waitFor(id, args.timeoutSeconds));
                }
                case 'callmesh_job_cancel': {
                    const id = needJob(args.jobId);
                    requireJob(id);
                    return hideEnv(await jobs.cancel(id));
                }
                case 'callmesh_job_list':
                    return { jobs: jobs.list({ state: parseState(args.state), limit: num(args.limit) }).map(hideEnv) };
                case 'callmesh_job_log': {
                    const id = needJob(args.jobId);
                    requireJob(id);
                    return { jobId: id, log: jobs.log(id, num(args.tailBytes)) };
                }
                default:
                    throw new Error(`Unknown job tool '${name}'`);
            }
        },
        async handleHttp(req) {
            const parts = req.pathname.split('/').filter(Boolean);
            if (parts[0] !== 'jobs' || !req.pathname.startsWith('/jobs'))
                return undefined;
            const method = req.method.toUpperCase();
            try {
                if (parts.length === 1) {
                    if (method === 'POST') {
                        const body = ((await req.readJson()) || {});
                        const bearer = /^Bearer\s+(.+)$/i.exec(String(req.headers?.authorization || ''))?.[1];
                        if (bearer && body._token === undefined)
                            body._token = bearer;
                        // the Idempotency-Key header is the operation key when the body names none (x-request-id never is)
                        const hk = req.headers?.['idempotency-key'];
                        if (body.operationKey === undefined && body.idempotencyKey === undefined && body.operationId === undefined && hk)
                            body.operationKey = Array.isArray(hk) ? hk[0] : hk;
                        return { status: 202, body: await start(body) };
                    }
                    if (method === 'GET') {
                        return {
                            status: 200,
                            body: {
                                jobs: jobs.list({ state: parseState(req.query.get('state')), limit: num(req.query.get('limit')) }).map(hideEnv),
                            },
                        };
                    }
                    return { status: 405, body: { error: 'Method not allowed' } };
                }
                if (parts.length === 3 && parts[2] === 'workspace' && method === 'GET')
                    return { status: 200, body: await workspace(decodeURIComponent(parts[1])) };
                if (parts.length === 3 && parts[2] === 'reconciliation' && method === 'GET')
                    return { status: 200, body: reconciliation(decodeURIComponent(parts[1]), { operationId: str(req.query.get('operationId')), operationKey: str(req.query.get('operationKey')) }) };
                if (parts.length === 3 && parts[2] === 'reconcile' && method === 'POST') {
                    const b = await req.readJson();
                    return { status: 200, body: await reconcile(decodeURIComponent(parts[1]), str(b?.expectedRevision) || '', str(b?.operationKey) || '') };
                }
                if (parts.length === 3 && parts[2] === 'execution-proof' && method === 'GET')
                    return { status: 200, body: admissions.jobExecutionProof(decodeURIComponent(parts[1])) };
                if (parts[1] === 'policy-capabilities' && parts.length === 2 && method === 'GET')
                    return { status: 200, body: await policyCapabilities() };
                if (parts[1] === 'operations' && parts.length === 3 && method === 'GET')
                    return { status: 200, body: jobOperation(decodeURIComponent(parts[2])) };
                const id = parts[1];
                const action = parts[2];
                if (parts.length > 3)
                    return { status: 404, body: { error: 'Not found' } };
                if (!jobs.get(id))
                    return notFound(id);
                if (!action && method === 'GET')
                    return { status: 200, body: hideEnv(requireJob(id)) };
                if (action === 'wait' && method === 'GET') {
                    return { status: 200, body: hideWait(await waitFor(id, req.query.get('timeoutSeconds'))) };
                }
                if (action === 'log' && method === 'GET') {
                    return { status: 200, body: { jobId: id, log: jobs.log(id, num(req.query.get('tailBytes'))) } };
                }
                if (action === 'cancel' && method === 'POST') {
                    return { status: 200, body: hideEnv(await jobs.cancel(id)) };
                }
                return { status: 404, body: { error: 'Not found' } };
            }
            catch (err) {
                const code = err && typeof err.code === 'string' ? err.code : undefined;
                return { status: code === 'idempotency_conflict' || code === 'outcome_unknown' ? 409 : 400, body: { error: err instanceof Error ? err.message : String(err), ...(code ? { code } : {}) } };
            }
        },
        cliCommands: () => ['job'],
        async handleCli(ctx) {
            const [sub, arg] = ctx.positionals;
            const id = () => {
                const v = (0, feature_surface_1.flagString)(ctx.flags, 'id') || arg;
                if (!v)
                    throw new Error(USAGE[sub] || USAGE.all);
                return v;
            };
            switch (sub) {
                case 'start': {
                    const provider = (0, feature_surface_1.flagString)(ctx.flags, 'provider');
                    const prompt = (0, inputs_1.flagTextOrFile)(ctx.flags, 'prompt', 'prompt-file');
                    const session = (0, feature_surface_1.flagString)(ctx.flags, 'conversation') || (0, feature_surface_1.flagString)(ctx.flags, 'session');
                    const viaConversation = (0, feature_surface_1.flagString)(ctx.flags, 'conversation') !== undefined;
                    const name = (0, feature_surface_1.flagString)(ctx.flags, 'name');
                    (0, inputs_1.refuseUnknownFlags)(ctx.flags, ['provider', 'name', 'prompt', 'prompt-file', 'system', 'model', 'weight', 'family', 'effort', 'native-effort', 'cd', 'media', 'env', 'conversation', 'session', 'label', 'idempotency-key', 'operation-id', 'operation-key', 'application-id', 'execution-policy', 'execution-policy-file', 'opstead-file', 'tools', 'token', 'idle-timeout', 'max-duration', ...inputs_1.ACCESS_FLAGS], 'job start');
                    if (ctx.flags.tools !== undefined && ctx.flags.tools !== true && ctx.flags.tools !== 'true')
                        throw new registry_1.OperationError('invalid_input', '--tools is a switch');
                    if (ctx.flags.tools && ctx.flags.toolless)
                        throw new registry_1.OperationError('invalid_input', 'Choose --tools or --toolless');
                    if ((0, feature_surface_1.flagString)(ctx.flags, 'execution-policy') && (0, feature_surface_1.flagString)(ctx.flags, 'execution-policy-file'))
                        throw new registry_1.OperationError('invalid_input', 'Choose one execution policy input');
                    for (const flag of ['execution-policy-file', 'opstead-file']) {
                        const file = (0, feature_surface_1.flagString)(ctx.flags, flag);
                        if (file && !path.isAbsolute(file))
                            throw new registry_1.OperationError('invalid_input', `--${flag} needs an absolute path`);
                    }
                    if (!prompt || (!provider && !session && !name))
                        throw new Error(USAGE.start);
                    ctx.print(await start({
                        provider,
                        applicationId: (0, feature_surface_1.flagString)(ctx.flags, 'application-id'),
                        _token: (0, feature_surface_1.flagString)(ctx.flags, 'token'),
                        executionPolicy: (0, feature_surface_1.flagString)(ctx.flags, 'execution-policy-file') ? JSON.parse(fs.readFileSync((0, feature_surface_1.flagString)(ctx.flags, 'execution-policy-file'), 'utf8')) : (0, feature_surface_1.flagString)(ctx.flags, 'execution-policy') ? JSON.parse((0, feature_surface_1.flagString)(ctx.flags, 'execution-policy')) : undefined,
                        opstead: (0, feature_surface_1.flagString)(ctx.flags, 'opstead-file') ? JSON.parse(fs.readFileSync((0, feature_surface_1.flagString)(ctx.flags, 'opstead-file'), 'utf8')) : undefined,
                        name,
                        userInput: prompt,
                        systemInstruction: (0, feature_surface_1.flagString)(ctx.flags, 'system'),
                        ...(0, inputs_1.flagSelection)(ctx.flags),
                        cd: (0, feature_surface_1.flagString)(ctx.flags, 'cd'),
                        media: (0, feature_surface_1.flagList)(ctx.flags, 'media'),
                        ...(0, inputs_1.flagAccess)(ctx.flags),
                        ...(ctx.flags.tools ? { toolless: false } : {}),
                        env: (0, inputs_1.flagEnv)(ctx.flags),
                        ...(viaConversation ? { conversationId: session } : { sessionId: session }),
                        label: (0, feature_surface_1.flagString)(ctx.flags, 'label'),
                        idempotencyKey: (0, feature_surface_1.flagString)(ctx.flags, 'operation-key') || (0, feature_surface_1.flagString)(ctx.flags, 'idempotency-key') || (0, feature_surface_1.flagString)(ctx.flags, 'operation-id'),
                        idleTimeoutSeconds: (0, feature_surface_1.flagNumber)(ctx.flags, 'idle-timeout'),
                        maxDurationSeconds: (0, feature_surface_1.flagNumber)(ctx.flags, 'max-duration'),
                    }));
                    return;
                }
                case 'workspace': {
                    ctx.print(await workspace(id()));
                    return;
                }
                case 'reconcile': {
                    ctx.print(await reconcile(id(), (0, feature_surface_1.flagString)(ctx.flags, 'expected-revision') || '', (0, feature_surface_1.flagString)(ctx.flags, 'operation-key') || ''));
                    return;
                }
                case 'reconciliation': {
                    (0, inputs_1.refuseUnknownFlags)(ctx.flags, ['id', 'operation-key', 'operation-id'], 'job reconciliation');
                    ctx.print(reconciliation(id(), { operationKey: (0, feature_surface_1.flagString)(ctx.flags, 'operation-key'), operationId: (0, feature_surface_1.flagString)(ctx.flags, 'operation-id') }));
                    return;
                }
                case 'execution-proof': {
                    ctx.print(admissions.jobExecutionProof(id()));
                    return;
                }
                case 'policy-capabilities': {
                    (0, inputs_1.refuseUnknownFlags)(ctx.flags, [], 'job policy-capabilities');
                    ctx.print(await policyCapabilities());
                    return;
                }
                case 'operation': {
                    (0, inputs_1.refuseUnknownFlags)(ctx.flags, ['operation-key'], 'job operation');
                    const key = (0, feature_surface_1.flagString)(ctx.flags, 'operation-key');
                    if (!key)
                        throw new Error('Usage: callmesh job operation --operation-key <key>');
                    ctx.print(jobOperation(key));
                    return;
                }
                case 'status':
                    ctx.print(hideEnv(requireJob(id())));
                    return;
                case 'wait': {
                    const jobId = id();
                    requireJob(jobId);
                    ctx.print(hideWait(await waitFor(jobId, (0, feature_surface_1.flagNumber)(ctx.flags, 'timeout'))));
                    return;
                }
                case 'cancel': {
                    const jobId = id();
                    requireJob(jobId);
                    ctx.print(hideEnv(await jobs.cancel(jobId)));
                    return;
                }
                case 'list':
                    ctx.print({ jobs: jobs.list({ state: parseState((0, feature_surface_1.flagString)(ctx.flags, 'state')), limit: (0, feature_surface_1.flagNumber)(ctx.flags, 'limit') }).map(hideEnv) });
                    return;
                case 'log': {
                    const jobId = id();
                    requireJob(jobId);
                    ctx.print(jobs.log(jobId));
                    return;
                }
                case 'run': {
                    if (!arg)
                        throw new Error(USAGE.run);
                    await jobs.runWorker(arg);
                    return;
                }
                default:
                    throw new Error(USAGE.all);
            }
        },
        cliHelp: () => [
            '  job start (--provider <p> | --name <alias>) (--prompt "<text>" | --prompt-file <path>) [--system s] [--model m] [--effort <level>]',
            '            [--cd dir] [--media path]... [--toolless] [--not-isolated] [--env KEY=VALUE]... [--conversation <conversationId>]',
            '            [--sandbox read-only|workspace-write|danger-full-access] [--confinement os-sandbox|folder-only|none] [--auto-grant true|false]',
            '            [--mcp-servers <json> | --mcp-servers-file <path>]   (a level the provider cannot hold is refused, unsupported_confinement; an unknown flag is invalid_input)',
            '            [--label l] [--idle-timeout <s>] [--max-duration <s>]   start a background job (--name fills the rest from the saved name)',
            '  job operation --operation-key <key>       look up a job start',
            '  job workspace --id <id>                   inspect the declared workspace after verified exit',
            '  job reconcile --id <id> --expected-revision <rev> --operation-key <key>   record inspection',
            '  job reconciliation --id <id> (--operation-key <key> | --operation-id <id>)   recover inspection receipt',
            '  job status --id <id>                       show a job',
            '  job wait --id <id> [--timeout <s>]         wait up to 50 s for it to finish',
            '  job cancel --id <id>                       stop a job',
            '  job list [--state s] [--limit n]           list jobs, newest first',
            '  job log --id <id>                          show the job progress lines and result',
        ].join('\n'),
    };
}
//# sourceMappingURL=job-surface.js.map