/**
 * Process confinement and sandbox policy (R8).
 *
 * Every provider driver declares what confinement its CLI can enforce:
 *   - 'os-sandbox': an operating-system sandbox holds tool execution to the declared policy
 *   - 'folder-only': the CLI is bound to the working folder, without an OS-level write sandbox
 *   - 'none': the CLI has no confinement mechanism
 *
 * Every room member and calling build declares a sandbox policy ('read-only' | 'workspace-write' | 'danger-full-access'),
 * and may require a minimum confinement level ('os-sandbox' | 'folder-only' | 'none'). A driver whose confinement
 * cannot satisfy what was asked is refused up front with error code 'unsupported_confinement'.
 */
export type SandboxPolicy = 'read-only' | 'workspace-write' | 'danger-full-access';
export type ConfinementKind = 'os-sandbox' | 'folder-only' | 'none';
export declare const SANDBOX_POLICIES: readonly SandboxPolicy[];
export declare const CONFINEMENT_KINDS: readonly ConfinementKind[];
/**
 * The sandbox levels each built-in CLI holds with a switch of its own, not merely by starting in a folder:
 *   - codex: `--sandbox read-only` / `--sandbox workspace-write` (its OS sandbox)
 *   - muse: its OS sandbox, and `--disable-write --disable-shell --disable-web-tools` for read-only
 * claude, agy, grok and kimi declare folder-only: they have no such switch, so read-only is refused for them unless the
 * call is also tools-off. A provider added by an extension is not listed: it cannot hold read-only except by toolless.
 */
export declare const ENFORCED_LEVELS: Readonly<Record<string, readonly SandboxPolicy[]>>;
/** Built-in CLIs that have no switch that skips their permission prompts, so none is ever generated for them. */
export declare const NO_BYPASS_FLAG: readonly string[];
/**
 * Verifies that `driver` can satisfy `requested` ('os-sandbox' | 'folder-only' | 'none' | SandboxPolicy | 'full-host').
 * Throws an Error with `code = 'unsupported_confinement'` when the driver's declared confinement falls short.
 */
export declare function assertConfinement(driver: unknown, requested: string, opts?: {
    toolless?: boolean;
}): void;
/**
 * Derives the declared `SandboxPolicy` of a room member from its switches and `sandbox_level`.
 *   - `isolated === false` or `sandbox_level === 'full-host'` -> `'danger-full-access'`
 *   - `toolless === false` or `sandbox_level === 'workspace-write'` -> `'workspace-write'`
 *   - otherwise (talk-only default) -> `'read-only'`
 */
export declare function memberSandboxPolicy(member: {
    isolated?: boolean;
    toolless?: boolean;
    sandbox_level?: string;
    sandboxPolicy?: SandboxPolicy;
}): SandboxPolicy;
//# sourceMappingURL=confinement.d.ts.map