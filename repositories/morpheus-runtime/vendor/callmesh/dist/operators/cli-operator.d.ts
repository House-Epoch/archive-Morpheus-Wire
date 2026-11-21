import { CallmeshRouter } from '../router';
import { SelectionReceipt, SelectionRequest } from '../selection/resolve';
import { PersistentSessionStore } from './session-store';
import { AccessFields, AccessReceipt } from '../process/access';
import type { OpSchema } from '../ops/registry';
import { CallReceiptStore, CallResult } from './call-receipts';
import { CallingBuild, ConversationContinuity, ConversationTurnRecord, ExecutionResult, ProviderId, TurnInput } from '../types/interaction';
/** Model and effort are asked for in the owner's words (model, family, weight, effort, nativeEffort); the router resolves them. */
export interface ExternalCliSessionOpenParams extends SelectionRequest, Partial<AccessFields> {
    /** Extra environment variables for the tool's process */
    env?: Record<string, string>;
    provider: ProviderId;
    systemInstruction?: string;
    operationType?: string;
    operationInstructions?: string;
    cd?: string;
    cwd?: string;
    createCwdIfMissing?: boolean;
    initialPrompt?: string;
    media?: string[];
    /** Provider-specific options, e.g. `{ persistentStdio: true }` for the Claude live pipe that accepts a steer mid-run */
    providerOptions?: CallingBuild['providerOptions'];
}
export interface ExternalCliSessionSendParams {
    sessionId: string;
    userInput: string;
    cd?: string;
    cwd?: string;
    media?: string[];
    turnInput?: TurnInput;
}
export interface ExternalCliSingleCallParams extends SelectionRequest, Partial<AccessFields> {
    /** Extra environment variables for the tool's process */
    env?: Record<string, string>;
    provider: ProviderId;
    userInput: string;
    systemInstruction?: string;
    operationType?: string;
    operationInstructions?: string;
    cd?: string;
    cwd?: string;
    createCwdIfMissing?: boolean;
    media?: string[];
    /** A repeat with the same key returns the first call's stored result instead of running the tool again; the same
     *  key with a different request is refused (idempotency_conflict). Without a key every call runs. */
    idempotencyKey?: string;
}
/** What a one-off call takes. Any other field is refused with invalid_input before anything is admitted or launched. */
export declare const SINGLE_CALL_SCHEMA: OpSchema;
/** What opening a conversation takes. Any other field is refused with invalid_input before anything is launched or saved. */
export declare const SESSION_OPEN_SCHEMA: OpSchema;
/**
 * External CLI Operator:
 * Allows external terminal agents and shell scripts to drive `callmesh` across
 * both Single-Off calls and multi-turn Conversational sessions from the command line.
 */
export declare class ExternalCliOperator {
    readonly router: CallmeshRouter;
    readonly sessionStore: PersistentSessionStore;
    readonly callReceipts: CallReceiptStore;
    constructor(router?: CallmeshRouter, sessionStore?: PersistentSessionStore, callReceipts?: CallReceiptStore);
    /**
     * Executes a single-off call and guarantees process tree termination after completion.
     */
    runSingleCall(params: ExternalCliSingleCallParams): Promise<CallResult>;
    private runSingleCallNow;
    /**
     * Opens a persistent conversational session (persisted to disk so subsequent shell commands
     * can send turns via `sendSessionTurn` without repeating the system instruction).
     */
    openSession(params: ExternalCliSessionOpenParams): Promise<{
        sessionId: string;
        provider: ProviderId;
        providerSessionId?: string;
        cwd: string;
        turnCount: number;
        revision?: number;
        firstTurnResult?: ExecutionResult;
        /** The receipt of the model and effort resolution */
        selection?: SelectionReceipt;
        /** The receipt of the access in force */
        access?: AccessReceipt;
        build: CallingBuild;
    }>;
    /**
     * Opens and persists a conversational session from a registered build id or inline `CallingBuild`,
     * sharing the exact same store persistence path as `openSession`.
     */
    openBuildSession(build: string | CallingBuild, options?: {
        cd?: string;
        cwd?: string;
        createCwdIfMissing?: boolean;
        initialPrompt?: string;
        media?: string[];
    }): Promise<{
        sessionId: string;
        provider: ProviderId;
        providerSessionId?: string;
        cwd: string;
        turnCount: number;
        revision?: number;
        firstTurnResult?: ExecutionResult;
        selection?: SelectionReceipt;
        access?: AccessReceipt;
        build: CallingBuild;
    }>;
    private finishOpenSession;
    /**
     * Sends the next turn into an existing conversational session by `sessionId`.
     * - If this is Turn 1 (because `openSession` was called without `initialPrompt`), sends
     *   `System Instruction + Operation Framing + User Input + Media File Paths`.
     * - If this is Turn 2+, resumes natively or replays saved history, then persists the updated record.
     */
    sendSessionTurn(params: ExternalCliSessionSendParams): Promise<{
        sessionId: string;
        provider: ProviderId;
        providerSessionId?: string;
        cwd: string;
        turnNumber: number;
        revision?: number;
        continuity?: ConversationContinuity;
        history: ConversationTurnRecord[];
        result: ExecutionResult;
        /** The receipt of the model and effort resolution made when the conversation was opened */
        selection?: SelectionReceipt;
        /** The receipt of the access the conversation was opened with */
        access?: AccessReceipt;
    }>;
    /**
     * Delivers text to the session's running turn. 'injected' = written into the live process as its next input;
     * 'restarted' = running one-shot turn was cancelled and restarted with steer prepended; 'unsupported' = cannot take
     * input mid-run; 'idle' = no turn is running. Only turns running in this process can be reached.
     */
    steerSession(input: {
        sessionId: string;
        text: string;
    }): Promise<{
        mode: 'injected' | 'restarted' | 'unsupported' | 'idle';
        reason?: string;
    }>;
    /** Cancels the session's running turn (if any) and resolves once the process has exited. */
    cancelSessionTurn(sessionId: string, options?: {
        reason?: string;
        graceMs?: number;
    }): Promise<{
        cancelled: boolean;
    }>;
    /**
     * Stops the session's running turn by the stop contract (stop request, grace period, hard kill of the process
     * tree) and resolves once the process has exited, with the one `stopped` event of each stopped turn.
     */
    stopSessionTurn(sessionId: string, options?: {
        reason?: string;
        graceMs?: number;
    }): Promise<{
        stopped: boolean;
        events: import("../types/interaction").StoppedEvent[];
    }>;
    listSessions(includeClosed?: boolean): import("./session-store").PersistedSessionData[];
    /** The healthy conversations and, beside them, the records that could not be listed (damaged or unreadable) with the reason. */
    listSessionsWithDamaged(includeClosed?: boolean): import("./session-store").ConversationInventory;
    getSessionData(sessionId: string): import("./session-store").PersistedSessionData | undefined;
    closeSession(sessionId: string): Promise<{
        sessionId: string;
        closed: boolean;
    }>;
}
//# sourceMappingURL=cli-operator.d.ts.map