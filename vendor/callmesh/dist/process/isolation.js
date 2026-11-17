"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.CLAUDE_NO_HOOKS_SETTINGS = exports.TOOLLESS_CAPABLE = exports.CODEX_TOOL_FEATURES = void 0;
exports.isIsolated = isIsolated;
exports.toollessArgs = toollessArgs;
exports.isolationArgs = isolationArgs;
exports.hooksOff = hooksOff;
exports.hooksOffArgs = hooksOffArgs;
exports.mcpArgs = mcpArgs;
exports.isolationEnv = isolationEnv;
/**
 * Isolation: run a provider CLI without the user's personal environment
 * (plugins, hooks, skills, user MCP servers, user rules/config), while keeping
 * the user's own login. Default ON; set `isolated: false` on a build to opt out.
 * Only CLI flags are used — the user's config files are never read or modified.
 */
function isIsolated(build) {
    return build.isolated !== false;
}
function toollessArgs(provider, build) {
    if (!build.toolless)
        return [];
    switch (provider) {
        case 'claude':
            return ['--tools', ''];
        case 'grok':
            // An empty --tools list is ignored by Grok (it keeps every tool), so allow exactly one harmless built-in:
            // the allow-list then excludes every file, shell, web and agent tool.
            return ['--tools', 'todo_write', '--disable-web-search'];
        case 'agy':
            // Antigravity has no tool list flag; plan mode holds every change to files or commands back, even when
            // permissions are auto-approved.
            return ['--mode', 'plan'];
        case 'codex':
            // No --tools flag in Codex: switch off every tool-bearing feature so the model can only answer in text.
            return [
                ...exports.CODEX_TOOL_FEATURES.flatMap((f) => ['--disable', f]),
                '-c', 'web_search="disabled"',
                // config override, not --sandbox: `codex exec resume` (every follow-up turn) rejects the --sandbox flag
                '-c', 'sandbox_mode="read-only"',
            ];
        default:
            return [];
    }
}
/** Codex features that give the model a way to act (run, read, browse, spawn). Disabled for toolless calls. */
exports.CODEX_TOOL_FEATURES = [
    'shell_tool', 'unified_exec', 'unified_exec_tty', 'shell_snapshot', 'view_image', 'image_generation',
    'browser_use', 'browser_use_external', 'computer_use', 'multi_agent', 'in_app_browser', 'workspace_dependencies',
    'worktrees', 'goals', 'tool_suggest', 'sleep_tool',
];
/** Built-in providers whose CLI can really be held to text-only work. Kimi's CLI has no switch for it. */
exports.TOOLLESS_CAPABLE = ['claude', 'codex', 'grok', 'agy'];
function isolationArgs(provider, build) {
    return [...isolationArgsBase(provider, build), ...hooksOffArgs(provider, build), ...mcpArgs(provider, build)];
}
/** True when the build must run without any hooks (build.noHooks, or providerOptions.noHooks). */
function hooksOff(build) {
    return build.noHooks === true || build.providerOptions?.noHooks === true;
}
/** Inline settings that switch every Claude Code hook off for one invocation, whichever settings file defines it. */
exports.CLAUDE_NO_HOOKS_SETTINGS = '{"disableAllHooks":true}';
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
function hooksOffArgs(provider, build) {
    if (!hooksOff(build))
        return [];
    switch (provider) {
        case 'claude':
            return ['--settings', exports.CLAUDE_NO_HOOKS_SETTINGS];
        case 'codex':
            return isIsolated(build) ? [] : ['--disable', 'hooks', '-c', 'notify=[]'];
        default:
            return [];
    }
}
function isolationArgsBase(provider, build) {
    if (!isIsolated(build))
        return toollessArgs(provider, build);
    return [...isolationBase(provider, build), ...toollessArgs(provider, build)];
}
/**
 * MCP servers the call should load (build.mcpServers): exactly these and no user-configured ones in isolated mode.
 * Claude takes a JSON --mcp-config; Codex takes per-server -c overrides. Others: not supported (throws when asked).
 */
function mcpArgs(provider, build) {
    const servers = build.mcpServers ?? {};
    const names = Object.keys(servers);
    if (!names.length)
        return [];
    if (build.toolless)
        throw new Error('toolless calls cannot load MCP servers');
    switch (provider) {
        case 'claude':
            return isIsolated(build) ? [] : ['--mcp-config', JSON.stringify({ mcpServers: servers })]; // isolated: in isolationBase
        case 'codex': {
            const toml = (v) => JSON.stringify(v); // a JSON string is a valid TOML basic string
            return names.flatMap((n) => {
                const s = servers[n];
                const key = `mcp_servers.${n.replace(/[^A-Za-z0-9_-]/g, '_')}`;
                const out = ['-c', `${key}.command=${toml(s.command)}`, '-c', `${key}.args=[${(s.args ?? []).map(toml).join(',')}]`];
                if (s.env && Object.keys(s.env).length)
                    out.push('-c', `${key}.env={${Object.entries(s.env).map(([k, v]) => `${k}=${toml(v)}`).join(',')}}`);
                return out;
            });
        }
        default:
            throw new Error(`MCP server loading is not supported for ${provider} yet`);
    }
}
function isolationBase(provider, build) {
    switch (provider) {
        case 'claude':
            return [
                // hooks off: no settings file is loaded at all (an empty list is accepted; checked live on claude 2.1.322)
                hooksOff(build) ? '--setting-sources=' : '--setting-sources=local',
                '--strict-mcp-config',
                '--mcp-config',
                JSON.stringify({ mcpServers: build.mcpServers ?? {} }),
                '--disable-slash-commands',
            ];
        case 'codex':
            // account-level apps/connectors and plugins load even without user config; switch them off per call
            return [
                '--ignore-user-config', '--ignore-rules',
                ...(process.platform === 'win32' && (build.sandboxPolicy === 'read-only' || build.sandboxPolicy === 'workspace-write') ? ['-c', 'windows.sandbox="elevated"'] : []),
                '--disable', 'apps', '--disable', 'memories', '--disable', 'plugins',
                '--disable', 'remote_plugin', '--disable', 'hooks', '--disable', 'skill_search',
            ];
        case 'agy':
            // --disable-slash-commands silently cancels --mode plan (verified live: files get written), and plan mode is
            // what holds a tools-off call, so the two are never combined.
            return build.toolless ? [] : ['--disable-slash-commands'];
        case 'kimi':
        case 'grok':
        default:
            return [];
    }
}
/** Environment overrides applied in isolated mode (merged under build.env). */
function isolationEnv(provider, build) {
    if (!isIsolated(build))
        return build.env;
    const base = {};
    if (provider === 'kimi')
        base.KIMI_CODE_TRUST_WORKSPACE = '0';
    return { ...base, ...(build.env ?? {}) };
}
//# sourceMappingURL=isolation.js.map