/** Trusted executor wrapper for a failure proved to precede provider submission. */
export declare class PreSubmissionJobError extends Error {
    readonly cause: unknown;
    constructor(cause: unknown);
}
/** Every state a job can be in; the last four are terminal. */
export declare const JOB_STATES: readonly ["queued", "running", "done", "failed", "cancelled", "interrupted"];
export type JobState = (typeof JOB_STATES)[number];
export interface JobRecord {
    id: string;
    kind: string;
    label?: string;
    payload: unknown;
    state: JobState;
    createdAt: string;
    startedAt?: string;
    finishedAt?: string;
    heartbeatAt?: string;
    lastOutputAt?: string;
    workerPid?: number;
    workerIdentity?: string;
    outputBytes: number;
    /** Last ~2000 characters of the stored progress lines (redacted; never the raw stream) */
    outputTail: string;
    /**
     * Progress kept on disk: one redacted line per line of output, newest last, at most 200 lines of
     * 200 characters. The raw output itself is never written to disk.
     */
    progressLines?: string[];
    result?: unknown;
    error?: {
        code: string;
        message: string;
        details?: Record<string, unknown>;
    };
    /**
     * Set when the job was stopped (timeout or cancel). true = the executor was seen to settle before
     * this terminal state was written; false = it had not settled when the stop grace period ran out,
     * so it may still be running.
     */
    stopObserved?: boolean;
    /** Durable conservative delivery marker, written before invoking the executor. */
    delivery?: 'may_have_been_sent' | 'terminal_committed';
    idleTimeoutMs: number;
    maxDurationMs: number;
    /** The caller's idempotency key: a second start with the same key returns this job instead of starting another */
    idempotencyKey?: string;
    /** Digest of the payload the key was first used with (a different payload under the same key is refused) */
    idempotencyDigest?: string;
}
export type JobExecutor = (payload: any, ctx: {
    jobId: string;
    signal: AbortSignal;
    onOutput: (chunk: string) => void;
}) => Promise<unknown>;
export interface JobManagerOptions {
    stateDir?: string;
    spawnWorker?: (jobId: string) => void;
    heartbeatMs?: number;
    staleAfterMs?: number;
    /**
     * How long runWorker waits, after aborting the executor's signal on a timeout or cancel, for the
     * executor to settle before it writes the terminal state. Default: max(2000, heartbeatMs).
     */
    stopGraceMs?: number;
}
/** Keep the standard room/job kernel shared, while isolating explicitly named job directories. */
export declare function jobAdmissionDir(stateDir: string): string;
export declare function isTerminalState(state: JobState): boolean;
export declare class JobManager {
    readonly stateDir: string;
    private readonly spawnWorker;
    private readonly heartbeatMs;
    private readonly staleAfterMs;
    private readonly stopGraceMs;
    private readonly executors;
    private readonly validators;
    private readonly liveOutput;
    constructor(opts?: JobManagerOptions);
    /**
     * `validate`, when given, checks a payload at start (before anything is stored or launched) and throws to refuse it:
     * the library door of a job is held to the same checks as the command, HTTP and MCP.
     */
    registerKind(kind: string, executor: JobExecutor, validate?: (payload: any) => void): void;
    kinds(): string[];
    start(input: {
        kind: string;
        payload: unknown;
        label?: string;
        idleTimeoutMs?: number;
        maxDurationMs?: number;
        /** A second start with the same key (and the same kind and payload) returns the first job's record; the same key
         *  with a different kind or payload is refused with the code idempotency_conflict. */
        idempotencyKey?: string;
        onRecord?: (jobId: string) => void;
    }): JobRecord;
    /**
     * Claims an idempotency key for a new job. Returns undefined when the key is now this job's; returns the first
     * job's record when the key was already used for the same kind and payload; throws idempotency_conflict when it
     * was used for something else. The index is on disk, so the key holds across processes and restarts.
     */
    private claimIdempotencyKey;
    get(id: string): JobRecord | undefined;
    list(opts?: {
        state?: JobState;
        limit?: number;
    }): JobRecord[];
    wait(id: string, timeoutMs?: number): Promise<{
        job: JobRecord;
        finished: boolean;
    }>;
    requestOwnedTreeStop(id: string): Promise<{
        treeExit: 'observed_descendants_exit' | 'unknown';
        pid?: number;
    }>;
    cancel(id: string): Promise<JobRecord>;
    /**
     * A job's log. While the job runs in this process: the last 64 KB of its raw output, from memory.
     * Otherwise what is stored: its redacted progress lines and, once it has finished, its result.
     */
    log(id: string, tailBytes?: number): string;
    /** Turns finished lines of raw output into stored progress lines: whole line redacted, then cut short. */
    private takeProgress;
    runWorker(id: string): Promise<JobRecord>;
    private runClaimed;
    private finish;
    private reconcile;
    private recordPath;
    private cancelPath;
    private claimPath;
    /** Resolves true when `settled` resolves within `ms`, false when the wait runs out first. */
    private settledWithin;
    private createExclusive;
    /** 'missing' = no claim file; 'stale' = its holder is gone; 'live' = held by a running process. */
    private claimStatus;
    /**
     * Takes the exclusive right to run a job. Returns the claim token, or undefined when another
     * live worker already holds the job. A claim whose process is dead is stale and is taken over.
     */
    private claimJob;
    private releaseClaim;
    private readRecord;
    private writeRecord;
}
//# sourceMappingURL=job-manager.d.ts.map