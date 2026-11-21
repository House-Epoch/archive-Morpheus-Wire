/** Public Callmesh operation-kernel control and event contracts. */
export type RoomControlAction = 'pause' | 'resume' | 'interrupt' | 'stop' | 'kill';
export type RoomExecutionState = 'idle' | 'running' | 'pausing' | 'paused' | 'interrupting' | 'interrupted' | 'stopping' | 'stopped';
export interface ProvenanceEnvelope {
    version: 'opstead.owner-proof/1';
    keyId: string;
    payload: string;
    signature: string;
}
export interface RoomControlRequest {
    roomId: string;
    action: RoomControlAction;
    operationKey?: string;
    expectedGeneration?: number;
    provenance?: ProvenanceEnvelope;
}
export interface ExecutionObservation {
    executionId: string;
    state: 'running' | 'exited' | 'unknown';
    pid?: number;
    exitCode?: number;
    observedAt: string;
}
export interface RoomControlReceipt {
    operationId: string;
    roomId: string;
    action: RoomControlAction;
    requestedState: RoomExecutionState;
    observedState: RoomExecutionState;
    generation: number;
    executions: ExecutionObservation[];
    requestedAt: string;
    observedAt?: string;
    deduplicated?: boolean;
}
export interface KernelEvent {
    eventId: string;
    operationId: string;
    causationId?: string;
    sequence: number;
    at: string;
    type: string;
    payload: Record<string, unknown>;
    cursor: string;
}
export interface KernelEventPage {
    events: KernelEvent[];
    nextCursor?: string;
}
//# sourceMappingURL=kernel.d.ts.map