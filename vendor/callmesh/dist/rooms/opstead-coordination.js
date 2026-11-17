"use strict";
var __importDefault = (this && this.__importDefault) || function (mod) {
    return (mod && mod.__esModule) ? mod : { "default": mod };
};
Object.defineProperty(exports, "__esModule", { value: true });
exports.validateRoomMetadata = validateRoomMetadata;
exports.updateRoomDirection = updateRoomDirection;
exports.beginConclusion = beginConclusion;
exports.reserveFinal = reserveFinal;
exports.completeFinal = completeFinal;
exports.finishConclusion = finishConclusion;
exports.holdAdmission = holdAdmission;
/** Pure Opstead coordination transitions. Call only under the engine's room
 * lock and persist resulting state before dispatch; no timers or storage here. */
// Generated copies of the Portal package's canonical contract/profile catalogs.
const opstead_contract_catalog_json_1 = __importDefault(require("./opstead-contract-catalog.json"));
const opstead_profiles_json_1 = __importDefault(require("./opstead-profiles.json"));
const opstead_profile_source_json_1 = __importDefault(require("./opstead-profile-source.json"));
const ACTORS = new Set(opstead_contract_catalog_json_1.default.actors);
function object(value, field) {
    if (!value || typeof value !== 'object' || Array.isArray(value))
        throw new Error(`invalid ${field}`);
    return value;
}
function text(value, field) {
    if (typeof value !== 'string' || !value.trim())
        throw new Error(`invalid ${field}`);
    return value;
}
function actor(value, field) {
    const name = text(value, field);
    if (!ACTORS.has(name))
        throw new Error(`unknown ${field}`);
    return name;
}
function ref(value, field) {
    const item = object(value, field);
    return { ref: text(item.ref, `${field}.ref`), revision: text(item.revision, `${field}.revision`) };
}
function validateRoomMetadata(input) {
    const v = object(input, 'metadata');
    if (v.schema !== 'opstead-room.v1')
        throw new Error('invalid metadata schema');
    const scope = object(v.scope, 'scope');
    const domain = text(scope.domain, 'scope.domain');
    if (!opstead_contract_catalog_json_1.default.domains.includes(domain))
        throw new Error('invalid domain');
    const p = object(v.profile, 'profile');
    const profile = { ...ref(p, 'profile'), effort: text(p.effort, 'profile.effort'), weight: text(p.weight, 'profile.weight') };
    const selected = opstead_profiles_json_1.default.room_profiles[profile.ref];
    const profileRevision = opstead_profile_source_json_1.default.sha256;
    if (!selected || profile.revision !== profileRevision || profile.effort !== selected.effort || profile.weight !== selected.weight)
        throw new Error('invalid or stale room profile');
    if (!Array.isArray(v.participants) || !v.participants.length)
        throw new Error('invalid participants');
    const participants = v.participants.map((item) => {
        const s = object(item, 'seat');
        const m = object(s.engine_member, 'engine_member');
        const seatPolicy = ref(s.policy, 'seat.policy');
        const requested = object(s.requested_policy, 'requested_policy');
        if (requested.policyRef !== seatPolicy.ref || requested.revision !== seatPolicy.revision || !['read-only', 'workspace-write'].includes(String(requested.sandboxPolicy)) || !['os-sandbox', 'folder-only', 'none'].includes(String(requested.confinement)))
            throw new Error('invalid requested seat policy');
        const allowed = new Set(['policyRef', 'revision', 'sandboxPolicy', 'confinement', 'availableTools', 'toolBindings', 'readRoots', 'writeRoots', 'network', 'processLimits']);
        if (Object.keys(requested).some(k => !allowed.has(k)))
            throw new Error('unknown requested policy field');
        for (const key of ['availableTools', 'readRoots', 'writeRoots'])
            if (requested[key] !== undefined) {
                const arr = requested[key];
                if (!Array.isArray(arr) || arr.some(x => typeof x !== 'string' || !x.trim()) || new Set(arr).size !== arr.length)
                    throw new Error('invalid requested policy list');
            }
        if (requested.network !== undefined && !['allow', 'deny'].includes(String(requested.network)))
            throw new Error('invalid requested network policy');
        if (requested.toolBindings !== undefined)
            object(requested.toolBindings, 'toolBindings');
        if (requested.processLimits !== undefined) {
            const limits = object(requested.processLimits, 'processLimits');
            if (Object.keys(limits).some(k => k !== 'maxDurationSeconds') || (limits.maxDurationSeconds !== undefined && (typeof limits.maxDurationSeconds !== 'number' || !Number.isFinite(limits.maxDurationSeconds) || limits.maxDurationSeconds <= 0)))
                throw new Error('invalid process limits');
        }
        const toolless = m.toolless === undefined ? true : m.toolless;
        if (typeof toolless !== 'boolean' || (toolless === false && requested.confinement !== 'os-sandbox'))
            throw new Error('invalid explicit native tool selection');
        const member = { name: text(m.name, 'member.name'), provider: text(m.provider, 'member.provider'), model: text(m.model, 'member.model'), effort: text(m.effort, 'member.effort'), sandbox: text(m.sandbox, 'member.sandbox'), confinement: text(m.confinement, 'member.confinement'), toolless };
        const name = actor(s.actor, 'seat.actor');
        const actorProfile = opstead_profiles_json_1.default.actors[name];
        if (!['low', 'normal', 'high'].includes(member.effort) || member.provider !== actorProfile.runtime || member.sandbox !== requested.sandboxPolicy || member.confinement !== requested.confinement)
            throw new Error('invalid member selection or requested constraints');
        return { actor: name, actor_instance: text(s.actor_instance, 'seat.actor_instance'), actor_soul: ref(s.actor_soul, 'actor_soul'), concerns: ref(s.concerns, 'concerns'), role: ref(s.role, 'role'), model: ref(s.model, 'model'), connector: ref(s.connector, 'connector'), policy: seatPolicy, requested_policy: { ...requested }, engine_member: member };
    });
    if (new Set(participants.map(s => s.actor)).size !== participants.length)
        throw new Error('duplicate participant');
    if (new Set(participants.map(s => s.engine_member.name.toLowerCase())).size !== participants.length)
        throw new Error('duplicate engine member');
    const lead = actor(v.lead, 'lead');
    if (!participants.some(s => s.actor === lead))
        throw new Error('lead not invited');
    const revision = v.direction_revision === undefined ? 0 : v.direction_revision;
    if (!Number.isSafeInteger(revision) || revision < 0)
        throw new Error('invalid direction revision');
    return { schema: 'opstead-room.v1', name: text(v.name, 'name'), scope: { domain, subject: text(scope.subject, 'scope.subject') }, work_ref: text(v.work_ref, 'work_ref'), purpose: text(v.purpose, 'purpose'), goal: text(v.goal, 'goal'), topic: text(v.topic, 'topic'), actor: actor(v.actor, 'actor'), actor_instance: text(v.actor_instance, 'actor_instance'), plan: ref(v.plan, 'plan'), policy: ref(v.policy, 'policy'), shared_soul: ref(v.shared_soul, 'shared_soul'), profile, lead, participants, direction_revision: revision };
}
function updateRoomDirection(metadata, expectedRevision, changes) {
    const current = validateRoomMetadata(metadata);
    if (current.direction_revision !== expectedRevision)
        throw new Error('stale direction revision');
    if (changes.goal === undefined && changes.topic === undefined)
        throw new Error('direction change required');
    return { ...current, goal: changes.goal === undefined ? current.goal : text(changes.goal, 'goal'), topic: changes.topic === undefined ? current.topic : text(changes.topic, 'topic'), direction_revision: current.direction_revision + 1 };
}
function assertConclusionState(state) {
    if (!state || state.schema !== 'opstead-conclusion.v1' || !['concluding', 'closed'].includes(state.status) || !Number.isSafeInteger(state.deadline_ms) || !Array.isArray(state.participants) || !state.participants.length || new Set(state.participants).size !== state.participants.length || state.participants.some(p => !ACTORS.has(p)) || !state.participants.includes(state.lead) || !Number.isSafeInteger(state.max_closing_turns) || state.max_closing_turns < 1 || state.max_closing_turns > state.participants.length || !state.finals || typeof state.finals !== 'object' || Array.isArray(state.finals))
        throw new Error('invalid conclusion state');
    const entries = Object.entries(state.finals);
    const keys = new Set();
    if (entries.length > state.max_closing_turns)
        throw new Error('invalid conclusion reservations');
    for (const [participant, turn] of entries) {
        if (!state.participants.includes(participant) || !turn || !['reserved', 'completed'].includes(turn.status) || typeof turn.operation_key !== 'string' || !turn.operation_key.trim() || keys.has(turn.operation_key) || (turn.status === 'completed' && (typeof turn.receipt_ref !== 'string' || !turn.receipt_ref.trim())))
            throw new Error('invalid conclusion reservation');
        keys.add(turn.operation_key);
    }
}
function beginConclusion(request, nowMs) {
    if (!Number.isSafeInteger(nowMs) || !Number.isSafeInteger(request.deadline_ms) || request.deadline_ms <= nowMs)
        throw new Error('invalid deadline');
    if (!Array.isArray(request.participants) || !request.participants.length || new Set(request.participants).size !== request.participants.length || request.participants.some(p => !ACTORS.has(p)) || !request.participants.includes(request.lead))
        throw new Error('invalid participants');
    if (!Number.isSafeInteger(request.max_closing_turns) || request.max_closing_turns < 1 || request.max_closing_turns > request.participants.length)
        throw new Error('invalid turn cap');
    return { schema: 'opstead-conclusion.v1', status: 'concluding', deadline_ms: request.deadline_ms, max_closing_turns: request.max_closing_turns, participants: [...request.participants], lead: request.lead, finals: {} };
}
function reserveFinal(state, participant, operationKey, nowMs) {
    assertConclusionState(state);
    if (state.status !== 'concluding' || !Number.isSafeInteger(nowMs) || nowMs >= state.deadline_ms)
        throw new Error('conclusion closed or deadline passed');
    if (!state.participants.includes(participant))
        throw new Error('participant not invited');
    text(operationKey, 'operation key');
    const prior = state.finals[participant];
    if (prior) {
        if (prior.operation_key === operationKey)
            return state;
        throw new Error('participant final turn already reserved');
    }
    if (Object.values(state.finals).some(f => f.operation_key === operationKey))
        throw new Error('operation key already reserved');
    if (Object.keys(state.finals).length >= state.max_closing_turns)
        throw new Error('closing turn cap reached');
    return { ...state, finals: { ...state.finals, [participant]: { operation_key: operationKey, status: 'reserved' } } };
}
function completeFinal(state, participant, operationKey, receiptRef, nowMs) {
    assertConclusionState(state);
    if (state.status !== 'concluding' || !Number.isSafeInteger(nowMs) || nowMs >= state.deadline_ms)
        throw new Error('conclusion closed or deadline passed');
    const prior = state.finals[participant];
    if (!prior || prior.operation_key !== operationKey)
        throw new Error('unknown final reservation');
    text(receiptRef, 'receipt reference');
    if (prior.status === 'completed') {
        if (prior.receipt_ref === receiptRef)
            return state;
        throw new Error('receipt conflict');
    }
    return { ...state, finals: { ...state.finals, [participant]: { ...prior, status: 'completed', receipt_ref: receiptRef } } };
}
function finishConclusion(state, nowMs, engineEvidence, leadSynthesis) {
    assertConclusionState(state);
    if (state.status !== 'concluding' || !Number.isSafeInteger(nowMs) || !Array.isArray(engineEvidence) || engineEvidence.some(x => typeof x !== 'string' || !x.trim()))
        throw new Error('invalid conclusion evidence');
    const completed = state.participants.filter(p => state.finals[p]?.status === 'completed').map(participant => ({ participant, receipt_ref: state.finals[participant].receipt_ref }));
    const pending = state.participants.filter(p => state.finals[p]?.status === 'reserved');
    const exhausted = Object.keys(state.finals).length >= state.max_closing_turns && pending.length === 0;
    if (nowMs < state.deadline_ms && completed.length < state.participants.length && !exhausted)
        throw new Error('conclusion still waiting');
    if (leadSynthesis && (leadSynthesis.participant !== state.lead || !completed.some(x => x.participant === state.lead && x.receipt_ref === leadSynthesis.receipt_ref)))
        throw new Error('lead synthesis must link the observed lead final receipt');
    return { state: { ...state, status: 'closed' }, completed, missing: state.participants.filter(p => !state.finals[p]), unknown: pending, evidence: [...engineEvidence], semantic_conclusion: leadSynthesis ? { ...leadSynthesis } : null, semantic_status: leadSynthesis ? 'produced' : 'not_produced' };
}
function holdAdmission(workRef, snapshot) {
    text(workRef, 'work reference');
    const unknown = (reason) => ({ decision: 'unknown', dispatch_allowed: false, reason });
    if (!snapshot || snapshot.available !== true || snapshot.complete !== true || typeof snapshot.revision !== 'string' || !snapshot.revision.trim() || snapshot.revision !== snapshot.current_revision || !Array.isArray(snapshot.holds) || !Array.isArray(snapshot.work_refs) || !Array.isArray(snapshot.dependencies))
        return unknown('authoritative hold snapshot unavailable or stale');
    if (snapshot.work_refs.some(x => typeof x !== 'string' || !x.trim()) || new Set(snapshot.work_refs).size !== snapshot.work_refs.length || !snapshot.work_refs.includes(workRef))
        return unknown('work scope missing from dependency snapshot');
    const known = new Set(snapshot.work_refs);
    const prerequisites = new Map(snapshot.work_refs.map(id => [id, []]));
    for (const edge of snapshot.dependencies) {
        if (!edge || !['blocks', 'related'].includes(edge.type) || !known.has(edge.prerequisite) || !known.has(edge.dependent))
            return unknown('unknown or ambiguous dependency');
        if (edge.type === 'blocks')
            prerequisites.get(edge.dependent).push(edge.prerequisite);
    }
    const relevant = new Set([workRef]);
    const pending = [workRef];
    while (pending.length)
        for (const prerequisite of prerequisites.get(pending.pop()))
            if (!relevant.has(prerequisite)) {
                relevant.add(prerequisite);
                pending.push(prerequisite);
            }
    for (const hold of snapshot.holds) {
        if (!hold || typeof hold.target !== 'string')
            return unknown('invalid hold');
        if (!relevant.has(hold.target))
            continue;
        if (hold.kind !== 'review_hold' || !['pending', 'archived'].includes(hold.lifecycle))
            return unknown('invalid hold');
        if (hold.lifecycle === 'archived') {
            if (hold.resolution?.eligible_for_release !== true || !Array.isArray(hold.resolution_evidence) || !hold.resolution_evidence.length || hold.resolution_evidence.some(x => typeof x !== 'string' || !x.trim()))
                return unknown('unverified release');
            continue;
        }
        return { decision: 'blocked', dispatch_allowed: false, reason: 'review hold on work or blocking prerequisite', hold_target: hold.target };
    }
    return { decision: 'allowed', dispatch_allowed: true, reason: 'no applicable active hold' };
}
//# sourceMappingURL=opstead-coordination.js.map