import { ChildProcess } from 'child_process';
import type { StopOptions, StoppedEvent } from '../types/interaction';
export type { StopOptions, StoppedEvent } from '../types/interaction';
/**
 * THE STOP CONTRACT. Every process this engine starts for a provider is stopped the same way, whichever driver
 * started it and whoever asked (cancel, abort signal, timeout, session close):
 *
 *   (a) stop request   the polite stop: stdin is closed when it is still open (the live pipe's own "you are done"),
 *                      and on macOS/Linux the process group gets SIGTERM.
 *   (b) grace period   the process gets `graceMs` (default 3 s) to end by itself.
 *   (c) hard kill      if it is still there, its whole process TREE is killed: on Windows, descendant process ids are
 *                      captured first via Win32 Toolhelp32 snapshot, then the root and every captured descendant id
 *                      are terminated; elsewhere, SIGKILL goes to the detached process group (`-pid`).
 *   (d) one event      exactly ONE `stopped` event is reported per process, saying why and whether it ended
 *                      'graceful' or was 'killed'. `stop()` resolves only after the process has exited; calling it
 *                      again returns the same promise and reports nothing more.
 *
 * Windows has no SIGTERM for a console process. So when stdin is not open there (a one-shot call, whose stdin was
 * closed right after the prompt), there is no polite stop to deliver; the grace period is then skipped and the
 * tree is killed at once (`graceMs: 0` in the event).
 *
 * After a graceful end, anything the process left behind is swept too (its process group on macOS/Linux; the
 * descendants it had when the stop began on Windows), so "stopped" always means the whole tree is gone.
 */
export declare const DEFAULT_STOP_GRACE_MS = 3000;
/** The default grace period: CALLMESH_STOP_GRACE_MS when it is a number of milliseconds, else 3000. */
export declare function defaultStopGraceMs(): number;
/** The abort reason of a stop asked through the stop contract: carries why, and optionally its own grace period. */
export declare class StopRequested extends Error {
    readonly stopReason: string;
    readonly graceMs?: number;
    constructor(options?: StopOptions);
}
/** What travels with a turn's abort signal: the turn's grace period and where its `stopped` event is reported. */
export interface StopContext {
    graceMs?: number;
    onStopped?: (event: StoppedEvent) => void;
}
/**
 * Ties a stop context to an abort signal. Whatever process is started with that signal reports its `stopped` event
 * to the context, without the driver in between having to pass anything along.
 */
export declare function bindStopContext(signal: AbortSignal, context: StopContext): void;
export type StopCall = StopOptions & {
    onStopped?: (event: StoppedEvent) => void;
};
/**
 * The stop to perform for a signal: its reason (from a `StopRequested` abort reason, else 'aborted'), its grace
 * period and where to report. `reason` overrides the reason, e.g. 'timeout' for a stop the signal did not ask for.
 */
export declare function stopCallFor(signal: AbortSignal | undefined, reason?: string, fallbackGraceMs?: number): StopCall;
/**
 * The one event for a turn out of what its process(es) reported. One process per turn is the rule; should a driver
 * have stopped several, a kill outranks a graceful end.
 */
export declare function strongestStopped(events: StoppedEvent[]): StoppedEvent | undefined;
export interface WindowsProcessRow {
    pid: number;
    parent: number;
    /** Win32 FILETIME 100ns tick count for requested root/descendant pids ('0' when unread). */
    created: string;
}
/** Pre-warms the unref'd Windows Toolhelp32 helper in the background when a supervised child is created. */
export declare function warmWindowsProcessTable(): void;
/**
 * Windows: reads the live process parent table (and creation times for `roots` and their descendants) via Win32
 * `CreateToolhelp32Snapshot`. Shared by `stop-contract.ts` and `rooms/holder-tree.ts`.
 */
export declare function listWindowsProcessTable(roots?: number[]): Promise<WindowsProcessRow[] | undefined>;
/**
 * Step (c) on its own: kills a process and everything under it, now. On Windows, captures the descendant process ids
 * first, then ends the root and every captured id, so no grandchild survives.
 */
export declare function hardKillTree(pid: number | undefined, _opts?: {
    wait?: boolean;
}): Promise<void>;
/** After a process has ended by itself: removes what it left running in its process group (macOS/Linux). */
export declare function sweepProcessGroup(pid: number | undefined): void;
/**
 * Stops one child process by the stop contract. One stopper per process; `stop()` may be called any number of
 * times and by anyone: the first call runs the contract, every call gets the same promise and the same event.
 */
export declare class ChildStopper {
    private readonly child;
    private readonly defaults;
    private stopping?;
    constructor(child: ChildProcess, defaults?: {
        graceMs?: number;
    });
    /** Whether a stop has been asked for (it may still be in its grace period). */
    get requested(): boolean;
    stop(call?: StopCall): Promise<StoppedEvent>;
    private run;
}
//# sourceMappingURL=stop-contract.d.ts.map