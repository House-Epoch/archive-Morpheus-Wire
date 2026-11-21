"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.accessProperties = exports.ACCESS_SCHEMA = exports.ACCESS_FIELDS = void 0;
exports.namesRestriction = namesRestriction;
exports.accessFrom = accessFrom;
exports.withAccess = withAccess;
exports.isRestricted = isRestricted;
exports.bypassAllowed = bypassAllowed;
exports.enforcementOf = enforcementOf;
exports.describeAccess = describeAccess;
exports.accessDigest = accessDigest;
const registry_1 = require("../ops/registry");
const access_schema_1 = require("./access-schema");
const confinement_1 = require("./confinement");
var access_schema_2 = require("./access-schema");
Object.defineProperty(exports, "ACCESS_FIELDS", { enumerable: true, get: function () { return access_schema_2.ACCESS_FIELDS; } });
Object.defineProperty(exports, "ACCESS_SCHEMA", { enumerable: true, get: function () { return access_schema_2.ACCESS_SCHEMA; } });
Object.defineProperty(exports, "accessProperties", { enumerable: true, get: function () { return access_schema_2.accessProperties; } });
/** A level or confinement that holds the agent to less than everything. */
function namesRestriction(f) {
    return f.sandboxPolicy === 'read-only' || f.sandboxPolicy === 'workspace-write' || f.confinement === 'os-sandbox' || f.confinement === 'folder-only';
}
/**
 * Reads the access controls from a door's input, after checking them. Only the fields the input names are returned.
 * Refused with invalid_input: a wrong type, a level that does not exist, `autoGrantPermissions: true` together with a
 * restriction, and MCP servers on a toolless request.
 */
function accessFrom(input, at = 'input') {
    const out = {};
    if (!input || typeof input !== 'object')
        return out;
    for (const field of access_schema_1.ACCESS_FIELDS) {
        const value = input[field];
        if (value === undefined)
            continue;
        const reason = (0, registry_1.checkSchema)(value, access_schema_1.ACCESS_SCHEMA[field], `${at}.${field}`);
        if (reason)
            throw new registry_1.OperationError('invalid_input', reason);
        out[field] = value;
    }
    const f = out;
    if (f.autoGrantPermissions === true && namesRestriction(f)) {
        throw new registry_1.OperationError('invalid_input', `${at}.autoGrantPermissions: true contradicts ${f.sandboxPolicy ? `sandboxPolicy ${f.sandboxPolicy}` : `confinement ${f.confinement}`}: a restricted request never skips permission prompts. Leave autoGrantPermissions out or set it to false.`);
    }
    if (f.toolless === true && f.mcpServers && Object.keys(f.mcpServers).length) {
        throw new registry_1.OperationError('invalid_input', `${at}.mcpServers: a toolless request cannot load MCP servers`);
    }
    return f;
}
/**
 * The build with the access controls of `input` applied. Fields the input does not name are left as the build has them,
 * except that a request which names a restriction and says nothing about permission prompts gets
 * `autoGrantPermissions: false`, so a preset or door default of "grant" never rides along with it.
 */
function withAccess(build, input, at = 'input') {
    const access = accessFrom(input, at);
    const out = { ...build, ...access };
    if (namesRestriction(access) && access.autoGrantPermissions === undefined)
        out.autoGrantPermissions = false;
    return out;
}
/**
 * True when the build asks for less than full access in the way a caller asks for it: read-only, or a confinement of
 * os-sandbox or folder-only, or workspace-write without an explicit grant. (A room member that was let in with tools
 * carries workspace-write together with an explicit grant; that is the room's documented tools mode and keeps its grant.
 * A door never produces that pair: it is refused as contradictory.)
 */
function isRestricted(build) {
    if (build.sandboxPolicy === 'read-only')
        return true;
    if (build.confinement === 'os-sandbox' || build.confinement === 'folder-only')
        return true;
    return build.sandboxPolicy === 'workspace-write' && build.autoGrantPermissions !== true;
}
/**
 * Whether a driver may skip the tool's permission prompts for this build. The default (nothing named) skips them; a
 * restricted build never does, whatever `autoGrantPermissions` says.
 */
function bypassAllowed(build) {
    return build.autoGrantPermissions !== false && !isRestricted(build);
}
/** True when the build runs without any tool at all, and the driver can really hold that. */
function toollessHolds(build, supportsToolless) {
    return build.toolless === true && supportsToolless;
}
/** Whether the driver can enforce `level` for this build exactly (read-only needs a switch of its own, or a held toolless). */
function enforcementOf(driver, level, build, supportsToolless) {
    if (driver.provider && confinement_1.ENFORCED_LEVELS[driver.provider]?.includes(level))
        return 'driver-switch';
    if (level === 'read-only')
        return toollessHolds(build, supportsToolless) ? 'driver-switch' : 'not-enforced';
    if (level === 'workspace-write')
        return driver.confinement === 'os-sandbox' || driver.confinement === 'folder-only' ? 'working-folder' : 'not-enforced';
    return 'not-enforced';
}
/**
 * Whether the launch carries a flag that skips the tool's permission prompts: the build allows it, the tool has such a flag
 * (kimi has none) and the driver emits it (codex emits none for a tools-off run, which has no tools to ask about).
 */
function generatesBypass(build, driver, supportsToolless) {
    if (!bypassAllowed(build))
        return false;
    if (driver.provider && confinement_1.NO_BYPASS_FLAG.includes(driver.provider))
        return false;
    if (driver.provider === 'codex' && build.toolless === true)
        return false;
    void supportsToolless;
    return true;
}
/** The receipt of what is in force for a build on a driver. A build that names nothing gets the receipt of the launch it will have. */
function describeAccess(build, driver, supportsToolless) {
    const named = build.sandboxPolicy;
    let inForce;
    if (named)
        inForce = named;
    else if (build.toolless === true && supportsToolless)
        inForce = 'read-only';
    else if (driver.provider && confinement_1.ENFORCED_LEVELS[driver.provider]?.includes('workspace-write'))
        inForce = 'workspace-write';
    else
        inForce = 'danger-full-access';
    return {
        requested: { sandboxPolicy: build.sandboxPolicy ?? null, confinement: build.confinement ?? null },
        inForce,
        enforcement: enforcementOf(driver, inForce, build, supportsToolless),
        permissionsBypassed: generatesBypass(build, driver, supportsToolless),
        mcpServers: Object.keys(build.mcpServers ?? {}).sort(),
    };
}
/**
 * What identifies the access of a request, for a retry key's digest: every named control, with each MCP server reduced to
 * its command, arguments and environment key names (a value is never written into a stored receipt). `toolless` is left
 * out because the call's digest already carries it. A request that names no control gives an empty object, so a receipt
 * written before access existed still matches it.
 */
function accessDigest(input) {
    const access = accessFrom(input);
    const out = {};
    for (const field of access_schema_1.ACCESS_FIELDS) {
        if (field === 'toolless' || access[field] === undefined)
            continue;
        if (field === 'mcpServers') {
            out.mcpServers = Object.fromEntries(Object.entries(access.mcpServers ?? {})
                .sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0))
                .map(([name, spec]) => [name, { command: spec.command, args: spec.args ?? [], envKeys: Object.keys(spec.env ?? {}).sort() }]));
        }
        else {
            out[field] = access[field];
        }
    }
    return out;
}
//# sourceMappingURL=access.js.map