import type { CliFlags } from './feature-surface';
import { SelectionRequest } from '../selection/resolve';
/** The only effort words of the contract. A program's own level names (xhigh, max, ultra, ...) are asked for with nativeEffort. */
export declare const EFFORT_WORDS: readonly string[];
/** The only weight words of the contract. */
export declare const WEIGHT_WORDS: readonly string[];
/** The selection words every door takes, as the schema properties of an MCP tool or an HTTP body. */
export declare function selectionProperties(): Record<string, {
    type: 'string';
    description: string;
}>;
/** The selection words in a command's usage line. */
export declare const SELECTION_USAGE: string;
/** Reads and checks the selection words an MCP tool or HTTP body carries. Nothing given gives an empty request. */
export declare function argSelection(args: Record<string, unknown> | undefined): SelectionRequest;
/** `--model`, `--weight`, `--family`, `--effort` and `--native-effort` from a parsed command line. */
export declare function flagSelection(flags: CliFlags): SelectionRequest;
export declare const ENV_KEY_PATTERN: RegExp;
/** Reads an `env` object from an MCP or HTTP body: string values only, keys checked. Empty means "none". */
export declare function parseEnvObject(value: unknown): Record<string, string> | undefined;
/** Reads repeated `--env KEY=VALUE` flags. The value may itself contain `=`. */
export declare function parseEnvPairs(pairs: string[]): Record<string, string> | undefined;
/** `--env` flags from a parsed command line. */
export declare function flagEnv(flags: CliFlags): Record<string, string> | undefined;
/** Reads a UTF-8 text file, dropping one leading byte-order mark. */
export declare function readTextFile(file: string): string;
/**
 * The text of an input that can be given inline (`--prompt "..."`) or from a file (`--prompt-file path`).
 * Giving both is an error. Returns undefined when neither is given.
 */
export declare function flagTextOrFile(flags: CliFlags, inlineKey: string, fileKey: string): string | undefined;
/**
 * Environment values an operator attached to a name, a member or a job are for the child process only. Every
 * answer a door gives (command output, HTTP body, MCP result) passes through this: wherever an `env` map of
 * strings appears, the keys are kept and each value is replaced with "[hidden]". Stored state keeps the values.
 */
export declare function hideEnvValues<T>(value: T): T;
/** The access flags in a command's usage line. */
export declare const ACCESS_USAGE = "[--toolless] [--not-isolated] [--sandbox read-only|workspace-write|danger-full-access] [--confinement os-sandbox|folder-only|none] [--auto-grant true|false] [--mcp-servers <json> | --mcp-servers-file <path>]";
/** The flag names `flagAccess` reads. A command that takes access controls lists these among its own. */
export declare const ACCESS_FLAGS: string[];
/**
 * The access controls from a parsed command line, in the shape every door's input has (see src/process/access.ts, which
 * checks them). `--auto-grant` takes the words true or false and nothing else; `--mcp-servers` takes the JSON object.
 */
export declare function flagAccess(flags: CliFlags): Record<string, unknown>;
/**
 * Refuses a command flag the command does not define, with invalid_input naming it. `allowed` is the command's own flags;
 * `--json` is always allowed.
 */
export declare function refuseUnknownFlags(flags: CliFlags, allowed: readonly string[], command: string): void;
//# sourceMappingURL=inputs.d.ts.map