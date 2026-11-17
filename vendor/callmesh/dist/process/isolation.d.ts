import type { CallingBuild, ProviderId } from '../types/interaction.js';
/**
 * Isolation: run a provider CLI without the user's personal environment
 * (plugins, hooks, skills, user MCP servers, user rules/config), while keeping
 * the user's own login. Default ON; set `isolated: false` on a build to opt out.
 * Only CLI flags are used — the user's config files are never read or modified.
 */
export declare function isIsolated(build: CallingBuild): boolean;
export declare function toollessArgs(provider: ProviderId, build: CallingBuild): string[];
/** Codex features that give the model a way to act (run, read, browse, spawn). Disabled for toolless calls. */
export declare const CODEX_TOOL_FEATURES: string[];
/** Built-in providers whose CLI can really be held to text-only work. Kimi's CLI has no switch for it. */
export declare const TOOLLESS_CAPABLE: ProviderId[];
export declare function isolationArgs(provider: ProviderId, build: CallingBuild): string[];
/** True when the build must run without any hooks (build.noHooks, or providerOptions.noHooks). */
export declare function hooksOff(build: CallingBuild): boolean;
/** Inline settings that switch every Claude Code hook off for one invocation, whichever settings file defines it. */
export declare const CLAUDE_NO_HOOKS_SETTINGS = "{\"disableAllHooks\":true}";
/**
 * Hooks off (build.noHooks): the operator's personal hooks must not run inside this call, isolated or not. A room
 * member sets it, because a hook that fires in a member's turn (a Stop hook that blocks the stop, for one) takes the
 * turn over and writes outside the room. Only each CLI's own switches are used; no config file is read or changed.
 *  - claude: `--settings {"disableAllHooks":true}` beats the user, project and local settings files; in isolated
 *    mode no settings file is loaded at all (`--setting-sources=`, see isolationBase).
 *  - codex: the `hooks` feature is disabled and the `notify` program is emptied (isolated mode already does the
 *    first and never loads the user config that holds the second).
 *  - agy, grok, kimi, muse: their CLIs have no switch for it, so nothing is added.
 */
export declare function hooksOffArgs(provider: ProviderId, build: CallingBuild): string[];
/**
 * MCP servers the call should load (build.mcpServers): exactly these and no user-configured ones in isolated mode.
 * Claude takes a JSON --mcp-config; Codex takes per-server -c overrides. Others: not supported (throws when asked).
 */
export declare function mcpArgs(provider: ProviderId, build: CallingBuild): string[];
/** Environment overrides applied in isolated mode (merged under build.env). */
export declare function isolationEnv(provider: ProviderId, build: CallingBuild): Record<string, string> | undefined;
//# sourceMappingURL=isolation.d.ts.map