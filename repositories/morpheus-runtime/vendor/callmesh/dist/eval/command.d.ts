type Flags = Record<string, string | string[] | boolean>;
export declare const EVAL_HELP = "Engine eval (keyless, no model, no network):\n  callmesh eval [--up-to-step <1-8>] [--only E8,E14] [--runs <n>] [--json]   Run the keyless cases; exit 1 on any failure\n  callmesh eval --live [--json]                                         Run E10, the live case (real agent CLIs, signed in)";
/** `callmesh eval`: prints one line per case (pass/fail and wall time) and returns the process exit code. */
export declare function runEvalCommand(flags: Flags, print?: (line: string) => void): Promise<number>;
export {};
//# sourceMappingURL=command.d.ts.map