"use strict";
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
Object.defineProperty(exports, "__esModule", { value: true });
exports.NO_BYPASS_FLAG = exports.ENFORCED_LEVELS = exports.CONFINEMENT_KINDS = exports.SANDBOX_POLICIES = void 0;
exports.assertConfinement = assertConfinement;
exports.memberSandboxPolicy = memberSandboxPolicy;
exports.SANDBOX_POLICIES = ['read-only', 'workspace-write', 'danger-full-access'];
exports.CONFINEMENT_KINDS = ['os-sandbox', 'folder-only', 'none'];
/**
 * The sandbox levels each built-in CLI holds with a switch of its own, not merely by starting in a folder:
 *   - codex: `--sandbox read-only` / `--sandbox workspace-write` (its OS sandbox)
 *   - muse: its OS sandbox, and `--disable-write --disable-shell --disable-web-tools` for read-only
 * claude, agy, grok and kimi declare folder-only: they have no such switch, so read-only is refused for them unless the
 * call is also tools-off. A provider added by an extension is not listed: it cannot hold read-only except by toolless.
 */
exports.ENFORCED_LEVELS = {
    codex: ['read-only', 'workspace-write'],
    muse: ['read-only', 'workspace-write'],
};
/** Built-in CLIs that have no switch that skips their permission prompts, so none is ever generated for them. */
exports.NO_BYPASS_FLAG = ['kimi'];
function confinementRank(kind) {
    switch (kind) {
        case 'os-sandbox':
            return 2;
        case 'folder-only':
            return 1;
        case 'none':
            return 0;
        default:
            return -1;
    }
}
function unsupportedConfinement(message) {
    return Object.assign(new Error(message), { code: 'unsupported_confinement' });
}
/**
 * Verifies that `driver` can satisfy `requested` ('os-sandbox' | 'folder-only' | 'none' | SandboxPolicy | 'full-host').
 * Throws an Error with `code = 'unsupported_confinement'` when the driver's declared confinement falls short.
 */
function assertConfinement(driver, requested, opts = {}) {
    const d = (driver && typeof driver === 'object' ? driver : {});
    const label = typeof d.provider === 'string' && d.provider
        ? d.provider
        : typeof d.id === 'string' && d.id
            ? d.id
            : 'unknown';
    const actual = typeof d.confinement === 'string' ? d.confinement : undefined;
    const rank = confinementRank(actual);
    if (requested === 'os-sandbox') {
        if (rank < 2) {
            throw unsupportedConfinement(`Driver '${label}' declares confinement '${actual ?? 'none'}' and cannot satisfy 'os-sandbox'.`);
        }
        return;
    }
    // read-only is held only by a switch of the driver's own (it lists the level in `enforces`) or by a tools-off run that the
    // driver really holds (`opts.toolless`). A declaration of folder-only never satisfies it: starting in a folder is not a write boundary.
    if (requested === 'read-only') {
        const enforced = typeof d.provider === 'string' && Boolean(exports.ENFORCED_LEVELS[d.provider]?.includes('read-only'));
        if (!enforced && opts.toolless !== true) {
            throw unsupportedConfinement(`Driver '${label}' declares confinement '${actual ?? 'none'}' and has no switch that holds 'read-only'; ` +
                `it cannot be asked for read-only unless the call is also tools-off (toolless) on a provider that supports it. The request is refused, not widened.`);
        }
        return;
    }
    if (requested === 'folder-only' || requested === 'workspace-write') {
        if (rank < 1) {
            throw unsupportedConfinement(`Driver '${label}' declares confinement '${actual ?? 'none'}' and cannot satisfy '${requested}'.`);
        }
        return;
    }
    if (requested === 'none' || requested === 'danger-full-access' || requested === 'full-host') {
        if (rank < 0) {
            throw unsupportedConfinement(`Driver '${label}' declares no valid confinement.`);
        }
        return;
    }
    throw unsupportedConfinement(`Unknown confinement or sandbox policy '${requested}' requested for '${label}'.`);
}
/**
 * Derives the declared `SandboxPolicy` of a room member from its switches and `sandbox_level`.
 *   - `isolated === false` or `sandbox_level === 'full-host'` -> `'danger-full-access'`
 *   - `toolless === false` or `sandbox_level === 'workspace-write'` -> `'workspace-write'`
 *   - otherwise (talk-only default) -> `'read-only'`
 */
function memberSandboxPolicy(member) {
    if (member.sandboxPolicy && exports.SANDBOX_POLICIES.includes(member.sandboxPolicy)) {
        return member.sandboxPolicy;
    }
    if (member.isolated === false || member.sandbox_level === 'full-host') {
        return 'danger-full-access';
    }
    if (member.toolless === false || member.sandbox_level === 'workspace-write') {
        return 'workspace-write';
    }
    return 'read-only';
}
//# sourceMappingURL=confinement.js.map