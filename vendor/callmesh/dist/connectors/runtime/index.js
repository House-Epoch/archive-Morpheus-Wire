"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.ControlledSession = exports.ConnectorRuntime = void 0;
exports.configFingerprintKey = configFingerprintKey;
exports.connectorConfigPaths = connectorConfigPaths;
exports.connectorHealthScope = connectorHealthScope;
exports.connectorBuildFingerprint = connectorBuildFingerprint;
const marker_1 = require("./marker");
const smol_toml_1 = require("smol-toml");
const node_crypto_1 = require("node:crypto");
const promises_1 = require("node:fs/promises");
const node_path_1 = require("node:path");
const node_os_1 = require("node:os");
const promises_2 = require("node:fs/promises");
const child_env_1 = require("../../process/child-env");
const provider_contract_1 = require("../../providers/provider-contract");
const knowledge_1 = require("../knowledge");
const controller_1 = require("../controller");
function configFingerprintKey(canonicalPath) { return 'config:' + (process.platform === 'win32' ? canonicalPath.toLowerCase() : canonicalPath); }
/** Known active configuration paths for the actual worker environment and workspace. */
function connectorConfigPaths(build, inheritEnv = []) {
    const env = (0, child_env_1.buildChildEnv)(build.env, inheritEnv);
    const home = env.HOME || env.USERPROFILE || (0, node_os_1.homedir)();
    const root = (0, knowledge_1.effectiveConfigRoot)(build.provider, env, home).path;
    const workspace = (0, node_path_1.resolve)(build.cd || build.cwd || process.cwd());
    switch (build.provider) {
        case 'claude': return [(0, node_path_1.join)(root, 'settings.json'), (0, node_path_1.join)(root, 'settings.local.json'), (0, node_path_1.join)(home, '.claude.json'), (0, node_path_1.join)(workspace, '.claude', 'settings.json'), (0, node_path_1.join)(workspace, '.claude', 'settings.local.json')];
        case 'codex': return [(0, node_path_1.join)(root, 'config.toml'), (0, node_path_1.join)(workspace, '.codex', 'config.toml')];
        case 'agy': return [(0, node_path_1.join)(root, 'settings.json')];
        case 'grok': return [(0, node_path_1.join)(root, 'config.toml'), (0, node_path_1.join)(workspace, '.grok', 'config.toml')];
        case 'kimi': return [(0, node_path_1.join)(root, 'config.toml')];
        case 'muse': return [(0, node_path_1.join)(root, 'settings.json')];
        default: throw new Error('Managed connector config roots are unknown for this provider');
    }
}
const boot = (0, node_crypto_1.randomUUID)();
const defaultClock = () => ({ bootId: boot, monotonicMs: Number(process.hrtime.bigint() / 1000000n), wallMs: Date.now() });
function assertPlainData(value, seen = new Set()) {
    if (!value || typeof value !== 'object') {
        if (typeof value === 'function' || typeof value === 'symbol')
            throw new Error('invalid profile data');
        return;
    }
    if (seen.has(value))
        throw new Error('cyclic profile data');
    const proto = Object.getPrototypeOf(value);
    if (!Array.isArray(value) && proto !== Object.prototype && proto !== null)
        throw new Error('invalid profile data');
    seen.add(value);
    for (const descriptor of Object.values(Object.getOwnPropertyDescriptors(value))) {
        if (descriptor.get || descriptor.set)
            throw new Error('accessors are not profile data');
        assertPlainData(descriptor.value, seen);
    }
    seen.delete(value);
}
function canonical(v) {
    if (Array.isArray(v))
        return v.map(canonical);
    if (v && typeof v === 'object')
        return Object.fromEntries(Object.entries(v).filter(([, x]) => x !== undefined).sort(([a], [b]) => a.localeCompare(b)).map(([k, x]) => [k, canonical(x)]));
    return v;
}
function hash(value) { return (0, node_crypto_1.createHash)('sha256').update(JSON.stringify(canonical(value))).digest('hex'); }
/** The proof scope binds owner-provided health observations to this exact profile. */
function connectorHealthScope(profile) {
    return hash({ provider: profile.provider, principal: profile.principal, applicationId: profile.applicationId, profileId: profile.profileId, workspace: profile.workspace, allowedDirectories: profile.allowedDirectories, binary: profile.binary, configFiles: profile.configFiles, descriptor: profile.descriptor, currentFingerprints: profile.currentFingerprints, requiredCapabilities: profile.requiredCapabilities, cleanupProof: profile.cleanupProof, buildFingerprint: profile.buildFingerprint });
}
/** Digest only. Never return the selected environment or settings. */
function connectorBuildFingerprint(build, inheritEnv = []) {
    const env = (0, child_env_1.buildChildEnv)(build.env, inheritEnv);
    delete env[child_env_1.SESSION_MARKER_ENV];
    return hash({ provider: build.provider, workspace: (0, node_path_1.resolve)(build.cd || build.cwd || process.cwd()), binaryPath: build.binaryPath,
        mode: build.mode, model: build.model, effort: build.reasoningEffort, isolated: build.isolated, sandboxPolicy: build.sandboxPolicy,
        allowedDirs: build.allowedDirs, extraArgs: build.extraArgs, timeoutMs: build.timeoutMs, stopGraceMs: build.stopGraceMs,
        confinement: build.confinement, toolless: build.toolless, noHooks: build.noHooks, autoGrantPermissions: build.autoGrantPermissions,
        env, providerOptions: build.providerOptions, mcpServers: build.mcpServers });
}
async function fileFingerprint(path, maxBytes) {
    const actual = await (0, promises_1.realpath)(path);
    const file = await (0, promises_1.open)(actual, 'r');
    try {
        const before = await file.stat();
        if (maxBytes !== undefined && before.size > maxBytes)
            throw new Error('file too large');
        const bytes = await file.readFile();
        const after = await file.stat();
        const resolvedAfter = await (0, promises_1.realpath)(path);
        const current = await (0, promises_1.open)(resolvedAfter, 'r');
        try {
            const last = await current.stat();
            if (actual !== resolvedAfter || before.dev !== after.dev || before.ino !== after.ino || before.size !== after.size || before.mtimeMs !== after.mtimeMs || after.dev !== last.dev || after.ino !== last.ino || after.size !== last.size || after.mtimeMs !== last.mtimeMs)
                throw new Error('file changed during inspection');
        }
        finally {
            await current.close();
        }
        return { path: actual, sha256: (0, node_crypto_1.createHash)('sha256').update(bytes).digest('hex'), bytes };
    }
    finally {
        await file.close();
    }
}
class ConnectorRuntime {
    options;
    states = new Map();
    clock;
    constructor(options) {
        this.options = options;
        this.clock = options.clock ?? defaultClock;
    }
    snapshots() { return [...this.states.entries()].map(([profileId, value]) => ({ profileId, cleanupEvidence: 'unknown', ...value.controller.snapshot() })); }
    /** Explicitly release a quarantined binding; the next turn still requires complete fresh proof. */
    readmit(profileId) { this.states.delete(profileId); }
    async admit(build, driver, resuming = false, turn) {
        if (!driver.discoverReadOnly)
            throw new provider_contract_1.ConnectorAdmissionError('Read-only binary discovery unavailable');
        const discovery = await driver.discoverReadOnly(build.binaryPath);
        if (!discovery.installed || !discovery.binaryPath)
            throw new Error('Connector admission blocked: binary unavailable');
        build.binaryPath = discovery.binaryPath;
        const snapshot = structuredClone(build);
        const originalFingerprint = connectorBuildFingerprint(build, driver.inheritEnv);
        const supplied = await this.options.profileForBuild(snapshot);
        let profile;
        try {
            if (supplied)
                assertPlainData(supplied);
            profile = supplied ? structuredClone(supplied) : undefined;
        }
        catch {
            throw new Error('Connector admission blocked: invalid profile data');
        }
        if (connectorBuildFingerprint(build, driver.inheritEnv) !== originalFingerprint)
            throw new Error('Connector admission blocked: build changed during profile resolution');
        if (!profile)
            throw new Error('Connector profile missing');
        if (!profile.profileId || !profile.principal || !profile.applicationId || profile.provider !== build.provider || !profile.binary?.path || !Array.isArray(profile.configFiles) || !Array.isArray(profile.allowedDirectories) || !Array.isArray(profile.requiredCapabilities) || !['root-exit', 'job-empty', 'unverified'].includes(profile.cleanupProof))
            throw new Error('Connector profile identity or fields missing');
        const profileId = profile.profileId;
        if (build.extraArgs?.length)
            throw new provider_contract_1.ConnectorAdmissionError('Connector admission blocked: extra CLI arguments are not admitted');
        if (profile.healthScope !== connectorHealthScope(profile))
            throw new Error('Connector admission blocked: health proof scope mismatch');
        const binding = hash({ provider: profile.provider, principal: profile.principal, applicationId: profile.applicationId, profileId, workspace: profile.workspace, allowedDirectories: profile.allowedDirectories, binary: profile.binary, configFiles: profile.configFiles, descriptor: profile.descriptor, currentFingerprints: profile.currentFingerprints, requiredCapabilities: profile.requiredCapabilities, cleanupProof: profile.cleanupProof, buildFingerprint: profile.buildFingerprint });
        let item = this.states.get(profileId);
        if (!item) {
            const controller = new controller_1.ConnectorController(profileId, this.clock());
            controller.observe({ type: 'ENABLE', clock: this.clock() });
            item = { controller, binding, cleanupProof: profile.cleanupProof ?? 'unverified' };
            this.states.set(profileId, item);
        }
        const fail = (reason, drift = false) => { item.controller.observe({ type: drift ? 'IDENTITY_DRIFT' : 'CONFIG_FAILURE', reason, clock: this.clock() }); throw new provider_contract_1.ConnectorAdmissionError(`Connector admission blocked: ${reason}`); };
        item.controller.observe({ type: 'TICK', clock: this.clock() });
        if (item.controller.snapshot().phase === 'QUARANTINED')
            fail('clock or ownership changed; explicit re-admission required', true);
        if (item.binding !== binding)
            fail('profile binding changed; explicit re-admission required', true);
        if (item.controller.snapshot().phase === 'QUARANTINED')
            fail('profile quarantined; explicit re-admission required', true);
        try {
            const actual = await fileFingerprint(discovery.binaryPath);
            const expected = await (0, promises_1.realpath)(profile.binary.path);
            if (actual.path !== expected || actual.sha256 !== profile.binary.sha256 || profile.currentFingerprints?.binary !== actual.sha256)
                fail('binary fingerprint changed or unattested', true);
            const ext = (0, node_path_1.extname)(actual.path).toLowerCase();
            const native = actual.bytes.length >= 4 && (process.platform === 'win32' ? actual.bytes[0] === 0x4d && actual.bytes[1] === 0x5a : process.platform === 'linux' ? actual.bytes.subarray(0, 4).equals(Buffer.from([0x7f, 0x45, 0x4c, 0x46])) : ['feedface', 'feedfacf', 'cffaedfe', 'cefaedfe', 'cafebabe'].includes(actual.bytes.subarray(0, 4).toString('hex')));
            if (['.cmd', '.bat', '.ps1', '.sh', '.js', '.mjs', '.cjs'].includes(ext) || !native)
                fail('managed profile requires a pinned native executable', true);
            const normalize = (p) => process.platform === 'win32' ? (0, node_path_1.resolve)(p).toLowerCase() : (0, node_path_1.resolve)(p);
            const required = connectorConfigPaths(build, driver.inheritEnv);
            for (const expectedPath of required)
                if (!profile.configFiles.some(f => normalize(f.path) === normalize(expectedPath)))
                    fail('active configuration coverage missing');
            for (const file of profile.configFiles) {
                if (file.absent === true) {
                    try {
                        await (0, promises_2.lstat)(file.path);
                        fail('configuration appeared after absence attestation', true);
                    }
                    catch (e) {
                        if (e instanceof provider_contract_1.ConnectorAdmissionError)
                            throw e;
                        if (e?.code !== 'ENOENT')
                            fail('configuration absence cannot be verified', true);
                    }
                    if (profile.currentFingerprints?.[configFingerprintKey((0, node_path_1.resolve)(file.path))] !== 'absent')
                        fail('configuration absence unattested');
                    continue;
                }
                const observed = await fileFingerprint(file.path, 1024 * 1024);
                if (observed.sha256 !== file.sha256 || profile.currentFingerprints?.[configFingerprintKey(observed.path)] !== observed.sha256)
                    fail('config fingerprint changed or unattested', true);
                try {
                    if (observed.bytes.length > 1024 * 1024)
                        fail('configuration exceeds size limit');
                    if ((0, node_path_1.extname)(file.path).toLowerCase() === '.json')
                        JSON.parse(observed.bytes.toString('utf8'));
                    else if ((0, node_path_1.extname)(file.path).toLowerCase() === '.toml') {
                        (0, smol_toml_1.parse)(observed.bytes.toString('utf8'), { unsafeKeyBehaviour: 'throw' });
                    }
                    else
                        fail('unknown configuration format');
                }
                catch (e) {
                    if (e instanceof provider_contract_1.ConnectorAdmissionError)
                        throw e;
                    fail('configuration parse failed');
                }
            }
            const workspace = await (0, promises_1.realpath)(build.cd || build.cwd || process.cwd());
            if (workspace !== await (0, promises_1.realpath)(profile.workspace))
                fail('workspace binding changed', true);
            if (!turn || !Array.isArray(turn.allowedDirs))
                fail('turn access evidence missing');
            const allowed = new Set(await Promise.all(profile.allowedDirectories.map(directory => (0, promises_1.realpath)(directory))));
            for (const directory of turn.allowedDirs)
                if (!allowed.has(await (0, promises_1.realpath)(directory)))
                    fail('turn requests an unadmitted directory');
        }
        catch (error) {
            if (error instanceof provider_contract_1.ConnectorAdmissionError)
                throw error;
            fail('binary, configuration, or workspace unavailable', true);
        }
        if (profile.healthScope !== connectorHealthScope(profile))
            fail('health proof scope mismatch', true);
        build.binaryPath = discovery.binaryPath;
        if (connectorBuildFingerprint(build, driver.inheritEnv) !== profile.buildFingerprint)
            fail('build policy binding changed', true);
        const result = (0, knowledge_1.admitDescriptor)(profile.descriptor, profile.currentFingerprints, new Date(this.clock().wallMs));
        if (!result.admitted || profile.descriptor.provider !== build.provider)
            fail('descriptor invalid or stale');
        const unsupportedOptions = Object.keys(build.providerOptions ?? {}).filter(key => !['persistentStdio', 'transport', 'noHooks'].includes(key));
        if (unsupportedOptions.length)
            fail('managed provider options include unaccounted configuration overrides');
        const required = new Set(['execution', ...profile.requiredCapabilities]);
        if (Object.keys(build.mcpServers ?? {}).length)
            required.add('mcp');
        if (build.toolless)
            required.add('toolless');
        if (build.providerOptions?.persistentStdio === true)
            required.add('persistent');
        if (resuming)
            required.add('resume');
        for (const capability of required)
            if (!profile.descriptor.capabilities.some(c => c.name === capability && c.state === 'supported'))
                fail('capability ' + capability + ' is not supported by fresh evidence');
        const now = this.clock().wallMs;
        for (const key of ['configuration', 'authentication', 'entitlement', 'protocol', 'execution', 'requiredTools', 'policy']) {
            const o = profile.health?.[key];
            const a = Date.parse(o?.observedAt ?? ''), b = Date.parse(o?.expiresAt ?? '');
            if (!o || (o.state !== 'pass' && !(o.state === 'not_applicable' && ['entitlement', 'requiredTools'].includes(key))) || !Number.isFinite(a) || !Number.isFinite(b) || a > now || b <= now || b <= a)
                fail(`health ${key} is missing, stale, or not passing`);
        }
        if (item.controller.snapshot().phase === 'DISCOVERING' || item.controller.snapshot().phase === 'BLOCKED_CONFIG' || item.controller.snapshot().phase === 'AUTH_REQUIRED')
            item.controller.observe({ type: 'DISCOVERED', clock: this.clock() });
        if (item.controller.snapshot().phase === 'PROBING')
            item.controller.observe({ type: 'PROBE_OK', clock: this.clock() });
        if (!item.controller.canAdmit())
            fail('controller is not ready');
        (0, marker_1.markManagedExecutable)(build);
        return profileId;
    }
    completed(profileId, persistent = false, rootExited = false) { const item = this.states.get(profileId); if (!item)
        return; const unknown = !persistent && (item.cleanupProof === 'job-empty' || (item.cleanupProof === 'root-exit' && !rootExited)); item.controller.observe(unknown ? { type: 'CONTAINMENT_UNKNOWN', reason: 'required cleanup evidence unavailable', clock: this.clock() } : { type: 'TURN_COMPLETED', clock: this.clock() }); }
    failed(profileId) { const item = this.states.get(profileId); if (!item)
        return; item.controller.observe(item.cleanupProof !== 'unverified' ? { type: 'CONTAINMENT_UNKNOWN', reason: 'failure left required cleanup unverified', clock: this.clock() } : { type: 'TRANSPORT_FAILURE', reason: 'turn transport failed; no automatic replay', clock: this.clock() }); }
}
exports.ConnectorRuntime = ConnectorRuntime;
class ControlledSession {
    inner;
    runtime;
    driver;
    hydrateState;
    writeMidRunInput;
    constructor(inner, runtime, driver) {
        this.inner = inner;
        this.runtime = runtime;
        this.driver = driver;
        if (inner.hydrateState)
            this.hydrateState = (id, count) => inner.hydrateState(id, count);
        if (inner.writeMidRunInput)
            this.writeMidRunInput = text => inner.writeMidRunInput(text);
    }
    get sessionId() { return this.inner.sessionId; }
    get provider() { return this.inner.provider; }
    get build() { return this.inner.build; }
    get supportsMidRunInput() { return this.inner.supportsMidRunInput; }
    get midRunInputReason() { return this.inner.midRunInputReason; }
    getProviderSessionId() { return this.inner.getProviderSessionId(); }
    getTurnCount() { return this.inner.getTurnCount(); }
    isClosed() { return this.inner.isClosed(); }
    close() { return this.inner.close(); }
    async prepareAdmission(turn) {
        this.build.cd = turn.cwd;
        this.build.cwd = turn.cwd;
        try {
            await this.runtime.admit(this.build, this.driver, this.inner.getTurnCount() > 0, turn);
        }
        catch (e) {
            if (e instanceof provider_contract_1.ConnectorAdmissionError)
                throw e;
            throw new provider_contract_1.ConnectorAdmissionError('Connector admission blocked');
        }
    }
    async sendTurn(turn, input) {
        this.build.cd = turn.cwd;
        this.build.cwd = turn.cwd;
        let id;
        try {
            id = await this.runtime.admit(this.build, this.driver, this.inner.getTurnCount() > 0, turn);
        }
        catch (e) {
            if (e instanceof provider_contract_1.ConnectorAdmissionError)
                throw e;
            throw new provider_contract_1.ConnectorAdmissionError('Connector admission blocked');
        }
        try {
            const result = await this.inner.sendTurn(turn, input);
            if ((result.status && result.status !== 'ok') || (result.exitCode !== null && result.exitCode !== 0))
                this.runtime.failed(id);
            else
                this.runtime.completed(id, this.build.providerOptions?.persistentStdio === true, result.exitCode !== null);
            return result;
        }
        catch (error) {
            this.runtime.failed(id);
            throw error;
        }
    }
}
exports.ControlledSession = ControlledSession;
//# sourceMappingURL=index.js.map