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
exports.CallmeshRouter = void 0;
const outcome_js_1 = require("./process/outcome.js");
const child_env_js_1 = require("./process/child-env.js");
const isolation_js_1 = require("./process/isolation.js");
const confinement_js_1 = require("./process/confinement.js");
const access_1 = require("./process/access");
const crypto = __importStar(require("crypto"));
const stop_contract_1 = require("./process/stop-contract");
const tracked_session_driver_1 = require("./core/tracked-session-driver");
const turn_runner_1 = require("./core/turn-runner");
const claude_1 = require("./providers/claude");
const codex_1 = require("./providers/codex");
const agy_1 = require("./providers/agy");
const grok_1 = require("./providers/grok");
const kimi_1 = require("./providers/kimi");
const muse_1 = require("./providers/muse");
const registry_1 = require("./builds/registry");
const media_manager_1 = require("./media/media-manager");
const interaction_composer_1 = require("./core/interaction-composer");
const conversational_session_1 = require("./core/conversational-session");
const maintenance_manager_1 = require("./maintenance/maintenance-manager");
const communication_hub_1 = require("./hub/communication-hub");
const programmable_handler_1 = require("./hub/programmable-handler");
const driver_schema_1 = require("./providers/driver-schema");
const resolve_1 = require("./selection/resolve");
const profiles_1 = require("./selection/profiles");
const runtime_1 = require("./connectors/runtime");
const knowledge_1 = require("./connectors/knowledge");
const health_1 = require("./connectors/health");
class CallmeshRouter {
    providers = new Map();
    builtInIds = new Set();
    maintainedProviders = new Set();
    builds;
    mediaManager;
    composer;
    hub;
    handler;
    activeSessions = new Map();
    sessionDrivers = new WeakMap();
    stoppedListeners = new Set();
    options;
    connectorRuntime;
    constructor(options = {}) {
        this.options = options;
        this.connectorRuntime = options.connectorControl ? new runtime_1.ConnectorRuntime(options.connectorControl) : undefined;
        this.builds = new registry_1.CallingBuildRegistry(true);
        this.mediaManager = new media_manager_1.MediaPathManager(options.mediaStagingDir);
        this.composer = new interaction_composer_1.InteractionComposer(this.mediaManager);
        this.hub = new communication_hub_1.CommunicationHub(this, options.hubDir);
        this.handler = new programmable_handler_1.ProgrammableHandler(this, this.hub);
        // Register decoupled per-provider drivers
        const builtIn = { source: 'builtin' };
        this.registerProvider(new claude_1.ClaudeProviderDriver(), builtIn);
        this.registerProvider(new codex_1.CodexProviderDriver(), builtIn);
        this.registerProvider(new agy_1.AgyProviderDriver(), builtIn);
        this.registerProvider(new grok_1.GrokProviderDriver(), builtIn);
        this.registerProvider(new kimi_1.KimiProviderDriver(), builtIn);
        this.registerProvider(new muse_1.MuseProviderDriver(), builtIn);
        if (options.builds) {
            for (const build of options.builds) {
                this.builds.register(build);
            }
        }
        // Runtime extensions register after the built-ins and can never replace one. A broken extension is reported,
        // not thrown, so it cannot stop callmesh from starting.
        if (options.extensions !== false) {
            const { loadExtensions } = require('./extensions/extension-loader');
            this.extensionReport = loadExtensions(this, options.extensions || {});
        }
    }
    /** What the last extension load found: drivers registered, and folders that failed with the reason. */
    extensionReport = {
        loaded: [],
        failed: [],
    };
    /**
     * The one way a driver is registered (built-in, extension or direct call). The driver is validated against the
     * versioned driver schema first (src/providers/driver-schema.ts) and refused, with every problem named, when it does
     * not fit. An id that is already registered is refused unless `options.replace` is true. A built-in id is
     * refused for an extension even with `replace`.
     */
    registerProvider(driver, options = {}) {
        const source = options.source ?? 'direct';
        const problems = (0, driver_schema_1.driverContractProblems)(driver);
        if (problems.length) {
            const id = typeof driver?.provider === 'string' ? driver.provider : '(no id)';
            throw new Error(`Driver '${id}' was not registered: ${problems[0]}${problems.length > 1 ? ` (+${problems.length - 1} more: ${problems.slice(1).join('; ')})` : ''}`);
        }
        const id = driver.provider;
        if (this.providers.has(id)) {
            if (source === 'extension' && this.builtInIds.has(id)) {
                throw new Error(`Driver '${id}' was not registered: '${id}' is a built-in id and an extension can never replace a built-in`);
            }
            if (!options.replace) {
                throw new Error(`Driver '${id}' was not registered: id '${id}' is already registered (pass { replace: true } to replace it)`);
            }
        }
        this.providers.set(id, driver);
        if (source === 'builtin')
            this.builtInIds.add(id);
    }
    inspectConnector(provider) {
        this.getProvider(provider);
        const pack = (0, knowledge_1.loadKnowledgePack)(process.cwd());
        return { provider, descriptor: pack.descriptors.find(d => d.provider === provider), issues: pack.issues, runtime: this.connectorRuntime ? this.connectorRuntime.snapshots() : [], management: this.connectorRuntime ? 'managed' : 'unmanaged' };
    }
    assessConnectorHealth(provider) { return (0, health_1.assessConnector)(this.getProvider(provider)); }
    connectorRuntimeSnapshots() { return this.connectorRuntime?.snapshots() ?? []; }
    readmitConnectorProfile(profileId) { if (!this.connectorRuntime)
        throw new Error('Connector control is not configured'); this.connectorRuntime.readmit(profileId); }
    /** Whether `id` is one of the drivers callmesh itself registers at start (an extension can never replace these). */
    isBuiltInProvider(id) {
        return this.builtInIds.has(id);
    }
    /**
     * Retrieves the decoupled driver for a specific provider ('claude' | 'codex' | 'agy' | 'grok' | 'kimi' | 'muse').
     */
    /** Every registered provider id: the built-ins plus any extension, in registration order. */
    listProviders() {
        return Array.from(this.providers.keys());
    }
    assertRequestedTransport(build) {
        const driver = this.getProvider(build.provider);
        if (Object.keys(build.mcpServers ?? {}).length && !(driver.mcpCapable ?? ['claude', 'codex'].includes(build.provider)))
            throw new Error('Requested per-call MCP is unsupported by this adapter');
        if (build.providerOptions?.persistentStdio === true && (build.mode !== 'conversational' || !['claude', 'agy'].includes(build.provider)))
            throw new Error('Requested persistent stdio is unsupported by this adapter');
        const transport = build.providerOptions?.transport;
        if (transport !== undefined && transport !== 'per-turn' && !(transport === 'persistent-stdio' && build.providerOptions?.persistentStdio === true && ['claude', 'agy'].includes(build.provider)))
            throw new Error('Requested connector transport is unsupported by this adapter');
    }
    /** Whether a provider can really be held to text-only work (`toolless: true`). */
    supportsToolless(provider) {
        const driver = this.providers.get(provider);
        if (!driver)
            return false;
        return driver.supportsToolless ?? isolation_js_1.TOOLLESS_CAPABLE.includes(provider);
    }
    /** Whether a provider's CLI has an option for the reasoning effort level. */
    supportsEffort(provider) {
        return this.providers.get(provider)?.supportsEffort === true;
    }
    /**
     * An effort level is a preference, not a safety control: for a provider that cannot take it, the call goes ahead
     * without it. The level is removed from the build here, so no driver ever sees it.
     */
    dropUnsupportedEffort(build) {
        if (build.reasoningEffort && !this.supportsEffort(build.provider))
            delete build.reasoningEffort;
    }
    catalogMemo = new Map();
    /** The live model list of a connector whose reasoning levels come from it; undefined for any other, or when it cannot be had. Remembered for five minutes. */
    async selectionCatalog(provider, binaryPath) {
        if (!profiles_1.PROFILES[provider]?.levels.fromCatalog)
            return undefined;
        const key = `${provider}|${binaryPath ?? ''}`;
        const hit = this.catalogMemo.get(key);
        if (hit && Date.now() - hit.at < 300_000)
            return hit.models;
        let models;
        try {
            if (this.options.selectionCatalog)
                models = await this.options.selectionCatalog(provider, binaryPath);
            else {
                const driver = this.providers.get(provider);
                models = driver?.listModels ? (await driver.listModels(binaryPath)).models : undefined;
            }
        }
        catch {
            models = undefined;
        }
        this.catalogMemo.set(key, { at: Date.now(), models });
        return models;
    }
    /** The remembered live model list of a connector, for the doors that resolve without waiting (room members); undefined when none is remembered. */
    selectionCatalogSnapshot(provider, binaryPath) {
        return this.catalogMemo.get(`${provider}|${binaryPath ?? ''}`)?.models;
    }
    /** Reads and remembers the live model list of a connector whose levels come from it, so the next synchronous resolution can use it. */
    async warmSelectionCatalog(provider, binaryPath) {
        await this.selectionCatalog(provider, binaryPath);
    }
    /**
     * The one resolver every door uses: the owner's words (exact model or family and weight, effort low|normal|high, or a
     * program's own level as nativeEffort), layered call > preset > saved name > connector defaults, become the program's
     * own model id and level, with a receipt. See src/selection/resolve.ts.
     */
    async resolveSelection(provider, layers, opts = {}) {
        const catalog = await this.selectionCatalog(provider, opts.binaryPath);
        return (0, resolve_1.resolveSelection)({ connector: provider, layers, catalog });
    }
    /**
     * A copy of a registered build with the caller's words applied on top: the build's own model, level and selection are the
     * operation preset, the call's words win field by field. Used by dispatch. With no words given the build is returned as it is.
     */
    async withCallSelection(build, call) {
        if (!call || Object.keys(call).length === 0)
            return build;
        const preset = (0, resolve_1.selectionFrom)({
            ...(build.model !== undefined ? { model: build.model } : {}),
            ...(build.reasoningEffort !== undefined ? { nativeEffort: build.reasoningEffort } : {}),
            ...build.selection,
        });
        const res = await this.resolveSelection(build.provider, { call, preset }, { binaryPath: build.binaryPath });
        const out = { ...build, model: res.model, selectionReceipt: res.receipt, selectionContract: 1 };
        out.reasoningEffort = res.effort.binding === 'option' || res.effort.binding === 'config' ? res.effort.native : undefined;
        delete out.selection;
        return out;
    }
    /**
     * Resolves `build.selection` (when there is one) into the build's native model and level, records the receipt and removes
     * the request, so a build that is stored and reopened later is never resolved a second time. A build without a selection
     * is launched as given.
     */
    async applySelection(build) {
        if (!build.selection)
            return;
        const request = { ...(0, resolve_1.selectionFrom)(build.selection) };
        if (request.model === undefined && build.model !== undefined)
            request.model = build.model;
        if (request.effort === undefined && request.nativeEffort === undefined && build.reasoningEffort !== undefined)
            request.nativeEffort = build.reasoningEffort;
        const res = await this.resolveSelection(build.provider, { call: (0, resolve_1.selectionFrom)(request) }, { binaryPath: build.binaryPath });
        build.model = res.model;
        build.reasoningEffort = res.effort.binding === 'option' || res.effort.binding === 'config' ? res.effort.native : undefined;
        build.selectionReceipt = res.receipt;
        build.selectionContract = 1;
        delete build.selection;
    }
    /**
     * Every process the engine starts declares itself (see process/child-env.ts). A room or job layer
     * that already stamped its own `<room-or-job id>:<member>` value keeps it; anything else is stamped
     * from the build here, the one choke point every call and session passes through.
     */
    stampSessionMarker(build) {
        const existing = build.env?.[child_env_js_1.SESSION_MARKER_ENV];
        if (typeof existing === 'string' && existing.trim())
            return;
        build.env = (0, child_env_js_1.stampSessionMarker)(build.env, `${build.id}:${build.provider}`);
    }
    /** A tools-off request must really be tools-off: refuse it for a provider whose CLI cannot be held to it. */
    assertToollessHonoured(build) {
        if (build.toolless && !this.supportsToolless(build.provider)) {
            throw Object.assign(new Error(`'${build.provider}' cannot run tools-off: its command-line tool has no switch that removes its tools. ` +
                `Run it without toolless, or use a provider that supports it (${this.listProviders().filter((id) => this.supportsToolless(id)).join(', ')}).`), { code: 'unsupported_confinement' });
        }
    }
    /** The `access` receipt of a build on its driver: the level asked for and in force, how it is held, whether prompts are skipped, MCP server names. */
    describeAccess(build) {
        return (0, access_1.describeAccess)(build, this.getProvider(build.provider), this.supportsToolless(build.provider));
    }
    /**
     * Refuses, before anything is admitted or launched, a build whose tools-off, confinement or sandbox request its driver
     * cannot hold exactly (unsupported_confinement). A door that admits work for later (a job) asks this at admission.
     */
    assertAccessHonoured(build) {
        this.assertRequestedTransport(build);
        this.assertToollessHonoured(build);
        this.assertConfinementHonoured(build);
    }
    /** Refuses a call or session when the driver cannot satisfy the requested confinement or sandbox policy (R8). */
    assertConfinementHonoured(build) {
        const driver = this.getProvider(build.provider);
        if (build.confinement) {
            (0, confinement_js_1.assertConfinement)(driver, build.confinement);
        }
        // read-only is checked whatever the driver declares: a driver that says nothing cannot hold it either
        if (build.sandboxPolicy && (driver.confinement !== undefined || build.sandboxPolicy === 'read-only')) {
            (0, confinement_js_1.assertConfinement)(driver, build.sandboxPolicy, { toolless: build.toolless === true && this.supportsToolless(build.provider) });
        }
    }
    getProvider(provider) {
        const driver = this.providers.get(provider);
        if (!driver) {
            throw new Error(`Provider '${provider}' is not registered. Registered: ${this.listProviders().join(', ')}. To add one, run: callmesh extension playbook`);
        }
        return driver;
    }
    /** Asks one provider's own tool for its family's model list. */
    async listModels(provider) {
        const driver = this.getProvider(provider);
        if (typeof driver.listModels !== 'function') {
            throw new Error(`'${provider}' does not report its models yet; add listModels to its driver (callmesh extension playbook, step: Model list)`);
        }
        return driver.listModels();
    }
    /**
     * Registers a custom CallingBuild (system instruction, operation framing, mode, provider, permissions).
     */
    registerBuild(build) {
        return this.builds.register(build);
    }
    /**
     * Auto-detects installation location and version for a single provider across Windows, macOS, and Linux.
     */
    async discoverProvider(provider, customBinaryPath) {
        return this.getProvider(provider).discover(customBinaryPath);
    }
    /**
     * Auto-detects all 6 providers ('claude', 'codex', 'agy', 'grok', 'kimi', 'muse') across common OS install locations & PATH.
     */
    /** Providers supported in the product: all six are detect-or-install options. */
    static ACTIVE_PROVIDERS = ['claude', 'codex', 'agy', 'grok', 'kimi', 'muse'];
    /**
     * Responsive provider status for the app button: not_installed -> INSTALL,
     * needs_auth -> AUTHORIZE, connected -> CONNECTED / MANAGE.
     */
    async statusAll() {
        const out = {};
        await Promise.all(this.listProviders().map(async (id) => { out[id] = await this.status(id); }));
        return out;
    }
    /** One provider's button state, read fresh from the machine (never cached). */
    async status(id) {
        const driver = this.getProvider(id);
        const d = await driver.discover();
        const mcp = driver.mcpCapable ?? CallmeshRouter.MCP_CAPABLE.includes(id);
        const effort = driver.supportsEffort === true;
        if (!d.installed)
            return { provider: id, name: driver.displayName, state: 'not_installed', mcp, effort };
        let auth = { authenticated: false, detail: '' };
        try {
            auth = await driver.checkAuth(d.binaryPath);
        }
        catch (e) {
            auth.detail = String(e?.message || e);
        }
        return { provider: id, name: driver.displayName, state: auth.authenticated ? 'connected' : 'needs_auth', mcp, effort, binaryPath: d.binaryPath, version: d.version, detail: auth.detail.slice(0, 300) };
    }
    /**
     * CLIs that can load MCP servers for a single call without touching the user's own CLI configuration
     * (Claude: --mcp-config; Codex: -c mcp_servers.*). Antigravity and Grok only manage MCP through persistent config
     * commands, and Kimi has no MCP option, so they serve tool-free work (e.g. Stage 1) but not tool-driven chat yet.
     */
    static MCP_CAPABLE = ['claude', 'codex'];
    /**
     * INSTALL button: runs the CLI's official installer only on this explicit call (never in the background), then
     * continues straight into authorization when the install succeeded. Returns the fresh state either way.
     */
    async install(id, opts = {}) {
        const report = await this.ensureReady(id, { autoInstall: true, autoUpdate: false, autoLogin: false, onProgress: opts.onProgress });
        let st = await this.status(id);
        if (st.state === 'needs_auth' && opts.authorize !== false)
            st = await this.authorize(id, opts);
        return { ...st, ...(report.error ? { output: report.error } : {}) };
    }
    /** AUTHORIZE button: the CLI's own browser sign-in (its persisted session); no API keys. Returns the fresh state. */
    async authorize(id, opts = {}) {
        const r = await this.loginProvider(id, { openBrowser: true, onProgress: opts.onProgress, onAuthPrompt: opts.onAuthPrompt });
        return { ...(await this.status(id)), authUrl: r.authUrl, deviceCode: r.deviceCode };
    }
    async discoverAll() {
        const ids = this.listProviders();
        const entries = await Promise.all(ids.map(async (id) => [id, await this.discoverProvider(id)]));
        return Object.fromEntries(entries);
    }
    /**
     * Runs automatic maintenance for a provider:
     * - Locates installation across common Mac/Windows/Linux paths
     * - Installs if missing (when `autoInstall !== false`)
     * - Runs update command (when `autoUpdate !== false`; if already up to date, reports `alreadyUpToDate: true` and continues)
     * - Verifies auth and runs browser login confirmation if requested (`autoLogin: true`)
     */
    async ensureReady(provider, options, customBinaryPath) {
        const driver = this.getProvider(provider);
        const report = await (0, maintenance_manager_1.ensureProviderMaintained)(driver, options || this.options.defaultMaintenanceOptions, customBinaryPath);
        if (report.ready) {
            this.maintainedProviders.add(provider);
        }
        return report;
    }
    /**
     * Runs `ensureReady` across all (or a subset of) providers.
     */
    async maintainAll(options, providers = this.listProviders()) {
        const results = {};
        for (const id of providers) {
            results[id] = await this.ensureReady(id, options);
        }
        return results;
    }
    /**
     * Triggers scripted browser login confirmation for a specific provider.
     */
    async loginProvider(provider, options) {
        const driver = this.getProvider(provider);
        return driver.loginWithBrowser(undefined, options);
    }
    /**
     * Executes a SINGLE-OFF ('single-call') CLI operation:
     * - Opens the terminal in the specified `cd` / `cwd` and bypasses workspace trust prompts
     * - Composes [System Instruction + Operation Framing + User Input + Media File Paths]
     * - Automatically grants directory/file read permissions for any attached media
     * - Streams output and deterministically kills the terminal process tree upon completion
     * - Cleans up any temporary staged media files
     */
    async call(buildOrId, inputOrPrompt, options) {
        const baseBuild = this.builds.get(buildOrId);
        const targetCd = options?.cd || options?.cwd || baseBuild.cd || baseBuild.cwd;
        const build = {
            ...baseBuild,
            mode: 'single-call',
            cd: targetCd,
            cwd: targetCd,
            createCwdIfMissing: options?.createCwdIfMissing ?? baseBuild.createCwdIfMissing,
            noHooks: baseBuild.noHooks ?? baseBuild.providerOptions?.noHooks ?? true,
        };
        this.assertRequestedTransport(build);
        this.assertToollessHonoured(build);
        this.assertConfinementHonoured(build);
        await this.applySelection(build);
        this.dropUnsupportedEffort(build);
        this.stampSessionMarker(build);
        if (this.options.autoMaintainOnFirstUse && !this.maintainedProviders.has(build.provider)) {
            const maintenance = await this.ensureReady(build.provider, this.options.defaultMaintenanceOptions, build.binaryPath);
            if (!maintenance.ready)
                throw new Error(maintenance.error || 'Provider maintenance did not establish readiness');
        }
        const input = typeof inputOrPrompt === 'string' ? { userInput: inputOrPrompt } : inputOrPrompt;
        const callScopeId = `call-${crypto.randomUUID()}`;
        const preparedTurn = this.composer.prepareTurn(build, input, 1, callScopeId);
        build.cd = preparedTurn.cwd;
        build.cwd = preparedTurn.cwd;
        const driver = this.getProvider(build.provider);
        // The stop contract for a single call: the call's own signal carries the build's grace period and collects the
        // process's `stopped` event, whichever driver runs it. The caller's signal is chained into it.
        const callAbort = new AbortController();
        const processEvents = [];
        (0, stop_contract_1.bindStopContext)(callAbort.signal, { graceMs: build.stopGraceMs, onStopped: (event) => processEvents.push(event) });
        const outer = input.signal;
        const forward = () => callAbort.abort(outer?.reason instanceof stop_contract_1.StopRequested ? outer.reason : new stop_contract_1.StopRequested({ reason: 'aborted' }));
        if (outer?.aborted)
            forward();
        else
            outer?.addEventListener('abort', forward, { once: true });
        let managedProfile;
        try {
            if (this.connectorRuntime)
                managedProfile = await this.connectorRuntime.admit(build, driver, false, preparedTurn);
            const rawResult = await driver.executeSingleCall(build, preparedTurn, { ...input, signal: callAbort.signal });
            const executed = (0, turn_runner_1.sanitizeExecutionResult)((0, outcome_js_1.classifyOutcome)(rawResult), build);
            if (managedProfile) {
                if ((rawResult.status && rawResult.status !== 'ok') || (executed.status && executed.status !== 'ok'))
                    this.connectorRuntime.failed(managedProfile);
                else
                    this.connectorRuntime.completed(managedProfile, false, rawResult.exitCode !== null);
            }
            const withAccessReceipt = { ...executed, access: this.describeAccess(build) };
            return build.selectionReceipt ? { ...withAccessReceipt, selection: build.selectionReceipt } : withAccessReceipt;
        }
        catch (error) {
            if (managedProfile)
                this.connectorRuntime.failed(managedProfile);
            throw error;
        }
        finally {
            outer?.removeEventListener('abort', forward);
            const stopped = (0, stop_contract_1.strongestStopped)(processEvents);
            if (stopped) {
                try {
                    input.onStopped?.(stopped);
                }
                catch {
                    // a listener's failure must not change how the call ends
                }
                this.emitStopped({ ...stopped, provider: build.provider });
            }
            this.mediaManager.cleanupStagedFiles(preparedTurn.mediaFiles, callScopeId);
        }
    }
    /**
     * Listens for every `stopped` event of this router: one per stopped session turn and one per stopped single call,
     * each reported after its process has exited. Returns a way to stop listening.
     */
    onTurnStopped(listener) {
        this.stoppedListeners.add(listener);
        return () => this.stoppedListeners.delete(listener);
    }
    emitStopped(event) {
        for (const listener of Array.from(this.stoppedListeners)) {
            try {
                listener(event);
            }
            catch {
                // one listener's failure must not keep the event from the others
            }
        }
    }
    /**
     * Opens a CONVERSATIONAL ('conversational') CLI session:
     * - Auto-opens the session terminal in the specified `cd` / `cwd` directory with workspace trust bypass
     * - Sends System Instruction + Operation Framing ONCE on Turn 1
     * - Sustains the session across turns so Turn 2+ only sends User Input + Media File Paths
     * - Automatically unlocks directory permissions for any media attached on any turn
     */
    async openSession(buildOrId, options) {
        const baseBuild = this.builds.get(buildOrId);
        const requestedCd = options?.cd || options?.cwd || baseBuild.cd || baseBuild.cwd;
        const createIfMissing = options?.createCwdIfMissing ?? baseBuild.createCwdIfMissing;
        const resolvedWorkspace = this.composer.trustManager.resolveWorkspaceCwd({
            cd: requestedCd,
            createIfMissing,
            bypassTrust: (0, access_1.bypassAllowed)(baseBuild),
        });
        const build = {
            ...baseBuild,
            mode: 'conversational',
            cd: resolvedWorkspace.cwd,
            cwd: resolvedWorkspace.cwd,
            createCwdIfMissing: createIfMissing,
            noHooks: baseBuild.noHooks ?? baseBuild.providerOptions?.noHooks ?? true,
        };
        this.assertRequestedTransport(build);
        this.assertToollessHonoured(build);
        this.assertConfinementHonoured(build);
        await this.applySelection(build);
        this.dropUnsupportedEffort(build);
        this.stampSessionMarker(build);
        if (this.options.autoMaintainOnFirstUse && !this.maintainedProviders.has(build.provider)) {
            const maintenance = await this.ensureReady(build.provider, this.options.defaultMaintenanceOptions, build.binaryPath);
            if (!maintenance.ready)
                throw new Error(maintenance.error || 'Provider maintenance did not establish readiness');
        }
        const driver = this.getProvider(build.provider);
        const driverSession = new tracked_session_driver_1.TrackedSessionDriver(this.connectorRuntime ? new runtime_1.ControlledSession(driver.createSession(build), this.connectorRuntime, driver) : driver.createSession(build), (event) => this.emitStopped({ ...event, provider: build.provider, sessionId: session.sessionId }));
        const session = new conversational_session_1.ConversationalSession(driverSession, this.composer, this.mediaManager);
        this.activeSessions.set(session.sessionId, session);
        this.sessionDrivers.set(session, driverSession);
        return session;
    }
    /**
     * The live driver handles this process holds for a session id. A session restored from disk keeps its persisted id
     * but is filed under a fresh one, so this matches on the id the session reports, not on the map key.
     */
    liveDriversFor(sessionId) {
        const found = [];
        for (const session of this.activeSessions.values()) {
            if (session.sessionId !== sessionId)
                continue;
            const tracked = this.sessionDrivers.get(session);
            if (tracked)
                found.push(tracked);
        }
        return found;
    }
    /**
     * Delivers text to the session's running turn. 'injected' = written into the live process as its next input;
     * 'restarted' = running one-shot turn was cancelled and restarted with steer prepended; 'unsupported' = cannot take
     * input mid-run when restarts are disabled; 'idle' = no turn of this session is running in this process.
     */
    async steerSession(sessionId, text, options) {
        const running = this.liveDriversFor(sessionId).filter((d) => d.isTurnRunning());
        if (running.length === 0)
            return { mode: 'idle' };
        return running[running.length - 1].steer(text, options);
    }
    /**
     * Stops the session's running turn (if any) in this process, by the one stop contract every driver shares
     * (src/process/stop-contract.ts): stop request, grace period (`graceMs`, else the build's `stopGraceMs`, else
     * 3 s), hard kill of the whole process tree. Resolves only after the process has exited. `events` holds exactly
     * one `stopped` event per stopped turn; a second call while the stop is under way waits for the same stop and
     * returns the same event, and listeners hear it once.
     */
    async stopSessionTurn(sessionId, options = {}) {
        const results = await Promise.all(this.liveDriversFor(sessionId).map((d) => d.cancelTurn(options)));
        return { stopped: results.some((r) => r.cancelled), events: results.flatMap((r) => r.stopped) };
    }
    /** Cancels the session's running turn (if any) in this process and resolves once its process has exited. */
    async cancelSessionTurn(sessionId, options = {}) {
        const { stopped } = await this.stopSessionTurn(sessionId, { reason: 'cancel', ...options });
        return { cancelled: stopped };
    }
    /** Whether a turn of this session is running in this process right now. */
    isSessionTurnRunning(sessionId) {
        return this.liveDriversFor(sessionId).some((d) => d.isTurnRunning());
    }
    /**
     * The open session with this id. A session restored from disk reports its persisted id but is filed under the
     * fresh id it was opened with, so the id a session reports is matched too: the same member then keeps one session
     * (and one live process) for as long as this process runs, instead of a new one for every turn.
     */
    getSession(sessionId) {
        return this.findSessionEntry(sessionId)?.[1];
    }
    findSessionEntry(sessionId) {
        const direct = this.activeSessions.get(sessionId);
        if (direct)
            return [sessionId, direct];
        for (const entry of this.activeSessions.entries()) {
            if (entry[1].sessionId === sessionId && !entry[1].isClosed())
                return entry;
        }
        return undefined;
    }
    listActiveSessions() {
        return Array.from(this.activeSessions.values()).filter((s) => !s.isClosed());
    }
    async closeSession(sessionId) {
        const entry = this.findSessionEntry(sessionId);
        if (!entry)
            return false;
        await entry[1].close();
        this.activeSessions.delete(entry[0]);
        return true;
    }
    async closeAllSessions() {
        const sessions = Array.from(this.activeSessions.values());
        this.activeSessions.clear();
        await Promise.all(sessions.map((s) => s.close()));
    }
}
exports.CallmeshRouter = CallmeshRouter;
//# sourceMappingURL=router.js.map