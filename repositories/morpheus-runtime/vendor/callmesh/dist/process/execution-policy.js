"use strict";
var __importDefault = (this && this.__importDefault) || function (mod) {
    return (mod && mod.__esModule) ? mod : { "default": mod };
};
Object.defineProperty(exports, "__esModule", { value: true });
exports.EXECUTION_POLICY_SCHEMA = void 0;
exports.resolveExecutionPolicy = resolveExecutionPolicy;
const registry_1 = require("../ops/registry");
const execution_policy_schema_json_1 = __importDefault(require("./execution-policy.schema.json"));
const atelier_environment_1 = require("./atelier-environment");
/** Generated from the shared Opstead contract catalog. */
exports.EXECUTION_POLICY_SCHEMA = execution_policy_schema_json_1.default;
function resolveExecutionPolicy(raw, args) {
    if (raw === undefined)
        return undefined;
    const problem = (0, registry_1.checkSchema)(raw, exports.EXECUTION_POLICY_SCHEMA, 'executionPolicy');
    if (problem)
        throw new registry_1.OperationError('invalid_input', problem);
    const p = raw;
    if (!['read-only', 'workspace-write'].includes(p.sandboxPolicy) || p.confinement !== 'os-sandbox')
        throw new registry_1.OperationError('capability_unavailable', 'this profile requires Codex native read-only or workspace-write and os-sandbox');
    if (args.provider !== 'codex')
        throw new registry_1.OperationError('capability_unavailable', 'executionPolicy currently supports only the Codex native sandbox');
    for (const field of ['availableTools', 'readRoots', 'writeRoots', 'network'])
        if (p[field] !== undefined)
            throw new registry_1.OperationError('capability_unavailable', `executionPolicy.${field} is not enforced by this profile`);
    const environment = p.toolBindings === undefined ? undefined : (0, atelier_environment_1.resolveAtelierEnvironment)(p.toolBindings, args.env, args.cd);
    if (args.env !== undefined && !environment)
        throw new registry_1.OperationError('capability_unavailable', 'executionPolicy requires a declared supported environment binding');
    for (const field of ['media', 'mcpServers']) {
        const value = args[field];
        if (value !== undefined && !(Array.isArray(value) && value.length === 0))
            throw new registry_1.OperationError('capability_unavailable', `executionPolicy cannot safely combine with ${field}`);
    }
    if (args.isolated === false || args.toolless === true || args.autoGrantPermissions === true)
        throw new registry_1.OperationError('invalid_input', 'executionPolicy conflicts with requested access switches');
    if (args.sandboxPolicy !== undefined && args.sandboxPolicy !== p.sandboxPolicy)
        throw new registry_1.OperationError('invalid_input', 'executionPolicy conflicts with sandboxPolicy');
    if (args.confinement !== undefined && args.confinement !== p.confinement)
        throw new registry_1.OperationError('invalid_input', 'executionPolicy conflicts with confinement');
    if (p.processLimits && args.maxDurationSeconds !== undefined && args.maxDurationSeconds !== p.processLimits.maxDurationSeconds)
        throw new registry_1.OperationError('invalid_input', 'executionPolicy conflicts with maxDurationSeconds');
    return { requested: JSON.parse(JSON.stringify(p)), effective: { policyRef: p.policyRef, revision: p.revision, sandboxPolicy: p.sandboxPolicy, confinement: 'os-sandbox', isolated: true, toolless: false, autoGrantPermissions: false, ...(environment ? { toolBindings: p.toolBindings, environmentBindings: environment } : {}), ...(p.processLimits ? { processLimits: p.processLimits } : {}) }, evidence: { sandbox: 'codex-native-switch-unverified', isolation: 'codex-driver-switch-unverified', ...(environment ? { environmentBindings: 'validated-scalar-assignment-no-access-grant' } : {}), ...(p.processLimits ? { processLimits: 'engine-timeout-unverified' } : {}) } };
}
//# sourceMappingURL=execution-policy.js.map