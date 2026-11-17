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
exports.REGISTRY_MODULE = void 0;
exports.requireSeam = requireSeam;
exports.seamExport = seamExport;
exports.registryOperations = registryOperations;
exports.observeAdmissions = observeAdmissions;
exports.errorCode = errorCode;
/**
 * Every engine seam the eval cases reach for, in one place. Each is loaded lazily, so the suite compiles and runs
 * against any engine revision: a case whose step has not landed fails with "seam missing (step N): <name>".
 *
 * Agreed names live here and only here. When the engine names a seam differently, change it in this file.
 */
const path = __importStar(require("path"));
const harness_1 = require("./harness");
function tryRequire(rel) {
    try {
        return require(path.join(__dirname, '..', rel));
    }
    catch (err) {
        const code = err.code;
        if (code === 'MODULE_NOT_FOUND' && String(err.message).includes(rel.replace(/\\/g, '/').split('/').pop()))
            return undefined;
        throw err;
    }
}
function requireSeam(rel, step) {
    const m = tryRequire(rel);
    if (!m)
        throw new harness_1.SeamMissing(`module src/${rel}.ts`, step);
    return m;
}
function seamExport(rel, name, step) {
    const m = requireSeam(rel, step);
    if (!(name in m))
        throw new harness_1.SeamMissing(`export '${name}' from src/${rel}.ts`, step);
    return m[name];
}
/**
 * Step 1 (R11 operation registry), module `src/ops/registry.ts`:
 *   OPERATIONS: Record<string, OperationSpec> | OperationSpec[]   every declared op, keyed/named 'room.create' ...
 *     OperationSpec = { name, input: ReplySchema, output: ReplySchema, permission, effectClass, mutates, writes }
 *   observeAdmissions(fn: (e: { door: 'cli'|'http'|'mcp'|'webhook'; op: string; input: unknown; digest: string }) => void): () => void
 *     called once per admitted operation at every door, after strict validation, before the op runs
 *   Errors: invalid input throws (CLI, MCP) an Error with code 'invalid_input'; HTTP answers 400 { code: 'invalid_input' }.
 *           an op whose return breaks op.output throws/answers code 'output_contract_violation'.
 */
exports.REGISTRY_MODULE = 'ops/registry';
function registryOperations() {
    const ops = seamExport(exports.REGISTRY_MODULE, 'OPERATIONS', 1);
    if (Array.isArray(ops))
        return ops;
    if (ops && typeof ops === 'object') {
        return Object.entries(ops).map(([k, v]) => ({ ...v, name: v?.name ?? k }));
    }
    throw new harness_1.SeamMissing('OPERATIONS as an array or record of operation specs', 1);
}
function observeAdmissions(fn) {
    const observe = seamExport(exports.REGISTRY_MODULE, 'observeAdmissions', 1);
    return observe(fn);
}
/** The error code an engine error carries: err.code, or body.code for an HTTP answer. */
function errorCode(errOrBody) {
    if (!errOrBody || typeof errOrBody !== 'object')
        return undefined;
    const o = errOrBody;
    if (typeof o.code === 'string')
        return o.code;
    if (o.error && typeof o.error === 'object' && typeof o.error.code === 'string')
        return o.error.code;
    return undefined;
}
//# sourceMappingURL=seams.js.map