import { CallingBuild, ExecutionResult, PreparedTurn, ProviderId, StopOptions, StoppedEvent, TurnInput } from '../types/interaction';
import { ProviderSessionDriver, SteerResult } from '../providers/provider-contract';
import { SteerTurnOptions, TurnRunner, TurnRunRequest } from './turn-runner';
/**
 * Wraps a provider session driver with a unified `TurnRunner` so every caller (SDK, operator, rooms, jobs) shares
 * one turn execution path: stop-contract cancellation, progress events, mid-turn steering (`'injected'` on live pipes,
 * `'restarted'` on one-shot processes), outcome classification, and `commandSpec.env` redaction.
 */
export declare class TrackedSessionDriver implements ProviderSessionDriver {
    private readonly inner;
    readonly runner: TurnRunner;
    constructor(inner: ProviderSessionDriver, 
    /** Told about every stopped turn of this session, once per turn */
    onTurnStopped?: (event: StoppedEvent) => void);
    get sessionId(): string;
    get provider(): ProviderId;
    get build(): CallingBuild;
    get supportsMidRunInput(): boolean;
    get midRunInputReason(): string | undefined;
    prepareAdmission(preparedTurn: PreparedTurn): Promise<void>;
    getProviderSessionId(): string | undefined;
    getTurnCount(): number;
    hydrateState(providerSessionId: string, turnCount: number): void;
    canHydrateState(): boolean;
    isClosed(): boolean;
    close(): Promise<void>;
    isTurnRunning(): boolean;
    runManagedTurn(request: TurnRunRequest): Promise<ExecutionResult>;
    sendTurn(preparedTurn: PreparedTurn, input: TurnInput): Promise<ExecutionResult>;
    writeMidRunInput(text: string): void | Promise<void>;
    steer(text: string, options?: SteerTurnOptions): Promise<SteerResult>;
    cancelTurn(options?: StopOptions): Promise<{
        cancelled: boolean;
        stopped: StoppedEvent[];
    }>;
}
//# sourceMappingURL=tracked-session-driver.d.ts.map