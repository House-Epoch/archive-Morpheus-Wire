"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.ConnectorController = void 0;
exports.createConnectorState = createConnectorState;
exports.transitionConnector = transitionConnector;
exports.scheduleRetry = scheduleRetry;
exports.reconcileOwnedWork = reconcileOwnedWork;
const node_crypto_1 = require("node:crypto");
function createConnectorState(clock) {
    return { phase: 'DISABLED', reason: 'disabled by policy', clock, halfOpenProbeInFlight: false, observations: 0, transitions: 0 };
}
/** Pure control-plane transition. Turn results belong to the durable job record, never this state. */
function transitionConnector(state, event) {
    const actions = [];
    let phase = state.phase, reason = state.reason, retryAtWallMs = state.retryAtWallMs, retryAtMonotonicMs = state.retryAtMonotonicMs, half = state.halfOpenProbeInFlight;
    const elapsed = event.clock.monotonicMs - state.clock.monotonicMs;
    const wallElapsed = event.clock.wallMs - state.clock.wallMs;
    const clockInvalid = !event.clock.bootId || event.clock.monotonicMs < 0 || event.clock.wallMs < 0 || !Number.isFinite(elapsed) || !Number.isFinite(wallElapsed) || event.clock.bootId !== state.clock.bootId || elapsed < 0 || Math.abs(wallElapsed - elapsed) > 300000;
    if (clockInvalid && state.phase !== 'DISABLED') {
        phase = 'QUARANTINED';
        reason = 'clock epoch changed; reconcile ownership and schedules';
        retryAtWallMs = undefined;
        half = false;
        actions.push('RECONCILE');
    }
    else if (event.type === 'DISABLE') {
        phase = 'DISABLED';
        reason = event.reason ?? 'disabled by policy';
        retryAtWallMs = undefined;
        half = false;
    }
    else if (event.type === 'DRAIN') {
        phase = 'DRAINING';
        reason = event.reason ?? 'draining';
        retryAtWallMs = undefined;
        half = false;
    }
    else if (event.type === 'IDENTITY_DRIFT' || event.type === 'PROTOCOL_FAILURE' || event.type === 'CONTAINMENT_UNKNOWN') {
        phase = 'QUARANTINED';
        reason = event.reason ?? event.type;
        retryAtWallMs = undefined;
        half = false;
        actions.push('RECONCILE');
    }
    else if (state.phase === 'QUARANTINED') {
        if (event.type === 'RECONCILED') {
            phase = 'DISCOVERING';
            reason = event.reason ?? 'reconciled; fresh evidence required';
            actions.push('DISCOVER');
        }
    }
    else if (state.phase === 'DRAINING') { /* explicit disable or quarantine only */ }
    else if (state.phase === 'DISABLED') {
        if (event.type === 'ENABLE') {
            phase = 'DISCOVERING';
            reason = event.reason ?? 'enabled';
            actions.push('DISCOVER');
        }
    }
    else {
        switch (event.type) {
            case 'CONFIG_FAILURE':
                phase = 'BLOCKED_CONFIG';
                reason = event.reason ?? 'configuration invalid';
                half = false;
                break;
            case 'AUTH_FAILURE':
                phase = 'AUTH_REQUIRED';
                reason = event.reason ?? 'explicit authentication failure';
                half = false;
                break;
            case 'DISCOVERED':
                if (state.phase === 'DISCOVERING' || state.phase === 'BLOCKED_CONFIG' || state.phase === 'AUTH_REQUIRED') {
                    phase = 'PROBING';
                    reason = event.reason ?? 'prerequisites discovered';
                    actions.push('PROBE');
                }
                break;
            case 'PROBE_OK':
                if (state.phase === 'PROBING') {
                    phase = 'READY';
                    reason = event.reason ?? 'required checks passed';
                    half = false;
                    retryAtWallMs = undefined;
                }
                break;
            case 'OPTIONAL_FAILURE':
                if (state.phase === 'READY' || state.phase === 'DEGRADED') {
                    phase = 'DEGRADED';
                    reason = event.reason ?? 'optional dependency unavailable';
                }
                break;
            case 'TRANSPORT_FAILURE':
                if (state.phase === 'READY' || state.phase === 'DEGRADED' || state.phase === 'PROBING') {
                    phase = 'DEGRADED';
                    reason = event.reason ?? 'transport unavailable';
                    half = false;
                }
                break;
            case 'RETRY_SCHEDULED':
                if ((state.phase === 'READY' || state.phase === 'DEGRADED' || state.phase === 'PROBING' || state.phase === 'BACKOFF') && Number.isFinite(event.retryAtWallMs) && event.retryAtWallMs >= event.clock.wallMs) {
                    phase = 'BACKOFF';
                    reason = event.reason;
                    retryAtWallMs = event.retryAtWallMs;
                    retryAtMonotonicMs = event.clock.monotonicMs + (event.retryAtWallMs - event.clock.wallMs);
                    half = false;
                }
                break;
            case 'CIRCUIT_OPENED':
                if ((state.phase === 'READY' || state.phase === 'DEGRADED' || state.phase === 'PROBING' || state.phase === 'BACKOFF' || state.phase === 'CIRCUIT_OPEN') && Number.isFinite(event.retryAtWallMs) && event.retryAtWallMs >= event.clock.wallMs) {
                    phase = 'CIRCUIT_OPEN';
                    reason = event.reason;
                    retryAtWallMs = event.retryAtWallMs;
                    retryAtMonotonicMs = event.clock.monotonicMs + (event.retryAtWallMs - event.clock.wallMs);
                    half = false;
                }
                break;
            case 'TICK':
                if ((state.phase === 'BACKOFF' || state.phase === 'CIRCUIT_OPEN') && retryAtMonotonicMs !== undefined && event.clock.monotonicMs >= retryAtMonotonicMs && !half) {
                    phase = 'PROBING';
                    reason = 'scheduled probe';
                    half = true;
                    actions.push('PROBE');
                }
                break;
            case 'SILENCE_WARNING':
                actions.push('WARN_SILENCE');
                break;
            // A completed per-turn process and persistent idle are normal, not reconnect triggers.
            case 'TURN_COMPLETED':
            case 'PER_TURN_EXIT':
            case 'IDLE': break;
        }
    }
    return { state: { phase, reason, clock: event.clock, retryAtWallMs, retryAtMonotonicMs, halfOpenProbeInFlight: half, observations: state.observations + 1, transitions: state.transitions + (phase === state.phase ? 0 : 1) }, actions };
}
/** Deterministic jitter, with provider minimum and caller deadline both enforced. */
function scheduleRetry(i) {
    if (![i.attempt, i.maxAttempts, i.nowWallMs, i.deadlineWallMs, i.retryAfterMs ?? 0, i.baseMs ?? 2000, i.capMs ?? 60000].every(Number.isFinite) || !Number.isSafeInteger(i.attempt) || !Number.isSafeInteger(i.maxAttempts) || i.attempt < 0 || i.maxAttempts < 0 || (i.retryAfterMs ?? 0) < 0 || (i.baseMs ?? 2000) <= 0 || (i.capMs ?? 60000) <= 0)
        return { allowed: false, reason: 'invalid retry parameters' };
    if (i.delivery !== 'NOT_SENT' && !i.readOnlyReplayProven)
        return { allowed: false, reason: 'ambiguous delivery requires reconciliation' };
    if (i.attempt >= i.maxAttempts)
        return { allowed: false, reason: 'retry budget exhausted' };
    const exponential = Math.min(i.capMs ?? 60000, (i.baseMs ?? 2000) * 2 ** Math.min(i.attempt, 30));
    const hash = (0, node_crypto_1.createHash)('sha256').update(JSON.stringify([i.instanceId, i.operationId, i.attempt])).digest().readUInt32BE(0);
    const jitter = Math.floor(exponential * (0.75 + (hash / 0xffffffff) * 0.25));
    const delayMs = Math.max(jitter, i.retryAfterMs ?? 0), retryAtWallMs = i.nowWallMs + delayMs;
    if (!Number.isSafeInteger(retryAtWallMs) || retryAtWallMs >= i.deadlineWallMs)
        return { allowed: false, reason: 'retry cannot fit within deadline' };
    return { allowed: true, delayMs, retryAtWallMs, algorithm: 'sha256-v1' };
}
/** Records evidence only. Never starts a process or submits a prompt. Unknown cleanup retains capacity. */
async function reconcileOwnedWork(store, observation) {
    const status = await store.reconcileIfOwner(observation);
    return { status, releaseCapacity: status === 'updated' && observation.cleanup === 'empty', outcome: observation.terminal };
}
/** One coordinator per connector/profile. The host supplies real observations and executes returned actions. */
class ConnectorController {
    profileId;
    current;
    fingerprint;
    constructor(profileId, clock) {
        this.profileId = profileId;
        if (!profileId || !clock.bootId || !Number.isFinite(clock.wallMs) || !Number.isFinite(clock.monotonicMs) || clock.monotonicMs < 0) {
            throw new Error('A profile and valid boot clock are required');
        }
        this.current = createConnectorState(clock);
    }
    snapshot() { return { ...this.current, clock: { ...this.current.clock } }; }
    observe(event) {
        const result = transitionConnector(this.current, event);
        this.current = result.state;
        return result.actions;
    }
    canAdmit(requiredDependenciesHealthy = true) {
        return requiredDependenciesHealthy && (this.current.phase === 'READY' || this.current.phase === 'DEGRADED');
    }
    /** Record only the fingerprint of verified admission evidence, never credentials or configuration. */
    setEvidenceFingerprint(fingerprint) {
        if (!fingerprint.trim())
            throw new Error('Evidence fingerprint is required');
        this.fingerprint = fingerprint;
    }
    /** Host revalidates actual evidence immediately before the existing job admission. */
    async begin(clock, revalidate, requiredDependenciesHealthy = true) {
        this.observe({ type: 'TICK', clock });
        if (!this.canAdmit(requiredDependenciesHealthy) || !this.fingerprint)
            return { allowed: false, reason: this.current.reason };
        const expected = this.fingerprint;
        let observed;
        try {
            observed = await revalidate();
        }
        catch {
            return { allowed: false, reason: 'evidence revalidation failed' };
        }
        if (!this.canAdmit(requiredDependenciesHealthy))
            return { allowed: false, reason: this.current.reason };
        if (observed !== expected || this.fingerprint !== expected) {
            this.observe({ type: 'IDENTITY_DRIFT', clock, reason: 'admission evidence changed' });
            return { allowed: false, reason: this.current.reason };
        }
        return { allowed: true, reason: 'evidence validated' };
    }
    /** The host commits terminal job evidence separately before reporting completion here. */
    complete(clock, cleanup) {
        this.observe(cleanup === 'empty' ? { type: 'TURN_COMPLETED', clock } : { type: 'CONTAINMENT_UNKNOWN', clock });
    }
    fail(clock, cleanup, reason) {
        this.observe(cleanup === 'empty' ? { type: 'TRANSPORT_FAILURE', clock, reason } : { type: 'CONTAINMENT_UNKNOWN', clock, reason });
    }
    retry(input, clock) {
        if (input.nowWallMs !== clock.wallMs)
            return { allowed: false, reason: 'retry clock does not match observation' };
        if (!['READY', 'DEGRADED', 'PROBING', 'BACKOFF'].includes(this.current.phase)) {
            return { allowed: false, reason: `connector is ${this.current.phase}` };
        }
        const decision = scheduleRetry(input);
        if (decision.allowed) {
            this.observe({ type: 'RETRY_SCHEDULED', retryAtWallMs: decision.retryAtWallMs, reason: 'retry scheduled', clock });
            if (this.current.phase !== 'BACKOFF')
                return { allowed: false, reason: this.current.reason };
        }
        return decision;
    }
    async reconcile(store, observation) {
        return reconcileOwnedWork(store, observation);
    }
}
exports.ConnectorController = ConnectorController;
//# sourceMappingURL=index.js.map