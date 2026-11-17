import { ProgressEvent } from './room-progress';
/**
 * Member liveness: notices within a quarter second when the process running a member's turn is gone.
 *
 * progress.json records, for every running member, the pid of the process running its turn and when that process
 * started. A pid alone is not enough: once a process exits, the system can hand its pid to an unrelated process, and
 * a plain "is this pid alive" check would then report the dead member as alive. So a pid counts as the member only
 * while the process holding it started when the recorded one did.
 *
 * The cheap check (does the pid exist) runs every 50 ms. The start-time check costs more on some systems (a
 * PowerShell call on Windows), so it runs when a pid is first watched and then every 10 s. A death is reported as a
 * `member_died` progress event on the room's hub channel and in progress.json.
 */
export declare const LIVENESS_POLL_MS = 50;
export declare const LIVENESS_VERIFY_MS = 10000;
/** Start times are compared to within this much: Node's own start-up and clock rounding stay well inside it */
export declare const START_TOLERANCE_MS = 3000;
/** Whether a process with this pid exists (EPERM means it exists but belongs to someone else). */
export declare function pidExists(pid: number): boolean;
/** When the process with this pid started, in ms since the epoch; undefined when it is gone or cannot be read. */
export declare function processStartMs(pid: number): Promise<number | undefined>;
export interface LivenessTarget {
    member: string;
    pid: number;
    /** When the member's process started; when missing, the first start time read becomes the reference */
    startMs?: number;
}
/**
 * Watches member processes and calls `onDied` once per target whose process exits, or whose pid now belongs to a
 * process that started at another time. Clock, pid check and start-time reader can be swapped for tests.
 */
export declare class LivenessMonitor {
    private readonly onDied;
    private readonly watched;
    private timer?;
    private readonly pollMs;
    private readonly verifyMs;
    private readonly toleranceMs;
    private readonly exists;
    private readonly startTime;
    private readonly now;
    constructor(onDied: (t: LivenessTarget, reason: string) => void, opts?: {
        pollMs?: number;
        verifyMs?: number;
        toleranceMs?: number;
        now?: () => number;
        exists?: (pid: number) => boolean;
        startTime?: (pid: number) => Promise<number | undefined>;
    });
    private key;
    /** Makes the watched set exactly `targets` (members no longer running are dropped). */
    sync(targets: LivenessTarget[]): void;
    get size(): number;
    private died;
    private checkOne;
    /** One round of checks (the timer calls this; tests may call it by hand). */
    check(): void;
    start(): this;
    stop(): void;
}
/** The running members in progress.json whose process this machine can check. */
export declare function runningTargets(roomDir: string): LivenessTarget[];
/**
 * Watches one room's running members: re-reads progress.json every `refreshMs` for turns that started or ended,
 * and reports each death through RoomProgress (progress.json) and `publish` (the hub channel room:<roomId>).
 */
export declare function watchRoomLiveness(roomDir: string, publish: (ev: ProgressEvent) => void, opts?: {
    refreshMs?: number;
    onDied?: (ev: ProgressEvent) => void;
} & ConstructorParameters<typeof LivenessMonitor>[1]): {
    stop: () => void;
    monitor: LivenessMonitor;
    refresh: () => void;
};
/**
 * A one-off check for `room read --progress`: any running member whose process is gone (or whose pid was reused) is
 * reported dead now, so a reader never shows a turn as running after its process has gone.
 */
export declare function checkRoomLivenessOnce(roomDir: string, publish: (ev: ProgressEvent) => void, opts?: {
    exists?: (pid: number) => boolean;
    startTime?: (pid: number) => Promise<number | undefined>;
    toleranceMs?: number;
}): Promise<ProgressEvent[]>;
//# sourceMappingURL=member-liveness.d.ts.map