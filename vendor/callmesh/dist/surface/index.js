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
var __exportStar = (this && this.__exportStar) || function(m, exports) {
    for (var p in m) if (p !== "default" && !Object.prototype.hasOwnProperty.call(exports, p)) __createBinding(exports, m, p);
};
Object.defineProperty(exports, "__esModule", { value: true });
exports.createRoomAgentTurn = createRoomAgentTurn;
exports.createSupervisorRun = createSupervisorRun;
exports.hostPrincipals = hostPrincipals;
exports.createFeatureSurfaces = createFeatureSurfaces;
const connector_surface_1 = require("../connectors/connector-surface");
const fs = __importStar(require("fs"));
const os = __importStar(require("os"));
const path = __importStar(require("path"));
const verified_process_1 = require("../process/verified-process");
const child_env_1 = require("../process/child-env");
const confinement_1 = require("../process/confinement");
const job_manager_1 = require("../jobs/job-manager");
const job_surface_1 = require("../jobs/job-surface");
const room_manager_1 = require("../rooms/room-manager");
const room_surface_1 = require("../rooms/room-surface");
const supervisor_host_1 = require("../rooms/supervisor-host");
const session_store_1 = require("../operators/session-store");
const extension_surface_1 = require("../extensions/extension-surface");
const name_directory_1 = require("../names/name-directory");
const name_surface_1 = require("../names/name-surface");
const model_catalog_1 = require("../models/model-catalog");
const model_surface_1 = require("../models/model-surface");
const guide_surface_1 = require("../guide/guide-surface");
const admission_1 = require("../ops/admission");
const state_root_1 = require("../process/state-root");
const opstead_beads_1 = require("../rooms/opstead-beads");
const contained_context_1 = require("../process/contained-context");
const execution_policy_1 = require("../process/execution-policy");
const policy_evidence_1 = require("../process/policy-evidence");
__exportStar(require("./feature-surface"), exports);
/**
 * One room member's turn: the member keeps its own persisted conversational session, so it remembers the room
 * across posts and across processes. Cancellation and live output are passed through, so a room post running as a
 * background job can be cancelled and is seen as alive while its agents are producing output.
 */
