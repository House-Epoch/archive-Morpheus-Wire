/**
 * A feature (background jobs, rooms, extensions, ...) describes itself once and is then reachable the same way from
 * every door of callmesh: the `callmesh` command, the local HTTP bridge, and the MCP tool server. The three doors
 * iterate over the registered surfaces; they contain no feature-specific code.
 */
export interface McpToolDefinition {
    name: string;
    description: string;
    inputSchema: Record<string, unknown>;
    /** A schema for the tool's structured result. A tool that declares one is answered with structuredContent beside the text. */
    outputSchema?: Record<string, unknown>;
}
export type CliFlags = Record<string, string | string[] | boolean>;
export interface HttpRequestContext {
    method: string;
    /** URL path without query string, e.g. '/jobs/job-123/wait' */
    pathname: string;
    query: URLSearchParams;
    /** Parses the JSON request body ({} when empty). */
    readJson: () => Promise<unknown>;
    /** The request body exactly as sent (a signed webhook is checked over these bytes) */
    readText?: () => Promise<string>;
    /** Request headers, lower-case names */
    headers?: Record<string, string | string[] | undefined>;
}
export interface HttpResult {
    status: number;
    body: unknown;
}
export interface CliContext {
    /** First word after `callmesh`, e.g. 'job' */
    command: string;
    /** Remaining bare words, e.g. ['start'] */
    positionals: string[];
    flags: CliFlags;
    /** True when the caller passed --json */
    json: boolean;
    /** Writes one result to stdout: pretty JSON when `json` is set or `value` is not a string, else the string. */
    print: (value: unknown) => void;
}
export interface FeatureSurface {
    /** Short feature name, e.g. 'jobs' */
    readonly name: string;
    /** MCP tools this feature exposes. Names start with `callmesh_`. */
    mcpTools(): McpToolDefinition[];
    /** Runs one of this feature's MCP tools. Called only for names returned by `mcpTools()`. */
    callMcpTool(name: string, args: Record<string, unknown>): Promise<unknown>;
    /** Handles an HTTP request, or resolves `undefined` when the path does not belong to this feature. */
    handleHttp(req: HttpRequestContext): Promise<HttpResult | undefined>;
    /** Top-level `callmesh <command>` words this feature owns, e.g. ['job']. */
    cliCommands(): string[];
    /** Runs one of this feature's CLI commands. Throw an Error with a usage message on bad input. */
    handleCli(ctx: CliContext): Promise<void>;
    /** Help lines for `callmesh` with no arguments. */
    cliHelp(): string;
}
/** Reads a string flag, or undefined. */
export declare function flagString(flags: CliFlags, key: string): string | undefined;
/** Reads a repeatable flag as a list. */
export declare function flagList(flags: CliFlags, key: string): string[];
/** Reads a numeric flag, or undefined. Throws on a non-number. */
export declare function flagNumber(flags: CliFlags, key: string): number | undefined;
//# sourceMappingURL=feature-surface.d.ts.map