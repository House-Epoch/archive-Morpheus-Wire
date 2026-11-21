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
exports.ROOM_WEBHOOK_ROUTES = exports.ROOM_HTTP_ROUTES = exports.MCP_RETRY_KEY_FIELD = exports.MCP_TOKEN_FIELD = exports.DEFAULT_CLAIM_WAIT_MS = exports.CLI_OPS = exports.TOKEN_DESCRIPTION = exports.RETRY_KEY_DESCRIPTION = exports.MCP_OPS = void 0;
exports.publishRoomProgress = publishRoomProgress;
exports.publishAgentEvent = publishAgentEvent;
exports.publishAgentWarning = publishAgentWarning;
exports.renderProgress = renderProgress;
exports.roomPostJobExecutor = roomPostJobExecutor;
exports.roomTurnJobExecutor = roomTurnJobExecutor;
exports.roomFinalJobExecutor = roomFinalJobExecutor;
exports.renderAgentState = renderAgentState;
exports.roomMcpTools = roomMcpTools;
exports.createRoomSurface = createRoomSurface;
const opstead_beads_1 = require("./opstead-beads");
const policy_evidence_1 = require("../process/policy-evidence");
const message_source_1 = require("./message-source");
const path = __importStar(require("path"));
const crypto = __importStar(require("crypto"));
const cli_operator_1 = require("../operators/cli-operator");
const feature_surface_1 = require("../surface/feature-surface");
const inputs_1 = require("../surface/inputs");
const resolve_1 = require("../selection/resolve");
const registry_1 = require("../ops/registry");
const admission_1 = require("../ops/admission");
const effects_1 = require("../ops/effects");
const registry_2 = require("../ops/registry");
const verified_process_1 = require("../process/verified-process");
const tokens_1 = require("../auth/tokens");
const confinement_1 = require("../process/confinement");
const execution_policy_1 = require("../process/execution-policy");
const access_1 = require("../process/access");
const room_manager_1 = require("./room-manager");
const room_progress_1 = require("./room-progress");
const room_supervisor_1 = require("./room-supervisor");
const room_watch_1 = require("./room-watch");
const member_liveness_1 = require("./member-liveness");
const provenance_1 = require("../ops/provenance");
/** Publishes one progress event on the room's hub channel, in the fixed shape, under metadata.progress. */
function publishRoomProgress(router, room, event) {
    router.hub.publish({
        channel: 'room:' + room.id,
        sender: event.member,
        text: (0, room_progress_1.formatProgressLine)(event),
        type: 'session_event',
        metadata: { progress: event, roomName: room.name },
    });
}
/** Publishes one agent event (agent.state_changed or wait_cycle) on the room's hub channel, under metadata.agentEvent. */
function publishAgentEvent(router, room, event) {
    router.hub.publish({
        channel: 'room:' + room.id,
        sender: 'room',
        text: event.type === 'wait_cycle'
            ? `wait_cycle: ${(event.members || []).join(', ')} wait on each other`
            : event.type === 'wait_cycle_check_cut_short'
                ? `wait-cycle check cut short: ${event.limit} limit ${event.limitValue}`
                : `@${event.member ?? event.membershipId} ${event.previous} -> ${event.current}${event.cause ? ` (${event.cause})` : ''}`,
        type: 'session_event',
        metadata: { agentEvent: event, roomName: room.name },
    });
}
/** Publishes a warning on the room's hub channel: the agent state record could not be settled. */
function publishAgentWarning(router, room, error) {
    const why = error instanceof Error ? error.message : String(error);
    router.hub.publish({
        channel: 'room:' + room.id,
        sender: 'room',
        text: `warning: the agent state could not be recorded: ${why}`,
        type: 'session_event',
        metadata: { warning: 'agent_state_settle_failed', roomName: room.name },
    });
}
/** The block `room read --progress` prints under the transcript: each member's state, budget and latest line. */
function renderProgress(views) {
    if (!views.length)
        return '-- progress: no agent members --';
    const lines = ['-- progress --'];
    for (const v of views) {
        const budget = `turns ${v.usage.turns}/${v.caps.turns}, tries ${v.usage.tries}/${v.caps.tries}, ${v.caps.minutes} min/turn`;
        // the state is the engine's derived agent state (idle, working or waiting); a health other than available is shown beside it
        const a = v.agentState;
        const state = a ? (a.health === 'available' ? a.state : `${a.state} | ${a.health}`) : v.running ? 'running' : 'idle';
        const ev = v.running ? v.last : v.lastWork || v.last;
        const line = ev ? `${ev.kind}: ${ev.text} (${ev.at.slice(11, 19)})` : '';
        lines.push(`@${v.member} [${state}] ${budget}${line ? '\n    ' + line : ''}`);
    }
    return lines.join('\n');
}
const ADDRESSING = 'Write @name in a message to address a member: the name must be the member\'s exact name (any letter case). ' +
    '@all addresses every agent. Nothing else is matched: not a part of a name, and not a provider, model or designation. ' +
    'An addressed agent gets a turn in its own persistent conversation, so it remembers the room, and its reply is posted back; ' +
    'replies can address other members, up to the room hop limit. ';
const SLOW = 'A post with @mentions runs real agent turns and can take minutes, so pass background: true and then follow it with the job tools. ';
/** The old background post job (one job ran the whole post). Kept for jobs recorded before 'room_turn' existed. */
function roomPostJobExecutor(rooms, admissions) {
    return (payload, ctx) => {
        if (!payload || typeof payload !== 'object' || !payload.roomId)
            throw new Error('room_post job needs a payload with roomId');
        if (admissions)
            assertRoomDispatchGeneration(admissions, payload.roomId, payload.controlGeneration);
        return rooms.post(payload.roomId, {
            from: payload.from,
            text: payload.text,
            expectSeq: payload.expectSeq,
            operationId: payload.operationId,
            deliver: payload.deliver === false ? false : undefined,
            signal: ctx.signal,
            onOutput: ctx.onOutput,
            jobId: ctx.jobId,
        });
    };
}
/** One addressed member's turn on a recorded post, and that turn's follow-ups: one background job per member. */
function roomTurnJobExecutor(rooms, admissions) {
    return (payload, ctx) => {
        if (!payload || typeof payload !== 'object' || !payload.roomId || typeof payload.postSeq !== 'number' || !payload.member) {
            throw new Error('room_turn job needs a payload with roomId, postSeq and member');
        }
        if (admissions)
            assertRoomDispatchGeneration(admissions, payload.roomId, payload.controlGeneration);
        const room = rooms.get(payload.roomId);
        if (room?.opstead) {
            const seat = room.opstead.participants.find(p => p.engine_member.name.toLowerCase() === payload.member.toLowerCase());
            if (!seat || !payload.executionPolicy || (0, provenance_1.canonicalOwnerJson)(seat.requested_policy) !== (0, provenance_1.canonicalOwnerJson)(payload.executionPolicy))
                throw Object.assign(new Error('Room turn policy does not match the pinned seat'), { code: 'invalid_input' });
        }
        return rooms.deliverFrom(payload.roomId, payload.postSeq, [payload.member], { signal: ctx.signal, onOutput: ctx.onOutput, jobId: ctx.jobId });
    };
}
function roomFinalJobExecutor(rooms, admissions, onFinal) {
    return async (payload, ctx) => {
        try {
            const room = rooms.get(payload.roomId), seat = room?.opstead?.participants.find(p => p.actor === payload.participant);
            if (!seat || seat.engine_member.name.toLowerCase() !== String(payload.member).toLowerCase() || !payload.executionPolicy || (0, provenance_1.canonicalOwnerJson)(seat.requested_policy) !== (0, provenance_1.canonicalOwnerJson)(payload.executionPolicy) || admissions.roomApplicationStopped(payload.roomId))
                throw new registry_1.OperationError('invalid_input', 'Final turn does not match its pinned seat');
            const remaining = payload.deadlineMs - Date.now();
            if (remaining <= 0)
                throw new registry_1.OperationError('capability_unavailable', 'Conclusion deadline passed');
            const result = await rooms.deliverFinal(payload.roomId, payload.postSeq, payload.member, payload.participant, payload.key, { signal: AbortSignal.any([ctx.signal, AbortSignal.timeout(remaining)]), onOutput: ctx.onOutput, jobId: ctx.jobId, synthesis: payload.synthesis });
            if (result?.kind === 'reply' && result.message?.id) {
                admissions.completeRoomFinal(payload.roomId, payload.participant, payload.key, result.message.id, payload.synthesis === true);
                admissions.finishRoomConclusion(payload.roomId);
            }
            return result;
        }
        finally {
            onFinal?.(payload.roomId);
        }
    };
}
function assertRoomDispatchGeneration(admissions, roomId, generation) {
    const control = admissions.roomControl(roomId);
    if (admissions.roomApplicationStopped(roomId))
        throw Object.assign(new Error('Application dispatch is stopped'), { code: 'application_stopped' });
    if (control.state !== 'running')
        throw Object.assign(new Error(`Room ${roomId} is ${control.state}; new turns are fenced`), { code: 'room_paused' });
    if (generation !== undefined && generation !== control.generation) {
        throw Object.assign(new Error(`Room ${roomId} turn belongs to control generation ${generation}; current generation is ${control.generation}`), { code: 'stale_generation' });
    }
}
class NotFoundError extends Error {
}
/** An operation that declares operationKey among its inputs reads a key; every other operation is admitted under one. */
function takesKeyAsInput(opName) {
    return Object.prototype.hasOwnProperty.call((0, registry_1.getOperation)(opName).input.properties ?? {}, 'operationKey');
}
/** What a repeat of a key is answered with when the first run failed after it began to write. */
function isUnknownReceipt(v) {
    return !!v && typeof v === 'object' && v.deduplicated === true && v.outcome === 'unknown';
}
function str(v) {
    return typeof v === 'string' && v !== '' ? v : undefined;
}
function toMember(raw) {
    if (!raw || typeof raw !== 'object')
        throw new Error('member must be an object');
    const external = raw.external === true || raw.kind === 'external';
    return {
        name: String(raw.name || ''),
        kind: external ? 'external' : 'agent',
        provider: str(raw.provider),
        ...(0, resolve_1.selectionFrom)(raw, `member ${String(raw.name || '')}`),
        designation: str(raw.designation),
        systemInstruction: str(raw.systemInstruction),
        // members are talk-only unless tools are switched on explicitly (toolless: false)
        toolless: raw.toolless === false ? false : undefined,
        caps: typeof raw.caps === 'string'
            ? (0, room_supervisor_1.parseCaps)(raw.caps)
            : raw.caps && typeof raw.caps === 'object'
                ? (0, room_supervisor_1.parseCaps)(Object.entries(raw.caps).map(([k, v]) => `${k}=${v}`).join(','))
                : undefined,
        // isolated unless run with the tool's own setup is asked for explicitly (isolated: false)
        isolated: raw.isolated === false ? false : undefined,
        env: (0, inputs_1.parseEnvObject)(raw.env),
        sandbox_level: str(raw.sandbox),
        confinement: str(raw.confinement),
        ...memberAccess(raw),
    };
}
/**
 * The access controls a room member takes beyond its switches: the permission-prompt grant and its MCP servers, read by the
 * one reader every door uses. The room's own words for the level (sandbox: read-only, workspace-write, full-host) are
 * checked against the grant the same way a call's level is.
 */