function createRoomAgentTurn(router, store = new session_store_1.PersistentSessionStore()) {
    return async ({ room, member, prompt, firstTurn, systemInstruction, signal, onOutput, onEvent, registerSteer, onSpawn, token }) => {
        if (!member.provider)
            throw new Error(`Room member '${member.name}' has no provider`);
        // the member's own working folder (its sandbox under <room cd>/.room/<member>/), else the room's folder
        const cd = member.cwd || room.cd;
        if (room.opstead && (!cd || !path.isAbsolute(cd)))
            throw Object.assign(new Error('Opstead room turns require an absolute workspace directory'), { code: 'capability_unavailable' });
        const seat = room.opstead?.participants.find(p => p.engine_member.name.toLowerCase() === member.name.toLowerCase());
        if (room.opstead && (!seat || !(0, contained_context_1.currentContainedExecution)()))
            throw Object.assign(new Error('Opstead turns require a contained, pinned execution'), { code: 'capability_unavailable' });
        if (seat?.requested_policy.processLimits !== undefined)
            throw Object.assign(new Error('Scoped process limits are not yet established by policy evidence'), { code: 'capability_unavailable' });
        const policy = seat ? (0, execution_policy_1.resolveExecutionPolicy)(seat.requested_policy, { provider: member.provider, sandboxPolicy: (0, confinement_1.memberSandboxPolicy)(member), confinement: member.confinement, env: member.env, mcpServers: member.mcpServers, toolless: member.toolless !== false }) : undefined;
        if (seat) {
            const matched = await (0, policy_evidence_1.policyEvidence)(() => router.getProvider('codex').discover());
            if (!matched.available || !matched.profiles?.includes(seat.requested_policy.sandboxPolicy))
                throw Object.assign(new Error('Room policy evidence does not match this runtime'), { code: 'capability_unavailable' });
        }
        // What a member reads in a room is written by other agents and outside parties, so a member is talk-only by
        // default: its tools are switched off and no permission is granted for it. Only a member explicitly added with
        // tools (toolless === false) may act on files and commands, and then only with the room folder as its workspace.
        const canAct = member.toolless === false;
        const sandboxPolicy = (0, confinement_1.memberSandboxPolicy)(member);
        const memberBuild = {
            id: `room-${room.id}-${member.name}`,
            provider: member.provider,
            mode: 'conversational',
            systemInstruction,
            model: member.model,
            reasoningEffort: member.effort,
            // undefined = isolated (the default); false = the tool's own setup. Environment goes to the child process only.
            isolated: seat ? true : member.isolated,
            env: (0, child_env_1.stampSessionMarker)(member.env, `${room.id}:${member.name}`),
            toolless: !canAct,
            sandboxPolicy,
            confinement: member.confinement,
            cd,
            cwd: cd,
            autoGrantPermissions: seat ? false : canAct && member.autoGrantPermissions !== false,
            ...(member.mcpServers ? { mcpServers: member.mcpServers } : {}),
            // A member never runs the operator's personal hooks, isolated or not: a hook that fires inside a turn
            // (a Stop hook that blocks the stop) takes the turn over and writes outside the room.
            noHooks: true,
            // Claude's live stream-json pipe takes a steer mid-run; the other drivers restart the turn instead
            ...(member.provider === 'claude' ? { providerOptions: { persistentStdio: true } } : {}),
        };
        const session = firstTurn || !member.sessionId
            ? await router.openSession(memberBuild, { cd })
            : await store.restoreSession(router, member.sessionId, { build: memberBuild });
        // a session saved before members ran with hooks off is restored with them off too (the saved build is reused)
        if (session.build && session.build.noHooks !== true)
            session.build.noHooks = true;
        if (session.build && seat)
            Object.assign(session.build, memberBuild, { mcpServers: undefined });
        else if (session.build && !session.build.sandboxPolicy)
            session.build.sandboxPolicy = sandboxPolicy;
        if (cd && !firstTurn)
            session.setCwd(cd);
        // this turn's own token (R4) reaches the child as CALLMESH_TOKEN, so the agent's own callmesh calls prove who it is
        if (token && session.build)
            session.build.env = { ...(session.build.env || {}), CALLMESH_TOKEN: token };
        // a steer that lands while this turn runs is written into the live session when the driver can take it;
        // otherwise RoomManager cancels and restarts the turn with the repacked room envelope
        const steerId = session.sessionId;
        registerSteer?.((text) => router.steerSession(steerId, text, { allowRestart: false }).then((r) => r.mode === 'injected'));
        // the process the driver starts is reported to the room, which watches it for the length of the turn
        const onProcessStart = onSpawn ? (pid, stillOwned) => {
            const startMs = Date.now();
            onSpawn({ pid, startMs });
            if (stillOwned)
                void (0, verified_process_1.captureWindowsIdentity)(pid, stillOwned).then((identity) => { if (identity)
                    onSpawn({ pid, startMs, identity }); });
        } : undefined;
        const maxSeconds = policy?.effective?.processLimits?.maxDurationSeconds;
        const turnSignal = maxSeconds ? AbortSignal.any([...(signal ? [signal] : []), AbortSignal.timeout(maxSeconds * 1000)]) : signal;
        store.trackSession(session);
        const result = await session.send({ userInput: prompt, signal: turnSignal, onStdoutChunk: onOutput, onStderrChunk: onOutput, onEvent, onProcessStart });
        const saved = store.saveSession(session);
        return { text: result.text, sessionId: saved.sessionId, status: result.status, error: result.error?.message };
    };
}
/**
 * One keyless, non-interactive, talk-only turn through a provider CLI the router already drives, in a throwaway
 * folder, for the room supervisor. The session is closed when the turn ends.
 */
