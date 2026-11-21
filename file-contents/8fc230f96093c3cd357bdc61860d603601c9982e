"use strict";
var __createBinding = (this && this.__createBinding) || (Object.create ? (function(o, m, k, k2) {
    if (k2 === undefined) k2 = k;
    var desc = Object.getOwnPropertyDescriptor(m, k);
    if (!desc || ("get" in desc ? !m.__esModule : desc.writable || desc.configurable)) {
      desc = { enumerable: true, get: function() { return m[k]; } };
    }
    Object.defineProperty(o, k2, desc);
}) : (function(o, m, k, k2) {
    if (k2 === undefined) k2 = k;
    o[k2] = m[k];
}));
var __setModuleDefault = (this && this.__setModuleDefault) || (Object.create ? (function(o, v) {
    Object.defineProperty(o, "default", { enumerable: true, value: v });
}) : function(o, v) {
    o["default"] = v;
});
var __importStar = (this && this.__importStar) || (function () {
    var ownKeys = function(o) {
        ownKeys = Object.getOwnPropertyNames || function (o) {
            var ar = [];
            for (var k in o) if (Object.prototype.hasOwnProperty.call(o, k)) ar[ar.length] = k;
            return ar;
        };
        return ownKeys(o);
    };
    return function (mod) {
        if (mod && mod.__esModule) return mod;
        var result = {};
        if (mod != null) for (var k = ownKeys(mod), i = 0; i < k.length; i++) if (k[i] !== "default") __createBinding(result, mod, k[i]);
        __setModuleDefault(result, mod);
        return result;
    };
})();
Object.defineProperty(exports, "__esModule", { value: true });
exports.SECRET_REF_PREFIX = void 0;
exports.isSecretRef = isSecretRef;
exports.storeSecretRef = storeSecretRef;
exports.resolveSecretRef = resolveSecretRef;
exports.resolveSecretEntry = resolveSecretEntry;
exports.encodeEnvRefs = encodeEnvRefs;
exports.decodeEnvRefs = decodeEnvRefs;
exports.maskMcpServers = maskMcpServers;
exports.encodeMcpEnv = encodeMcpEnv;
exports.restoreMcpEnv = restoreMcpEnv;
const crypto = __importStar(require("crypto"));
/**
 * Secret references (R8).
 *
 * Persisted room files (`room.json`, `<secretsDir>/*.json`, and persisted session builds) never hold raw secret
 * values on disk. Instead each entry is persisted as `{ ref: "secret://..." }`:
 *   - `secret://env/<NAME>` resolves `<NAME>` from the caller's environment at child spawn;
 *   - `secret://mem/<id>` points to a value held only in this caller process's memory map.
 */
exports.SECRET_REF_PREFIX = 'secret://';
const MEM_REF_PREFIX = 'secret://mem/';
const ENV_REF_PREFIX = 'secret://env/';
/** Values live only in the caller's process memory; disk holds only opaque random ids. */
const refToValue = new Map();
const valueToRef = new Map();
function isSecretRef(value) {
    return typeof value === 'string' && value.startsWith(exports.SECRET_REF_PREFIX);
}
/**
 * Registers a value or existing `secret://...` URI and returns the `{ ref }` object safe to persist on disk.
 * Never embeds any part of the secret value in the ref identifier.
 */
function storeSecretRef(valueOrRef) {
    if (isSecretRef(valueOrRef)) {
        return { ref: valueOrRef };
    }
    const existing = valueToRef.get(valueOrRef);
    if (existing) {
        return { ref: existing };
    }
    const ref = `${MEM_REF_PREFIX}${crypto.randomBytes(12).toString('hex')}`;
    refToValue.set(ref, valueOrRef);
    valueToRef.set(valueOrRef, ref);
    return { ref };
}
/**
 * Resolves a `secret://...` URI to its live string value in this process (or from `env` for `secret://env/<NAME>`).
 * Returns `undefined` when the ref is unknown to this process and not backed by `env`.
 */
function resolveSecretRef(ref, env = process.env) {
    if (ref.startsWith(MEM_REF_PREFIX)) {
        return refToValue.get(ref);
    }
    if (ref.startsWith(ENV_REF_PREFIX)) {
        const varName = ref.slice(ENV_REF_PREFIX.length);
        return varName ? env[varName] : undefined;
    }
    return undefined;
}
/**
 * Resolves a stored secret entry (`{ ref: "secret://..." }` or a legacy string) back to its value when available in
 * this process or environment, falling back to the `secret://...` URI itself when unresolvable here.
 */
function resolveSecretEntry(entry, env = process.env) {
    if (entry && typeof entry === 'object' && typeof entry.ref === 'string') {
        const ref = entry.ref;
        return resolveSecretRef(ref, env) ?? ref;
    }
    if (typeof entry === 'string') {
        if (isSecretRef(entry)) {
            return resolveSecretRef(entry, env) ?? entry;
        }
        return entry;
    }
    return '';
}
/** Encodes a map of `KEY -> value` into `{ KEY: { ref: "secret://..." } }` for disk persistence. */
function encodeEnvRefs(env) {
    const out = {};
    for (const [key, val] of Object.entries(env)) {
        if (val === undefined || val === null)
            continue;
        out[key] = storeSecretRef(String(val));
    }
    return out;
}
/** Decodes a persisted `{ KEY: { ref } }` map for the requested keys. */
function decodeEnvRefs(stored, keys, env = process.env) {
    const src = stored ?? {};
    const out = {};
    for (const key of keys) {
        out[key] = key in src ? resolveSecretEntry(src[key], env) : '';
    }
    return out;
}
/**
 * MCP servers with each `env` map replaced by its key names (`envKeys`), for a file that must not hold a value. The
 * values go to the secret store beside it (`encodeMcpEnv`) and come back with `restoreMcpEnv`.
 */
function maskMcpServers(servers) {
    if (!servers)
        return undefined;
    const out = {};
    for (const [name, spec] of Object.entries(servers)) {
        const { env, ...rest } = spec;
        out[name] = env && Object.keys(env).length ? { ...rest, envKeys: Object.keys(env) } : rest;
    }
    return out;
}
/** The environment of each MCP server as secret references, keyed `mcp:<server>` (a name no environment variable can have). */
function encodeMcpEnv(servers) {
    const out = {};
    for (const [name, spec] of Object.entries(servers ?? {})) {
        if (spec.env && Object.keys(spec.env).length)
            out[`mcp:${name}`] = encodeEnvRefs(spec.env);
    }
    return out;
}
/** Gives each masked server its environment back from the stored references. A server that still carries `env` (a record written before the values were kept apart) is left as it is. */
function restoreMcpEnv(masked, stored, env = process.env) {
    if (!masked)
        return undefined;
    const out = {};
    for (const [name, spec] of Object.entries(masked)) {
        const { envKeys, ...rest } = spec;
        out[name] = (envKeys && envKeys.length
            ? { ...rest, env: decodeEnvRefs(stored?.[`mcp:${name}`], envKeys, env) }
            : rest);
    }
    return out;
}
//# sourceMappingURL=secret-refs.js.map