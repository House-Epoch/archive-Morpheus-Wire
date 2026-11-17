import { ProgressEvent } from './room-progress';
export interface WatchMember {
    name: string;
    provider?: string;
}
/**
 * The watch state machine. It takes hub lines and clock ticks and returns the lines to print, so it can be tested
 * without files or timers.
 */
export declare class RoomWatcher {
    private readonly opts;
    private readonly deadAfterMs;
    private readonly lastAt;
    private readonly dead;
    private readonly active;
    /** member_died events already printed (they arrive both from this watch's own monitor and from the hub) */
    private readonly diedSeqs;
    constructor(opts: {
        roomId: string;
        members: WatchMember[];
        deadAfterMs?: number;
        json?: boolean;
    });
    /** Marks a member as running since `at` (from progress.json when watch starts). */
    running(member: string, at: number): void;
    isRunning(member: string): boolean;
    private render;
    /** A progress event, from the hub or from a job log. */
    event(ev: ProgressEvent, now: number, note?: string): string[];
    /** One line of the hub log. */
    hubLine(line: string, now: number): string[];
    /** A message posted to the room: a member's reply ends its turn; a stop or failure notice ends the named member's. */
    roomMessage(sender: string, text: string, seq: number | undefined, timestamp: string | undefined, now: number): string[];
    /** Clock tick: reports each running member silent for longer than the dead limit, once. */
    tick(now: number): string[];
}
/** Reads what has been appended to a file since the last call, in whole lines. */
export declare class FileTail {
    private readonly file;
    private offset;
    private rest;
    constructor(file: string, opts?: {
        fromStart?: boolean;
        fromOffset?: number;
    });
    read(): string[];
}
interface RoomMsg {
    seq: number;
    from: string;
    text: string;
    kind: string;
    mentions: string[];
}
/**
 * Who is running in a turn started by the older engine, which ran mentioned members one at a time in mention order:
 * the first member mentioned by the job's post (or by a reply after it) that has not answered yet.
 */
export declare function legacyRunningMember(messages: RoomMsg[], payload: {
    from?: string;
    text?: string;
}, agents: string[]): string | undefined;
/** Turns lines from an older engine's job log into progress events for the member that is running. */
export declare class JobLogProgress {
    private readonly now;
    private readonly extractors;
    private seq;
    lastEventMs: number;
    constructor(now?: () => number);
    line(line: string, member: string | undefined, provider: string | undefined): ProgressEvent[];
    heartbeat(member: string, quietMs: number): ProgressEvent;
    private make;
}
export interface RunWatchOptions {
    roomId: string;
    roomDir: string;
    hubLog: string;
    members: WatchMember[];
    print: (line: string) => void;
    json?: boolean;
    /** Stop after this long (default: run until interrupted) */
    forMs?: number;
    deadAfterMs?: number;
    /** Show the last n progress events already in the hub log before going live */
    history?: number;
    pollMs?: number;
    heartbeatMs?: number;
    /** Where background jobs live (default: next to the rooms folder) */
    jobsDir?: string;
    /** Publishes a progress event on the room's hub channel (member_died, found by this watch's liveness monitor) */
    publish?: (ev: ProgressEvent) => void;
    /** Turn the liveness monitor off (tests that drive the watch by hand) */
    liveness?: boolean;
}
export declare function runRoomWatch(o: RunWatchOptions): Promise<void>;
export {};
//# sourceMappingURL=room-watch.d.ts.map