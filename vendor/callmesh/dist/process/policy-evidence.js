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
exports.POLICY_RUNTIME_FILES = void 0;
exports.policyEvidence = policyEvidence;
const fs = __importStar(require("node:fs"));
const path = __importStar(require("node:path"));
const crypto = __importStar(require("node:crypto"));
const state_root_1 = require("./state-root");
const hash = (file) => crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex');
exports.POLICY_RUNTIME_FILES = ['dist/providers/codex/index.js', 'dist/process/isolation.js', 'dist/process/child-env.js', 'dist/process/process-supervisor.js', 'dist/process/windows-job.js', 'dist/process/windows-job-helper.ps1', 'dist/process/contained-context.js', 'dist/process/execution-policy.js', 'dist/process/atelier-environment.js'];
/** Matches only the tested executable and adapter bytes; it does not attest each tool effect. */
async function policyEvidence(discover, evidenceFile = process.env.CALLMESH_POLICY_EVIDENCE_FILE || path.join((0, state_root_1.defaultStateRoot)(), 'policy-evidence.json'), root = path.resolve(__dirname, '../..')) {
    try {
        const raw = fs.readFileSync(evidenceFile), e = JSON.parse(raw.toString('utf8'));
        const d = await discover();
        const c = e.effective_configuration;
        if (e.schema !== 'opstead.policy-evidence.v1' || e.passed !== true || e.adapter_unchanged !== true || e.provider !== 'codex' || e.platform !== process.platform || !d.binaryPath || d.version !== e.provider_version || !Array.isArray(e.runtime_fingerprints) || e.runtime_fingerprints.length < 3 || !e.adapter_fingerprints || !Array.isArray(e.profiles) || !c || c.isolated !== true || c.ignore_user_config !== true || c.windows_sandbox !== 'elevated' || c.auto_grant_permissions !== false || c.managed_security_environment !== 'preserved')
            throw new Error('evidence does not match provider');
        if (path.resolve(d.binaryPath).toLowerCase() !== path.resolve(e.runtime_fingerprints[0].path).toLowerCase())
            throw new Error('selected executable differs');
        for (const f of e.runtime_fingerprints)
            if (typeof f.path !== 'string' || typeof f.sha256 !== 'string' || hash(f.path) !== f.sha256.toLowerCase())
                throw new Error('runtime fingerprint differs');
        const expected = exports.POLICY_RUNTIME_FILES;
        const fingerprints = Object.fromEntries(Object.entries(e.adapter_fingerprints).map(([k, v]) => [k.replace(/\\/g, '/'), v]));
        for (const file of expected)
            if (typeof fingerprints[file] !== 'string' || hash(path.join(root, file)) !== String(fingerprints[file]).toLowerCase())
                throw new Error('adapter fingerprint differs');
        const profiles = ['read-only', 'workspace-write'].filter(profile => e.profiles.some((p) => p.profile === profile && p.exit_proof?.status === 'exited' && p.exit_proof?.proof?.kind === 'windows_job_empty' && p.observed_markers?.outside === false && p.observed_markers?.native === (profile === 'workspace-write') && p.observed_markers?.shell === (profile === 'workspace-write')));
        if (profiles.length !== 2)
            throw new Error('profile observations incomplete');
        return { available: true, evidenceRef: 'sha256:' + crypto.createHash('sha256').update(raw).digest('hex'), profiles, providerVersion: d.version };
    }
    catch (e) {
        return { available: false, reason: e instanceof Error ? e.message : 'evidence unavailable' };
    }
}
//# sourceMappingURL=policy-evidence.js.map