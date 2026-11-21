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
exports.ATELIER_ENVIRONMENT_CONTRACT = void 0;
exports.resolveAtelierEnvironment = resolveAtelierEnvironment;
const fs = __importStar(require("node:fs"));
const path = __importStar(require("node:path"));
const node_crypto_1 = require("node:crypto");
const registry_1 = require("../ops/registry");
exports.ATELIER_ENVIRONMENT_CONTRACT = 'atelier.environment.v1';
const fail = (message) => { throw new registry_1.OperationError('invalid_input', `Atelier environment: ${message}`); };
const real = (value) => {
    if (typeof value !== 'string' || !path.isAbsolute(value) || /[\0\r\n]/.test(value))
        return fail('an absolute existing path is required');
    try {
        return fs.realpathSync.native(value);
    }
    catch {
        return fail('declared path is unavailable');
    }
};
const same = (a, b) => process.platform === 'win32' ? a.toLowerCase() === b.toLowerCase() : a === b;
const identifier = (value) => typeof value === 'string' && /^[A-Za-z0-9][A-Za-z0-9_-]{0,79}$/.test(value) ? value : fail('invalid identity');
/** Scalar assignment metadata only. These bindings grant no filesystem or tool access. */
function resolveAtelierEnvironment(bindings, env, cwd) {
    if (!bindings || typeof bindings !== 'object' || Array.isArray(bindings) || Object.keys(bindings).length !== 1 || bindings.atelier !== exports.ATELIER_ENVIRONMENT_CONTRACT)
        throw new registry_1.OperationError('capability_unavailable', 'Only the declared atelier.environment.v1 scalar binding is supported');
    if (!env || typeof env !== 'object' || Array.isArray(env))
        return fail('a complete declared environment is required');
    const values = env, keys = Object.keys(values).sort();
    const builder = ['ATELIER_JOB', 'ATELIER_ATTEMPT', 'ATELIER_RUN', 'ATELIER_PROMPT_FILE'];
    const reviewer = ['ATELIER_REVIEW', 'ATELIER_LENSES', 'ATELIER_CHECKIN', 'ATELIER_RUN'];
    const direction = ['ATELIER_CHECKIN', 'ATELIER_RUN'];
    const shape = (expected) => JSON.stringify(keys) === JSON.stringify([...expected].sort());
    const seat = shape(builder) ? 'builder' : shape(reviewer) ? 'reviewer' : shape(direction) ? 'direction' : fail('unknown or incomplete seat variables');
    for (const value of Object.values(values))
        if (typeof value !== 'string' || value.length > 4096 || /[\0\r\n]/.test(value))
            return fail('values must be bounded single-line strings');
    const run = real(values.ATELIER_RUN), work = real(cwd);
    if (seat === 'builder') {
        const job = identifier(values.ATELIER_JOB), attempt = values.ATELIER_ATTEMPT;
        if (!/^[1-9][0-9]{0,5}$/.test(attempt))
            return fail('invalid attempt');
        if (!same(work, real(path.join(run, 'wt', `${job}-${attempt}`))))
            return fail('builder workspace differs from its assignment');
        const prompt = real(values.ATELIER_PROMPT_FILE), expected = path.join(run, 'wt', `${job}-${attempt}.prompt.md`);
        if (!same(prompt, expected) || !fs.statSync(prompt).isFile())
            return fail('prompt must be the declared run artifact');
    }
    else {
        const checkin = identifier(values.ATELIER_CHECKIN);
        if (!same(work, real(path.join(run, 'checkins', checkin))))
            return fail('review workspace differs from its check-in');
        if (seat === 'reviewer') {
            identifier(values.ATELIER_REVIEW);
            if (values.ATELIER_LENSES.length > 1024)
                return fail('review lenses exceed the metadata limit');
        }
    }
    const relative = path.relative(run, work);
    if (!relative || relative === '..' || relative.startsWith('..' + path.sep) || path.isAbsolute(relative))
        return fail('workspace leaves the declared run');
    const digest = (0, node_crypto_1.createHash)('sha256').update(JSON.stringify(Object.fromEntries(keys.map(key => [key, values[key]])))).digest('hex');
    return { contract: exports.ATELIER_ENVIRONMENT_CONTRACT, seat, variableNames: keys, digest, accessGranted: false };
}
//# sourceMappingURL=atelier-environment.js.map