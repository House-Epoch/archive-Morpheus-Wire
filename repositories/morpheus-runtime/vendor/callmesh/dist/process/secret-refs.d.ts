/**
 * Secret references (R8).
 *
 * Persisted room files (`room.json`, `<secretsDir>/*.json`, and persisted session builds) never hold raw secret
 * values on disk. Instead each entry is persisted as `{ ref: "secret://..." }`:
 *   - `secret://env/<NAME>` resolves `<NAME>` from the caller's environment at child spawn;
 *   - `secret://mem/<id>` points to a value held only in this caller process's memory map.
 */
export declare const SECRET_REF_PREFIX = "secret://";
export interface SecretRefEntry {
    ref: string;
}
export declare function isSecretRef(value: unknown): value is string;
/**
 * Registers a value or existing `secret://...` URI and returns the `{ ref }` object safe to persist on disk.
 * Never embeds any part of the secret value in the ref identifier.
 */
export declare function storeSecretRef(valueOrRef: string): SecretRefEntry;
/**
 * Resolves a `secret://...` URI to its live string value in this process (or from `env` for `secret://env/<NAME>`).
 * Returns `undefined` when the ref is unknown to this process and not backed by `env`.
 */
export declare function resolveSecretRef(ref: string, env?: NodeJS.ProcessEnv): string | undefined;
/**
 * Resolves a stored secret entry (`{ ref: "secret://..." }` or a legacy string) back to its value when available in
 * this process or environment, falling back to the `secret://...` URI itself when unresolvable here.
 */
export declare function resolveSecretEntry(entry: unknown, env?: NodeJS.ProcessEnv): string;
/** Encodes a map of `KEY -> value` into `{ KEY: { ref: "secret://..." } }` for disk persistence. */
export declare function encodeEnvRefs(env: Record<string, string>): Record<string, SecretRefEntry>;
/** Decodes a persisted `{ KEY: { ref } }` map for the requested keys. */
export declare function decodeEnvRefs(stored: Record<string, unknown> | undefined, keys: readonly string[], env?: NodeJS.ProcessEnv): Record<string, string>;
/** A stdio MCP server specification as far as secrets go: only `env` can hold a value to protect. */
interface McpSpecLike {
    command: string;
    args?: string[];
    env?: Record<string, string>;
}
/**
 * MCP servers with each `env` map replaced by its key names (`envKeys`), for a file that must not hold a value. The
 * values go to the secret store beside it (`encodeMcpEnv`) and come back with `restoreMcpEnv`.
 */
export declare function maskMcpServers<T extends McpSpecLike>(servers: Record<string, T> | undefined): Record<string, Omit<T, 'env'> & {
    envKeys?: string[];
}> | undefined;
/** The environment of each MCP server as secret references, keyed `mcp:<server>` (a name no environment variable can have). */
export declare function encodeMcpEnv(servers: Record<string, McpSpecLike> | undefined): Record<string, Record<string, SecretRefEntry>>;
/** Gives each masked server its environment back from the stored references. A server that still carries `env` (a record written before the values were kept apart) is left as it is. */
export declare function restoreMcpEnv<T extends McpSpecLike>(masked: Record<string, Omit<T, 'env'> & {
    envKeys?: string[];
    env?: Record<string, string>;
}> | undefined, stored: Record<string, unknown> | undefined, env?: NodeJS.ProcessEnv): Record<string, T> | undefined;
export {};
//# sourceMappingURL=secret-refs.d.ts.map