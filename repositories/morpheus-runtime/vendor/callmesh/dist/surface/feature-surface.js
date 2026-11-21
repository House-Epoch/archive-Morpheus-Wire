"use strict";
/**
 * A feature (background jobs, rooms, extensions, ...) describes itself once and is then reachable the same way from
 * every door of callmesh: the `callmesh` command, the local HTTP bridge, and the MCP tool server. The three doors
 * iterate over the registered surfaces; they contain no feature-specific code.
 */
Object.defineProperty(exports, "__esModule", { value: true });
exports.flagString = flagString;
exports.flagList = flagList;
exports.flagNumber = flagNumber;
/** Reads a string flag, or undefined. */
function flagString(flags, key) {
    const v = flags[key];
    return typeof v === 'string' ? v : undefined;
}
/** Reads a repeatable flag as a list. */
function flagList(flags, key) {
    const v = flags[key];
    if (v === undefined || typeof v === 'boolean')
        return [];
    return Array.isArray(v) ? v : [v];
}
/** Reads a numeric flag, or undefined. Throws on a non-number. */
function flagNumber(flags, key) {
    const v = flagString(flags, key);
    if (v === undefined)
        return undefined;
    const n = Number(v);
    if (!Number.isFinite(n))
        throw new Error(`--${key} must be a number`);
    return n;
}
//# sourceMappingURL=feature-surface.js.map