import type { ProviderId } from '../types/interaction.js';
/**
 * Rolling pool of single-shot workers: as soon as one finishes, the next starts.
 * The pool manages capacity only. Which provider runs an item, and whether a failed item runs again,
 * is the host's policy:
 * - the provider comes from the host: `pickProvider(item, attempt, lastProvider)` when supplied, else
 *   `item.provider`, else the only entry of `providers`. The pool never chooses between providers
 *   and never moves an item to another provider by itself.
 * - `maxAttemptsPerItem` defaults to 1: a failed item is flagged, not retried, unless the host raises it
 *   (and, if it wants one more call at the end of the run, sets `retrySetAsideAtEnd`)
 * - global concurrency cap (default 10) + optional per-provider caps
 * - a provider failing `pauseAfterConsecutiveFailures` times in a row is paused for `pauseMs`
 *   (a provider that is not signed in is paused for the whole run); an item waits for a timed pause
 *   to lift, and fails without a call when its provider is paused for the whole run
 * - progress is written after every item so a restart resumes where it left off; each saved record
 *   carries a digest of the item input, and an item whose input changed (or whose record has no
 *   digest) runs again instead of returning the saved result
 * No answer checking: a worker result is accepted as-is when the call succeeds.
 */
export interface WorkItem {
    id: string;
    input: string;
    /** Provider that runs this item; required when the pool has several providers and no `pickProvider` */
    provider?: ProviderId;
}
/**
 * Host policy: the provider for this call. `attempt` starts at 1; `lastProvider` is the provider of the
 * item's previous attempt in this run, if any. Must return one of the pool's `providers`.
 */
export type ProviderPicker = (item: WorkItem, attempt: number, lastProvider: ProviderId | undefined) => ProviderId;
export interface WorkerCallResult {
    ok: boolean;
    text?: string;
    error?: string;
    needsAuth?: boolean;
}
export type WorkerExecutor = (item: WorkItem, provider: ProviderId, attempt: number) => Promise<WorkerCallResult>;
export interface WorkerPoolOptions {
    /** Providers the pool tracks capacity and pauses for; every item's provider must be one of these */
    providers: ProviderId[];
    executor: WorkerExecutor;
    /** Host policy for which provider runs each call; without it the item's own `provider` is used */
    pickProvider?: ProviderPicker;
    maxConcurrent?: number;
    perProviderMax?: Partial<Record<ProviderId, number>>;
    /** Calls allowed per item in one run; default 1 (no automatic retry) */
    maxAttemptsPerItem?: number;
    /** Give items that used up their attempts one more call after the rest of the run; default false */
    retrySetAsideAtEnd?: boolean;
    pauseAfterConsecutiveFailures?: number;
    pauseMs?: number;
    backoffMs?: (attempt: number) => number;
    progressFile?: string;
    onEvent?: (event: PoolEvent) => void;
}
export type PoolEvent = {
    type: 'start';
    id: string;
    provider: ProviderId;
    attempt: number;
    live: number;
} | {
    type: 'done';
    id: string;
    provider: ProviderId;
} | {
    type: 'retry';
    id: string;
    provider: ProviderId;
    attempt: number;
    error: string;
} | {
    type: 'set_aside';
    id: string;
} | {
    type: 'flagged';
    id: string;
    error: string;
} | {
    type: 'provider_paused';
    provider: ProviderId;
    untilMs: number;
};
export interface ItemRecord {
    status: 'pending' | 'done' | 'set_aside' | 'flagged';
    attempts: number;
    text?: string;
    provider?: ProviderId;
    lastError?: string;
    /** sha256 of the item input this record belongs to */
    inputDigest?: string;
}
export interface PoolResult {
    done: string[];
    flagged: string[];
    records: Record<string, ItemRecord>;
    peakLive: number;
}
export declare class WorkerPool {
    private readonly o;
    private readonly maxConcurrent;
    private readonly maxAttempts;
    private readonly pauseAfter;
    private readonly pauseMs;
    private readonly backoffMs;
    private records;
    private live;
    private peakLive;
    private liveByProvider;
    private consecutiveFails;
    private pausedUntil;
    constructor(o: WorkerPoolOptions);
    run(items: WorkItem[]): Promise<PoolResult>;
    private drain;
    private work;
    private available;
    /** The provider the host named for this call. Throws when there is none or it is not one of `providers`. */
    private chooseProvider;
    /** Waits for a free slot on this provider. False when the provider is paused for the whole run. */
    private waitForRoom;
    private acquire;
    private release;
    private noteFailure;
    private load;
    private save;
}
//# sourceMappingURL=worker-pool.d.ts.map