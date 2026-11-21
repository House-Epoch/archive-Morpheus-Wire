import { ProviderSessionDriver, SteerResult } from '../providers/provider-contract';
import { CallingBuild, ExecutionResult, PreparedTurn, StopOptions, StoppedEvent, TurnInput } from '../types/interaction';
export interface SteerTurnOptions {
    /**
     * One-shot drivers cannot safely restart an already submitted turn; steering returns unsupported.
     * This compatibility option cannot enable replay.
     */
    allowRestart?: boolean;
}
export interface TurnRunRequest {
    preparedTurn: PreparedTurn;
    input: TurnInput;
    /** Compatibility callback retained for callers; one-shot steering does not restart submitted work. */
    reprepare?: (userInput: string) => PreparedTurn;
    /** Optional label for `ProgressEvent.member`; defaults to `build.id` or `build.provider`. */
    memberName?: string;
}
/** Redacts raw environment values in `result.commandSpec` (`env` and any MCP server environment values in `args`). */
export declare function sanitizeExecutionResult(result: ExecutionResult, build?: CallingBuild): ExecutionResult;
/**
 * Unified turn execution engine shared by the SDK session path (`router.openSession` + `session.send`) and the room
 * path (`RoomManager` -> `createRoomAgentTurn` -> `router.openSession` + `session.send`).
 *
 * Guarantees identical semantics across both paths:
 * - Stop contract cancellation and tree cleanup before settlement
 * - Live progress extraction (`{ seq, member, kind, text, at }`) with secret redaction
 * - Mid-turn steering is injected only when the driver supports it; other drivers report unsupported
 * - Outcome classification and `commandSpec.env` redaction
 */
export declare class TurnRunner {
    private readonly driver;
    private readonly onTurnStopped?;
    private readonly running;
    private progressSeq;
    constructor(driver: ProviderSessionDriver, onTurnStopped?: ((event: StoppedEvent) => void) | undefined);
    get build(): CallingBuild;
    get supportsMidRunInput(): boolean;
    isRunning(): boolean;
    run(request: TurnRunRequest): Promise<ExecutionResult>;
    private requestCancel;
    private reportStopped;
    steer(text: string, options?: SteerTurnOptions): Promise<SteerResult>;
    cancel(options?: StopOptions): Promise<{
        cancelled: boolean;
        stopped: StoppedEvent[];
    }>;
}
export declare function runTurn(driver: ProviderSessionDriver, request: TurnRunRequest, onTurnStopped?: (event: StoppedEvent) => void): Promise<ExecutionResult>;
//# sourceMappingURL=turn-runner.d.ts.map