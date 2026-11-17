export type ConnectorPhase = 'DISABLED' | 'DISCOVERING' | 'BLOCKED_CONFIG' | 'AUTH_REQUIRED' | 'PROBING' | 'READY' | 'DEGRADED' | 'BACKOFF' | 'CIRCUIT_OPEN' | 'DRAINING' | 'QUARANTINED';
export interface ClockReading {
    bootId: string;
    monotonicMs: number;
    wallMs: number;
}
export interface ConnectorState {
    phase: ConnectorPhase;
    reason: string;
    clock: ClockReading;
    retryAtWallMs?: number;
    retryAtMonotonicMs?: number;
    halfOpenProbeInFlight: boolean;
    observations: number;
    transitions: number;
}
export type ConnectorAction = 'DISCOVER' | 'PROBE' | 'RECONCILE' | 'WARN_SILENCE';
export type ConnectorEvent = {
    type: 'ENABLE' | 'DISABLE' | 'DRAIN' | 'DISCOVERED' | 'PROBE_OK' | 'OPTIONAL_FAILURE' | 'AUTH_FAILURE' | 'CONFIG_FAILURE' | 'PROTOCOL_FAILURE' | 'IDENTITY_DRIFT' | 'CONTAINMENT_UNKNOWN' | 'TRANSPORT_FAILURE' | 'TURN_COMPLETED' | 'PER_TURN_EXIT' | 'IDLE' | 'SILENCE_WARNING' | 'RECONCILED';
    reason?: string;
    clock: ClockReading;
} | {
    type: 'RETRY_SCHEDULED';
    retryAtWallMs: number;
    reason: string;
    clock: ClockReading;
} | {
    type: 'CIRCUIT_OPENED';
    retryAtWallMs: number;
    reason: string;
    clock: ClockReading;
} | {
    type: 'TICK';
    clock: ClockReading;
};
export declare function createConnectorState(clock: ClockReading): ConnectorState;
/** Pure control-plane transition. Turn results belong to the durable job record, never this state. */
export declare function transitionConnector(state: ConnectorState, event: ConnectorEvent): {
    state: ConnectorState;
    actions: ConnectorAction[];
};
export interface RetryInput {
    instanceId: string;
    operationId: string;
    attempt: number;
    maxAttempts: number;
    nowWallMs: number;
    deadlineWallMs: number;
    retryAfterMs?: number;
    delivery: 'NOT_SENT' | 'MAY_HAVE_BEEN_SENT' | 'ACCEPTED';
    readOnlyReplayProven?: boolean;
    baseMs?: number;
    capMs?: number;
}
export type RetryDecision = {
    allowed: true;
    delayMs: number;
    retryAtWallMs: number;
    algorithm: 'sha256-v1';
} | {
    allowed: false;
    reason: string;
};
/** Deterministic jitter, with provider minimum and caller deadline both enforced. */
export declare function scheduleRetry(i: RetryInput): RetryDecision;
/** Implemented by the existing durable job store; claim and commit must fence atomically by generation. */
export interface ReconciliationStore {
    reconcileIfOwner(input: {
        jobId: string;
        ownerId: string;
        generation: number;
        bootId: string;
        cleanup: 'empty' | 'unknown';
        terminal: 'committed' | 'unresolved';
    }): Promise<'updated' | 'stale_owner'>;
}
export interface ReconciliationObservation {
    jobId: string;
    ownerId: string;
    generation: number;
    bootId: string;
    cleanup: 'empty' | 'unknown';
    terminal: 'committed' | 'unresolved';
}
/** Records evidence only. Never starts a process or submits a prompt. Unknown cleanup retains capacity. */
export declare function reconcileOwnedWork(store: ReconciliationStore, observation: ReconciliationObservation): Promise<{
    status: 'updated' | 'stale_owner';
    releaseCapacity: boolean;
    outcome: 'committed' | 'unresolved';
}>;
/** One coordinator per connector/profile. The host supplies real observations and executes returned actions. */
export declare class ConnectorController {
    readonly profileId: string;
    private current;
    private fingerprint?;
    constructor(profileId: string, clock: ClockReading);
    snapshot(): Readonly<ConnectorState>;
    observe(event: ConnectorEvent): ConnectorAction[];
    canAdmit(requiredDependenciesHealthy?: boolean): boolean;
    /** Record only the fingerprint of verified admission evidence, never credentials or configuration. */
    setEvidenceFingerprint(fingerprint: string): void;
    /** Host revalidates actual evidence immediately before the existing job admission. */
    begin(clock: ClockReading, revalidate: () => Promise<string>, requiredDependenciesHealthy?: boolean): Promise<{
        allowed: boolean;
        reason: string;
    }>;
    /** The host commits terminal job evidence separately before reporting completion here. */
    complete(clock: ClockReading, cleanup: 'empty' | 'unknown'): void;
    fail(clock: ClockReading, cleanup: 'empty' | 'unknown', reason: string): void;
    retry(input: RetryInput, clock: ClockReading): RetryDecision;
    reconcile(store: ReconciliationStore, observation: ReconciliationObservation): Promise<{
        status: "updated" | "stale_owner";
        releaseCapacity: boolean;
        outcome: "committed" | "unresolved";
    }>;
}
//# sourceMappingURL=index.d.ts.map