/**
 * Windows refuses a command-line argument over about 32,000 characters (CreateProcess limit), so a long prompt is
 * never handed to a tool as an argument there. Other systems allow far more.
 */
export declare const LONG_PROMPT_LIMIT_WIN32 = 24000;
export declare const LONG_PROMPT_LIMIT_OTHER = 120000;
/** Tests only: pass a number to force the limit, or undefined to go back to the platform default. */
export declare function setLongPromptLimit(limit: number | undefined): void;
/** The longest prompt, in characters, that may be passed as a command-line argument. */
export declare function longPromptLimit(): number;
export declare function isLongPrompt(text: string): boolean;
/** True when the tool is started through a Windows .cmd/.bat launcher, where cmd.exe cuts an argument at its first line break. */
export declare function isCmdLauncher(launcherPath: string | undefined): boolean;
/** True when this text must not travel as an argument through this launcher (it has a line break and cmd.exe would cut it). */
export declare function cutByLauncher(text: string, launcherPath: string | undefined): boolean;
export declare function promptTooLongError(provider: string, length: number): Error;
export interface StagedPrompt {
    /** The temp file holding the prompt */
    path: string;
    /** Deletes the file; safe to call more than once */
    cleanup: () => void;
}
/** Writes a prompt to a temp file (owner-only where the platform supports it). */
export declare function stagePromptFile(text: string): StagedPrompt;
/**
 * For a tool that takes its prompt only as a command-line argument and has no file or standard-input route.
 * A prompt within the limit is returned as it is. A longer one is written to a file inside the agent's own
 * working folder, and the argument becomes one short line telling the agent to read that file and act on it.
 * That needs an agent that can read files: for a tools-off agent the prompt is refused before anything is spawned.
 * The file stays in the working folder as the record of what the agent was told.
 */
export declare function argumentOrPointer(provider: string, text: string, opts: {
    cwd: string;
    canReadFiles: boolean;
    launcherPath?: string;
}): string;
/**
 * Decides how a prompt reaches a tool whose prompt is normally a command-line argument.
 * Short prompt: nothing to do (returns undefined). Long prompt and the tool can read a file: the file is written and
 * returned (the driver adds the tool's own file option and cleans up after the process ends). Long prompt and the
 * tool has no file or stdin route: throws before anything is spawned.
 */
export declare function stageLongPrompt(provider: string, text: string, toolCanReadFile: boolean, opts?: {
    launcherPath?: string;
}): StagedPrompt | undefined;
//# sourceMappingURL=long-prompt.d.ts.map