"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.OPERATIONS = exports.OperationError = exports.OPERATION_ERROR_CODES = void 0;
exports.checkSchema = checkSchema;
exports.canonical = canonical;
exports.inputDigest = inputDigest;
exports.getOperation = getOperation;
exports.writesIntersect = writesIntersect;
exports.observeAdmissions = observeAdmissions;
exports.admit = admit;
exports.checkOutput = checkOutput;
const crypto_1 = require("crypto");
const repo_leases_1 = require("../rooms/repo-leases");
const access_schema_1 = require("../process/access-schema");
/**
 * Every code an OperationError carries. The last four belong to the conversation store (operators/session-store.ts): a write
 * fenced by a newer revision, a lock held by a live process, a record that is there but cannot be used, a record the file
 * system refused. The operating guide (src/guide) reads this list and must describe every code in it.
 */
exports.OPERATION_ERROR_CODES = [
    'invalid_input', 'output_contract_violation', 'unknown_operation', 'capability_unavailable', 'payload_too_large',
    'stale_session_revision', 'conversation_busy', 'conversation_damaged', 'conversation_unreadable',
    // model and effort selection (selection/resolve.ts): a capability nobody has recorded, a model the connector does not offer
    'capability_unknown', 'model_unavailable',
    'legacy_admission_quarantine', 'receipt_corrupt',
];
class OperationError extends Error {
    code;
    constructor(code, message) {
        super(message);
        this.code = code;
    }
}
exports.OperationError = OperationError;
// ---------------------------------------------------------------------------------------------------------------
// schema checking
function typeOf(v) {
    if (v === null)
        return 'null';
    if (Array.isArray(v))
        return 'array';
    return typeof v;
}
function typeMatches(v, t) {
    switch (t) {
        case 'integer':
            return typeof v === 'number' && Number.isInteger(v);
        case 'number':
            return typeof v === 'number' && Number.isFinite(v);
        default:
            return typeOf(v) === t;
    }
}
/** The first reason `value` breaks `schema`, or undefined when it conforms. `closed` (inputs): an object with
 *  declared properties takes no other key. Outputs are checked open: a return may carry more than it declares. */