function memberAccess(raw) {
    const level = raw.sandbox === 'full-host' ? 'danger-full-access' : raw.sandbox;
    const read = (0, access_1.accessFrom)({ autoGrantPermissions: raw.autoGrantPermissions, mcpServers: raw.mcpServers, sandboxPolicy: level, confinement: raw.confinement }, `member ${String(raw.name || '')}`);
    return {
        ...(read.autoGrantPermissions !== undefined ? { autoGrantPermissions: read.autoGrantPermissions } : {}),
        ...(read.mcpServers ? { mcpServers: read.mcpServers } : {}),
    };
}
/** One member's agent state as text: the engine's reason first, then the agent's own note, labelled as such. */
function renderAgentState(v) {
    const r = v.reason;
    const why = Array.isArray(r.waitingOn)
        ? `waiting on ${r.waitingOn.map((w) => `${w.kind} ${w.id}`).join(', ')}`
        : Array.isArray(r.jobIds)
            ? `owed work ${[...r.jobIds, ...(Array.isArray(r.turnIds) ? r.turnIds.map((t) => `turn ${t}`) : [])].join(', ')}${r.requestedBy ? `, asked by ${r.requestedBy}` : ''}`
            : `idle since ${r.since}`;
    const lines = [`@${v.member} ${v.state} (revision ${v.stateRevision}, since ${v.since}) health ${v.health}`, `  reason: ${why}`];
    if (v.note)
        lines.push(`  note (written by the agent, untrusted): ${v.note.text}`);
    return lines.join('\n');
}
function renderMessages(messages) {
    return messages
        .map((m) => `#${m.seq} ${m.kind || 'message'} ${m.from}${m.to && m.to.length ? ' -> @' + m.to.join(', @') : ''}: ${m.text}`)
        .join('\n');
}
function renderRoom(room) {
    const members = room.members
        .map((m) => m.kind === 'external'
        ? `  @${m.name} (external)`
        : `  @${m.name} ${m.provider}${m.model ? '/' + m.model : ''}${m.designation ? ' #' + m.designation : ''}`)
        .join('\n');
    return `${room.id}  "${room.name}"${room.closed ? ' [closed]' : ''}${room.topic ? '  ' + room.topic : ''}\n${members || '  (no members)'}`;
}
function parseMemberSpec(spec) {
    // a bare name is a saved name (callmesh name set ...): provider, model and designation come from the directory
    if (/^[A-Za-z][A-Za-z0-9_-]*$/.test(spec.trim()))
        return { name: spec.trim() };
    const m = /^([^=]+)=([^:#]+)(?::([^#]+))?(?:#(.+))?$/.exec(spec);
    if (!m)
        throw new Error(`Bad --member "${spec}". Use a saved name, or <name>=<provider>[:<model>][#<designation>]`);
    return { name: m[1], provider: m[2], model: m[3], designation: m[4] };
}
/** MCP tool name -> operation name. The tool's arguments are the operation's input as they are. */
exports.MCP_OPS = {
    callmesh_application_operation: 'application.operation.get',
    callmesh_work_hold_begin: 'work.hold.begin',
    callmesh_work_hold_reconcile: 'work.hold.reconcile',
    callmesh_work_hold_status: 'work.hold.status',
    callmesh_room_conclude: 'room.conclude',
    callmesh_room_conclusion: 'room.conclusion.get',
    callmesh_room_final: 'room.final',
    callmesh_room_direction: 'room.direction',
    callmesh_room_member_add: 'room.member.add',
    callmesh_room_capabilities: 'room.capabilities',
    callmesh_room_create: 'room.create',
    callmesh_room_list: 'room.list',
    callmesh_room_get: 'room.get',
    callmesh_room_add_member: 'room.add',
    callmesh_room_remove_member: 'room.remove',
    callmesh_room_post: 'room.post',
    callmesh_room_read: 'room.read',
    callmesh_room_progress: 'room.progress',
    callmesh_room_agent_state: 'agent.state.get',
    callmesh_room_operation: 'operation.get',
    callmesh_application_control: 'application.control',
    callmesh_application_control_status: 'application.control.get',
    callmesh_room_control: 'room.control',
    callmesh_room_control_status: 'room.control.get',
    callmesh_operation_events: 'operation.events',
    callmesh_room_send: 'room.send',
    callmesh_room_withdraw: 'room.withdraw',
    callmesh_room_reconcile: 'room.reconcile',
    callmesh_room_inbox: 'room.inbox',
    callmesh_room_steer: 'room.steer',
    callmesh_room_close: 'room.close',
    callmesh_room_verify: 'room.verify',
    callmesh_room_grant: 'room.grant',
    callmesh_room_revoke: 'room.revoke',
    callmesh_room_claim: 'room.claim',
    callmesh_room_release: 'room.release',
    callmesh_room_promote: 'room.promote',
};
exports.RETRY_KEY_DESCRIPTION = 'Optional retry key. Send the same key again to repeat this exact request safely: the engine runs it once and returns the first result. A different request under the same key is refused. Look a key up with callmesh_room_operation.';
exports.TOKEN_DESCRIPTION = 'Optional access token for this room, when the host requires tokens. It is sign-in material: it is not part of the operation input and is never stored in the room.';
/**
 * Adds the two envelope fields every room tool takes beside its input (callMcpTool takes them out before the operation is
 * checked): the token on every tool, and the retry key on every tool whose operation changes something. A lookup that
 * declares operationKey as its own input already has the field and keeps it.
 */
function addEnvelopeFields(tool) {
    const opName = exports.MCP_OPS[tool.name];
    const properties = { ...(tool.inputSchema.properties ?? {}) };
    properties[exports.MCP_TOKEN_FIELD] = { type: 'string', description: exports.TOKEN_DESCRIPTION };
    if (opName && (0, registry_1.getOperation)(opName).mutates)
        properties[exports.MCP_RETRY_KEY_FIELD] = { type: 'string', description: exports.RETRY_KEY_DESCRIPTION };
    return { ...tool, inputSchema: { ...tool.inputSchema, properties } };
}
// ---------------------------------------------------------------------------------------------------------------
// the room tool definitions and the command table: module level, so the operating guide reads them without a running engine
const memberSchema = {
    type: 'object',
    properties: {
        name: { type: 'string', description: 'Handle used with @, e.g. "reviewer1". Letters, digits, _ or -.' },
        provider: { type: 'string', description: 'claude, codex, agy, grok or kimi. Required unless external.' },
        ...(0, inputs_1.selectionProperties)(),
        designation: { type: 'string', description: 'A role label shown beside the member, e.g. "reviewer". It is a label, not an address: @name matches only the exact member name.' },
        systemInstruction: { type: 'string' },
        isolated: { type: 'boolean', description: 'Default: request provider-specific isolation, whose effect varies by provider. false = do not request isolation switches and declare danger-full-access. Members request hooks off, but hooks may still run where suppression is unsupported. The isolated declaration is read-only (workspace-write with tools); these are declared access levels, not an operating-system sandbox.' },
        env: { type: 'object', additionalProperties: { type: 'string' }, description: 'Extra environment variables for this member\'s process, as { NAME: "value" }. Values go to the child process only.' },
        caps: {
            type: 'object',
            properties: { turns: { type: 'integer', minimum: 1 }, tries: { type: 'integer', minimum: 1 }, minutes: { type: 'number', minimum: 1 } },
            description: 'Per-member limits: turns in this room (default 6), failed tries (3), minutes per turn (30). A person @-mentioning the member raises its turn cap by 1.',
        },
        toolless: { type: 'boolean', description: 'Members are talk-only by default. Pass false to let this member use its tools (files, commands) in the room folder; only for members you trust with what other members write.' },
        sandbox: { type: 'string', enum: ['read-only', 'workspace-write', 'full-host'], description: 'Declared sandbox level for this member (read-only, workspace-write, full-host).' },
        confinement: { type: 'string', enum: ['os-sandbox', 'folder-only', 'none'], description: 'Minimum confinement mechanism required from the provider driver (os-sandbox, folder-only, none).' },
        external: { type: 'boolean', description: 'A person, app or cloud agent that posts and reads through the API; never started by callmesh.' },
    },
    required: ['name'],
};
const roomProp = { type: 'string', description: 'Room id or name' };
const STRICT = ' Input is checked strictly: a wrong type or an unknown field is refused with invalid_input and nothing is written.';
const baseTools = [
    { name: 'callmesh_application_operation', description: 'Read one owner-authorized application operation without retrying it.', inputSchema: { type: 'object', properties: { applicationId: { type: 'string' }, operation: { type: 'string' }, targetOperationKey: { type: 'string' }, targetOperationId: { type: 'string' }, lookupKey: { type: 'string' }, provenance: { type: 'object' } }, required: ['applicationId', 'operation', 'lookupKey', 'provenance'] } },
    { name: 'callmesh_work_hold_begin', description: 'Fence affected work before a Beads hold journal write.', inputSchema: { type: 'object', properties: { workRef: { type: 'string' }, affectedWorkRefs: { type: 'array', items: { type: 'string' } }, expectedGeneration: { type: 'integer' }, eventDigest: { type: 'string' }, eventKeyHash: { type: 'string' }, affectedRevision: { type: 'string' }, action: { type: 'string', enum: ['record', 'release'] } }, required: ['workRef', 'affectedWorkRefs', 'expectedGeneration', 'eventDigest', 'eventKeyHash', 'affectedRevision', 'action'] } },
    { name: 'callmesh_work_hold_reconcile', description: 'Settle a pending fence after the engine verifies the Beads journal event.', inputSchema: { type: 'object', properties: { beginOperationId: { type: 'string' }, expectedGeneration: { type: 'integer' }, eventDigest: { type: 'string' } }, required: ['beginOperationId', 'expectedGeneration', 'eventDigest'] } },
    { name: 'callmesh_work_hold_status', description: 'Read a work hold fence.', inputSchema: { type: 'object', properties: { workRef: { type: 'string' } }, required: ['workRef'] } },
    { name: 'callmesh_room_conclude', description: 'Fence new dispatch and begin a bounded factual conclusion.', inputSchema: { type: 'object', properties: { room: roomProp, expectedGeneration: { type: 'integer' }, deadlineMs: { type: 'integer' }, maxClosingTurns: { type: 'integer' }, participants: { type: 'array', items: { type: 'string' } }, lead: { type: 'string' }, provenance: { type: 'object' } }, required: ['room', 'expectedGeneration', 'deadlineMs', 'maxClosingTurns', 'participants', 'lead'] } },
    { name: 'callmesh_room_conclusion', description: 'Read the bounded conclusion state and factual report.', inputSchema: { type: 'object', properties: { room: roomProp }, required: ['room'] } },
    { name: 'callmesh_room_final', description: 'Record one participant final contribution under a unique operation key.', inputSchema: { type: 'object', properties: { room: roomProp, participant: { type: 'string' }, from: { type: 'string' }, text: { type: 'string' } }, required: ['room', 'participant', 'from', 'text'] } },
    { name: 'callmesh_room_member_add', description: 'Add a pinned participant with owner provenance to a quiescent Opstead room.', inputSchema: { type: 'object', properties: { room: roomProp, expectedGeneration: { type: 'integer' }, seat: { type: 'object' }, requestDigest: { type: 'string' }, provenance: { type: 'object' } }, required: ['room', 'expectedGeneration', 'seat', 'requestDigest', 'provenance'] } },
    { name: 'callmesh_room_direction', description: 'Update room goal or topic with a signed owner request and expected direction revision.', inputSchema: { type: 'object', properties: { room: roomProp, expectedRevision: { type: 'integer' }, goal: { type: 'string' }, topic: { type: 'string' }, provenance: { type: 'object' } }, required: ['room', 'expectedRevision'] } },
    { name: 'callmesh_room_capabilities', description: 'Discover verified room metadata and owner-message features; incomplete dispatch and conclusion features are unavailable.', inputSchema: { type: 'object', properties: {} } },
    { name: 'callmesh_application_control', description: 'Fence a named application and stop or resume its registered room executions.', inputSchema: { type: 'object', properties: { applicationId: { type: 'string' }, action: { type: 'string', enum: ['stop_all', 'kill_all', 'resume_all'] }, provenance: { type: 'object' } }, required: ['applicationId', 'action', 'provenance'] } },
    { name: 'callmesh_application_control_status', description: 'Read a named application dispatch fence.', inputSchema: { type: 'object', properties: { applicationId: { type: 'string' } }, required: ['applicationId'] } },
    { name: 'callmesh_room_control', description: 'Pause or resume a room with signed owner provenance.', inputSchema: { type: 'object', properties: { room: roomProp, action: { type: 'string', enum: ['pause', 'resume', 'interrupt', 'stop', 'kill'] }, expectedGeneration: { type: 'integer' }, provenance: { type: 'object' } }, required: ['room', 'action', 'provenance'] } },
    { name: 'callmesh_room_control_status', description: 'Read the current room control state.', inputSchema: { type: 'object', properties: { room: roomProp }, required: ['room'] } },
    { name: 'callmesh_operation_events', description: 'Read durable operation events for a room.', inputSchema: { type: 'object', properties: { room: roomProp, after: { type: 'string' }, limit: { type: 'integer' } }, required: ['room'] } },
    {
        name: 'callmesh_room_create',
        description: 'Create a named room where several agents are members and talk to each other. ' + ADDRESSING + SLOW + STRICT,
        inputSchema: {
            type: 'object',
            properties: {
                name: { type: 'string' },
                topic: { type: 'string' },
                applicationId: { type: 'string' },
                opstead: { type: 'object', additionalProperties: true },
                provenance: { type: 'object' },
                cd: { type: 'string', description: 'The room folder. Each agent member works in its own copy of it under <cd>/.room/<member>/ (a git worktree when cd is in a git repo, else a copy), unless sharedCwd is true' },
                sharedCwd: { type: 'boolean', description: 'true = every member works in cd itself (no per-member folder)' },
                maxHops: { type: 'integer', description: 'Most agent turns one post may trigger (default 6, max 50)' },
                replySchema: { type: 'object', description: 'Optional schema for the "data" of a member\'s structured reply. A member may end its reply with a fenced json block { text?, to?, pass?, data? }; data must satisfy this schema (supported: type, required, properties, enum, items) or it is dropped and an error message records why.' },
                principals: { type: 'array', items: { type: 'string' }, description: 'Names that may post, send and steer without being members. The list replaces the host\'s default list (which is empty unless the host sets one).' },
                members: { type: 'array', items: memberSchema },
            },
            required: ['name'],
        },
    },
    {
        name: 'callmesh_room_list',
        description: 'List rooms (open ones unless includeClosed is true).',
        inputSchema: { type: 'object', properties: { includeClosed: { type: 'boolean' } } },
    },
    {
        name: 'callmesh_room_get',
        description: 'Show one room: its members (each with its membership id, generation and agent state), topic and last message number. Reading settles the agent state record of the room: a change the records already show is written to its event stream.',
        inputSchema: { type: 'object', properties: { room: roomProp }, required: ['room'] },
    },
    {
        name: 'callmesh_room_add_member',
        description: 'Add an agent (needs a provider) or an external member (external: true) to a room. ' + ADDRESSING + STRICT,
        inputSchema: {
            type: 'object',
            properties: { room: roomProp, ...memberSchema.properties },
            required: ['room', 'name'],
        },
    },
    {
        name: 'callmesh_room_remove_member',
        description: 'Remove a member from a room.',
        inputSchema: { type: 'object', properties: { room: roomProp, name: { type: 'string' } }, required: ['room', 'name'] },
    },
    {
        name: 'callmesh_room_post',
        description: 'Post a message to a room as "from": a member of the room, or one of its principals. Any other sender is refused with unknown_sender and the refusal is recorded. ' + ADDRESSING + SLOW +
            'With background: true it records the post and returns { jobId, jobIds, roomId, seq } at once: one job per addressed agent, all running together. With deliver: false the message is recorded without waking anyone.' + STRICT,
        inputSchema: {
            type: 'object',
            properties: {
                room: roomProp,
                provenance: { type: 'object' },
                actorInstance: { type: 'string', description: 'Declared participant or owner instance, separate from verified provenance.' },
                from: { type: 'string', description: 'Sender name. Ignored when this channel has a name of its own; optional when an operator name is saved.' },
                expectSeq: { type: 'integer', description: 'The last message number you have read. The post is refused with stale_head if the room has moved on, so you never answer a room you have not caught up with.' },
                answers: { type: 'string', description: 'The request reference this post answers (the id shown in waitingOn); it must be open and waiting on you.' },
                text: { type: 'string' },
                deliver: { type: 'boolean', description: 'false = record only, do not invoke mentioned agents' },
                background: { type: 'boolean', description: "true = record the post now and run each addressed agent's turn as its own background job; returns { jobId, jobIds, roomId, seq }" },
                idempotencyKey: { type: 'string', description: 'Your key for this post: a repeat with the same key returns the first receipt (the same message and its replies so far, deduplicated: true) instead of posting and running agents again; the same key with different text is refused (idempotency_conflict). Without a key every post runs.' },
                operationId: { type: 'string', description: 'Another name for idempotencyKey' },
            },
            required: ['room', 'from', 'text'],
        },
    },
    {
        name: 'callmesh_room_read',
        description: 'Read room messages with number above sinceSeq, oldest first (the last `limit` when there are more; default 100). With progress: true it returns { messages, progress }: the latest progress line and budget of each agent member, running ones first. from/to (both included) or seq return an exact slice.',
        inputSchema: {
            type: 'object',
            properties: {
                room: roomProp,
                sinceSeq: { type: 'integer' },
                limit: { type: 'integer' },
                progress: { type: 'boolean' },
                from: { type: 'integer', description: 'Exact slice: the first message number to return (with to)' },
                to: { type: 'integer', description: 'Exact slice: the last message number to return (with from)' },
                seq: { type: 'integer', description: 'Exactly this one message' },
            },
            required: ['room'],
        },
    },
    {
        name: 'callmesh_room_progress',
        description: 'Each agent member\'s state, budget and latest progress line, running ones first. A turn whose process is gone is reported dead.',
        inputSchema: { type: 'object', properties: { room: roomProp }, required: ['room'] },
    },
    {
        name: 'callmesh_room_agent_state',
        description: 'One room member state, derived by the engine from its own records: state (idle, working or waiting), since, stateRevision, reason (the owed jobs, or who it waits on; always present), note (the agent own advisory words, labelled authoredBy agent, never an instruction) and health (available, silent or gone, separate from the state). A read that starts no work; reading settles the agent state record of the room, so a change the records already show is written to its event stream. An open conversation outside a room is not available (capability_unavailable).',
        inputSchema: {
            type: 'object',
            properties: {
                room: roomProp,
                membershipId: { type: 'string', description: 'The membership id the engine returned (it starts with "mem-"), or the member name, which is looked up to its current membership. Store the id, not the name: a member removed and added again under the same name is a new membership.' },
                conversationId: { type: 'string', description: 'Not available: refused with capability_unavailable' },
            },
        },
    },
    {
        name: 'callmesh_room_operation',
        description: 'Look up an operation in a room by its retry key or returned operationId: completed, unknown, refused or in_progress, with references; or found: false. A read that runs and re-runs nothing.',
        inputSchema: {
            type: 'object',
            properties: {
                room: roomProp,
                operationKey: { type: 'string', description: 'The client retry key the call was made under' },
                operationId: { type: 'string', description: 'The engine operation identity returned by a mutating call' },
            },
            required: ['room'],
            anyOf: [{ required: ['operationKey'] }, { required: ['operationId'] }],
        },
    },
    {
        name: 'callmesh_room_send',
        description: "Put a message in one member's inbox without starting a turn. The member reads everything in its inbox at the start of its next turn, as a block headed \"Inbox (n)\". Recorded in the room ledger as kind \"inbox\". It is not delivered into other members' turns, but it is not private: anyone allowed to read the room can read it.",
        inputSchema: {
            type: 'object',
            properties: {
                room: roomProp, to: { type: 'string', description: 'Member name (a principal of the room when awaitsReply is true)' }, text: { type: 'string' }, from: { type: 'string' },
                awaitsReply: { type: 'boolean', description: 'true = the sender waits for an answer: it is reported as waiting until the recipient answers, the request is withdrawn or it is closed for another recorded cause. Needs nonempty request text; the room\'s ordinary message limits apply, and only the note taken from it is cut to the note byte limit.' },
                answers: { type: 'string', description: 'The request reference this message answers (the id shown in waitingOn). It must be open and waiting on you. With none, a message that addresses a waiting member answers the oldest open request between you.' },
            },
            required: ['room', 'to', 'text'],
        },
    },
    {
        name: 'callmesh_room_reconcile',
        description: 'Run the coordinator for a room: it starts what the records say is owed (a replacement for an interrupted turn that is safe to repeat, a queued follow-up, a recovery turn) and closes requests that cannot be delivered, then returns what it started and closed. Reading a room never does this; this is the one operation that does, besides the writes that create the obligation.',
        inputSchema: { type: 'object', properties: { room: roomProp, from: { type: 'string' } }, required: ['room'] },
    },
    {
        name: 'callmesh_room_withdraw',
        description: 'Withdraw a blocking request (a room_send with awaitsReply, or a recorded provider prompt) by its request reference, the id of the message that carries it: its sender stops waiting on it. Only the sender or a principal of the room may. Withdrawing twice changes nothing.',
        inputSchema: {
            type: 'object',
            properties: { room: roomProp, requestId: { type: 'string', description: 'The request reference: the id shown in waitingOn' }, from: { type: 'string' } },
            required: ['room', 'requestId'],
        },
    },
    {
        name: 'callmesh_room_inbox',
        description: "List a member's inbox: direct messages (inbox and steer) not yet delivered to it, or every one with all: true.",
        inputSchema: {
            type: 'object',
            properties: { room: roomProp, member: { type: 'string' }, all: { type: 'boolean' } },
            required: ['room', 'member'],
        },
    },
    {
        name: 'callmesh_room_steer',
        description: "Interrupt a member's running turn with a message (kind \"steer\"). Where its tool takes input mid-run the steer is written into the live conversation; otherwise the turn is cancelled and restarted with the steer first. With no turn running it waits in the inbox. Returns the outcome: injected, restarted, queued, or pending (still running after waitMs).",
        inputSchema: {
            type: 'object',
            properties: {
                room: roomProp,
                to: { type: 'string', description: 'Member name' },
                text: { type: 'string' },
                from: { type: 'string' },
                waitMs: { type: 'number', description: 'How long to wait for the outcome (default 15000)' },
            },
            required: ['room', 'to', 'text'],
        },
    },
    {
        name: 'callmesh_room_close',
        description: 'Close a room. Closed rooms keep their history, accept no more posts, and every member conversation is ended.',
        inputSchema: { type: 'object', properties: { room: roomProp }, required: ['room'] },
    },
    {
        name: 'callmesh_room_grant',
        description: 'Let a principal act in a room (recorded on the ledger). Actions: post, send, steer, invite, remove, close, room:create, or *.',
        inputSchema: { type: 'object', properties: { room: roomProp, principal: { type: 'string' }, actions: { type: 'array', items: { type: 'string' } } }, required: ['room', 'principal', 'actions'] },
    },
    {
        name: 'callmesh_room_revoke',
        description: 'Stop a principal acting in a room (recorded on the ledger). Every door refuses its very next call.',
        inputSchema: { type: 'object', properties: { room: roomProp, principal: { type: 'string' } }, required: ['room', 'principal'] },
    },
    {
        name: 'callmesh_room_claim',
        description: 'Claim paths (globs) a member is about to write in a room whose members share one folder. Waits (up to waitMs, default 30000) while another holder claims an overlapping path; disjoint claims hold at once. Returns { claimId }: give it back with callmesh_room_release. Posts and reads never wait on a claim.',
        inputSchema: {
            type: 'object',
            properties: { room: roomProp, member: { type: 'string' }, globs: { type: 'array', items: { type: 'string' }, description: 'e.g. ["src/**", "README.md"]' }, waitMs: { type: 'integer' } },
            required: ['room', 'member', 'globs'],
        },
    },
    {
        name: 'callmesh_room_release',
        description: 'Give back a path claim by its claimId.',
        inputSchema: { type: 'object', properties: { room: roomProp, claimId: { type: 'string' } }, required: ['room', 'claimId'] },
    },
    {
        name: 'callmesh_room_promote',
        description: "Promote work into the room folder's repository. One promote at a time per repository (every folder and linked worktree of it), across rooms and processes; recorded on the ledger with its fence number.",
        inputSchema: { type: 'object', properties: { room: roomProp, member: { type: 'string' } }, required: ['room'] },
    },
    {
        name: 'callmesh_room_verify',
        description: 'Check the room ledger: every message is chained by hash to the one before it. Reports whether any message was changed, removed or reordered, and the current head hash.',
        inputSchema: { type: 'object', properties: { room: roomProp }, required: ['room'] },
    },
];
const GLOBAL_FLAGS = new Set(['json']);
exports.CLI_OPS = {
    'application-operation': { op: 'application.operation.get', usage: 'callmesh room application-operation --application-id <id> --operation <name> (--target-key <key> | --record-id <id>) --lookup-key <key> --provenance <json>', flags: { 'application-id': ['applicationId', 'string'], operation: ['operation', 'string'], 'target-key': ['targetOperationKey', 'string'], 'record-id': ['targetOperationId', 'string'], 'lookup-key': ['lookupKey', 'string'], provenance: ['provenance', 'string'] } },
    'hold-begin': { op: 'work.hold.begin', usage: 'callmesh room hold-begin --work-ref <ref> --affected-work-ref <ref>... --expected-generation <n> --event-digest <sha> --event-key-hash <sha> --affected-revision <sha> --action record|release --operation-id <key>', flags: { 'work-ref': ['workRef', 'string'], 'affected-work-ref': ['affectedWorkRefs', 'list'], 'expected-generation': ['expectedGeneration', 'number'], 'event-digest': ['eventDigest', 'string'], 'event-key-hash': ['eventKeyHash', 'string'], 'affected-revision': ['affectedRevision', 'string'], action: ['action', 'string'] } },
    'hold-reconcile': { op: 'work.hold.reconcile', usage: 'callmesh room hold-reconcile --begin-operation-id <id> --expected-generation <n> --event-digest <sha> --operation-id <key>', flags: { 'begin-operation-id': ['beginOperationId', 'string'], 'expected-generation': ['expectedGeneration', 'number'], 'event-digest': ['eventDigest', 'string'] } },
    'hold-status': { op: 'work.hold.status', usage: 'callmesh room hold-status --work-ref <ref>', flags: { 'work-ref': ['workRef', 'string'] } },
    conclude: { op: 'room.conclude', usage: 'callmesh room conclude --room <r> --expected-generation <n> --deadline-ms <ms> --max-closing-turns <n> --participant <actor>... --lead <actor> --provenance <json> --operation-id <key>', flags: { room: ['room', 'string'], 'expected-generation': ['expectedGeneration', 'number'], 'deadline-ms': ['deadlineMs', 'number'], 'max-closing-turns': ['maxClosingTurns', 'number'], participant: ['participants', 'list'], lead: ['lead', 'string'], provenance: ['provenance', 'string'] } },
    conclusion: { op: 'room.conclusion.get', usage: 'callmesh room conclusion --room <r>', flags: { room: ['room', 'string'] } },
    final: { op: 'room.final', usage: 'callmesh room final --room <r> --participant <actor> --from <member> --text <text> --operation-id <key>', flags: { room: ['room', 'string'], participant: ['participant', 'string'], from: ['from', 'string'] }, text: ['text', 'text-file'] },
    'member-add': { op: 'room.member.add', usage: 'callmesh room member-add --room <r> --expected-generation <n> --seat <json> --request-digest <sha256> --provenance <json> --operation-id <key>', flags: { room: ['room', 'string'], 'expected-generation': ['expectedGeneration', 'number'], seat: ['seat', 'string'], 'request-digest': ['requestDigest', 'string'], provenance: ['provenance', 'string'] } },
    direction: { op: 'room.direction', usage: 'callmesh room direction --room <r> --expected-revision <n> [--goal <text>] [--topic <text>] --provenance <json> --operation-id <key>', flags: { room: ['room', 'string'], 'expected-revision': ['expectedRevision', 'number'], goal: ['goal', 'string'], topic: ['topic', 'string'], provenance: ['provenance', 'string'] } },
    capabilities: { op: 'room.capabilities', usage: 'callmesh room capabilities', flags: {} },
    create: {
        op: 'room.create',
        usage: 'callmesh room create --name <n> [--topic t] [--cd dir] [--shared-cwd] [--max-hops n] [--reply-schema <json> | --reply-schema-file <path>] [--principal <name>]... [--member <name>=<provider>[:<model>][#<designation>]]...',
        flags: {
            'opstead': ['opstead', 'string'], 'members-json': ['members', 'string'], provenance: ['provenance', 'string'], name: ['name', 'string'], topic: ['topic', 'string'], 'application-id': ['applicationId', 'string'], cd: ['cd', 'string'], 'shared-cwd': ['sharedCwd', 'switch'],
            'max-hops': ['maxHops', 'number'], principal: ['principals', 'list'], member: ['members', 'list'],
            'reply-schema': ['replySchema', 'string'], 'reply-schema-file': ['replySchema', 'string'],
        },
    },
    add: {
        op: 'room.add',
        usage: 'callmesh room add --room <r> --name <n> (--provider <p> | --external) ' + inputs_1.SELECTION_USAGE + ' [--designation d] [--system s] [--tools] [--not-isolated] [--sandbox read-only|workspace-write|full-host] [--confinement os-sandbox|folder-only|none] [--no-auto-grant] [--mcp-servers <json>] [--env KEY=VALUE]... [--caps turns=6,tries=3,minutes=30]',
        flags: {
            room: ['room', 'string'], name: ['name', 'string'], provider: ['provider', 'string'], model: ['model', 'string'],
            weight: ['weight', 'string'], family: ['family', 'string'], effort: ['effort', 'string'], 'native-effort': ['nativeEffort', 'string'], designation: ['designation', 'string'], system: ['systemInstruction', 'string'],
            external: ['external', 'switch'], tools: ['toolless', 'switch', false], 'not-isolated': ['isolated', 'switch', false],
            sandbox: ['sandbox', 'string'], confinement: ['confinement', 'string'],
            'no-auto-grant': ['autoGrantPermissions', 'switch', false], 'mcp-servers': ['mcpServers', 'string'],
            env: ['env', 'list'], caps: ['caps', 'string'],
        },
    },
    remove: { op: 'room.remove', usage: 'callmesh room remove --room <r> --name <n>', flags: { room: ['room', 'string'], name: ['name', 'string'] } },
    post: {
        op: 'room.post',
        usage: 'callmesh room post --room <r> [--from <who>] (--text "<message>" | --text-file <path>) [--expect-seq <n>] [--idempotency-key <key>] [--background] [--no-deliver]',
        flags: {
            room: ['room', 'string'], provenance: ['provenance', 'string'], 'actor-instance': ['actorInstance', 'string'], from: ['from', 'string'], 'expect-seq': ['expectSeq', 'number'], answers: ['answers', 'string'],
            'idempotency-key': ['idempotencyKey', 'string'],
            background: ['background', 'switch'], deliver: ['deliver', 'switch'], 'no-deliver': ['deliver', 'switch', false],
        },
        text: ['text', 'text-file'],
    },
    send: {
        op: 'room.send',
        usage: 'callmesh room send --room <r> --to <member> (--text "<message>" | --text-file <path>) [--from <who>] [--awaits-reply]',
        flags: { room: ['room', 'string'], to: ['to', 'string'], from: ['from', 'string'], 'awaits-reply': ['awaitsReply', 'switch'], answers: ['answers', 'string'] },
        text: ['text', 'text-file'],
    },
    reconcile: {
        op: 'room.reconcile',
        usage: 'callmesh room reconcile --room <r> [--from <who>]',
        flags: { room: ['room', 'string'], from: ['from', 'string'] },
    },
    withdraw: {
        op: 'room.withdraw',
        usage: 'callmesh room withdraw --room <r> --request <requestId> [--from <who>]',
        flags: { room: ['room', 'string'], request: ['requestId', 'string'], from: ['from', 'string'] },
    },
    inbox: { op: 'room.inbox', usage: 'callmesh room inbox --room <r> --member <m> [--all]', flags: { room: ['room', 'string'], member: ['member', 'string'], all: ['all', 'switch'] } },
    steer: {
        op: 'room.steer',
        usage: 'callmesh room steer --room <r> --to <member> (--text "<message>" | --text-file <path>) [--from <who>] [--wait-ms n]',
        flags: { room: ['room', 'string'], to: ['to', 'string'], from: ['from', 'string'], 'wait-ms': ['waitMs', 'number'] },
        text: ['text', 'text-file'],
    },
    read: {
        op: 'room.read',
        usage: 'callmesh room read --room <r> [--since <seq>] [--limit n] [--progress] [--from <seq> --to <seq>] [--seq <n>]',
        flags: {
            room: ['room', 'string'], since: ['sinceSeq', 'number'], limit: ['limit', 'number'], progress: ['progress', 'switch'],
            from: ['from', 'number'], to: ['to', 'number'], seq: ['seq', 'number'],
        },
    },
    progress: { op: 'room.progress', usage: 'callmesh room progress --room <r>', flags: { room: ['room', 'string'] } },
    state: {
        op: 'agent.state.get',
        usage: 'callmesh room state --room <r> --membership <member>',
        flags: { room: ['room', 'string'], membership: ['membershipId', 'string'], conversation: ['conversationId', 'string'] },
    },
    'application-control': { op: 'application.control', usage: 'callmesh room application-control --application-id <id> --action stop_all|kill_all|resume_all --provenance <json> --operation-id <key>', flags: { 'application-id': ['applicationId', 'string'], action: ['action', 'string'], provenance: ['provenance', 'string'] } },
    'application-status': { op: 'application.control.get', usage: 'callmesh room application-status --application-id <id>', flags: { 'application-id': ['applicationId', 'string'] } },
    control: { op: 'room.control', usage: 'callmesh room control --room <r> --action pause|resume --provenance <json> --operation-id <key>', flags: { room: ['room', 'string'], action: ['action', 'string'], 'expected-generation': ['expectedGeneration', 'number'], provenance: ['provenance', 'string'] } },
    'control-status': { op: 'room.control.get', usage: 'callmesh room control-status --room <r>', flags: { room: ['room', 'string'] } },
    events: { op: 'operation.events', usage: 'callmesh room events --room <r> [--after <cursor>] [--limit <n>]', flags: { room: ['room', 'string'], after: ['after', 'string'], limit: ['limit', 'number'] } },
    operation: {
        op: 'operation.get',
        usage: 'callmesh room operation --room <r> (--operation-id <key> | --record-id <operationId>)',
        flags: { room: ['room', 'string'], 'operation-id': ['operationKey', 'string'], 'record-id': ['operationId', 'string'] },
    },
    list: { op: 'room.list', usage: 'callmesh room list [--all]', flags: { all: ['includeClosed', 'switch'] } },
    show: { op: 'room.get', usage: 'callmesh room show --room <r>', flags: { room: ['room', 'string'] } },
    close: { op: 'room.close', usage: 'callmesh room close --room <r>', flags: { room: ['room', 'string'] } },
    verify: { op: 'room.verify', usage: 'callmesh room verify --room <r>', flags: { room: ['room', 'string'] } },
    grant: { op: 'room.grant', usage: 'callmesh room grant --room <r> --principal <name> --action <a>...', flags: { room: ['room', 'string'], principal: ['principal', 'string'], action: ['actions', 'list'] } },
    revoke: { op: 'room.revoke', usage: 'callmesh room revoke --room <r> --principal <name>', flags: { room: ['room', 'string'], principal: ['principal', 'string'] } },
    claim: {
        op: 'room.claim',
        usage: 'callmesh room claim --room <r> --member <m> --glob <glob>... [--wait-ms n]',
        flags: { room: ['room', 'string'], member: ['member', 'string'], glob: ['globs', 'list'], 'wait-ms': ['waitMs', 'number'] },
    },
    release: { op: 'room.release', usage: 'callmesh room release --room <r> --claim <claimId>', flags: { room: ['room', 'string'], claim: ['claimId', 'string'] } },
    promote: { op: 'room.promote', usage: 'callmesh room promote --room <r> [--member <m>]', flags: { room: ['room', 'string'], member: ['member', 'string'] } },
};
/** How long room.claim waits for an overlapping claim when no waitMs is given. */
exports.DEFAULT_CLAIM_WAIT_MS = 30_000;
/** The name of the field that carries the access token beside an MCP tool's input. */
exports.MCP_TOKEN_FIELD = '_token';
/** The name of the field that carries the retry key beside an MCP tool's input (CLI and HTTP have their own, see the guide). */
exports.MCP_RETRY_KEY_FIELD = 'operationKey';
/** The room tools as the tool list serves them: the definitions with the two envelope fields added. Needs no running engine. */
function roomMcpTools() {
    return baseTools.map(addEnvelopeFields);
}
/**
 * The HTTP routes of each registry operation, as handleHttp serves them ({room} etc. are path segments). An operation with no
 * route is reachable on the other doors only. A test calls every route and checks that the handler recognises it.
 */
exports.ROOM_HTTP_ROUTES = {
    'application.operation.get': ['POST /applications/{applicationId}/operations/lookup'],
    'work.hold.begin': ['POST /work/holds/begin'],
    'work.hold.reconcile': ['POST /work/holds/reconcile'],
    'work.hold.status': ['GET /work/holds/{workRef}'],
    'room.conclude': ['POST /rooms/{room}/conclusion'],
    'room.conclusion.get': ['GET /rooms/{room}/conclusion'],
    'room.final': ['POST /rooms/{room}/finals'],
    'room.direction': ['POST /rooms/{room}/direction'],
    'room.member.add': ['POST /rooms/{room}/managed-members'],
    'room.capabilities': ['GET /rooms/capabilities'],
    'room.create': ['POST /rooms'],
    'room.list': ['GET /rooms'],
    'room.get': ['GET /rooms/{room}'],
    'agent.state.get': ['GET /rooms/{room}/members/{membershipId}/state', 'GET /agents/state?room={room}&membershipId={membershipId}'],
    'application.control': ['POST /applications/{applicationId}/control'],
    'application.control.get': ['GET /applications/{applicationId}/control'],
    'room.control': ['POST /rooms/{room}/control'],
    'room.control.get': ['GET /rooms/{room}/control'],
    'operation.events': ['GET /rooms/{room}/events'],
    'operation.get': ['GET /rooms/{room}/operations/{operationKey}', 'GET /rooms/{room}/operations/by-id/{operationId}'],
    'room.add': ['POST /rooms/{room}/members'],
    'room.remove': ['DELETE /rooms/{room}/members/{name}'],
    'room.post': ['POST /rooms/{room}/messages'],
    'room.send': ['POST /rooms/{room}/inbox'],
    'room.reconcile': ['POST /rooms/{room}/reconcile'],
    'room.withdraw': ['DELETE /rooms/{room}/requests/{requestId}'],
    'room.inbox': ['GET /rooms/{room}/inbox?member={member}'],
    'room.steer': ['POST /rooms/{room}/steer'],
    'room.read': ['GET /rooms/{room}/messages'],
    'room.progress': ['GET /rooms/{room}/progress'],
    'room.verify': ['GET /rooms/{room}/verify'],
    'room.grant': [],
    'room.revoke': [],
    'room.close': ['POST /rooms/{room}/close'],
    'room.claim': ['POST /rooms/{room}/claims'],
    'room.release': ['DELETE /rooms/{room}/claims/{claimId}'],
    'room.promote': ['POST /rooms/{room}/promote'],
};
/** The signed webhook routes (the webhook door): the body is signed with the engine's key. */
exports.ROOM_WEBHOOK_ROUTES = {
    'room.create': ['POST /hooks/rooms'],
    'room.post': ['POST /hooks/{room}'],
};
function createRoomSurface(router, opts = {}) {
    const rooms = opts.rooms ||
        new room_manager_1.RoomManager({
            agentTurn: (0, room_manager_1.createOperatorAgentTurn)(new cli_operator_1.ExternalCliOperator(router)),
            stateDir: opts.stateDir,
            defaultPrincipals: opts.defaultPrincipals,
            selectionCatalog: (provider) => (typeof router.selectionCatalogSnapshot === 'function' ? router.selectionCatalogSnapshot(provider) : undefined),
            memberGuard: (member) => {
                if (member.kind !== 'agent' || !member.provider || typeof router?.getProvider !== 'function')
                    return;
                const driver = router.getProvider(member.provider);
                if (member.toolless !== false && typeof router.supportsToolless === 'function' && !router.supportsToolless(member.provider)) {
                    throw Object.assign(new Error(`'${member.provider}' cannot be held to talk-only: its command-line tool has no switch that removes its tools.`), { code: 'unsupported_confinement' });
                }
                if (member.confinement)
                    (0, confinement_1.assertConfinement)(driver, member.confinement);
                if (driver.confinement !== undefined)
                    (0, confinement_1.assertConfinement)(driver, (0, confinement_1.memberSandboxPolicy)(member), { toolless: member.toolless !== false && typeof router.supportsToolless === 'function' && router.supportsToolless(member.provider) });
            },
            onProgress: (room, event) => publishRoomProgress(router, room, event),
            onMessage: (room, message) => {
                router.hub.publish({
                    channel: 'room:' + room.id,
                    sender: message.from,
                    text: message.text,
                    type: 'message',
                    metadata: { seq: message.seq, kind: message.kind, mentions: message.mentions, roomName: room.name },
                });
            },
        });
    // a member whose process is found gone is published, and the state change it causes is recorded at once
    const onLiveness = (room) => (ev) => {
        publishRoomProgress(router, room, ev);
        if (ev.kind === 'member_died')
            rooms.settleAgentStates(room.id);
    };
    const find = (idOrName) => {
        const key = str(idOrName);
        if (!key)
            throw new registry_1.OperationError('invalid_input', 'room is required (id or name)');
        const room = rooms.get(key);
        if (!room)
            throw new NotFoundError(`Unknown room: ${key}`);
        return room;
    };
    // the sender name is stamped here, not taken on trust, whenever this channel has a name of its own
    const sender = (explicit) => {
        const from = opts.resolveSender ? opts.resolveSender(str(explicit)) : str(explicit);
        if (!from)
            throw new registry_1.OperationError('invalid_input', 'from is required');
        return from;
    };
    /** Read-only target resolution: the room the operation names, before anything is written. */
    const resolveTarget = (input) => {
        if (input.room === undefined)
            return { target: {} };
        const room = find(input.room);
        return { room, target: { roomId: room.id, roomName: room.name, cwd: room.cd } };
    };
    const createRoom = (input) => {
        const created = rooms.create({
            name: input.name,
            opstead: input.opstead,
            topic: input.topic,
            cd: input.cd,
            sharedCwd: input.sharedCwd === true ? true : undefined,
            maxHops: input.maxHops,
            replySchema: input.replySchema,
            principals: input.principals,
            members: Array.isArray(input.members) ? input.members.map(toMember) : undefined,
            createdBy: input.createdBy,
            ownerProof: input.ownerProof, ownerProofBody: input.ownerProofBody,
            parentRoomId: input.parentRoomId,
        });
        if (created.opstead)
            admissions.bindRoomWork(created.id, created.opstead.work_ref);
        if (input.applicationId)
            admissions.attachApplicationRoom(input.applicationId, created.id);
        return projectRoom(created);
    };
    /** Runs one admitted operation on its canonical input. */
    const execute = async (opName, input, room, who = {}) => {
        switch (opName) {
            case 'work.hold.status': return admissions.workFence(input.workRef);
            case 'room.conclusion.get': {
                admissions.finishRoomConclusion(room.id);
                return admissions.roomConclusion(room.id) ?? { state: null };
            }
            case 'room.direction': return rooms.updateOpsteadDirection(room.id, input.expectedRevision, { goal: input.goal, topic: input.topic }, input._leadGuard);
            case 'room.capabilities': {
                const evidence = await (0, policy_evidence_1.policyEvidence)(() => router.getProvider('codex').discover());
                return { opsteadMetadata: 'opstead-room.v1', ownerCreateProof: 'opstead.owner-proof/1', ownerMessageProof: 'opstead.owner-proof/1', ownerMemberAddProof: 'opstead.owner-proof/1', opsteadMessageAttribution: 'v1', boundedConclusion: 'v1', holdAdmission: 'v1', executionPolicy: evidence.available ? 'codex-native.v1' : null, dispatchReady: evidence.available };
            }
            case 'room.create': return createRoom(input);
            case 'application.control.get': return admissions.applicationControl(input.applicationId);
            case 'room.list':
                return rooms.list(input.includeClosed === true).map(projectRoom);
            case 'room.get': {
                // each membership carries its agent state object (state, reason, note, health)
                await (0, member_liveness_1.checkRoomLivenessOnce)(rooms.roomPath(room.id), onLiveness(room));
                const states = new Map(rooms.agentStates(room.id).map((s) => [s.membershipId, s]));
                return { ...projectRoom(room), members: room.members.map((m) => ({ ...m, ...(room.opstead ? { executionReadiness: memberReadiness(room, m) } : {}), agentState: states.get(m.membershipId) })) };
            }
            case 'agent.state.get': {
                if (input.conversationId !== undefined) {
                    if (input.membershipId !== undefined)
                        throw new registry_1.OperationError('invalid_input', 'agent.state.get takes a membershipId or a conversationId, not both');
                    // an open conversation outside a room has no engine-held records to derive a state from in this build
                    throw new registry_1.OperationError('capability_unavailable', 'agent.state.get is not available for a conversation: agent state is derived for room members only');
                }
                if (!room || input.membershipId === undefined)
                    throw new registry_1.OperationError('invalid_input', 'agent.state.get needs room and membershipId (or a conversationId)');
                await (0, member_liveness_1.checkRoomLivenessOnce)(rooms.roomPath(room.id), onLiveness(room));
                try {
                    return rooms.agentState(room.id, input.membershipId);
                }
                catch (err) {
                    if (err instanceof Error && /^No member /.test(err.message))
                        throw new NotFoundError(err.message);
                    throw err;
                }
            }
            case 'room.control.get':
                admissions.settleRoomPause(room.id);
                admissions.settleRoomStop(room.id);
                {
                    const status = admissions.roomControl(room.id);
                    return { ...status, observedState: status.state, executions: admissions.roomExecutions(room.id).map(e => ({ executionId: e.executionId, state: 'unknown' })), ...admissions.roomControlRequest(room.id, status.operationId, who.principal) };
                }
            case 'operation.events':
                return admissions.events({ after: input.after, limit: input.limit, room: room.id });
            case 'operation.get': {
                // what became of one operation key in this room; never runs or re-runs anything
                if (input.operationKey !== undefined && input.operationId !== undefined)
                    throw new registry_1.OperationError('invalid_input', 'operation.get takes operationKey or operationId, not both');
                const fence = admissions.membershipFence(room.id);
                if (fence) {
                    const evidence = rooms.membershipEvidence(room.id, fence.operationId);
                    const r = evidence?.receipt;
                    if (evidence && evidence.expectedGeneration === fence.expectedGeneration && evidence.seatDigest === fence.seatDigest && r?.roomId === room.id && r?.operationId === fence.operationId && r?.generation === fence.expectedGeneration + 1 && r?.member?.membershipId)
                        admissions.reconcileMembership(room.id, fence.operationId, fence.seatDigest, r);
                }
                const found = input.operationId !== undefined
                    ? admissions.lookupById(room.id, input.operationId, who.principal)
                    : admissions.lookup(room.id, input.operationKey, who.principal);
                return found ?? { found: false, room: room.id, ...(input.operationKey !== undefined ? { operationKey: input.operationKey } : { operationId: input.operationId }) };
            }
            case 'room.add': {
                const { room: _r, ...member } = input;
                const added = toMember(member);
                // a connector's live model list (codex) is read before the member is resolved, so its levels are the program's own
                if (added.provider && typeof router.warmSelectionCatalog === 'function')
                    await router.warmSelectionCatalog(added.provider);
                return rooms.addMember(room.id, added);
            }
            case 'room.remove':
                return rooms.removeMember(room.id, input.name);
            case 'room.post':
                return postRoom(room, input);
            case 'room.send':
                return rooms.send(room.id, { from: sender(input.from), to: input.to, text: input.text, awaitsReply: input.awaitsReply, fromMembershipId: input.fromMembershipId, toMembershipId: input.toMembershipId, answers: input.answers });
            case 'room.reconcile': {
                // find the deaths first, then run the coordinator once: the one step that starts or closes anything
                await (0, member_liveness_1.checkRoomLivenessOnce)(rooms.roomPath(room.id), (ev) => publishRoomProgress(router, room, ev));
                return rooms.coordinateAgents(room.id);
            }
            case 'room.withdraw':
                return rooms.withdrawRequest(room.id, input.requestId, sender(input.from));
            case 'room.inbox':
                return rooms.inbox(room.id, input.member, { includeDelivered: input.all === true });
            case 'room.steer': {
                const waitMs = typeof input.waitMs === 'number' ? Math.max(0, Math.min(120_000, input.waitMs)) : undefined;
                return rooms.steer(room.id, { from: sender(input.from), to: input.to, text: input.text, waitMs });
            }
            case 'room.read': {
                const messages = rooms.read(room.id, { sinceSeq: input.sinceSeq, limit: input.limit, from: input.from, to: input.to, seq: input.seq });
                if (input.progress !== true)
                    return messages;
                return { messages, progress: await progressOf(room) };
            }
            case 'room.progress':
                return progressOf(room);
            case 'room.verify':
                return rooms.verify(room.id);
            case 'room.close':
                return rooms.close(room.id);
            case 'room.grant':
                return rooms.grant(room.id, input.principal, input.actions);
            case 'room.revoke':
                return rooms.revoke(room.id, input.principal);
            case 'room.claim': {
                const lease = await rooms.claim(room.id, input.member, input.globs, { waitMs: input.waitMs ?? exports.DEFAULT_CLAIM_WAIT_MS });
                return { roomId: room.id, member: String(input.member).toLowerCase(), claimId: lease.id, globs: input.globs };
            }
            case 'room.release':
                return { roomId: room.id, claimId: input.claimId, released: rooms.releaseClaim(room.id, input.claimId) };
            case 'room.promote': {
                const r = await rooms.promote(room.id, { member: input.member });
                return { repoKey: r.repoKey, fence: r.fence, ...(r.member ? { member: r.member } : {}) };
            }
            default:
                throw new registry_1.OperationError('unknown_operation', `Unknown operation: ${opName}`);
        }
    };
    /**
     * Identity (R4). Once the engine has a signing key, every call proves its caller: a token (CLI --token, HTTP
     * Authorization: Bearer, MCP _token) or a signed webhook. The token must reach the room, allow the action, name
     * the sender it posts as, and keep any sandbox it asks for within its own; the room's ledger head is read on every
     * call, so a revoke refuses the very next one. Without a key the engine is open, as before.
     */
    const authorize = (door, opName, input, room, auth) => {
        const stateDir = rooms.stateDir;
        if (door === 'webhook') {
            // the signature was checked at the door: the caller holds the engine's key; a revoke on the ledger still holds
            const from = typeof input.from === 'string' ? input.from.toLowerCase() : undefined;
            if (room && from && rooms.authState(room.id).revoked.has(from))
                throw new tokens_1.AuthError('forbidden', `@${from}'s access to room "${room.name}" was revoked`);
            return { principal: from };
        }
        if (!auth.token) {
            if (!(0, tokens_1.authEnabled)(stateDir))
                return {};
            throw new tokens_1.AuthError('unauthorized', 'A token is required: pass --token, Authorization: Bearer <token>, or _token');
        }
        const claims = (0, tokens_1.verifyToken)(stateDir, auth.token);
        const principal = claims.principal;
        if (!(0, tokens_1.allows)(claims, (0, tokens_1.actionFor)(opName)))
            throw new tokens_1.AuthError('forbidden', `This token does not allow ${(0, tokens_1.actionFor)(opName)}`);
        if (room) {
            const reach = claims.rooms === '*' || claims.rooms.includes(room.id) || claims.rooms.includes(room.name) ||
                // a room this principal opened from a room in reach stays in reach
                (room.parentRoomId !== undefined && room.createdBy === principal && claims.rooms.includes(room.parentRoomId));
            if (!reach)
                throw new tokens_1.AuthError('forbidden', `This token does not reach room "${room.name}"`);
            if (rooms.authState(room.id).revoked.has(principal))
                throw new tokens_1.AuthError('forbidden', `@${principal}'s access to room "${room.name}" was revoked`);
        }
        if (['room.post', 'room.send', 'room.steer', 'room.withdraw', 'room.reconcile'].includes(opName) && input.from !== undefined && String(input.from).toLowerCase() !== principal) {
            throw new tokens_1.AuthError('forbidden', `This token is for @${principal}; it cannot act as @${input.from}`);
        }
        if (opName === 'room.claim' && String(input.member).toLowerCase() !== principal) {
            throw new tokens_1.AuthError('forbidden', `This token is for @${principal}; it cannot claim paths for @${input.member}`);
        }
        const asked = [
            ...(opName === 'room.add' ? [effectiveSandbox(input)] : []),
            ...(Array.isArray(input.members) ? input.members.map(effectiveSandbox) : []),
        ].filter(Boolean);
        for (const level of asked) {
            if (!(0, tokens_1.sandboxWithin)(level, claims.maxSandbox))
                throw new tokens_1.AuthError('forbidden', `Sandbox "${level}" is wider than this token allows (${claims.maxSandbox ?? 'workspace-write'})`);
        }
        return { principal, claims };
    };
    /**
     * The sandbox a member really gets: the widest of the level it asks for and what its switches give it (tools on =
     * workspace-write; run with the tool's own setup = full-host). A level narrower than the switches is a conflict.
     */
    const effectiveSandbox = (m) => {
        if (!m || typeof m !== 'object' || m.external === true || m.kind === 'external')
            return undefined;
        // an MCP server specification is a command the engine runs, and an environment can load code (NODE_OPTIONS, PATH,
        // LD_PRELOAD, ...): a member that names either is a full-host member. No list of dangerous names is kept: any
        // non-empty environment counts.
        for (const field of ['mcpServers', 'env']) {
            if (m[field] && typeof m[field] === 'object' && Object.keys(m[field]).length > 0)
                return 'full-host';
        }
        const fromSwitches = m.isolated === false ? 'full-host' : m.toolless === false ? 'workspace-write' : 'read-only';
        const rank = (s) => ['read-only', 'workspace-write', 'full-host'].indexOf(s);
        if (m.provider === 'codex' && m.confinement === 'os-sandbox' && m.isolated !== false && m.sandbox === 'read-only')
            return 'read-only';
        if (m.sandbox && rank(m.sandbox) < rank(fromSwitches)) {
            throw new registry_1.OperationError('invalid_input', `@${m.name}: sandbox "${m.sandbox}" conflicts with its switches, which give it ${fromSwitches}`);
        }
        return m.sandbox && rank(m.sandbox) > rank(fromSwitches) ? m.sandbox : fromSwitches;
    };
    /** Every door ends here: strict admission, target resolution, identity, the declared writes, the run, the output check. */
    const admissions = opts.admissions || new admission_1.AdmissionStore(path.join(rooms.stateDir, 'admissions'));
    rooms.setKernelControl(admissions);
    for (const existing of rooms.list(true))
        if (existing.opstead)
            admissions.bindRoomWork(existing.id, existing.opstead.work_ref);
    const memberReadiness = (room, member) => {
        if (!room.opstead)
            return undefined;
        const seat = room.opstead.participants.find(p => p.engine_member.name.toLowerCase() === member.name.toLowerCase());
        if (!seat)
            return { available: false, reason: 'No pinned execution policy for this member.' };
        try {
            (0, execution_policy_1.resolveExecutionPolicy)(seat.requested_policy, { provider: member.provider, sandboxPolicy: (0, confinement_1.memberSandboxPolicy)(member), confinement: member.confinement, env: member.env, mcpServers: member.mcpServers, toolless: member.toolless !== false });
            return { available: null, reason: 'Execution readiness must be verified at dispatch.' };
        }
        catch (e) {
            return { available: false, reason: e instanceof Error ? e.message : 'Execution policy is unavailable.' };
        }
    };
    const projectRoom = (room) => {
        const control = admissions.roomControl(room.id);
        const members = room.members.map(({ env, mcpServers, ...member }) => ({ ...member, ...(mcpServers ? { mcpServerNames: Object.keys(mcpServers).sort() } : {}), ...(room.opstead ? { executionReadiness: memberReadiness(room, room.members.find(m => m.name === member.name)) } : {}) }));
        const applications = admissions.applicationsForRoom(room.id).map(id => admissions.applicationControl(id));
        const eventHead = admissions.roomEventHead(room.id);
        const sourceRevision = (0, registry_2.inputDigest)('room.source', { applications, eventHead, id: room.id, name: room.name, topic: room.topic, opstead: room.opstead, closed: room.closed, changedAt: room.changedAt ?? room.createdAt, createdBy: room.createdBy, createdByBasis: room.createdByBasis, changedBy: room.changedBy, changedByBasis: room.changedByBasis, lastSeq: room.lastSeq, headHash: room.headHash, members, control });
        const changedAt = [room.changedAt ?? room.createdAt, control.requestedAt, eventHead.at, ...applications.map(a => a.changedAt)].filter((x) => !!x).sort().at(-1);
        let changedBy = room.changedBy ?? 'unknown';
        let changedByBasis = room.changedByBasis ?? 'unknown';
        const actorName = (v) => room.opstead?.participants.find(p => p.engine_member.name.toLowerCase() === String(v || '').toLowerCase())?.actor;
        if (eventHead.at && eventHead.at >= (room.changedAt ?? room.createdAt)) {
            if (eventHead.type === 'room.conclusion.finished') {
                changedBy = 'engine';
                changedByBasis = 'service';
            }
            else if (eventHead.actor?.toLowerCase() === 'nik' && (['room.control', 'room.direction', 'room.conclude', 'room.member.add'].includes(eventHead.operation || '') || (room.opstead && eventHead.operation === 'room.post'))) {
                changedBy = 'Nik';
                changedByBasis = 'verified_owner';
            }
            else {
                const actor = actorName(eventHead.actor);
                changedBy = actor ?? 'unknown';
                changedByBasis = actor ? 'declared' : 'unknown';
            }
        }
        for (const app of applications)
            if (app.changedAt && app.changedAt >= (eventHead.at ?? room.changedAt ?? room.createdAt)) {
                changedBy = app.actor?.toLowerCase() === 'nik' ? 'Nik' : 'unknown';
                changedByBasis = changedBy === 'Nik' ? 'verified_owner' : 'unknown';
            }
        return { ...room, changedAt, changedBy, changedByBasis, sourceRevision, ...(control.operationId ? { executionState: control.state, controlGeneration: control.generation, controlOperationId: control.operationId, controlRequestedAt: control.requestedAt } : {}) };
    };
    const scheduleConclusion = (roomId, deadlineMs) => {
        const delay = Math.max(0, Math.min(2147483647, deadlineMs - Date.now()));
        const timer = setTimeout(() => { try {
            if (Date.now() < deadlineMs)
                scheduleConclusion(roomId, deadlineMs);
            else
                admissions.finishRoomConclusion(roomId);
        }
        catch { } }, delay);
        timer.unref?.();
    };
    const dispatchConclusion = async (roomId) => {
        if (!opts.startJob)
            return;
        const room = rooms.get(roomId), current = admissions.roomConclusion(roomId), state = current?.state;
        if (!room?.opstead || !state || state.status !== 'concluding' || Date.now() >= state.deadline_ms || admissions.roomApplicationStopped(roomId))
            return;
        const eligible = room.opstead.participants.filter(p => state.participants.includes(p.actor));
        const lead = eligible.find(p => p.actor === state.lead);
        if (!lead)
            return;
        const peers = eligible.filter(p => p.actor !== state.lead).slice(0, Math.max(0, state.max_closing_turns - 1));
        const seats = [...peers, lead];
        const invitation = await rooms.conclusionInvitation(roomId, seats.map(p => p.engine_member.name.toLowerCase()));
        const launch = (seat, synthesis) => {
            const key = `conclusion:${roomId}:${seat.actor}`;
            let reserved = false;
            try {
                reserved = admissions.tryReserveRoomFinal(roomId, seat.actor, key);
            }
            catch {
                return;
            }
            if (!reserved)
                return;
            try {
                const member = room.members.find(m => m.name.toLowerCase() === seat.engine_member.name.toLowerCase());
                opts.startJob('room_final_turn', { roomId, postSeq: invitation.seq, member: seat.engine_member.name.toLowerCase(), participant: seat.actor, key, deadlineMs: state.deadline_ms, executionPolicy: seat.requested_policy, synthesis, cd: member?.cwd || room.cd }, `room ${room.name} final @${seat.engine_member.name}`);
            }
            catch { /* uncertain reservation stays unknown; never launch it again */ }
        };
        for (const seat of peers)
            launch(seat, false);
        const latest = admissions.roomConclusion(roomId)?.state;
        const peersDone = peers.every(p => latest?.finals[p.actor]?.status === 'completed');
        if (peersDone || Date.now() >= (current?.leadStartAt ?? 0))
            launch(lead, true);
    };
    const kickConclusion = (roomId) => { setImmediate(() => { void dispatchConclusion(roomId).catch(() => undefined); }); };
    const scheduleLead = (roomId, at) => { const timer = setTimeout(() => kickConclusion(roomId), Math.max(0, Math.min(2147483647, at - Date.now()))); timer.unref?.(); };
    for (const item of admissions.pendingRoomConclusions()) {
        scheduleConclusion(item.roomId, item.deadlineMs);
        scheduleLead(item.roomId, item.leadStartAt);
        kickConclusion(item.roomId);
    }
    const beadsSource = opts.beadsSource || new opstead_beads_1.BeadsCliSource(process.env.OPSTEAD_BEADS_EXECUTABLE || 'bd', process.env.OPSTEAD_BEADS_CWD || 'D:/Luna Portal/Luna');
    const ownerProofPublicKeys = opts.ownerProofPublicKeys || (() => {
        const raw = process.env.CALLMESH_OWNER_PUBLIC_KEYS_JSON;
        if (!raw)
            return {};
        try {
            const value = JSON.parse(raw);
            if (!value || typeof value !== 'object' || Array.isArray(value) || Object.values(value).some((v) => typeof v !== 'string'))
                return {};
            return value;
        }
        catch {
            return {};
        }
    })();
    const runOp = async (door, opName, raw, auth = {}) => {
        let ownerEnvelope;
        let inputRaw = raw;
        if (['application.operation.get', 'room.create', 'room.control', 'application.control', 'room.post', 'room.direction', 'room.conclude', 'room.member.add'].includes(opName) && raw && typeof raw === 'object' && !Array.isArray(raw)) {
            const { provenance, ...effectInput } = raw;
            ownerEnvelope = provenance;
            inputRaw = effectInput;
        }
        if (['work.hold.begin', 'work.hold.reconcile'].includes(opName) && !auth.operationKey)
            throw new registry_1.OperationError('invalid_input', 'Managed hold changes require an operation key');
        if (opName === 'room.final' && !auth.operationKey)
            throw new registry_1.OperationError('invalid_input', 'Final contribution requires an operation key');
        const admission = (0, registry_1.admit)(door, opName, inputRaw);
        const { room, target } = resolveTarget(admission.input);
        let ownerProof;
        if (opName === 'application.operation.get') {
            if (!ownerEnvelope || Boolean(admission.input.targetOperationKey) === Boolean(admission.input.targetOperationId))
                throw new registry_1.OperationError('invalid_input', 'Owner lookup requires proof and exactly one target key or id');
            ownerProof = (0, provenance_1.verifyOwnerProof)(ownerEnvelope, { publicKeys: ownerProofPublicKeys, expected: { scope: { kind: 'application', id: String(admission.input.applicationId) }, operation: opName, operationKey: String(admission.input.lookupKey), requestBody: admission.input } });
            return admissions.lookupApplicationOperation(String(admission.input.applicationId), String(admission.input.operation), { key: admission.input.targetOperationKey, id: admission.input.targetOperationId }, ownerProof.principal);
        }
        if (opName === 'room.create' && ownerEnvelope) {
            if (!auth.operationKey || admission.input.applicationId !== 'opstead' || !admission.input.opstead)
                throw new registry_1.OperationError('invalid_input', 'Owner room creation requires an Opstead application and operation key');
            ownerProof = (0, provenance_1.verifyOwnerProof)(ownerEnvelope, { publicKeys: ownerProofPublicKeys, expected: { scope: { kind: 'application', id: 'opstead' }, operation: 'room.create', operationKey: auth.operationKey, requestBody: admission.input } });
        }
        if (opName === 'room.control' || opName === 'application.control') {
            if (!ownerEnvelope)
                throw new registry_1.OperationError('invalid_input', 'room.control requires a signed owner provenance envelope');
            const key = auth.operationKey;
            if (!key)
                throw new registry_1.OperationError('invalid_input', 'room.control requires an operation key bound by the owner proof');
            const effectBody = opName === 'room.control' ? { roomId: room.id, action: admission.input.action } : { applicationId: admission.input.applicationId, action: admission.input.action };
            if (admission.input.expectedGeneration !== undefined)
                effectBody.expectedGeneration = admission.input.expectedGeneration;
            ownerProof = (0, provenance_1.verifyOwnerProof)(ownerEnvelope, {
                publicKeys: ownerProofPublicKeys,
                expected: { scope: opName === 'room.control' ? { kind: 'room', id: room.id } : { kind: 'application', id: String(admission.input.applicationId) }, operation: `${opName === 'room.control' ? 'room' : 'application'}.${admission.input.action}`, operationKey: key, requestBody: effectBody },
            });
        }
        if (opName === 'room.post' && room?.opstead && (ownerEnvelope || String(admission.input.from || '').toLowerCase() === 'nik')) {
            if (!ownerEnvelope || !auth.operationKey)
                throw new registry_1.OperationError('invalid_input', 'Owner room post requires a signed proof and operation key');
            const body = { roomId: room.id };
            for (const [field, value] of Object.entries(admission.input))
                if (field !== 'room' && field !== 'from' && value !== undefined)
                    body[field] = value;
            ownerProof = (0, provenance_1.verifyOwnerProof)(ownerEnvelope, { publicKeys: ownerProofPublicKeys, expected: { scope: { kind: 'room', id: room.id }, operation: 'room.post', operationKey: auth.operationKey, requestBody: body } });
        }
        if ((opName === 'room.direction' || opName === 'room.conclude') && ownerEnvelope) {
            if (!auth.operationKey)
                throw new registry_1.OperationError('invalid_input', 'Room direction requires signed owner provenance and operation key');
            const body = { roomId: room.id };
            for (const [field, value] of Object.entries(admission.input))
                if (field !== 'room' && value !== undefined)
                    body[field] = value;
            ownerProof = (0, provenance_1.verifyOwnerProof)(ownerEnvelope, { publicKeys: ownerProofPublicKeys, expected: { scope: { kind: 'room', id: room.id }, operation: opName, operationKey: auth.operationKey, requestBody: body } });
        }
        if (opName === 'room.member.add') {
            if (!ownerEnvelope || !auth.operationKey || !room?.opstead)
                throw new registry_1.OperationError('invalid_input', 'Signed owner membership request required');
            const body = { roomId: room.id, expectedGeneration: admission.input.expectedGeneration, seat: admission.input.seat, requestDigest: admission.input.requestDigest };
            ownerProof = (0, provenance_1.verifyOwnerProof)(ownerEnvelope, { publicKeys: ownerProofPublicKeys, expected: { scope: { kind: 'room', id: room.id }, operation: opName, operationKey: auth.operationKey, requestBody: body } });
        }
        const who = ownerProof ? { principal: ownerProof.principal } : authorize(door, opName, admission.input, room, auth);
        if ((opName === 'room.direction' || opName === 'room.conclude') && !ownerProof) {
            if (!auth.token || !auth.operationKey || !room?.opstead || !who.claims)
                throw new registry_1.OperationError('invalid_input', 'An authenticated assigned lead or owner proof is required');
            const lead = room.opstead.participants.find(p => p.actor === room.opstead.lead);
            const c = who.claims;
            if (!lead || c.principal.toLowerCase() !== lead.engine_member.name.toLowerCase() || c.parentRoom !== room.id || !Number.isSafeInteger(c.controlGeneration) || !c.applicationGenerations)
                throw Object.assign(new Error('Token does not identify the current assigned lead'), { code: 'forbidden' });
            admissions.withParentRoomDispatch(room.id, c.controlGeneration, c.applicationGenerations, () => undefined);
        }
        const spec = (0, registry_1.getOperation)(opName);
        spec.writes(admission.input, target);
        // Every mutation gets a durable engine identity. A supplied retry key deduplicates across doors; otherwise the
        // engine creates an unguessable one for this request and returns the operationId in its object receipt.
        if (spec.mutates) {
            const principal = who.principal || (typeof admission.input.from === 'string' ? admission.input.from.toLowerCase() : undefined) || 'operator';
            const key = auth.operationKey || crypto.randomUUID();
            const scopeApplication = opName === 'room.create' || opName === 'application.control' ? str(admission.input.applicationId) : room ? admissions.applicationsForRoom(room.id)[0] : undefined;
            return admissions.run({ principal, op: opName, key, digest: admission.digest, room: room?.id, scopeApplication }, async (ctx) => {
                const value = await (0, message_source_1.withMessageInterface)(door, () => runAdmitted(opName, admission.input, room, who, ctx.operationId, ownerProof, auth.operationKey));
                return value && typeof value === 'object' && !Array.isArray(value)
                    ? { ...value, operationId: ctx.operationId }
                    : value;
            });
        }
        return (0, message_source_1.withMessageInterface)(door, () => runAdmitted(opName, admission.input, room, who));
    };
    const runAdmitted = async (opName, admitted, room, who, kernelOperationId, ownerProof, operationKey) => {
        const input = { ...admitted };
        if (opName === 'room.create' && ownerProof) {
            input.ownerProof = ownerProof;
            input.ownerProofBody = admitted;
        }
        if ((opName === 'room.direction' || opName === 'room.conclude') && !ownerProof && who.claims && room) {
            const c = who.claims;
            input._leadGuard = (fn) => admissions.withParentRoomDispatch(room.id, c.controlGeneration, c.applicationGenerations, fn);
        }
        if (opName === 'room.post' && ownerProof) {
            input.ownerProof = ownerProof;
            const body = { roomId: room.id };
            for (const [field, value] of Object.entries(admitted))
                if (field !== 'room' && field !== 'from' && value !== undefined)
                    body[field] = value;
            input.ownerProofBody = body;
        }
        if (who.principal && ['room.post', 'room.send', 'room.steer', 'room.withdraw', 'room.reconcile'].includes(opName))
            input.from = who.principal;
        if (opName === 'room.post' && input.operationId === undefined && input.idempotencyKey === undefined)
            input.operationId = kernelOperationId;
        if (opName === 'room.create' && who.claims) {
            input.createdBy = who.principal;
            if (who.claims.parentRoom) {
                input.parentRoomId = who.claims.parentRoom;
                const apps = admissions.applicationsForRoom(who.claims.parentRoom);
                if (apps.length) {
                    if (apps.length !== 1 || (input.applicationId && input.applicationId !== apps[0]))
                        throw new registry_1.OperationError('invalid_input', 'Child application must match its parent');
                    if (!Number.isSafeInteger(who.claims.controlGeneration) || !who.claims.applicationGenerations)
                        throw new registry_1.OperationError('capability_unavailable', 'Scoped child needs a generation-bound turn token');
                    input.applicationId = apps[0];
                    if (input.opstead && input.applicationId !== 'opstead')
                        throw new registry_1.OperationError('invalid_input', 'Opstead rooms require applicationId opstead');
                    return (0, registry_1.checkOutput)(opName, admissions.withParentRoomDispatch(who.claims.parentRoom, who.claims.controlGeneration, who.claims.applicationGenerations, () => admissions.withParentWorkDispatch(who.claims.parentRoom, who.claims.workFence, () => createRoom(input))));
                }
            }
        }
        if (opName === 'room.create' && input.opstead && input.applicationId !== 'opstead')
            throw new registry_1.OperationError('invalid_input', 'Opstead rooms require applicationId opstead');
        if (opName === 'work.hold.begin') {
            if (!kernelOperationId)
                throw new registry_1.OperationError('invalid_input', 'Hold begin requires admission');
            const snapshot = await (0, opstead_beads_1.loadHoldSnapshot)(beadsSource, input.workRef);
            if (!snapshot.available || !snapshot.complete)
                throw new registry_1.OperationError('capability_unavailable', 'Relevant Beads snapshot is unavailable');
            const affected = await (0, opstead_beads_1.loadAffectedSnapshot)(beadsSource, input.workRef);
            if (!affected.available || !affected.complete || affected.revision !== input.affectedRevision || JSON.stringify([...new Set(input.affectedWorkRefs)].sort()) !== JSON.stringify([...affected.affected_dependants].sort()))
                throw new registry_1.OperationError('capability_unavailable', 'Affected Beads dependency closure is unavailable or changed');
            (0, effects_1.effectStarted)();
            return admissions.beginWorkHold(input.workRef, input.affectedWorkRefs, input.expectedGeneration, input.eventDigest, input.eventKeyHash, snapshot.revision, input.action, kernelOperationId, input.affectedRevision);
        }
        if (opName === 'work.hold.reconcile') {
            if (!kernelOperationId)
                throw new registry_1.OperationError('invalid_input', 'Hold reconciliation requires admission');
            const transition = admissions.holdTransition(input.beginOperationId);
            if (!transition || transition.state !== 'pending' || transition.eventDigest !== input.eventDigest)
                throw new registry_1.OperationError('invalid_input', 'Pending hold transition does not match');
            const snapshot = await (0, opstead_beads_1.loadHoldSnapshot)(beadsSource, transition.target);
            const matches = snapshot.journal_events.filter(e => e.target === transition.target && e.payload_digest === transition.eventDigest && e.operation_key_hash === transition.eventKeyHash && e.comment_id && (transition.action === 'release' ? !!e.previous_operation_key_hash : !e.previous_operation_key_hash));
            if (!snapshot.available || !snapshot.complete || matches.length !== 1)
                throw new registry_1.OperationError('capability_unavailable', 'The Beads hold journal event is not verified');
            (0, effects_1.effectStarted)();
            return admissions.settleWorkHold(input.beginOperationId, input.expectedGeneration, input.eventDigest, kernelOperationId);
        }
        if (opName === 'room.member.add') {
            if (!kernelOperationId || !operationKey || !ownerProof || !room?.opstead)
                throw new registry_1.OperationError('invalid_input', 'Signed membership operation required');
            const digest = crypto.createHash('sha256').update((0, provenance_1.canonicalOwnerJson)(input.seat)).digest('hex');
            rooms.validateOpsteadMember(room.id, input.seat);
            admissions.beginMembership(room.id, input.expectedGeneration, kernelOperationId, digest);
            (0, effects_1.effectStarted)();
            return rooms.addOpsteadMember(room.id, input.seat, kernelOperationId, input.expectedGeneration, digest, input.requestDigest, operationKey, memberReadiness);
        }
        if (opName === 'room.conclude') {
            if (!kernelOperationId || (!ownerProof && !input._leadGuard) || !room?.opstead)
                throw new registry_1.OperationError('invalid_input', 'Conclusion needs an Opstead room and authenticated owner or lead');
            const invited = room.opstead.participants.map(p => p.actor);
            if (JSON.stringify([...input.participants].sort()) !== JSON.stringify([...invited].sort()) || input.lead !== room.opstead.lead)
                throw new registry_1.OperationError('invalid_input', 'Conclusion participants or lead do not match the pinned room');
            (0, effects_1.effectStarted)();
            const begin = () => admissions.beginRoomConclusion(room.id, { deadline_ms: input.deadlineMs, max_closing_turns: input.maxClosingTurns, participants: input.participants, lead: input.lead }, input.expectedGeneration, kernelOperationId);
            const state = input._leadGuard ? input._leadGuard(begin) : begin();
            scheduleConclusion(room.id, state.deadline_ms);
            scheduleLead(room.id, admissions.roomConclusion(room.id).leadStartAt);
            kickConclusion(room.id);
            return { state, operationId: kernelOperationId };
        }
        if (opName === 'room.final') {
            if (!kernelOperationId || !room?.opstead)
                throw new registry_1.OperationError('invalid_input', 'Final requires an Opstead room');
            const seat = room.opstead.participants.find(p => p.actor === input.participant);
            if (!seat || seat.engine_member.name.toLowerCase() !== String(input.from).toLowerCase() || (who.principal && who.principal.toLowerCase() !== String(input.from).toLowerCase()))
                throw new registry_1.OperationError('forbidden', 'Final sender does not match the participant');
            (0, effects_1.effectStarted)();
            admissions.reserveRoomFinal(room.id, input.participant, kernelOperationId);
            const result = await rooms.post(room.id, { from: input.from, text: input.text, deliver: false, operationId: kernelOperationId });
            admissions.completeRoomFinal(room.id, input.participant, kernelOperationId, result.message.id);
            admissions.finishRoomConclusion(room.id);
            return { roomId: room.id, participant: input.participant, message: result.message, operationId: kernelOperationId };
        }
        if (opName === 'application.control') {
            if (!kernelOperationId || !ownerProof)
                throw new registry_1.OperationError('invalid_input', 'application.control requires owner proof');
            (0, effects_1.effectStarted)();
            const state = input.action === 'resume_all' ? 'running' : 'stopped';
            const result = admissions.transitionApplicationControl(input.applicationId, state, kernelOperationId);
            const executions = [];
            const roomStops = admissions.applicationRooms(input.applicationId).flatMap(roomId => admissions.roomExecutions(roomId).map(execution => ({ roomId, execution })));
            executions.push(...await Promise.all(roomStops.map(async ({ roomId, execution }) => { if (state === 'stopped' && execution.jobId && opts.stopJob)
                await opts.stopJob(execution.jobId).catch(() => undefined); const treeExit = state === 'stopped' && execution.pid && execution.identity ? await (0, verified_process_1.terminateVerifiedWindowsTree)(execution.pid, execution.identity) : 'unknown'; return { roomId, executionId: execution.executionId, treeExit, state: 'unknown' }; })));
            const jobObservations = await Promise.all(admissions.applicationJobs(input.applicationId).map(async (job) => {
                const observation = state === 'stopped' && job.jobId && opts.stopJob ? await opts.stopJob(job.jobId) : { treeExit: 'unknown' };
                if (job.jobId)
                    admissions.recordApplicationJobExit(job.jobId, observation);
                return { operationId: job.operationId, jobId: job.jobId, state: 'unknown', ...observation };
            }));
            executions.push(...jobObservations);
            return { ...result, operationId: kernelOperationId, requestedState: state, observedState: state === 'stopped' && executions.length ? 'stopping' : state, executions, coverage: 'registered-room-and-job-executions' };
        }
        if (opName === 'room.control') {
            if (!kernelOperationId || !ownerProof)
                throw new registry_1.OperationError('invalid_input', 'room.control needs an admitted owner proof');
            const before = admissions.roomControl(room.id);
            if (input.expectedGeneration !== undefined && input.expectedGeneration !== before.generation) {
                throw Object.assign(new Error(`Room control generation is ${before.generation}, not ${input.expectedGeneration}`), { code: 'stale_generation' });
            }
            (0, effects_1.effectStarted)();
            const requestedAt = new Date().toISOString();
            let control = admissions.transitionRoomControl({
                roomId: room.id,
                state: input.action === 'pause' ? 'pausing' : input.action === 'resume' ? 'running' : input.action === 'interrupt' ? 'interrupting' : 'stopping',
                expectedGeneration: before.generation,
                operationId: kernelOperationId,
            });
            if (input.action === 'pause') {
                // Existing turn reservations drain naturally; new work is fenced at the same SQLite generation transition.
                const deadline = Date.now() + 5_000;
                while (admissions.roomExecutionCount(room.id, before.generation) > 0 && Date.now() < deadline) {
                    await new Promise((resolve) => setTimeout(resolve, 25));
                }
                if (admissions.roomExecutionCount(room.id, before.generation) === 0) {
                    admissions.settleRoomPause(room.id);
                    control = admissions.roomControl(room.id);
                }
            }
            else if (input.action === 'resume') {
                rooms.settleAgentStates(room.id);
            }
            else {
                // Only a matching OS handle may be terminated. Tree exit and workspace reconciliation remain unconfirmed.
                const executions = admissions.roomExecutions(room.id, before.generation);
                const observations = await Promise.all(executions.map(async (e) => { if (e.jobId && opts.stopJob)
                    await opts.stopJob(e.jobId).catch(() => undefined); return { executionId: e.executionId, state: 'unknown', ...(e.pid === undefined ? {} : { pid: e.pid }), treeExit: e.pid && e.identity ? await (0, verified_process_1.terminateVerifiedWindowsTree)(e.pid, e.identity) : 'unknown', observedAt: new Date().toISOString() }; }));
                control = admissions.transitionRoomControl({ roomId: room.id, state: input.action !== 'interrupt' && admissions.roomExecutionCount(room.id) === 0 ? 'stopped' : 'interrupted', expectedGeneration: control.generation, operationId: kernelOperationId });
                return { operationId: kernelOperationId, roomId: room.id, action: input.action, requestedState: input.action === 'interrupt' ? 'interrupted' : 'stopped', observedState: control.state, generation: control.generation, executions: observations, requestedAt, observedAt: new Date().toISOString() };
            }
            const executions = admissions.roomExecutions(room.id, before.generation).map((e) => ({
                executionId: e.executionId, state: 'unknown', ...(e.pid === undefined ? {} : { pid: e.pid, startMs: e.startMs }), observedAt: new Date().toISOString(),
            }));
            return {
                operationId: kernelOperationId, roomId: room.id, action: input.action,
                requestedState: input.action === 'pause' ? 'paused' : 'running',
                observedState: control.state, generation: control.generation, executions,
                requestedAt, observedAt: new Date().toISOString(),
            };
        }
        const value = await execute(opName, input, room, who);
        return (0, registry_1.checkOutput)(opName, value);
    };
    // a turn whose process is gone is reported dead now, not shown as running
    const progressOf = async (room) => {
        await (0, member_liveness_1.checkRoomLivenessOnce)(rooms.roomPath(room.id), onLiveness(room));
        return rooms.progress(room.id);
    };
    const postRoom = async (room, a) => {
        const from = a.ownerProof ? a.ownerProof.principal : sender(a.from);
        const text = a.text;
        const expectSeq = a.expectSeq;
        // one key, two names: operationId and idempotencyKey
        const operationId = str(a.operationId) || str(a.idempotencyKey);
        const control = admissions.roomControl(room.id);
        const deliver = a.deliver === false || control.state !== 'running' || admissions.roomApplicationStopped(room.id) ? false : undefined;
        // record only (deliver: false) has nothing to run in the background: it is recorded here and now
        if ((a.background === true || room.opstead) && deliver !== false) {
            if (!opts.startJob)
                throw new Error('Background posting is not available: no job manager is connected to rooms');
            // the post is recorded now; each addressed agent's turn then runs as its own job, all at once
            const recorded = await rooms.post(room.id, { from, text, expectSeq, operationId, deliver: false, answers: a.answers, ownerProof: a.ownerProof, ownerProofBody: a.ownerProofBody, actorInstance: a.actorInstance });
            const seq = recorded.message.seq;
            if (recorded.deduplicated)
                return { jobIds: [], roomId: room.id, seq, deduplicated: true };
            const agents = recorded.message.mentions.filter((n) => room.members.some((m) => m.name === n && m.kind === 'agent'));
            if (control.state !== 'running')
                return { jobIds: [], roomId: room.id, seq, deferred: true, controlGeneration: control.generation };
            const jobIds = agents.map((member) => {
                (0, effects_1.effectStarted)();
                const seat = room.opstead?.participants.find(p => p.engine_member.name.toLowerCase() === member.toLowerCase());
                if (room.opstead && !seat)
                    throw new Error('No pinned policy for room member');
                const configured = room.members.find(m => m.name.toLowerCase() === member.toLowerCase());
                const id = opts.startJob('room_turn', { roomId: room.id, postSeq: seq, member, from, controlGeneration: control.generation, ...(seat ? { executionPolicy: seat.requested_policy, cd: configured?.cwd || room.cd } : {}) }, `room ${room.name} @${member}`).id;
                (0, effects_1.referenceJob)(id);
                return id;
            });
            rooms.settleAgentStates(room.id); // the work is admitted: each addressed member's transition is recorded now
            return { jobId: jobIds[0], jobIds, roomId: room.id, seq };
        }
        const result = await rooms.post(room.id, { from, text, expectSeq, operationId, deliver, answers: a.answers, ownerProof: a.ownerProof, ownerProofBody: a.ownerProofBody, actorInstance: a.actorInstance });
        // additive: the room, the posted message's number and the room's last number after the post, at the top level
        return { ...result, roomId: room.id, seq: result.message.seq, lastSeq: room.lastSeq };
    };
    const tools = baseTools.map(addEnvelopeFields);
    async function callMcpTool(name, a) {
        const opName = exports.MCP_OPS[name];
        if (!opName)
            throw new Error(`Unknown room tool: ${name}`);
        // the token travels beside the input, never inside it: it is not part of the operation or its digest
        const { _token, operationKey, ...args } = (a ?? {});
        const token = typeof _token === 'string' && _token ? _token : process.env.CALLMESH_TOKEN || undefined;
        // a lookup names the key it asks about: there it is an input field, not the key this call is admitted under
        if (takesKeyAsInput(opName))
            return runOp('mcp', opName, { ...args, ...(operationKey !== undefined ? { operationKey } : {}) }, { token });
        return runOp('mcp', opName, args, { token, operationKey: str(operationKey) });
    }
    /** A query value: a whole number becomes a number, anything else stays text (and is refused where a number is due). */
    const queryValue = (v) => (v === null ? undefined : /^\d+$/.test(v) ? Number(v) : v);
    const queryBool = (v) => (v === null ? undefined : v === 'true' ? true : v === 'false' ? false : v);
    const body = async (req) => {
        const b = await req.readJson();
        if (b === undefined || b === null)
            return {};
        if (typeof b !== 'object' || Array.isArray(b))
            throw new registry_1.OperationError('invalid_input', 'the request body must be a JSON object');
        return b;
    };
    const header = (req, name) => {
        const v = req.headers?.[name];
        return Array.isArray(v) ? v[0] : v;
    };
    async function handleHttp(req) {
        const isHook = req.pathname === '/hooks/rooms' || req.pathname.startsWith('/hooks/');
        const isAgentState = req.pathname === '/agents/state';
        const isApplication = req.pathname.startsWith('/applications/');
        const isWork = req.pathname.startsWith('/work/holds/');
        if (req.pathname !== '/rooms' && !req.pathname.startsWith('/rooms/') && !isHook && !isAgentState && !isApplication && !isWork)
            return undefined;
        const parts = req.pathname.split('/').filter(Boolean).map((p) => decodeURIComponent(p));
        const method = req.method.toUpperCase();
        const bearer = /^Bearer\s+(.+)$/i.exec(header(req, 'authorization') || '')?.[1]?.trim();
        const http = async (status, opName, raw) => {
            // the operation key travels beside the input: the Idempotency-Key header or an operationKey body field
            if (takesKeyAsInput(opName))
                return { status, body: await runOp('http', opName, raw, { token: bearer }) };
            const { operationKey, ...rest } = raw;
            const key = str(operationKey) || str(header(req, 'idempotency-key'));
            const answer = await runOp('http', opName, rest, { token: bearer, operationKey: key });
            // a recorded unknown outcome is never a success status: the caller must look before it acts again
            return { status: isUnknownReceipt(answer) ? 409 : status, body: answer };
        };
        try {
            if (isHook) {
                // the webhook door: the body is signed with the engine's key and timestamped (five-minute window)
                if (method !== 'POST' || parts.length !== 2)
                    return { status: 404, body: { error: 'Not found' } };
                const text = req.readText ? await req.readText() : JSON.stringify(await req.readJson());
                (0, tokens_1.verifyWebhook)(rooms.stateDir, header(req, 'x-callmesh-timestamp'), header(req, 'x-callmesh-signature'), text, { method, pathname: req.pathname });
                let parsed = {};
                if (text.trim()) {
                    try {
                        parsed = JSON.parse(text);
                    }
                    catch {
                        throw new registry_1.OperationError('invalid_input', 'the webhook body must be JSON');
                    }
                }
                if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed))
                    throw new registry_1.OperationError('invalid_input', 'the webhook body must be a JSON object');
                if (parts[1] === 'rooms')
                    return { status: 201, body: await runOp('webhook', 'room.create', parsed) };
                return { status: 200, body: await runOp('webhook', 'room.post', { ...parsed, room: parts[1] }) };
            }
            if (isWork && parts.length === 3) {
                if (method === 'POST' && parts[2] === 'begin')
                    return await http(200, 'work.hold.begin', await body(req));
                if (method === 'POST' && parts[2] === 'reconcile')
                    return await http(200, 'work.hold.reconcile', await body(req));
                if (method === 'GET')
                    return await http(200, 'work.hold.status', { workRef: parts[2] });
            }
            if (isApplication && parts.length === 4 && parts[2] === 'operations' && parts[3] === 'lookup' && method === 'POST')
                return await http(200, 'application.operation.get', { ...(await body(req)), applicationId: parts[1] });
            if (isApplication && parts.length === 3 && parts[2] === 'control') {
                if (method === 'GET')
                    return await http(200, 'application.control.get', { applicationId: parts[1] });
                if (method === 'POST')
                    return await http(200, 'application.control', { ...(await body(req)), applicationId: parts[1] });
            }
            if (isAgentState) {
                // the same read by query: a member of a room (room and membershipId) or an open conversation (conversationId)
                if (method !== 'GET')
                    return { status: 405, body: { error: 'Method not allowed' } };
                const q = (k) => req.query.get(k) ?? undefined;
                return await http(200, 'agent.state.get', { room: q('room'), membershipId: q('membershipId'), conversationId: q('conversationId') });
            }
            if (parts.length === 1) {
                if (method === 'POST')
                    return await http(201, 'room.create', await body(req));
                if (method === 'GET') {
                    const all = req.query.get('includeClosed') ?? req.query.get('all');
                    return await http(200, 'room.list', { includeClosed: queryBool(all) });
                }
                return { status: 405, body: { error: 'Method not allowed' } };
            }
            if (parts[1] === 'capabilities' && parts.length === 2 && method === 'GET')
                return await http(200, 'room.capabilities', {});
            const room = parts[1];
            if (parts.length === 2 && method === 'GET')
                return await http(200, 'room.get', { room });
            if (parts[2] === 'members') {
                if (parts.length === 3 && method === 'POST')
                    return await http(201, 'room.add', { ...(await body(req)), room });
                if (parts.length === 4 && method === 'DELETE')
                    return await http(200, 'room.remove', { room, name: parts[3] });
                if (parts.length === 5 && parts[4] === 'state' && method === 'GET')
                    return await http(200, 'agent.state.get', { room, membershipId: parts[3] });
            }
            if (parts[2] === 'messages' && parts.length === 3) {
                if (method === 'POST') {
                    const b = await body(req);
                    return await http(b.background === true ? 202 : 200, 'room.post', { ...b, room });
                }
                if (method === 'GET') {
                    return await http(200, 'room.read', {
                        room,
                        sinceSeq: queryValue(req.query.get('sinceSeq')),
                        limit: queryValue(req.query.get('limit')),
                        progress: queryBool(req.query.get('progress')),
                        from: queryValue(req.query.get('from')),
                        to: queryValue(req.query.get('to')),
                        seq: queryValue(req.query.get('seq')),
                    });
                }
            }
            if (parts[2] === 'inbox' && parts.length === 3) {
                if (method === 'POST')
                    return await http(201, 'room.send', { ...(await body(req)), room });
                if (method === 'GET')
                    return await http(200, 'room.inbox', { room, member: req.query.get('member') ?? undefined, all: queryBool(req.query.get('all')) });
                return { status: 405, body: { error: 'Method not allowed' } };
            }
            if (parts[2] === 'conclusion' && parts.length === 3 && method === 'POST')
                return await http(200, 'room.conclude', { ...(await body(req)), room });
            if (parts[2] === 'conclusion' && parts.length === 3 && method === 'GET')
                return await http(200, 'room.conclusion.get', { room });
            if (parts[2] === 'finals' && parts.length === 3 && method === 'POST')
                return await http(200, 'room.final', { ...(await body(req)), room });
            if (parts[2] === 'managed-members' && parts.length === 3 && method === 'POST')
                return await http(200, 'room.member.add', { ...(await body(req)), room });
            if (parts[2] === 'direction' && parts.length === 3 && method === 'POST')
                return await http(200, 'room.direction', { ...(await body(req)), room });
            if (parts[2] === 'control' && parts.length === 3 && method === 'POST')
                return await http(200, 'room.control', { ...(await body(req)), room });
            if (parts[2] === 'control' && parts.length === 3 && method === 'GET')
                return await http(200, 'room.control.get', { room });
            if (parts[2] === 'events' && parts.length === 3 && method === 'GET')
                return await http(200, 'operation.events', { room, after: req.query.get('after') ?? undefined, limit: queryValue(req.query.get('limit')) });
            if (parts[2] === 'operations' && parts.length === 4 && method === 'GET')
                return await http(200, 'operation.get', { room, operationKey: parts[3] });
            if (parts[2] === 'operations' && parts[3] === 'by-id' && parts.length === 5 && method === 'GET')
                return await http(200, 'operation.get', { room, operationId: parts[4] });
            if (parts[2] === 'reconcile' && parts.length === 3 && method === 'POST')
                return await http(200, 'room.reconcile', { ...(await body(req)), room });
            if (parts[2] === 'requests' && parts.length === 4 && method === 'DELETE')
                return await http(200, 'room.withdraw', { room, requestId: parts[3], from: req.query.get('from') ?? undefined });
            if (parts[2] === 'steer' && parts.length === 3 && method === 'POST')
                return await http(200, 'room.steer', { ...(await body(req)), room });
            if (parts[2] === 'progress' && parts.length === 3 && method === 'GET')
                return await http(200, 'room.progress', { room });
            if (parts[2] === 'close' && parts.length === 3 && method === 'POST')
                return await http(200, 'room.close', { room });
            if (parts[2] === 'verify' && parts.length === 3 && method === 'GET')
                return await http(200, 'room.verify', { room });
            if (parts[2] === 'claims' && parts.length === 3 && method === 'POST')
                return await http(201, 'room.claim', { ...(await body(req)), room });
            if (parts[2] === 'claims' && parts.length === 4 && method === 'DELETE')
                return await http(200, 'room.release', { room, claimId: parts[3] });
            if (parts[2] === 'promote' && parts.length === 3 && method === 'POST')
                return await http(200, 'room.promote', { ...(await body(req)), room });
            return { status: 404, body: { error: 'Not found' } };
        }
        catch (err) {
            const message = err instanceof Error ? err.message : String(err);
            const code = err && typeof err.code === 'string' ? err.code : undefined;
            const status = err instanceof NotFoundError ? 404 : code === 'output_contract_violation' ? 500 : code === 'forbidden' ? 403
                : code === 'unauthorized' ? 401 : code === 'payload_too_large' ? 413 : code === 'idempotency_conflict' ? 409 : code === 'outcome_unknown' ? 409 : 400;
            return { status, body: code ? { error: message, code } : { error: message } };
        }
    }
    /** Turns a command's flags into its operation input, without coercing anything. */
    function cliInput(sub, f) {
        const spec = exports.CLI_OPS[sub];
        const input = {};
        const bad = (msg) => new registry_1.OperationError('invalid_input', `${msg}. Usage: ${spec.usage}`);
        const textFlags = spec.text ? new Set(spec.text) : new Set();
        for (const [flag, value] of Object.entries(f)) {
            if (GLOBAL_FLAGS.has(flag) || textFlags.has(flag))
                continue;
            const rule = Object.prototype.hasOwnProperty.call(spec.flags, flag) ? spec.flags[flag] : undefined;
            if (!rule)
                throw bad(`Unknown flag --${flag}`);
            const [field, kind, fixed] = rule;
            if (kind === 'switch')
                input[field] = value === true ? (fixed ?? true) : value;
            else if (kind === 'list')
                input[field] = Array.isArray(value) ? value : typeof value === 'string' ? [value] : value;
            else if (kind === 'number')
                input[field] = typeof value === 'string' && value.trim() !== '' && Number.isFinite(Number(value)) ? Number(value) : value;
            else
                input[field] = Array.isArray(value) ? value : value === true ? undefined : value;
            if (kind === 'string' && value === true)
                throw bad(`--${flag} needs a value`);
        }
        if (spec.text) {
            try {
                const text = (0, inputs_1.flagTextOrFile)(f, spec.text[0], spec.text[1]);
                if (text !== undefined)
                    input.text = text;
            }
            catch (err) {
                throw bad(err instanceof Error ? err.message : String(err));
            }
            if (input.text === undefined)
                throw bad(`Missing --${spec.text[0]} or --${spec.text[1]}`);
        }
        try {
            if (sub === 'hold-begin' && input.affectedWorkRefs === undefined)
                input.affectedWorkRefs = [];
            if (sub === 'post' && f.deliver && f['no-deliver'])
                throw new Error('Choose --deliver or --no-deliver');
            if ((sub === 'application-operation' || sub === 'create' || sub === 'control' || sub === 'application-control' || sub === 'post' || sub === 'direction' || sub === 'conclude' || sub === 'member-add') && typeof input.provenance === 'string') {
                try {
                    input.provenance = JSON.parse(input.provenance);
                }
                catch {
                    throw new Error('--provenance must be JSON');
                }
            }
            if (sub === 'member-add' && typeof input.seat === 'string') {
                try {
                    input.seat = JSON.parse(input.seat);
                }
                catch {
                    throw new Error('--seat must be JSON');
                }
            }
            if (sub === 'create') {
                if (typeof input.opstead === 'string') {
                    try {
                        input.opstead = JSON.parse(input.opstead);
                    }
                    catch {
                        throw new Error('--opstead must be JSON');
                    }
                }
                if (typeof input.members === 'string') {
                    try {
                        input.members = JSON.parse(input.members);
                    }
                    catch {
                        throw new Error('--members-json must be JSON');
                    }
                }
                const schemaText = (0, inputs_1.flagTextOrFile)(f, 'reply-schema', 'reply-schema-file');
                if (schemaText !== undefined) {
                    try {
                        input.replySchema = JSON.parse(schemaText);
                    }
                    catch {
                        throw new Error('--reply-schema must be JSON');
                    }
                }
                if (Array.isArray(input.members))
                    input.members = input.members.map((m) => (typeof m === 'string' ? parseMemberSpec(m) : m));
            }
            if (sub === 'add' && typeof input.mcpServers === 'string') {
                try {
                    input.mcpServers = JSON.parse(input.mcpServers);
                }
                catch {
                    throw new Error('--mcp-servers must be a JSON object of { name: { command, args, env } }');
                }
            }
            if (sub === 'add' && input.env !== undefined)
                input.env = Array.isArray(input.env) ? (0, inputs_1.parseEnvPairs)(input.env.map(String)) : input.env;
        }
        catch (err) {
            throw bad(err instanceof Error ? err.message : String(err));
        }
        return input;
    }
    async function handleCli(ctx) {
        const sub = ctx.positionals[0];
        const f = ctx.flags;
        const out = (value, text) => ctx.print(ctx.json ? value : text);
        if (sub === 'watch') {
            const usage = 'callmesh room watch --room <r> [--for <seconds>] [--dead-after <seconds>] [--history <n>]';
            const key = (0, feature_surface_1.flagString)(f, 'room');
            if (!key)
                throw new Error(`Missing --room. Usage: ${usage}`);
            const room = find(key);
            const secs = (k) => ((0, feature_surface_1.flagNumber)(f, k) !== undefined ? (0, feature_surface_1.flagNumber)(f, k) * 1000 : undefined);
            await (0, room_watch_1.runRoomWatch)({
                roomId: room.id,
                roomDir: rooms.roomPath(room.id),
                hubLog: router.hub.logPath,
                print: (line) => console.log(line), // one line per event, also with --json
                json: ctx.json,
                forMs: secs('for'),
                deadAfterMs: secs('dead-after'),
                history: (0, feature_surface_1.flagNumber)(f, 'history'),
                publish: (ev) => publishRoomProgress(router, room, ev),
                members: room.members.filter((m) => m.kind === 'agent').map((m) => ({ name: m.name, provider: m.provider })),
            });
            return;
        }
        if (sub === 'token') {
            // the operator mints a token on this machine (it holds the key). The first token makes the key: from then on
            // every door asks for one.
            const usage = 'callmesh room token --principal <name> [--room <id>]... [--action <a>]... [--sandbox <level>] [--hours <n>]';
            const principal = (0, feature_surface_1.flagString)(f, 'principal');
            if (!principal)
                throw new registry_1.OperationError('invalid_input', `Missing --principal. Usage: ${usage}`);
            const roomsList = [].concat(f.room ?? []).filter((r) => typeof r === 'string');
            const actions = [].concat(f.action ?? []).filter((r) => typeof r === 'string');
            const hours = (0, feature_surface_1.flagNumber)(f, 'hours') ?? 24;
            const token = (0, tokens_1.mintToken)(rooms.stateDir, {
                principal, rooms: roomsList.length ? roomsList : '*', actions: actions.length ? actions : ['*'],
                maxSandbox: (0, feature_surface_1.flagString)(f, 'sandbox') || 'workspace-write', expMs: Date.now() + hours * 3_600_000,
            });
            return out({ token, principal, hours }, token);
        }
        const spec = sub ? exports.CLI_OPS[sub] : undefined;
        if (!spec) {
            throw new Error('Usage: callmesh room <create|add|remove|post|send|inbox|steer|read|progress|state|operation|withdraw|reconcile|watch|list|show|verify|close|grant|revoke|claim|release|promote> ... (run `callmesh` for details)');
        }
        // the token travels beside the input (--token, or CALLMESH_TOKEN), never inside it
        // a lookup names the key it asks about: --operation-id is an input of that command, not the key it runs under
        const lookup = takesKeyAsInput(spec.op);
        const { token: tokenFlag, 'operation-id': opIdFlag, ...opFlags } = f;
        if (opIdFlag === true)
            throw new registry_1.OperationError('invalid_input', '--operation-id needs a value');
        if (tokenFlag === true)
            throw new registry_1.OperationError('invalid_input', '--token needs a value');
        const token = typeof tokenFlag === 'string' ? tokenFlag : process.env.CALLMESH_TOKEN || undefined;
        const value = await runOp('cli', spec.op, cliInput(sub, lookup ? { ...opFlags, 'operation-id': opIdFlag } : opFlags), { token, operationKey: !lookup && typeof opIdFlag === 'string' ? opIdFlag : undefined });
        if (isUnknownReceipt(value)) {
            return out(value, `outcome unknown: ${value.operation} under this key failed after it began to write (${value.error.code}: ${value.error.message}); it was not run again. Look it up with: room operation --room <r> --operation-id <key>`);
        }
        switch (sub) {
            case 'create':
            case 'add':
            case 'remove':
            case 'show':
            case 'close':
                return out(value, renderRoom(value));
            case 'list':
                return out(value, value.length ? value.map(renderRoom).join('\n') : 'No rooms.');
            case 'post': {
                if (value && Array.isArray(value.jobIds)) {
                    return out(value, value.jobIds.length
                        ? `posted #${value.seq}; ${value.jobIds.length} job(s) started for room ${value.roomId}: ${value.jobIds.join(', ')}`
                        : `posted #${value.seq} to room ${value.roomId}${value.deduplicated ? ' (already posted: nothing started again)' : '; no agent addressed'}`);
                }
                const pr = value;
                return out(value, renderMessages([pr.message, ...pr.replies]));
            }
            case 'send':
                return out(value, renderMessages([value]));
            case 'inbox':
                return out(value, value.length ? `Inbox (${value.length}):\n${renderMessages(value)}` : 'Inbox (0)');
            case 'steer':
                return out(value, `${renderMessages([value.message])}\nsteer ${value.outcome}${value.outcomeMessage ? ': ' + value.outcomeMessage.text : ''}`);
            case 'read':
                return Array.isArray(value)
                    ? out(value, renderMessages(value))
                    : out(value, `${renderMessages(value.messages)}\n${renderProgress(value.progress)}`);
            case 'progress':
                return out(value, renderProgress(value));
            case 'state':
                return out(value, renderAgentState(value));
            case 'verify':
                return out(value, value.ok
                    ? `ledger intact: ${value.messages} messages, head ${String(value.headHash).slice(0, 12)}`
                    : `LEDGER BROKEN at message ${value.brokenAtSeq}: ${value.reason}`);
            default:
                return out(value, JSON.stringify(value));
        }
    }
    return {
        name: 'rooms',
        rooms,
        kickConclusion,
        mcpTools: () => tools,
        // every answer leaves through the redactor: env keys are shown, env values never are
        callMcpTool: async (toolName, toolArgs) => (0, inputs_1.hideEnvValues)(await callMcpTool(toolName, toolArgs)),
        handleHttp: async (httpReq) => {
            const answer = await handleHttp(httpReq);
            return answer ? { ...answer, body: (0, inputs_1.hideEnvValues)(answer.body) } : answer;
        },
        cliCommands: () => ['room'],
        handleCli: (cliCtx) => handleCli({ ...cliCtx, print: (value) => cliCtx.print((0, inputs_1.hideEnvValues)(value)) }),
        cliHelp: () => [
            '  room create --name <n> [--topic t] [--cd dir] [--shared-cwd] [--max-hops n] [--reply-schema <json>] [--member <name>=<provider>[:<model>][#<designation>]]...',
            '           (each agent works in its own folder <cd>/.room/<member>/; --shared-cwd = all work in cd itself)',
            '           (senders must be members or principals; --principal replaces the host\'s default principals)',
            '  room member-add --room <r> --expected-generation <n> --seat <json> --request-digest <sha256> --provenance <json> --operation-id <key>',
            '  room add --room <r> --name <n> (--provider <p> | --external) ' + inputs_1.SELECTION_USAGE + ' [--designation d] [--system s] [--tools]',
            '           [--not-isolated] [--env KEY=VALUE]...   (--not-isolated = run with the tool\'s own setup)',
            '           [--sandbox read-only|workspace-write|full-host] [--confinement os-sandbox|folder-only|none] [--no-auto-grant] [--mcp-servers <json>]',
            '           (a member with --env or --mcp-servers needs a full-host token; a level its tool cannot hold is refused, unsupported_confinement)',
            '  room remove --room <r> --name <n>',
            '  room post --room <r> --from <who> (--text "<message>" | --text-file <path>) [--idempotency-key key] [--background] [--no-deliver]',
            '           (@name = that exact member, @all = every agent; --idempotency-key: a repeat with the same key returns the first receipt)',
            '           (addressed agents answer at once, in parallel; --background = one job per addressed agent)',
            '  room send --room <r> --to <member> --text "<message>" [--from <who>] [--awaits-reply]   (into its inbox, read at its next turn; --awaits-reply = the sender waits for an answer)',
            '  room inbox --room <r> --member <m> [--all]',
            '  room steer --room <r> --to <member> --text "<message>" [--from <who>] [--wait-ms n]   (interrupts its running turn)',
            '  room read --room <r> [--since <seq>] [--limit n] [--progress]   (--progress = each member\'s latest progress line and budget)',
            '  room read --room <r> --from <a> --to <b>   |   room read --room <r> --seq <n>   (exact slices)',
            '  room progress --room <r>   (each member\'s state, budget and latest progress line)',
            '  room reconcile --room <r> [--from <who>]   (the coordinator: starts what is owed, such as a replacement for an interrupted turn that is safe to repeat, and closes what cannot be delivered; reading never does)',
            '  room withdraw --room <r> --request <requestId> [--from <who>]   (the sender, or a principal, ends a blocking request)',
            '  room operation --room <r> --operation-id <key>   (what became of that key: completed, unknown or in_progress, with the error and the message and job ids; found: false when never used; starts nothing)',
            '  room state --room <r> --membership <member>   (idle, working or waiting, with its reason, note and health)',
            '  room watch --room <r> [--for <seconds>] [--dead-after <seconds>]   (live progress, one line per event; "<member> dead" after 3 min of silence)',
            '  room add ... [--caps turns=6,tries=3,minutes=30]   (per-member limits; a person @-mentioning a member raises its turn cap by 1)',
            '  room verify --room <r>',
            '  room claim --room <r> --member <m> --glob <glob>... [--wait-ms n]   |   room release --room <r> --claim <id>',
            '           (write claims in a shared-folder room: overlapping paths take turns, across processes)',
            '  room promote --room <r> [--member <m>]   (one promote at a time per repository)',
            '  room token --principal <name> [--room <id>]... [--action <a>]... [--hours n]   (mints a token; the first one turns tokens on at every door)',
            '  room grant --room <r> --principal <name> --action <a>...   |   room revoke --room <r> --principal <name>',
            '  (with tokens on: --token <t> or CALLMESH_TOKEN on the CLI, Authorization: Bearer over HTTP, _token over MCP)',
            '  room list [--all]   |   room show --room <r>   |   room close --room <r>',
            '  (every room command checks its flags strictly: an unknown flag or a wrong value is refused with invalid_input)',
        ].join('\n'),
    };
}
//# sourceMappingURL=room-surface.js.map