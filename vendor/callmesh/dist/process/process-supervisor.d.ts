import { StopCall } from './stop-contract';
import type { StoppedEvent } from '../types/interaction';
export * from './child-env';
export * from './stop-contract';
export interface SpawnCommandSpec {
    executable: string;
    args: string[];
    cwd?: string;
    /** Keys explicitly given to this call (the build's or member's `env`). They always reach the child. */
    env?: Record<string, string>;
    /**
     * Names of parent-environment variables the driver declares this CLI needs for its own sign-in and configuration
     * (e.g. CLAUDE_CONFIG_DIR). Beside these, the child inherits only the OS basics in `CHILD_ENV_ALLOWLIST`.
     */
    inheritEnv?: readonly string[];
    /** Grace period of the stop contract for this process, in milliseconds (default 3000) */
    stopGraceMs?: number;
    /** Called exactly once when this process was stopped (abort signal or timeout), after it has exited */
    onStopped?: (event: StoppedEvent) => void;
    stdinText?: string;
    maxOutputBytes?: number;
    maxLineBytes?: number;
    /** Runs once after the process has ended (or failed to start): removes temp files the command needed */
    cleanup?: () => void;
    timeoutMs?: number;
    signal?: AbortSignal;
    onSpawn?: (pid: number, stillOwned?: () => boolean) => void;
    onInputSubmitted?: () => void;
    onStdout?: (chunk: string) => void;
    onStderr?: (chunk: string) => void;
    onLine?: (line: string) => void;
}
export interface SupervisedProcessResult {
    stdout: string;
    stderr: string;
    exitCode: number | null;
    durationMs: number;
    killedCleanly: boolean;
    pid?: number;
}
export declare function resolveSpawnInvocation(executable: string, args: string[], platform?: NodeJS.Platform): {
    command: string;
    finalArgs: string[];
    useShell: boolean;
};
/**
 * Kills a process and all of its descendant subprocesses at once (step (c) of the stop contract, no grace period).
 * To stop a running provider process, use the stop contract instead (`ChildStopper`, `PersistentStdioProcess.stop`).
 */
export declare function killProcessTree(pid: number | undefined): Promise<boolean>;
/**
 * A `runSupervisedSingleProcess` for one provider: every process it starts inherits that provider's declared
 * sign-in/config variables (`CHILD_ENV_ALLOWLIST.providers[provider]`) and no other provider's.
 */
export declare function providerProcessRunner(provider: string): (spec: SpawnCommandSpec) => Promise<SupervisedProcessResult>;
/**
 * Runs a command to completion, streaming stdout/stderr lines, and guarantees
 * 100% headless execution (`windowsHide: true`, no console window popups) and
 * deterministic process tree termination in all exit/timeout/abort paths.
 */
export declare function runSupervisedSingleProcess(spec: SpawnCommandSpec): Promise<SupervisedProcessResult>;
/**
 * Persistent Live Stdio Process Pipe for Conversational sessions that stay open
 * across turns (strictly headless with windowsHide: true).
 */
export declare class PersistentStdioProcess {
    private readonly executable;
    private readonly args;
    private readonly cwd;
    private readonly env?;
    private readonly options;
    private child?;
    private lineListeners;
    private stderrListeners;
    private closed;
    private lineBuffer;
    private exited;
    private exitWaiters;
    private exitListeners;
    private stopper?;
    private stopping?;
    private outputFailure?;
    /**
     * @param env keys explicitly given to this session (the build's or member's `env`); they always reach the child
     * @param options.inheritEnv parent variables the driver declares this CLI needs (see `CHILD_ENV_ALLOWLIST`)
     * @param options.stopGraceMs grace period of the stop contract for this process (default 3000)
     */
    constructor(executable: string, args: string[], cwd: string, env?: Record<string, string> | undefined, options?: {
        inheritEnv?: readonly string[];
        stopGraceMs?: number;
        maxLineBytes?: number;
        maxChunkBytes?: number;
    });
    start(): void;
    /** Resolves once the process has exited (at once when it never started or is already gone). Bounded by `maxWaitMs`. */
    waitForExit(maxWaitMs?: number): Promise<void>;
    /** Calls `listener` once when the process is gone (at once when it already is). Returns a way to stop listening. */
    onExit(listener: () => void): () => void;
    isAlive(): boolean;
    getOutputFailure(): Error | undefined;
    getPid(): number | undefined;
    writeLine(line: string): void;
    onLine(listener: (line: string) => void): () => void;
    onStderr(listener: (chunk: string) => void): () => void;
    /**
     * Stops the process by the stop contract: stdin is closed (the live pipe's polite stop; plus SIGTERM to the group
     * on macOS/Linux), it gets the grace period, then its whole tree is killed. Resolves after the process has exited
     * with the one `stopped` event; a second call returns the same promise and reports nothing more.
     */
    stop(call?: StopCall): Promise<StoppedEvent>;
    /** Kills the process tree immediately (`graceMs: 0`) and resolves once it has exited. */
    kill(): Promise<void>;
}
//# sourceMappingURL=process-supervisor.d.ts.map