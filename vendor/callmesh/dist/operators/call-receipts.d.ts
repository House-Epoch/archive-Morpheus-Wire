import { ExecutionResult } from '../types/interaction';
/**
 * Receipts for single calls made with an idempotency key.
 *
 * The first call under a key runs and leaves a small receipt on disk: <state dir>/calls/<sha256 of the key>.json.
 * A repeat with the same key returns that receipt's result instead of running the tool again. The receipt holds the
 * final text and status only: no raw output streams, no parsed events, no command line, no environment.
 * The same key with a different request is refused (idempotency_conflict).
 */
/** What a receipt keeps of a call's result. */
export interface StoredCallResult {
    /** What the caller was answered with beyond the text, so a retry gets the same receipt back (R10) */
    mediaFiles?: ExecutionResult['mediaFiles'];
    grantedDirs?: ExecutionResult['grantedDirs'];
    /** The command without its arguments: arguments can carry the prompt or a secret, and are never stored */
    commandSpec?: {
        executable: string;
        cwd: string;
        env?: Record<string, string>;
    };
    provider: ExecutionResult['provider'];
    buildId: string;
    model?: string;
    mode: ExecutionResult['mode'];
    text: string;
    status?: ExecutionResult['status'];
    error?: ExecutionResult['error'];
    exitCode: number | null;
    durationMs: number;
    processKilled: boolean;
}
export interface CallReceipt {
    v: 1;
    /** sha256 of the key (the key itself is not stored) */
    keyHash: string;
    /** Digest of the request the key was first used with */
    digest: string;
    at: string;
    result: StoredCallResult;
}
/** A call's result; `deduplicated` is true when it came from a receipt and nothing ran. */
export type CallResult = ExecutionResult & {
    deduplicated?: boolean;
    idempotencyKey?: string;
};
/** Reads the key under either of its names. */
export declare function readIdempotencyKey(...values: unknown[]): string | undefined;
export declare class CallReceiptStore {
    private readonly dir;
    /** Calls running right now in this process, by key hash: a repeat waits for the first instead of running beside it */
    private readonly running;
    constructor(dir?: string);
    private file;
    read(key: string): CallReceipt | undefined;
    private write;
    private fromReceipt;
    /**
     * Runs `call` once per key. `request` is what identifies the call (provider, prompt, ...): a repeat must carry the
     * same request. A call that was never started (the tool is not signed in) and a call that threw leave no receipt,
     * so they can be tried again under the same key.
     */
    run(key: string, request: unknown, call: () => Promise<ExecutionResult>): Promise<CallResult>;
}
//# sourceMappingURL=call-receipts.d.ts.map