function createSupervisorRun(router) {
    return async (prompt, { provider, model }) => {
        const cd = fs.mkdtempSync(path.join(os.tmpdir(), 'callmesh-supervisor-'));
        const session = await router.openSession({ id: `supervisor-${Date.now()}`, provider, mode: 'conversational', model, toolless: true, isolated: true, noHooks: true, cd, cwd: cd, autoGrantPermissions: false }, { cd });
        try {
            const result = await session.send({ userInput: prompt, signal: AbortSignal.timeout(60_000) });
            return result.text;
        }
        finally {
            await router.closeSession(session.sessionId).catch(() => undefined);
            fs.rmSync(cd, { recursive: true, force: true });
        }
    };
}
/** The host's default principals: CALLMESH_PRINCIPALS (comma separated) and the operator's saved name. */
function hostPrincipals(names, env = process.env) {
    const list = String(env.CALLMESH_PRINCIPALS || '').split(',').map((p) => p.trim().toLowerCase()).filter(Boolean);
    let self;
    try {
        self = names.getSelf();
    }
    catch {
        self = undefined;
    }
    if (self)
        list.push(self.toLowerCase());
    return [...new Set(list)];
}
/**
 * Builds every feature surface for one router. The command, the HTTP bridge and the MCP server each call this once
 * and then serve whatever it returns.
 */
