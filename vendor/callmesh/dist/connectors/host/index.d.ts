import { type WindowsJobObservation } from '../../process/windows-job';
export interface HostCommand {
    executable: string;
    args: string[];
    cwd?: string;
    env?: NodeJS.ProcessEnv;
    helperPath?: string;
}
export interface HostOptions {
    command: HostCommand;
    /** Restarts after the first launch, not including that first launch. */
    maxRestarts: number;
    backoffMs: number;
    reconcileTimeoutMs?: number;
    /** Reconcile durable jobs before every controller launch. Throw to block launch. */
    beforeStart: (attempt: number) => Promise<void>;
    onEvidence?: (event: HostEvidence) => void;
}
export type HostEvidence = {
    type: 'starting';
    attempt: number;
} | {
    type: 'started';
    attempt: number;
    pid: number;
    executionId: string;
} | {
    type: 'cleanup';
    attempt: number;
    observation: WindowsJobObservation;
} | {
    type: 'restart_scheduled';
    attempt: number;
    delayMs: number;
} | {
    type: 'stopped';
    reason: HostStopReason;
};
export type HostStopReason = 'shutdown' | 'restart_budget_exhausted' | 'cleanup_unknown' | 'launch_unknown' | 'unsupported' | 'reconciliation_failed';
export interface HostResult {
    reason: HostStopReason;
    attempts: number;
    cleanup: 'empty' | 'unknown' | 'not_started';
}
/** Supervises only an explicit controller command; no job inputs or prompts are replayed. */
export declare class ConnectorHost {
    private readonly options;
    private stopping;
    private running?;
    private active?;
    private wakeDelay?;
    constructor(options: HostOptions);
    private emit;
    start(): Promise<HostResult>;
    stop(): Promise<HostResult>;
    private run;
}
//# sourceMappingURL=index.d.ts.map