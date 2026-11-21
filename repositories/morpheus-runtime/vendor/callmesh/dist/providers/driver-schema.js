"use strict";
/**
 * The versioned schema a driver must fit before it can be registered on a router. One place, used by every
 * registration (built-in, extension, direct call) and by the extension conformance check.
 *
 * Version 1 covers: the provider id and display name, the nine function members plus deliveryLimit, the optional
 * `listModels` function, and the capability fields below with their declared types. A data field that is not in
 * this schema is refused (names that start with an underscore are private driver state, not capabilities).
 */
Object.defineProperty(exports, "__esModule", { value: true });
exports.CAPABILITY_SCHEMA = exports.FUNCTION_MEMBERS = exports.PROMPT_ROUTES = exports.CONFINEMENT_VALUES = exports.PROVIDER_ID_PATTERN = exports.DRIVER_SCHEMA_VERSION = void 0;
exports.capabilityTypeProblem = capabilityTypeProblem;
exports.driverContractProblems = driverContractProblems;
/** Raise this number when a field is added to or removed from the schema; extension manifests declare it. */
exports.DRIVER_SCHEMA_VERSION = 1;
/** A provider id: lower-case letters, digits and dashes, 2 to 32 characters, starting with a letter. */
exports.PROVIDER_ID_PATTERN = /^[a-z][a-z0-9-]{1,31}$/;
exports.CONFINEMENT_VALUES = ['os-sandbox', 'folder-only', 'none'];
exports.PROMPT_ROUTES = ['argv', 'file', 'stdin'];
exports.FUNCTION_MEMBERS = [
    'discover',
    'install',
    'update',
    'checkAuth',
    'loginWithBrowser',
    'buildSingleCallCommand',
    'buildConversationalTurnCommand',
    'executeSingleCall',
    'createSession',
];
/** Every capability field a driver may carry as data, with the type its value must have. All are optional. */
exports.CAPABILITY_SCHEMA = {
    confinement: { enum: exports.CONFINEMENT_VALUES },
    mcpCapable: 'boolean',
    supportsToolless: 'boolean',
    supportsEffort: 'boolean',
    inheritEnv: 'string[]',
};
const DATA_MEMBERS = new Set(['provider', 'displayName', ...Object.keys(exports.CAPABILITY_SCHEMA)]);
/** Why `value` does not fit `type`, or undefined when it does. */
function capabilityTypeProblem(name, type, value) {
    if (type === 'boolean')
        return typeof value === 'boolean' ? undefined : `'${name}' must be a boolean (found ${describe(value)})`;
    if (type === 'string[]') {
        return Array.isArray(value) && value.every((v) => typeof v === 'string')
            ? undefined
            : `'${name}' must be a list of strings (found ${describe(value)})`;
    }
    return typeof value === 'string' && type.enum.includes(value)
        ? undefined
        : `'${name}' must be one of ${type.enum.map((v) => `'${v}'`).join(', ')} (found ${describe(value)})`;
}
function describe(value) {
    if (Array.isArray(value))
        return 'a list that is not all strings';
    if (value === null)
        return 'null';
    return typeof value === 'string' ? `'${value}'` : typeof value;
}
/**
 * Lists everything wrong with a driver object against schema version 1. An empty list means every member is present
 * with the right type, the id and display name are valid, every capability has its declared type and no unknown data
 * field is present. Calls `deliveryLimit()` once; never starts a process.
 */
function driverContractProblems(driver) {
    if (driver === null || (typeof driver !== 'object' && typeof driver !== 'function')) {
        return ['driver must be an object'];
    }
    const d = driver;
    const problems = [];
    if (typeof d.provider !== 'string') {
        problems.push("member 'provider' must be a string (the provider id)");
    }
    else if (!exports.PROVIDER_ID_PATTERN.test(d.provider)) {
        problems.push(`provider id '${d.provider}' does not match ${exports.PROVIDER_ID_PATTERN}`);
    }
    if (typeof d.displayName !== 'string' || !d.displayName.trim()) {
        problems.push("member 'displayName' must be a non-empty string");
    }
    for (const [name, type] of Object.entries(exports.CAPABILITY_SCHEMA)) {
        if (d[name] === undefined)
            continue;
        const bad = capabilityTypeProblem(name, type, d[name]);
        if (bad)
            problems.push(`capability ${bad} when present`);
    }
    for (const key of Object.keys(d)) {
        if (DATA_MEMBERS.has(key) || key === 'listModels' || key.startsWith('_') || d[key] === undefined || typeof d[key] === 'function')
            continue;
        problems.push(`field '${key}' is not in the driver schema version ${exports.DRIVER_SCHEMA_VERSION} (known capabilities: ${Object.keys(exports.CAPABILITY_SCHEMA).join(', ')})`);
    }
    for (const name of exports.FUNCTION_MEMBERS) {
        if (typeof d[name] !== 'function') {
            problems.push(`missing member '${name}' (must be a function, found ${d[name] === undefined ? 'nothing' : typeof d[name]})`);
        }
    }
    if (d.listModels !== undefined && typeof d.listModels !== 'function') {
        problems.push(`member 'listModels' must be a function when present (found ${typeof d.listModels})`);
    }
    problems.push(...deliveryLimitProblems(d));
    return problems;
}
/** The deliveryLimit() member must exist and return { promptRoute, maxArgvChars, systemOnArgv, launcherPath }. */
function deliveryLimitProblems(d) {
    if (typeof d.deliveryLimit !== 'function') {
        return [`missing member 'deliveryLimit' (must be a function returning { promptRoute, maxArgvChars, systemOnArgv, launcherPath }, found ${d.deliveryLimit === undefined ? 'nothing' : typeof d.deliveryLimit})`];
    }
    let lim;
    try {
        lim = d.deliveryLimit.call(d);
    }
    catch (e) {
        return [`deliveryLimit() threw: ${e instanceof Error ? e.message : String(e)}`];
    }
    if (!lim || typeof lim !== 'object')
        return ['deliveryLimit() must return an object'];
    const o = lim;
    const out = [];
    for (const k of ['promptRoute', 'maxArgvChars', 'systemOnArgv', 'launcherPath']) {
        if (!(k in o))
            out.push(`deliveryLimit() lacks '${k}'`);
    }
    if ('promptRoute' in o && !exports.PROMPT_ROUTES.includes(String(o.promptRoute)))
        out.push(`deliveryLimit() promptRoute '${String(o.promptRoute)}' must be one of argv, file, stdin`);
    if ('maxArgvChars' in o && !(typeof o.maxArgvChars === 'number' && o.maxArgvChars > 0))
        out.push("deliveryLimit() 'maxArgvChars' must be a positive number");
    if ('systemOnArgv' in o && typeof o.systemOnArgv !== 'boolean')
        out.push("deliveryLimit() 'systemOnArgv' must be a boolean");
    if ('launcherPath' in o && o.launcherPath !== undefined && typeof o.launcherPath !== 'string')
        out.push("deliveryLimit() 'launcherPath' must be a string or undefined");
    return out;
}
//# sourceMappingURL=driver-schema.js.map