import { ParsedProviderEvent } from '../types/interaction';
/**
 * Live progress for a running room member's turn.
 *
 * A member's turn can take many minutes, and the room transcript only shows its reply at the end. While the turn
 * runs, the engine turns the member's own stream (the same parsed provider events the drivers already produce and the
 * job log already records) into short progress events and publishes them on the room's hub channel.
 */
export type ProgressKind = 'doing' | 'found' | 'waiting' | 'heartbeat' | 'supervisor' | 'member_died';
export interface ProgressEvent {
    /** Increases by one for every progress event in the room */
    seq: number;
    member: string;
    kind: ProgressKind;
    /** One line, at most 200 characters */
    text: string;
    /** ISO time */
    at: string;
}
export declare const PROGRESS_TEXT_MAX = 200;
export declare const HEARTBEAT_MS = 30000;
export declare const DEAD_AFTER_MS: number;
/** One line, whitespace collapsed, at most `max` characters. */
export declare function oneLine(text: unknown, max?: number): string;
/**
 * Hides secrets in a progress line before it leaves the process (hub, progress.json, the supervisor's model call):
 * the member's own environment values, key-shaped tokens, NAME_KEY=value assignments and bearer headers.
 */
export declare function redactSecrets(text: string, known?: string[]): string;
/** Describes a tool call from the raw event the driver already parsed, whatever shape that provider uses. */
export declare function describeToolUse(ev: ParsedProviderEvent): string;
/**
 * Turns one member's parsed provider events into progress events. Holds a little state: codex reports a command
 * when it starts and again when it completes, and streamed text arrives in fragments that are joined into one line.
 */
export declare class ProgressExtractor {
    private readonly startedItems;
    private textBuf;
    /** Returns zero or more {kind, text} for one event. Streamed text is held until flushText(). */
    push(ev: ParsedProviderEvent): Array<{
        kind: ProgressKind;
        text: string;
    }>;
    /**
     * Emits held streamed text as one 'found' line. A mid-stream flush (keepTail) stops at the last whitespace and
     * holds back the final word, so a key arriving in fragments is never split across two lines and so escapes redaction.
     */
    flushText(keepTail?: boolean): Array<{
        kind: ProgressKind;
        text: string;
    }>;
}
export interface MemberProgressState {
    running: boolean;
    startedAt?: string;
    endedAt?: string;
    last?: ProgressEvent;
    /** Last non-heartbeat event: what the member was really doing */
    lastWork?: ProgressEvent;
    /** Last line the member itself produced that says what it does or found (a tool call or something it said) */
    lastNote?: ProgressEvent;
    /** Last event of any kind the member itself produced, a provider prompt included (never an engine heartbeat) */
    lastOwn?: ProgressEvent;
    /** The job that runs this turn, when it runs as one */
    jobId?: string;
    /** The process running this turn, and when it started (ms since epoch), so a reused pid is not taken for it */
    pid?: number;
    pidStartMs?: number;
    /** The machine that process runs on: only a watcher on the same machine can check it */
    host?: string;
    /** Set when the turn's process went away without ending the turn */
    died?: {
        at: string;
        reason: string;
    };
}
export interface RoomProgressState {
    seq: number;
    members: Record<string, MemberProgressState>;
    /** Jobs whose turns publish progress themselves (watch does not need to read their logs) */
    jobs?: string[];
}
export declare function readProgressState(roomDir: string): RoomProgressState;
/**
 * Publishes a room's progress events: numbers them, keeps progress.json current and hands each event to `publish`
 * (the hub). One per room per process; members running in parallel share it.
 */
export declare class RoomProgress {
    private readonly roomDir;
    private readonly publish;
    private readonly now;
    private state;
    constructor(roomDir: string, publish: (ev: ProgressEvent) => void, now?: () => number);
    private save;
    /** Re-reads the counter from disk so two processes posting to one room keep numbering upward. */
    private sync;
    emit(member: string, kind: ProgressKind, text: string, secrets?: string[]): ProgressEvent;
    begin(member: string, jobId?: string, proc?: {
        pid: number;
        startMs: number;
    }): void;
    end(member: string): void;
    /**
     * The process running `member`'s turn is gone. Emits one `member_died` event and marks the member stopped, but only
     * if progress.json still shows that same process (pid and start time) running the member: a turn that ended in
     * order, or a newer turn, is left alone. When several watchers see the death at once, one of them reports it.
     */
    died(member: string, proc: {
        pid: number;
        startMs?: number;
    }, reason: string): ProgressEvent | undefined;
    get snapshot(): RoomProgressState;
}
/**
 * One member's running turn: feeds its provider events through the extractor, and sends a heartbeat after every
 * 30 seconds without an event so a quiet member is still seen to be alive.
 */
export declare class MemberTurnProgress {
    private readonly room;
    readonly member: string;
    private readonly opts;
    private readonly extractor;
    private lastEventMs;
    private timer?;
    private textTimer?;
    private ended;
    private readonly startedMs;
    /** Every event this turn produced (the supervisor reads the recent ones) */
    readonly events: ProgressEvent[];
    constructor(room: RoomProgress, member: string, opts?: {
        heartbeatMs?: number;
        now?: () => number;
        onEvent?: (ev: ProgressEvent) => void;
        jobId?: string;
        /** Values never to show (the member's environment values) */
        secrets?: string[];
    });
    private now;
    /** Checks for silence; exposed for tests that drive time by hand. */
    tick(): void;
    private record;
    /** A provider event from the member's stream. */
    providerEvent(ev: ParsedProviderEvent): void;
    waiting(text: string): void;
    supervisor(text: string): void;
    end(): void;
}
/** When this process started, in ms since the epoch (the OS start time, to within the start-up of Node). */
export declare function selfStartMs(): number;
/** The line `room watch` prints for one event. */
export declare function formatProgressLine(ev: ProgressEvent): string;
//# sourceMappingURL=room-progress.d.ts.map