function checkSchema(value, schema, at = 'input', depth = 0, closed = true) {
    if (!schema || depth > 12)
        return undefined;
    if (Object.prototype.hasOwnProperty.call(schema, 'const') && value !== schema.const)
        return `${at} must equal ${JSON.stringify(schema.const)}`;
    if (schema.anyOf) {
        const reasons = schema.anyOf.map((s) => checkSchema(value, s, at, depth + 1, closed));
        if (reasons.every((r) => r !== undefined))
            return reasons[0];
    }
    if (schema.type) {
        const types = Array.isArray(schema.type) ? schema.type : [schema.type];
        if (!types.some((t) => typeMatches(value, t)))
            return `${at} must be ${types.join(' or ')}, got ${typeOf(value)}`;
    }
    if (schema.enum && !schema.enum.some((e) => e === value))
        return `${at} must be one of ${schema.enum.map((e) => JSON.stringify(e)).join(', ')}`;
    if (typeof value === 'number') {
        if (schema.exclusiveMinimum !== undefined && value <= schema.exclusiveMinimum)
            return `${at} must be greater than ${schema.exclusiveMinimum}`;
        if (schema.minimum !== undefined && value < schema.minimum)
            return `${at} must be at least ${schema.minimum}`;
        if (schema.maximum !== undefined && value > schema.maximum)
            return `${at} must be at most ${schema.maximum}`;
    }
    if (Array.isArray(value) && schema.uniqueItems && new Set(value.map((x) => JSON.stringify(x))).size !== value.length)
        return `${at} must contain unique items`;
    if (typeof value === 'string') {
        if (schema.minLength !== undefined && value.length < schema.minLength)
            return `${at} must not be empty`;
        if (schema.pattern !== undefined && !new RegExp(schema.pattern).test(value))
            return `${at} does not match ${schema.pattern}`;
    }
    if (value && typeof value === 'object' && !Array.isArray(value)) {
        const obj = value;
        if (Object.prototype.hasOwnProperty.call(obj, '__proto__'))
            return `${at}.__proto__ is not a known field`;
        for (const key of schema.required || []) {
            if (!Object.prototype.hasOwnProperty.call(obj, key) || obj[key] === undefined)
                return `${at}.${key} is required`;
        }
        const props = schema.properties || {};
        for (const key of Object.keys(obj)) {
            const v = obj[key];
            if (v === undefined)
                continue;
            if (Object.prototype.hasOwnProperty.call(props, key)) {
                const r = checkSchema(v, props[key], `${at}.${key}`, depth + 1, closed);
                if (r)
                    return r;
            }
            else if (schema.additionalProperties && typeof schema.additionalProperties === 'object') {
                const r = checkSchema(v, schema.additionalProperties, `${at}.${key}`, depth + 1, closed);
                if (r)
                    return r;
            }
            else if (schema.additionalProperties === false || (closed && schema.properties && schema.additionalProperties !== true)) {
                return `${at}.${key} is not a known field`;
            }
        }
    }
    if (Array.isArray(value) && schema.items) {
        for (let i = 0; i < value.length; i++) {
            const r = checkSchema(value[i], schema.items, `${at}[${i}]`, depth + 1, closed);
            if (r)
                return r;
        }
    }
    return undefined;
}
/** The input with undefined values dropped and keys sorted at every level: the form the digest is taken over. */
function canonical(value) {
    if (Array.isArray(value))
        return value.map(canonical);
    if (value && typeof value === 'object') {
        const out = {};
        for (const key of Object.keys(value).sort()) {
            const v = value[key];
            if (v !== undefined)
                out[key] = canonical(v);
        }
        return out;
    }
    return value;
}
function inputDigest(op, input) {
    return (0, crypto_1.createHash)('sha256').update(op + '\n' + JSON.stringify(canonical(input))).digest('hex');
}
// ---------------------------------------------------------------------------------------------------------------
// the room operations
const roomRef = { type: 'string', minLength: 1, description: 'Room id or name' };
const name = { type: 'string', minLength: 1 };
const text = { type: 'string' };
const memberInput = {
    type: 'object',
    properties: {
        name,
        kind: { type: 'string', enum: ['agent', 'external'] },
        provider: { type: 'string' },
        model: { type: 'string' },
        family: { type: 'string' },
        weight: { type: 'string' },
        effort: { type: 'string' },
        nativeEffort: { type: 'string' },
        designation: { type: 'string' },
        systemInstruction: { type: 'string' },
        isolated: { type: 'boolean' },
        env: { type: 'object', additionalProperties: { type: 'string' } },
        caps: {
            anyOf: [
                { type: 'string' },
                { type: 'object', properties: { turns: { type: 'integer', minimum: 1 }, tries: { type: 'integer', minimum: 1 }, minutes: { type: 'number', minimum: 1 } } },
            ],
        },
        toolless: { type: 'boolean' },
        external: { type: 'boolean' },
        sandbox: { type: 'string', enum: ['read-only', 'workspace-write', 'full-host'] },
        confinement: { type: 'string', enum: ['os-sandbox', 'folder-only', 'none'] },
        autoGrantPermissions: access_schema_1.ACCESS_SCHEMA.autoGrantPermissions,
        mcpServers: access_schema_1.ACCESS_SCHEMA.mcpServers,
    },
    required: ['name'],
};
const roomOut = {
    type: 'object',
    required: ['id', 'name', 'members'],
    properties: { id: { type: 'string' }, name: { type: 'string' }, members: { type: 'array' }, closed: { type: 'boolean' } },
};
const messageOut = {
    type: 'object',
    required: ['seq', 'id', 'from', 'text'],
    properties: { seq: { type: 'number' }, id: { type: 'string' }, from: { type: 'string' }, text: { type: 'string' } },
};
const progressOut = {
    type: 'array',
    items: { type: 'object', required: ['member', 'running', 'caps', 'usage'], properties: { member: { type: 'string' }, running: { type: 'boolean' } } },
};
const ledger = (t) => [`room:${t.roomId}:ledger`];
/** The room's agent-state records (turns, prompts, events): written whenever a change settles the state */
const agentRecords = (t) => `room:${t.roomId}:agent-state`;
function op(spec) {
    return spec;
}
exports.OPERATIONS = {
    'application.operation.get': op({ name: 'application.operation.get', input: { type: 'object', properties: { applicationId: name, operation: name, targetOperationKey: name, targetOperationId: name, lookupKey: name, provenance: { type: 'object' } }, required: ['applicationId', 'operation', 'lookupKey'] }, output: { type: 'object', additionalProperties: true }, permission: 'reader', effectClass: 'read', mutates: false, writes: () => [] }),
    'work.hold.begin': op({ name: 'work.hold.begin', input: { type: 'object', properties: { workRef: name, affectedWorkRefs: { type: 'array', items: name }, expectedGeneration: { type: 'integer', minimum: 0 }, eventDigest: name, eventKeyHash: name, affectedRevision: name, action: { type: 'string', enum: ['record', 'release'] } }, required: ['workRef', 'affectedWorkRefs', 'expectedGeneration', 'eventDigest', 'eventKeyHash', 'affectedRevision', 'action'] }, output: { type: 'object', additionalProperties: true }, permission: 'operator', effectClass: 'lifecycle', mutates: true, writes: (i) => ['work:' + String(i.workRef) + ':hold'] }),
    'work.hold.reconcile': op({ name: 'work.hold.reconcile', input: { type: 'object', properties: { beginOperationId: name, expectedGeneration: { type: 'integer', minimum: 0 }, eventDigest: name }, required: ['beginOperationId', 'expectedGeneration', 'eventDigest'] }, output: { type: 'object', additionalProperties: true }, permission: 'operator', effectClass: 'lifecycle', mutates: true, writes: () => ['work:hold:reconcile'] }),
    'work.hold.status': op({ name: 'work.hold.status', input: { type: 'object', properties: { workRef: name }, required: ['workRef'] }, output: { type: 'object', additionalProperties: true }, permission: 'reader', effectClass: 'read', mutates: false, writes: () => [] }),
    'room.conclude': op({ name: 'room.conclude', input: { type: 'object', properties: { room: roomRef, expectedGeneration: { type: 'integer', minimum: 0 }, deadlineMs: { type: 'integer', minimum: 1 }, maxClosingTurns: { type: 'integer', minimum: 1 }, participants: { type: 'array', items: name }, lead: name, provenance: { type: 'object' } }, required: ['room', 'expectedGeneration', 'deadlineMs', 'maxClosingTurns', 'participants', 'lead'] }, output: { type: 'object', additionalProperties: true }, permission: 'operator', effectClass: 'lifecycle', mutates: true, writes: (_i, t) => ['room:' + t.roomId + ':conclusion'] }),
    'room.conclusion.get': op({ name: 'room.conclusion.get', input: { type: 'object', properties: { room: roomRef }, required: ['room'] }, output: { type: 'object', additionalProperties: true }, permission: 'reader', effectClass: 'read', mutates: false, writes: () => [] }),
    'room.final': op({ name: 'room.final', input: { type: 'object', properties: { room: roomRef, participant: name, from: name, text: { type: 'string', minLength: 1 } }, required: ['room', 'participant', 'from', 'text'] }, output: { type: 'object', additionalProperties: true }, permission: 'writer', effectClass: 'append', mutates: true, writes: (_i, t) => ['room:' + t.roomId + ':finals'] }),
    'room.member.add': op({ name: 'room.member.add', input: { type: 'object', properties: { room: roomRef, expectedGeneration: { type: 'integer', minimum: 0 }, seat: { type: 'object', additionalProperties: true }, requestDigest: { type: 'string', pattern: '^[a-f0-9]{64}$' } }, required: ['room', 'expectedGeneration', 'seat', 'requestDigest'] }, output: { type: 'object', additionalProperties: true }, permission: 'operator', effectClass: 'lifecycle', mutates: true, writes: (_i, t) => ['room:' + t.roomId + ':members'] }),
    'room.direction': op({ name: 'room.direction', input: { type: 'object', properties: { room: roomRef, expectedRevision: { type: 'integer', minimum: 0 }, goal: { type: 'string', minLength: 1 }, topic: { type: 'string', minLength: 1 }, provenance: { type: 'object' } }, required: ['room', 'expectedRevision'] }, output: { type: 'object', additionalProperties: true }, permission: 'operator', effectClass: 'lifecycle', mutates: true, writes: (_i, t) => ['room:' + t.roomId + ':direction'] }),
    'room.capabilities': op({ name: 'room.capabilities', input: { type: 'object', properties: {} }, output: { type: 'object', properties: { opsteadMetadata: { type: 'string' }, ownerCreateProof: { type: 'string' }, ownerMessageProof: { type: 'string' }, ownerMemberAddProof: { type: 'string' }, opsteadMessageAttribution: { type: 'string' }, boundedConclusion: { type: 'string' }, holdAdmission: { type: 'string' }, executionPolicy: { type: ['string', 'null'] }, dispatchReady: { type: 'boolean' } }, required: ['opsteadMetadata', 'ownerCreateProof', 'ownerMessageProof', 'opsteadMessageAttribution', 'boundedConclusion', 'holdAdmission', 'executionPolicy', 'dispatchReady'] }, permission: 'reader', effectClass: 'read', mutates: false, writes: () => [] }),
    'room.create': op({
        name: 'room.create',
        input: {
            type: 'object',
            properties: {
                name: { ...name, pattern: '\\D' },
                topic: text,
                applicationId: name,
                opstead: { type: 'object', additionalProperties: true },
                provenance: { type: 'object' },
                cd: { type: 'string' },
                sharedCwd: { type: 'boolean' },
                maxHops: { type: 'integer', minimum: 1 },
                replySchema: { type: 'object' },
                principals: { type: 'array', items: name },
                members: { type: 'array', items: memberInput },
            },
            required: ['name'],
        },
        output: roomOut,
        permission: 'operator',
        effectClass: 'create',
        mutates: true,
        writes: (input) => [`room-name:${String(input.name).toLowerCase()}`],
    }),
    'room.list': op({
        name: 'room.list',
        input: { type: 'object', properties: { includeClosed: { type: 'boolean' } } },
        output: { type: 'array', items: roomOut },
        permission: 'reader',
        effectClass: 'read',
        mutates: false,
        writes: () => [],
    }),
    'room.get': op({
        name: 'room.get',
        input: { type: 'object', properties: { room: roomRef }, required: ['room'] },
        output: roomOut,
        permission: 'reader',
        effectClass: 'read',
        mutates: false,
        writes: () => [],
    }),
    // a read that never starts work: one member's agent state (state, reason, note, health, stateRevision)
    'agent.state.get': op({
        name: 'agent.state.get',
        input: {
            type: 'object',
            properties: {
                room: roomRef,
                // the member's handle: this build's identity for a membership
                membershipId: name,
                conversationId: name,
            },
        },
        output: {
            type: 'object',
            required: ['membershipId', 'state', 'since', 'stateRevision', 'reason', 'health'],
            properties: {
                membershipId: { type: 'string' },
                member: { type: 'string' },
                generation: { type: 'integer' },
                state: { type: 'string', enum: ['idle', 'working', 'waiting'] },
                since: { type: 'string' },
                stateRevision: { type: 'integer' },
                reason: { type: 'object' },
                note: { type: 'object' },
                health: { type: 'string', enum: ['available', 'silent', 'gone'] },
            },
        },
        permission: 'reader',
        effectClass: 'read',
        mutates: false,
        writes: () => [],
    }),
    // a read that starts nothing: what became of one operation key in a room (the receipt, or not found)
    'operation.get': op({
        name: 'operation.get',
        input: {
            type: 'object', properties: { room: roomRef, operationKey: name, operationId: name }, required: ['room'],
            anyOf: [{ type: 'object', required: ['operationKey'] }, { type: 'object', required: ['operationId'] }],
        },
        output: {
            type: 'object',
            required: ['found', 'room'],
            properties: {
                found: { type: 'boolean' },
                room: { type: 'string' },
                operationKey: { type: 'string' },
                operationId: { type: 'string' },
                operation: { type: 'string' },
                admission: { type: 'object' },
                outcome: { type: 'string', enum: ['completed', 'unknown', 'in_progress', 'refused'] },
                error: { type: 'object' },
                failedAt: { type: 'string' },
                references: { type: 'object' },
            },
        },
        permission: 'reader',
        effectClass: 'read',
        mutates: false,
        writes: () => [],
    }),
    'application.control': op({ name: 'application.control', input: { type: 'object', properties: { applicationId: name, action: { type: 'string', enum: ['stop_all', 'kill_all', 'resume_all'] }, provenance: { type: 'object' } }, required: ['applicationId', 'action'] }, output: { type: 'object', properties: { operationId: { type: 'string' }, applicationId: { type: 'string' }, state: { type: 'string' }, generation: { type: 'integer' }, executions: { type: 'array', items: { type: 'object' } } }, required: ['operationId', 'applicationId', 'state', 'generation', 'executions'] }, permission: 'operator', effectClass: 'lifecycle', mutates: true, writes: (i) => ['application:' + String(i.applicationId) + ':lifecycle'] }),
    'application.control.get': op({ name: 'application.control.get', input: { type: 'object', properties: { applicationId: name }, required: ['applicationId'] }, output: { type: 'object', properties: { applicationId: { type: 'string' }, state: { type: 'string' }, generation: { type: 'integer' } }, required: ['applicationId', 'state', 'generation'] }, permission: 'reader', effectClass: 'read', mutates: false, writes: () => [] }),
    'room.control': op({
        name: 'room.control',
        input: { type: 'object', properties: { room: roomRef, action: { type: 'string', enum: ['pause', 'resume', 'interrupt', 'stop', 'kill'] }, expectedGeneration: { type: 'integer', minimum: 0 }, provenance: { type: 'object' } }, required: ['room', 'action'] },
        output: { type: 'object', required: ['operationId', 'roomId', 'action', 'requestedState', 'observedState', 'generation', 'executions', 'requestedAt'], properties: { operationId: { type: 'string' }, roomId: { type: 'string' }, action: { type: 'string' }, requestedState: { type: 'string' }, observedState: { type: 'string' }, generation: { type: 'integer' }, executions: { type: 'array', items: { type: 'object' } }, requestedAt: { type: 'string' }, observedAt: { type: 'string' }, deduplicated: { type: 'boolean' } } },
        permission: 'operator', effectClass: 'lifecycle', mutates: true,
        writes: (_i, t) => [`room:${t.roomId}:lifecycle`],
    }),
    'room.control.get': op({
        name: 'room.control.get', input: { type: 'object', properties: { room: roomRef }, required: ['room'] },
        output: { type: 'object', required: ['roomId', 'state', 'generation'], properties: { roomId: { type: 'string' }, state: { type: 'string' }, generation: { type: 'integer' }, operationId: { type: 'string' }, requestedAt: { type: 'string' }, requestedState: { type: 'string' }, requestedAction: { type: 'string' }, observedState: { type: 'string' }, executions: { type: 'array', items: { type: 'object' } } } },
        permission: 'reader', effectClass: 'read', mutates: false, writes: () => [],
    }),
    'operation.events': op({
        name: 'operation.events', input: { type: 'object', properties: { room: roomRef, after: { type: 'string' }, limit: { type: 'integer', minimum: 1, maximum: 500 } }, required: ['room'] },
        output: { type: 'object', required: ['events'], properties: { events: { type: 'array', items: { type: 'object' } }, nextCursor: { type: 'string' } } },
        permission: 'reader', effectClass: 'read', mutates: false, writes: () => [],
    }),
    'room.add': op({
        name: 'room.add',
        input: { ...memberInput, properties: { room: roomRef, ...memberInput.properties }, required: ['room', 'name'] },
        output: roomOut,
        permission: 'operator',
        effectClass: 'membership',
        mutates: true,
        writes: (_i, t) => [`room:${t.roomId}:members`, ...ledger(t)],
    }),
    'room.remove': op({
        name: 'room.remove',
        input: { type: 'object', properties: { room: roomRef, name }, required: ['room', 'name'] },
        output: roomOut,
        permission: 'operator',
        effectClass: 'membership',
        mutates: true,
        writes: (_i, t) => [`room:${t.roomId}:members`, ...ledger(t), agentRecords(t)],
    }),
    'room.post': op({
        name: 'room.post',
        input: {
            type: 'object',
            properties: {
                room: roomRef, provenance: { type: 'object' },
                from: { type: 'string' }, actorInstance: { type: 'string', minLength: 1 },
                text: { ...text, minLength: 1 },
                deliver: { type: 'boolean' },
                background: { type: 'boolean' },
                expectSeq: { type: 'integer', minimum: 0 },
                answers: { type: 'string' },
                idempotencyKey: { type: 'string' },
                operationId: { type: 'string' },
            },
            required: ['room', 'text'],
        },
        output: {
            type: 'object',
            required: ['roomId', 'seq'],
            properties: { roomId: { type: 'string' }, seq: { type: 'number' }, message: messageOut, replies: { type: 'array', items: messageOut }, jobIds: { type: 'array' } },
        },
        permission: 'writer',
        effectClass: 'append',
        mutates: true,
        writes: (_i, t) => [...ledger(t), agentRecords(t)],
    }),
    'room.send': op({
        name: 'room.send',
        input: { type: 'object', properties: { room: roomRef, to: name, text, from: { type: 'string' }, awaitsReply: { type: 'boolean' }, fromMembershipId: { type: 'string' }, toMembershipId: { type: 'string' }, answers: { type: 'string' } }, required: ['room', 'to', 'text'] },
        output: messageOut,
        permission: 'writer',
        effectClass: 'append',
        mutates: true,
        writes: (i, t) => [...ledger(t), `room:${t.roomId}:inbox:${String(i.to).toLowerCase()}`, agentRecords(t)],
    }),
    // the coordinator step: starts what is owed (a replacement for an interrupted turn, a follow-up, a recovery turn) and closes what
    // cannot be delivered. Observation never does this; this operation does, under writer authority.
    'room.reconcile': op({
        name: 'room.reconcile',
        input: { type: 'object', properties: { room: roomRef, from: { type: 'string' } }, required: ['room'] },
        output: {
            type: 'object',
            required: ['roomId', 'started', 'closed'],
            properties: { roomId: { type: 'string' }, started: { type: 'array' }, closed: { type: 'array' }, recoveries: { type: 'array' } },
        },
        permission: 'writer',
        effectClass: 'append',
        mutates: true,
        writes: (_i, t) => [...ledger(t), agentRecords(t)],
    }),
    // the sender of a blocking request (or a principal of the room) withdraws it: the sender no longer waits on it
    'room.withdraw': op({
        name: 'room.withdraw',
        input: { type: 'object', properties: { room: roomRef, requestId: name, from: { type: 'string' } }, required: ['room', 'requestId'] },
        output: {
            type: 'object',
            required: ['roomId', 'requestId', 'withdrawn'],
            properties: { roomId: { type: 'string' }, requestId: { type: 'string' }, withdrawn: { type: 'boolean' } },
        },
        permission: 'writer',
        effectClass: 'append',
        mutates: true,
        writes: (_i, t) => [...ledger(t), agentRecords(t)],
    }),
    'room.inbox': op({
        name: 'room.inbox',
        input: { type: 'object', properties: { room: roomRef, member: name, all: { type: 'boolean' } }, required: ['room', 'member'] },
        output: { type: 'array', items: messageOut },
        permission: 'reader',
        effectClass: 'read',
        mutates: false,
        writes: () => [],
    }),
    'room.steer': op({
        name: 'room.steer',
        input: {
            type: 'object',
            properties: { room: roomRef, to: name, text, from: { type: 'string' }, waitMs: { type: 'number', minimum: 0 } },
            required: ['room', 'to', 'text'],
        },
        output: { type: 'object', required: ['message', 'outcome'], properties: { message: messageOut, outcome: { type: 'string', enum: ['injected', 'restarted', 'queued', 'pending'] } } },
        permission: 'writer',
        effectClass: 'append',
        mutates: true,
        writes: (i, t) => [...ledger(t), `room:${t.roomId}:inbox:${String(i.to).toLowerCase()}`],
    }),
    'room.read': op({
        name: 'room.read',
        input: {
            type: 'object',
            properties: {
                room: roomRef,
                sinceSeq: { type: 'integer', minimum: 0 },
                limit: { type: 'integer', minimum: 1 },
                progress: { type: 'boolean' },
                from: { type: 'integer', minimum: 1 },
                to: { type: 'integer', minimum: 1 },
                seq: { type: 'integer', minimum: 1 },
            },
            required: ['room'],
        },
        // an array of messages, or { messages, progress } when progress: true
        output: { anyOf: [{ type: 'array', items: messageOut }, { type: 'object', required: ['messages', 'progress'] }] },
        permission: 'reader',
        effectClass: 'read',
        mutates: false,
        writes: () => [],
    }),
    'room.progress': op({
        name: 'room.progress',
        input: { type: 'object', properties: { room: roomRef }, required: ['room'] },
        output: progressOut,
        permission: 'reader',
        effectClass: 'read',
        mutates: false,
        writes: () => [],
    }),
    'room.verify': op({
        name: 'room.verify',
        input: { type: 'object', properties: { room: roomRef }, required: ['room'] },
        output: {
            type: 'object',
            required: ['ok', 'messages', 'headHash'],
            properties: { ok: { type: 'boolean' }, messages: { type: 'number' }, unchained: { type: 'number' }, headHash: { type: 'string' } },
        },
        permission: 'reader',
        effectClass: 'read',
        mutates: false,
        writes: () => [],
    }),
    'room.grant': op({
        name: 'room.grant',
        input: { type: 'object', properties: { room: roomRef, principal: name, actions: { type: 'array', items: { type: 'string' } } }, required: ['room', 'principal', 'actions'] },
        output: messageOut,
        permission: 'operator',
        effectClass: 'membership',
        mutates: true,
        writes: (_i, t) => ledger(t),
    }),
    'room.revoke': op({
        name: 'room.revoke',
        input: { type: 'object', properties: { room: roomRef, principal: name }, required: ['room', 'principal'] },
        output: messageOut,
        permission: 'operator',
        effectClass: 'membership',
        mutates: true,
        writes: (_i, t) => ledger(t),
    }),
    'room.close': op({
        name: 'room.close',
        input: { type: 'object', properties: { room: roomRef }, required: ['room'] },
        output: roomOut,
        permission: 'operator',
        effectClass: 'lifecycle',
        mutates: true,
        writes: (_i, t) => [`room:${t.roomId}:lifecycle`, `room:${t.roomId}:members`, ...ledger(t)],
    }),
    // R3: a member's write claim on paths of a shared room folder, held until released (or its holder is gone)
    'room.claim': op({
        name: 'room.claim',
        input: {
            type: 'object',
            properties: { room: roomRef, member: name, globs: { type: 'array', items: name }, waitMs: { type: 'integer', minimum: 0 } },
            required: ['room', 'member', 'globs'],
        },
        output: {
            type: 'object',
            required: ['roomId', 'member', 'claimId', 'globs'],
            properties: { roomId: { type: 'string' }, member: { type: 'string' }, claimId: { type: 'string' }, globs: { type: 'array', items: { type: 'string' } } },
        },
        permission: 'writer',
        effectClass: 'lease',
        mutates: true,
        writes: (_i, t) => [`paths:${t.cwd ?? t.roomId}`],
    }),
    'room.release': op({
        name: 'room.release',
        input: { type: 'object', properties: { room: roomRef, claimId: name }, required: ['room', 'claimId'] },
        output: { type: 'object', required: ['roomId', 'claimId', 'released'], properties: { roomId: { type: 'string' }, claimId: { type: 'string' }, released: { type: 'boolean' } } },
        permission: 'writer',
        effectClass: 'lease',
        mutates: true,
        writes: (_i, t) => [`paths:${t.cwd ?? t.roomId}`],
    }),
    // R3: promote work into the room folder's repository under the per-repository lease (the merge itself is not built)
    'room.promote': op({
        name: 'room.promote',
        input: { type: 'object', properties: { room: roomRef, member: name }, required: ['room'] },
        output: {
            type: 'object',
            required: ['repoKey', 'fence'],
            properties: { repoKey: { type: 'string' }, fence: { type: 'number' }, member: { type: 'string' } },
        },
        permission: 'operator',
        effectClass: 'promote',
        mutates: true,
        writes: (_i, t) => [`repo:${t.cwd ? (0, repo_leases_1.canonicalRepoKey)(t.cwd) : t.roomId}`, ...ledger(t)],
    }),
};
function getOperation(opName) {
    const spec = Object.prototype.hasOwnProperty.call(exports.OPERATIONS, opName) ? exports.OPERATIONS[opName] : undefined;
    if (!spec)
        throw new OperationError('unknown_operation', `Unknown operation: ${opName}`);
    return spec;
}
/** True when two operations may not run at the same time: their writes intersect. */
function writesIntersect(a, b) {
    const set = new Set(a);
    return b.some((k) => set.has(k));
}
const observers = new Set();
/** Calls `fn` once per admitted operation at every door, after validation and before the operation runs. */
function observeAdmissions(fn) {
    observers.add(fn);
    return () => {
        observers.delete(fn);
    };
}
/**
 * Validates a door's input for `opName` strictly and admits it. Returns the canonical input. Throws invalid_input
 * on any mismatch; nothing has run and nothing has been written when it does.
 */
function admit(door, opName, raw) {
    const spec = getOperation(opName);
    if (!raw || typeof raw !== 'object' || Array.isArray(raw))
        throw new OperationError('invalid_input', `${opName}: input must be an object`);
    const reason = checkSchema(raw, spec.input, 'input');
    if (reason)
        throw new OperationError('invalid_input', `${opName}: ${reason}`);
    const input = canonical(raw);
    const admission = { door, op: opName, input, digest: inputDigest(opName, input) };
    for (const fn of [...observers]) {
        try {
            fn(admission);
        }
        catch {
            /* an observer never stops an operation */
        }
    }
    return admission;
}
/** Holds a return to the operation's declared output. Throws output_contract_violation when it breaks it. */
function checkOutput(opName, value) {
    const spec = getOperation(opName);
    const reason = checkSchema(value, spec.output, 'output', 0, false);
    if (reason)
        throw new OperationError('output_contract_violation', `${opName}: ${reason}`);
    return value;
}
//# sourceMappingURL=registry.js.map