function createFeatureSurfaces(router) {
    const jobs = new job_manager_1.JobManager();
    const names = new name_directory_1.NameDirectory({ knownProviders: () => router.listProviders() });
    // a job started with a saved name is filled in from the same names directory the rooms use
    const kernelControl = new admission_1.AdmissionStore(path.join((0, state_root_1.defaultStateRoot)(), 'rooms', 'admissions'));
    const beadsSource = new opstead_beads_1.BeadsCliSource(process.env.OPSTEAD_BEADS_EXECUTABLE || 'bd', process.env.OPSTEAD_BEADS_CWD || 'D:/Luna Portal/Luna');
    const jobSurface = (0, job_surface_1.createJobSurface)(router, jobs, { names, admissions: kernelControl, beadsSource });
    const sessionStore = new session_store_1.PersistentSessionStore();
    const rooms = new room_manager_1.RoomManager({
        agentTurn: createRoomAgentTurn(router, sessionStore),
        kernelControl,
        holdSource: beadsSource,
        // a member added by name alone is filled in from the saved names directory
        resolveMember: (name) => (names.get(name) ? names.toRoomMember(name) : undefined),
        selectionCatalog: (provider) => router.selectionCatalogSnapshot(provider),
        // closing a room or removing a member hangs up that member's session: no further turn can be sent on it
        onMemberSessionEnd: (_room, member) => {
            if (!member.sessionId)
                return;
            void router.closeSession(member.sessionId);
            sessionStore.markClosed(member.sessionId);
        },
        // A member whose tool cannot be confined to the requested policy or talk-only setting is refused when added (R8).
        memberGuard: (member) => {
            if (member.kind !== 'agent' || !member.provider)
                return;
            const driver = router.getProvider(member.provider);
            if (member.toolless !== false && !router.supportsToolless(member.provider)) {
                throw Object.assign(new Error(`'${member.provider}' cannot be held to talk-only: its command-line tool has no switch that removes its tools. ` +
                    `Add @${member.name} with tools switched on (--tools, or toolless: false) to accept that it can read and change files in the room folder, or leave it out.`), { code: 'unsupported_confinement' });
            }
            if (member.confinement)
                (0, confinement_1.assertConfinement)(driver, member.confinement);
            if (driver.confinement !== undefined)
                (0, confinement_1.assertConfinement)(driver, (0, confinement_1.memberSandboxPolicy)(member), { toolless: member.toolless !== false && router.supportsToolless(member.provider) });
        },
        // a running member's progress is published on the same channel while its turn runs
        onProgress: (room, event) => (0, room_surface_1.publishRoomProgress)(router, room, event),
        // a member's agent state is derived from the jobs that target it (the room_turn jobs above) and the room's own records;
        // each transition and each wait-cycle warning is published on the room's channel as it is recorded
        agentState: {
            jobs: () => jobs.list(),
            onEvent: (room, event) => (0, room_surface_1.publishAgentEvent)(router, room, event),
            onSettleError: (room, error) => (0, room_surface_1.publishAgentWarning)(router, room, error),
            // a turn for a recipient, a follow-up, a relaunch or a recovery notice starts the way a background post does: one room_turn job
            startTurn: (room, turn) => {
                const control = kernelControl.roomControl(room.id);
                if (control.state !== 'running' || kernelControl.roomApplicationStopped(room.id))
                    return undefined;
                const seat = room.opstead?.participants.find(p => p.engine_member.name.toLowerCase() === turn.member.toLowerCase());
                if (room.opstead && !seat)
                    return undefined;
                const configured = room.members.find(m => m.name.toLowerCase() === turn.member.toLowerCase());
                return jobs.start({ kind: 'room_turn', payload: { roomId: room.id, postSeq: turn.seq, member: turn.member, from: turn.from, controlGeneration: control.generation, ...(seat ? { executionPolicy: seat.requested_policy, cd: configured?.cwd || room.cd } : {}) }, label: turn.label, idempotencyKey: turn.key });
            },
        },
        // who may write to a room that names no principals: the host's list (CALLMESH_PRINCIPALS, comma separated)
        // and the operator's own saved name (callmesh name me <name>); the engine itself names nobody
        defaultPrincipals: hostPrincipals(names),
        // every turn is packed to its driver's delivery limit (R9): how the prompt travels and how much the command line holds
        deliveryLimit: (member) => {
            if (!member.provider)
                return undefined;
            try {
                return router.getProvider(member.provider).deliveryLimit();
            }
            catch {
                return undefined;
            }
        },
        // the supervisor asks the agent CLI named by CALLMESH_SUPERVISOR (<provider>[:<model>]); unset, only its loop check runs
        supervisorAskFactory: () => (0, supervisor_host_1.cliSupervisorAsk)(createSupervisorRun(router), process.env.CALLMESH_SUPERVISOR),
        // every room message is also published on the hub, so GET /events?channel=room:<id> streams the room live
        onMessage: (room, message) => {
            router.hub.publish({
                channel: `room:${room.id}`,
                sender: message.from,
                text: message.text,
                type: 'message',
                metadata: { seq: message.seq, kind: message.kind, mentions: message.mentions, roomName: room.name },
            });
        },
    });
    const roomSurface = (0, room_surface_1.createRoomSurface)(router, { stopJob: async (id) => { await jobs.cancel(id); return { treeExit: 'unknown' }; },
        rooms,
        beadsSource,
        startJob: (kind, payload, label) => jobs.start({ kind, payload, label }),
        resolveSender: (explicit) => names.resolveSender(explicit).from, });
    // createRoomSurface installs the shared SQLite control port on RoomManager before jobs can dispatch.
    jobs.registerKind('room_turn', (0, room_surface_1.roomTurnJobExecutor)(rooms, rooms.getKernelControl()));
    jobs.registerKind('room_final_turn', (0, room_surface_1.roomFinalJobExecutor)(rooms, rooms.getKernelControl(), roomSurface.kickConclusion));
    jobs.registerKind('room_post', (0, room_surface_1.roomPostJobExecutor)(rooms, rooms.getKernelControl()));
    const modelCatalog = new model_catalog_1.ModelCatalog(router);
    return [
        (0, guide_surface_1.createGuideSurface)(),
        (0, connector_surface_1.createConnectorSurface)(router),
        jobSurface,
        roomSurface,
        (0, name_surface_1.createNameSurface)(router, names, { checkModel: (p, m) => modelCatalog.check(p, m) }),
        (0, model_surface_1.createModelSurface)(router, modelCatalog),
        (0, extension_surface_1.createExtensionSurface)(router),
    ];
}
//# sourceMappingURL=index.js.map