import { ConclusionState, ConclusionRequest } from '../rooms/opstead-coordination';
import { EffectContext, EffectReferences } from './effects';
import { KernelEvent, KernelEventPage } from './kernel';
/**
 * Durable fenced admission (R10). The same (principal, operation, operation key) is one effect, however many times
 * and through whichever door it arrives. The intent is written to disk before the effect runs and the receipt after
 * it; a retry finds one of these:
 *   - the receipt: it gets the first receipt back, with deduplicated: true, and nothing runs again;
 *   - the intent with a different input digest: idempotency_conflict;
 *   - the intent with no receipt (the engine stopped between the effect and the receipt): outcome_unknown, and nothing
 *     runs again on its own. Whoever holds the key decides what to do next;
 *   - an unknown outcome (the operation said it was writing, then failed): the recorded failure comes back as the
 *     receipt, with deduplicated: true and outcome: 'unknown', and nothing runs again.
 * The key is released only when the operation failed before its first write. The operation says when it is about to
 * write through its context (ops/effects.ts); a failure that never said so is a refusal. A broad catch never implies rollback.
 * A transport request id (x-request-id) is never the key.
 */
export interface AdmissionRecord {
    operationId: string;
    principal: string;
    op: string;
    digest: string;
    state: 'intent' | 'done' | 'unknown' | 'refused';
    at: string;
    /** The room the operation named, when it named one: operation.get looks a key up inside one room. */
    room?: string;
    /** sha256 of the operation key: the key itself is never written down. */
    keyHash?: string;
    receipt?: unknown;
    /** state 'unknown': what the operation failed with, and when */
    error?: {
        code: string;
        message: string;
    };
    failedAt?: string;
    /** What the operation had produced (message ids, job ids) when it finished or failed. */
    references?: EffectReferences;
    events?: KernelEvent[];
    attempt?: number;
}
export interface UnknownReceipt {
    deduplicated: true;
    outcome: 'unknown';
    operation: string;
    error: {
        code: string;
        message: string;
    };
    failedAt: string;
    references: EffectReferences;
    receipt?: unknown;
}
export interface OperationReceipt {
    found: true;
    operationId: string;
    room: string;
    operationKey?: string;
    operation: string;
    admission: {
        principal: string;
        operation: string;
        digest: string;
        at: string;
    };
    outcome: 'completed' | 'unknown' | 'in_progress' | 'refused';
    error?: {
        code: string;
        message: string;
    };
    failedAt?: string;
    references: EffectReferences;
}
export declare class AdmissionStore {
    private readonly dir;
    private database?;
    private activeCalls;
    private readonly payloadDir;
    private get db();
    constructor(dir: string);
    close(): void;
    private enterCall;
    private leaveCall;
    private transactionDepth;
    private transaction;
    private immutablePayload;
    private appendEvent;
    private migrateLegacyJson;
    /** What a retry of this key is answered with, or undefined when the key was never seen. */
    private answer;
    /** Runs `effect` once per (principal, op, key). `effect` marks its first write through the context it is given. */
    run<T>(p: {
        principal: string;
        op: string;
        key: string;
        digest: string;
        room?: string;
        applicationId?: string;
        scopeApplication?: string;
    }, effect: (ctx: EffectContext) => Promise<T>): Promise<T>;
    private readOperation;
    events(input?: {
        after?: string;
        limit?: number;
        room?: string;
    }): KernelEventPage;
    roomControl(roomId: string): {
        roomId: string;
        state: 'idle' | 'running' | 'pausing' | 'paused' | 'interrupting' | 'interrupted' | 'stopping' | 'stopped' | 'concluding';
        generation: number;
        operationId?: string;
        requestedAt?: string;
    };
    /** Only expose the requested target from the current, completed owner's control receipt. */
    roomControlRequest(roomId: string, operationId: string | undefined, principal?: string): {
        requestedState: string;
        requestedAction: string;
    } | undefined;
    transitionRoomControl(input: {
        roomId: string;
        state: 'running' | 'pausing' | 'paused' | 'interrupting' | 'interrupted' | 'stopping' | 'stopped' | 'concluding';
        expectedGeneration?: number;
        operationId: string;
    }): {
        roomId: string;
        state: 'running' | 'pausing' | 'paused' | 'interrupting' | 'interrupted' | 'stopping' | 'stopped' | 'concluding';
        generation: number;
        operationId: string;
        requestedAt: string;
    };
    beginMembership(roomId: string, expectedGeneration: number, operationId: string, seatDigest: string): void;
    membershipFence(roomId: string): {
        operationId: string;
        expectedGeneration: number;
        seatDigest: string;
    } | undefined;
    private finalizeMembership;
    reconcileMembership(roomId: string, operationId: string, seatDigest: string, receipt: unknown): boolean;
    settleRoomPause(roomId: string): void;
    /** A completed stop remains interrupted until every held execution is reconciled. */
    settleRoomStop(roomId: string): void;
    workFence(workRef: string): {
        workRef: string;
        generation: number;
        state: 'settled' | 'pending';
        transitionId?: string;
    };
    bindRoomWork(roomId: string, workRef: string): void;
    withWorkDispatch<T>(workRef: string, generation: number, run: () => T): T;
    assertRoomLaunch(roomId: string, executionId: string, generation: number, apps: Record<string, number>, work?: {
        workRef: string;
        generation: number;
    }, final?: boolean): void;
    assertJobLaunch(jobId: string, applicationId: string, generation: number, work: {
        workRef: string;
        generation: number;
    }, parent?: {
        roomId: string;
        generation: number;
        apps: Record<string, number>;
        work?: {
            workRef: string;
            generation: number;
        };
    }): void;
    withParentWorkDispatch<T>(roomId: string, work: {
        workRef: string;
        generation: number;
    } | undefined, run: () => T): T;
    beginWorkHold(target: string, affected: string[], expectedGeneration: number, eventDigest: string, eventKeyHash: string, dependencyRevision: string, action: 'record' | 'release', operationId: string, affectedRevision: string): Record<string, unknown>;
    holdTransition(operationId: string): {
        target: string;
        refs: string[];
        eventDigest: string;
        eventKeyHash: string;
        dependencyRevision: string;
        action: string;
        state: string;
    } | undefined;
    settleWorkHold(beginId: string, expectedGeneration: number, eventDigest: string, operationId: string): Record<string, unknown>;
    beginRoomConclusion(roomId: string, request: ConclusionRequest, expectedGeneration: number, operationId: string): ConclusionState;
    pendingRoomConclusions(): Array<{
        roomId: string;
        deadlineMs: number;
        leadStartAt: number;
    }>;
    tryReserveRoomFinal(roomId: string, participant: string, key: string): boolean;
    roomConclusion(roomId: string): {
        state: ConclusionState;
        leadStartAt: number;
        report?: unknown;
    } | undefined;
    reserveRoomFinal(roomId: string, participant: string, key: string): ConclusionState;
    completeRoomFinal(roomId: string, participant: string, key: string, receipt: string, synthesis?: boolean): void;
    finishRoomConclusion(roomId: string): void;
    roomApplicationStopped(roomId: string): boolean;
    reserveRoomExecution(roomId: string, executionId: string, holdEvidence?: {
        workRef: string;
        generation: number;
        revision: string;
        consistency: string;
    }, final?: {
        participant: string;
        key: string;
    }, jobId?: string): {
        generation: number;
        admittedAt: string;
        applicationGenerations: Record<string, number>;
    };
    recordRoomExecutionProcess(executionId: string, pid: number, startMs: number, identity?: string): void;
    releaseRoomExecution(executionId: string): void;
    settleRoomJobReservations(jobId: string, reconciliationOperationId: string): number;
    roomExecutionCount(roomId: string, throughGeneration?: number): number;
    roomExecutions(roomId: string, throughGeneration?: number): Array<{
        executionId: string;
        generation: number;
        admittedAt: string;
        jobId?: string;
        pid?: number;
        startMs?: number;
        identity?: string;
    }>;
    /**
     * Looks one operation key up inside one room. Never runs or re-runs anything. `principal` narrows the answer to that
     * caller's keys; without one (an engine with no tokens) every principal's key of that name in the room is a match.
     * When the same key was used for several operations, the latest is returned. An intent with no receipt is in_progress:
     * the engine cannot tell a run still going from one that stopped before its receipt.
     */
    lookup(room: string, key: string, principal?: string): OperationReceipt | undefined;
    lookupById(room: string, operationId: string, principal?: string): OperationReceipt | undefined;
    attachApplicationRoom(applicationId: string, roomId: string): void;
    transitionApplicationControl(applicationId: string, state: 'running' | 'stopped', operationId: string): {
        applicationId: string;
        state: 'running' | 'stopped';
        generation: number;
    };
    withApplicationDispatch<T>(applicationId: string, run: () => T): T;
    recordApplicationJobExit(jobId: string, observation: {
        treeExit: 'observed_descendants_exit' | 'unknown';
        pid?: number;
    }): void;
    recordJobReconciliation(jobId: string, operationId: string, observation: Record<string, unknown>): void;
    /** Read a persisted reconciliation without inspecting or changing the workspace. */
    lookupJobReconciliation(query: {
        operationId?: string;
        operationKey?: string;
    }): Record<string, unknown>;
    recordContainedJobProof(jobId: string, observations: unknown[], workerPid: number, workerIdentity: string, launched: number): void;
    private completedWorkspaceInspection;
    jobExecutionProof(jobId: string): Record<string, unknown>;
    applicationJobs(applicationId: string): Array<{
        operationId: string;
        jobId?: string;
    }>;
    applicationsForRoom(roomId: string): string[];
    withParentRoomDispatch<T>(roomId: string, generation: number, appGenerations: Record<string, number>, run: () => T): T;
    roomEventHead(roomId: string): {
        sequence: number;
        at?: string;
        actor?: string;
        type?: string;
        operation?: string;
    };
    applicationRooms(applicationId: string): string[];
    applicationControl(applicationId: string): {
        applicationId: string;
        state: 'running' | 'stopped';
        generation: number;
        changedAt?: string;
        actor?: string;
    };
    recordJobReference(operationId: string, jobId: string): void;
    lookupJobOperation(key: string): Record<string, unknown>;
    lookupApplicationOperation(applicationId: string, operation: string, selector: {
        key?: string;
        id?: string;
    }, principal: string): Record<string, unknown>;
    static keyHash(key: string): string;
}
//# sourceMappingURL=admission.d.ts.map