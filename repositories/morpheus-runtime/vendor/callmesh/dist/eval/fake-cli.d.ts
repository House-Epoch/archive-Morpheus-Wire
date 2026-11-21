#!/usr/bin/env node
export interface FakeCliControls {
    reply?: string;
    echo?: boolean;
    delayMs?: number;
    crash?: number;
    hang?: boolean;
    oversizeBytes?: number;
    children?: number;
    controlDir?: string;
    pauseAt?: string;
    pidDir?: string;
    role?: string;
    promptFile?: string;
    writeFile?: string;
}
export declare const CHECKPOINTS: readonly ["start", "prompt-read", "before-reply", "before-write", "done"];
/** Turns controls into argv for the fake binary. */
export declare function fakeCliArgs(c: FakeCliControls): string[];
export declare function parseFakeCliArgs(argv: string[], envJson?: string): FakeCliControls;
//# sourceMappingURL=fake-cli.d.ts.map