import { ChildProcess } from 'child_process';
import { FakeCliControls } from './fake-cli';
import type { AgentTurnFn } from '../rooms/room-manager';
/** The compiled fake binary next to this file. */
export declare const FAKE_CLI_PATH: string;
/** A case failure with the reason the run prints. */
export declare class EvalFailure extends Error {
    constructor(message: string);
}
export declare function check(cond: unknown, reason: string): asserts cond;
/** An engine seam a case needs that the engine does not have yet: the case fails naming it. */
export declare class SeamMissing extends EvalFailure {
    constructor(seam: string, step: number);
}
export interface EvalContext {
    /** The repository root (holds src/ and package.json); E8 reads it */
    root: string;
    /** A fresh folder for this case, removed after it */
    dir: string;
    /** Where every fake process writes its pid file (the orphan check reads it) */
    pidDir: string;
    /** Makes a sub-folder of dir */
    mkdir(name: string): string;
    /** Starts the fake binary directly; the process is tracked and killed when the case ends */
    spawnFake(controls: FakeCliControls, opts?: {
        stdin?: string;
        cwd?: string;
        env?: NodeJS.ProcessEnv;
    }): ChildProcess;
    /** An AgentTurnFn that runs each member's turn in a real fake-binary process */
    fakeAgentTurn(controlsFor?: (member: string, prompt: string) => FakeCliControls): AgentTurnFn & {
        spawned: SpawnRecord[];
    };
    /** Registers a clean-up step run after the case (last registered runs first) */
    defer(fn: () => unknown | Promise<unknown>): void;
    /** Wall time since the case started, ms */
    elapsed(): number;
}
export interface SpawnRecord {
    member: string;
    pid: number;
    startMs: number;
    child: ChildProcess;
}
export declare function tmpDir(prefix: string): string;
export declare function rmrf(dir: string): void;
export declare const sleep: (ms: number) => Promise<void>;
/** Waits until fn() is truthy or timeoutMs passes; returns the last value. */
export declare function waitFor<T>(fn: () => T, timeoutMs: number, everyMs?: number): Promise<T>;
/** Pids written by fake processes under pidDir. */
export declare function trackedPids(pidDir: string): {
    pid: number;
    startMs: number;
    role: string;
}[];
/** Live fake processes left under pidDir. */
export declare function orphans(pidDir: string): number[];
export declare function createContext(root: string, runPidDir: string, caseId: string): EvalContext & {
    cleanup(): Promise<void>;
};
//# sourceMappingURL=harness.d.ts.map