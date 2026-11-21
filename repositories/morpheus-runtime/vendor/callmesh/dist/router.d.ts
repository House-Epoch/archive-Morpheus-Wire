import { AccessReceipt } from './process/access';
import { CallingBuild, ExecutionResult, MaintenanceOptions, ProviderDiscoveryResult, ProviderId, ProviderMaintenanceReport, StopOptions, StoppedEvent, TurnInput } from './types/interaction';
import type { ProviderStatus } from './types/interaction';
import { CliProviderDriver, ProviderModel, ProviderModelList, SteerResult } from './providers/provider-contract';
import { SteerTurnOptions } from './core/turn-runner';
import { CallingBuildRegistry } from './builds/registry';
import { MediaPathManager } from './media/media-manager';
import { InteractionComposer } from './core/interaction-composer';
import { ConversationalSession } from './core/conversational-session';
import { CommunicationHub } from './hub/communication-hub';
import { ProgrammableHandler } from './hub/programmable-handler';
import { Resolution, SelectionLayers, SelectionRequest } from './selection/resolve';
import { ConnectorControlOptions } from './connectors/runtime';
export interface CallmeshRouterOptions {
    connectorControl?: ConnectorControlOptions;
    /** Custom directory for temporary staged media files */
    mediaStagingDir?: string;
    /** Custom directory for CommunicationHub message persistence */
    hubDir?: string;
    /** Whether to automatically run maintenance (install/update check) on first call per provider (default: false unless enabled) */
    autoMaintainOnFirstUse?: boolean;
    /** Default maintenance options when autoMaintainOnFirstUse is enabled */
    defaultMaintenanceOptions?: MaintenanceOptions;
    /** Initial custom calling builds to register */
    builds?: CallingBuild[];
    /**
     * Runtime extensions (extra provider drivers, see docs/EXTENSION-PLAYBOOK.md). Default: load from
     * CALLMESH_EXTENSIONS_DIR and ~/.callmesh/extensions. Pass `false` to load none, or `{ dirs }` to choose folders.
     */
    extensions?: false | {
        dirs?: string[];
    };
    /**
     * Where the live model list comes from when a connector's reasoning levels are read from it (codex). Default: the driver's
     * own `listModels`. Return undefined when the list cannot be had; the owner-decided levels then apply.
     */
    selectionCatalog?: (provider: ProviderId, binaryPath?: string) => Promise<ProviderModel[] | undefined>;
}
/** A `stopped` event as the router reports it: which provider, and which session when it was a session turn. */
export type RouterStoppedEvent = StoppedEvent & {
    provider: ProviderId;
    sessionId?: string;
};
export interface RegisterProviderOptions {
    /** Replace a driver already registered under the same id. Never allowed to replace a built-in id for an extension. */
    replace?: boolean;
    /** Who is registering: callmesh's own constructor ('builtin'), the extension loader ('extension'), or any other caller ('direct', the default). */
    source?: 'builtin' | 'extension' | 'direct';
}
export declare class CallmeshRouter {
    private readonly providers;
    private readonly builtInIds;
    private readonly maintainedProviders;
    readonly builds: CallingBuildRegistry;
    readonly mediaManager: MediaPathManager;
    readonly composer: InteractionComposer;
    readonly hub: CommunicationHub;
    readonly handler: ProgrammableHandler;
    private readonly activeSessions;
    private readonly sessionDrivers;
    private readonly stoppedListeners;
    private readonly options;
    private readonly connectorRuntime?;
    constructor(options?: CallmeshRouterOptions);
    /** What the last extension load found: drivers registered, and folders that failed with the reason. */
    extensionReport: {
        loaded: {
            id: string;
            dir: string;
            displayName: string;
        }[];
        failed: {
            dir: string;
            error: string;
            file?: string;
            field?: string;
        }[];
    };
    /**
     * The one way a driver is registered (built-in, extension or direct call). The driver is validated against the
     * versioned driver schema first (src/providers/driver-schema.ts) and refused, with every problem named, when it does
     * not fit. An id that is already registered is refused unless `options.replace` is true. A built-in id is
     * refused for an extension even with `replace`.
     */
    registerProvider(driver: CliProviderDriver, options?: RegisterProviderOptions): void;
    inspectConnector(provider: ProviderId): {
        provider: ProviderId;
        descriptor: import("./connectors/knowledge").ConnectorDescriptor | undefined;
        issues: import("./connectors/knowledge").AdmissionIssue[];
        runtime: {
            phase: import("./index.js").ConnectorPhase;
            reason: string;
            clock: import("./index.js").ClockReading;
            retryAtWallMs?: number;
            retryAtMonotonicMs?: number;
            halfOpenProbeInFlight: boolean;
            observations: number;
            transitions: number;
            profileId: string;
            cleanupEvidence: "unknown";
        }[];
        management: string;
    };
    assessConnectorHealth(provider: ProviderId): Promise<import("./connectors/health").ConnectorHealth>;
    connectorRuntimeSnapshots(): {
        phase: import("./index.js").ConnectorPhase;
        reason: string;
        clock: import("./index.js").ClockReading;
        retryAtWallMs?: number;
        retryAtMonotonicMs?: number;
        halfOpenProbeInFlight: boolean;
        observations: number;
        transitions: number;
        profileId: string;
        cleanupEvidence: "unknown";
    }[];
    readmitConnectorProfile(profileId: string): void;
    /** Whether `id` is one of the drivers callmesh itself registers at start (an extension can never replace these). */
    isBuiltInProvider(id: ProviderId): boolean;
    /**
     * Retrieves the decoupled driver for a specific provider ('claude' | 'codex' | 'agy' | 'grok' | 'kimi' | 'muse').
     */
    /** Every registered provider id: the built-ins plus any extension, in registration order. */
    listProviders(): ProviderId[];
    private assertRequestedTransport;
    /** Whether a provider can really be held to text-only work (`toolless: true`). */
    supportsToolless(provider: ProviderId): boolean;
    /** Whether a provider's CLI has an option for the reasoning effort level. */
    supportsEffort(provider: ProviderId): boolean;
    /**
     * An effort level is a preference, not a safety control: for a provider that cannot take it, the call goes ahead
     * without it. The level is removed from the build here, so no driver ever sees it.
     */
    private dropUnsupportedEffort;
    private readonly catalogMemo;
    /** The live model list of a connector whose reasoning levels come from it; undefined for any other, or when it cannot be had. Remembered for five minutes. */
    private selectionCatalog;
    /** The remembered live model list of a connector, for the doors that resolve without waiting (room members); undefined when none is remembered. */
    selectionCatalogSnapshot(provider: ProviderId, binaryPath?: string): ProviderModel[] | undefined;
    /** Reads and remembers the live model list of a connector whose levels come from it, so the next synchronous resolution can use it. */
    warmSelectionCatalog(provider: ProviderId, binaryPath?: string): Promise<void>;
    /**
     * The one resolver every door uses: the owner's words (exact model or family and weight, effort low|normal|high, or a
     * program's own level as nativeEffort), layered call > preset > saved name > connector defaults, become the program's
     * own model id and level, with a receipt. See src/selection/resolve.ts.
     */
    resolveSelection(provider: ProviderId, layers: SelectionLayers, opts?: {
        binaryPath?: string;
    }): Promise<Resolution>;
    /**
     * A copy of a registered build with the caller's words applied on top: the build's own model, level and selection are the
     * operation preset, the call's words win field by field. Used by dispatch. With no words given the build is returned as it is.
     */
    withCallSelection(build: CallingBuild, call: SelectionRequest | undefined): Promise<CallingBuild>;
    /**
     * Resolves `build.selection` (when there is one) into the build's native model and level, records the receipt and removes
     * the request, so a build that is stored and reopened later is never resolved a second time. A build without a selection
     * is launched as given.
     */
    private applySelection;
    /**
     * Every process the engine starts declares itself (see process/child-env.ts). A room or job layer
     * that already stamped its own `<room-or-job id>:<member>` value keeps it; anything else is stamped
     * from the build here, the one choke point every call and session passes through.
     */
    private stampSessionMarker;
    /** A tools-off request must really be tools-off: refuse it for a provider whose CLI cannot be held to it. */
    private assertToollessHonoured;
    /** The `access` receipt of a build on its driver: the level asked for and in force, how it is held, whether prompts are skipped, MCP server names. */
    describeAccess(build: CallingBuild): AccessReceipt;
    /**
     * Refuses, before anything is admitted or launched, a build whose tools-off, confinement or sandbox request its driver
     * cannot hold exactly (unsupported_confinement). A door that admits work for later (a job) asks this at admission.
     */
    assertAccessHonoured(build: CallingBuild): void;
    /** Refuses a call or session when the driver cannot satisfy the requested confinement or sandbox policy (R8). */
    private assertConfinementHonoured;
    getProvider(provider: ProviderId): CliProviderDriver;
    /** Asks one provider's own tool for its family's model list. */
    listModels(provider: ProviderId): Promise<ProviderModelList>;
    /**
     * Registers a custom CallingBuild (system instruction, operation framing, mode, provider, permissions).
     */
    registerBuild(build: CallingBuild): CallingBuild;
    /**
     * Auto-detects installation location and version for a single provider across Windows, macOS, and Linux.
     */
    discoverProvider(provider: ProviderId, customBinaryPath?: string): Promise<ProviderDiscoveryResult>;
    /**
     * Auto-detects all 6 providers ('claude', 'codex', 'agy', 'grok', 'kimi', 'muse') across common OS install locations & PATH.
     */
    /** Providers supported in the product: all six are detect-or-install options. */
    static readonly ACTIVE_PROVIDERS: ProviderId[];
    /**
     * Responsive provider status for the app button: not_installed -> INSTALL,
     * needs_auth -> AUTHORIZE, connected -> CONNECTED / MANAGE.
     */
    statusAll(): Promise<Record<string, ProviderStatus>>;
    /** One provider's button state, read fresh from the machine (never cached). */
    status(id: ProviderId): Promise<ProviderStatus>;
    /**
     * CLIs that can load MCP servers for a single call without touching the user's own CLI configuration
     * (Claude: --mcp-config; Codex: -c mcp_servers.*). Antigravity and Grok only manage MCP through persistent config
     * commands, and Kimi has no MCP option, so they serve tool-free work (e.g. Stage 1) but not tool-driven chat yet.
     */
    static readonly MCP_CAPABLE: ProviderId[];
    /**
     * INSTALL button: runs the CLI's official installer only on this explicit call (never in the background), then
     * continues straight into authorization when the install succeeded. Returns the fresh state either way.
     */
    install(id: ProviderId, opts?: {
        onProgress?: (m: string) => void;
        onAuthPrompt?: MaintenanceOptions['onAuthPrompt'];
        authorize?: boolean;
    }): Promise<ProviderStatus & {
        output?: string;
    }>;
    /** AUTHORIZE button: the CLI's own browser sign-in (its persisted session); no API keys. Returns the fresh state. */
    authorize(id: ProviderId, opts?: {
        onProgress?: (m: string) => void;
        onAuthPrompt?: MaintenanceOptions['onAuthPrompt'];
    }): Promise<ProviderStatus & {
        authUrl?: string;
        deviceCode?: string;
    }>;
    discoverAll(): Promise<Record<ProviderId, ProviderDiscoveryResult>>;
    /**
     * Runs automatic maintenance for a provider:
     * - Locates installation across common Mac/Windows/Linux paths
     * - Installs if missing (when `autoInstall !== false`)
     * - Runs update command (when `autoUpdate !== false`; if already up to date, reports `alreadyUpToDate: true` and continues)
     * - Verifies auth and runs browser login confirmation if requested (`autoLogin: true`)
     */
    ensureReady(provider: ProviderId, options?: MaintenanceOptions, customBinaryPath?: string): Promise<ProviderMaintenanceReport>;
    /**
     * Runs `ensureReady` across all (or a subset of) providers.
     */
    maintainAll(options?: MaintenanceOptions, providers?: ProviderId[]): Promise<Record<ProviderId, ProviderMaintenanceReport>>;
    /**
     * Triggers scripted browser login confirmation for a specific provider.
     */
    loginProvider(provider: ProviderId, options?: Pick<MaintenanceOptions, 'openBrowser' | 'onAuthPrompt' | 'onProgress'>): Promise<{
        success: boolean;
        authUrl?: string;
        deviceCode?: string;
        output: string;
    }>;
    /**
     * Executes a SINGLE-OFF ('single-call') CLI operation:
     * - Opens the terminal in the specified `cd` / `cwd` and bypasses workspace trust prompts
     * - Composes [System Instruction + Operation Framing + User Input + Media File Paths]
     * - Automatically grants directory/file read permissions for any attached media
     * - Streams output and deterministically kills the terminal process tree upon completion
     * - Cleans up any temporary staged media files
     */
    call(buildOrId: string | CallingBuild, inputOrPrompt: string | TurnInput, options?: {
        cd?: string;
        cwd?: string;
        createCwdIfMissing?: boolean;
    }): Promise<ExecutionResult>;
    /**
     * Listens for every `stopped` event of this router: one per stopped session turn and one per stopped single call,
     * each reported after its process has exited. Returns a way to stop listening.
     */
    onTurnStopped(listener: (event: RouterStoppedEvent) => void): () => void;
    private emitStopped;
    /**
     * Opens a CONVERSATIONAL ('conversational') CLI session:
     * - Auto-opens the session terminal in the specified `cd` / `cwd` directory with workspace trust bypass
     * - Sends System Instruction + Operation Framing ONCE on Turn 1
     * - Sustains the session across turns so Turn 2+ only sends User Input + Media File Paths
     * - Automatically unlocks directory permissions for any media attached on any turn
     */
    openSession(buildOrId: string | CallingBuild, options?: {
        cd?: string;
        cwd?: string;
        createCwdIfMissing?: boolean;
    }): Promise<ConversationalSession>;
    /**
     * The live driver handles this process holds for a session id. A session restored from disk keeps its persisted id
     * but is filed under a fresh one, so this matches on the id the session reports, not on the map key.
     */
    private liveDriversFor;
    /**
     * Delivers text to the session's running turn. 'injected' = written into the live process as its next input;
     * 'restarted' = running one-shot turn was cancelled and restarted with steer prepended; 'unsupported' = cannot take
     * input mid-run when restarts are disabled; 'idle' = no turn of this session is running in this process.
     */
    steerSession(sessionId: string, text: string, options?: SteerTurnOptions): Promise<SteerResult>;
    /**
     * Stops the session's running turn (if any) in this process, by the one stop contract every driver shares
     * (src/process/stop-contract.ts): stop request, grace period (`graceMs`, else the build's `stopGraceMs`, else
     * 3 s), hard kill of the whole process tree. Resolves only after the process has exited. `events` holds exactly
     * one `stopped` event per stopped turn; a second call while the stop is under way waits for the same stop and
     * returns the same event, and listeners hear it once.
     */
    stopSessionTurn(sessionId: string, options?: StopOptions): Promise<{
        stopped: boolean;
        events: StoppedEvent[];
    }>;
    /** Cancels the session's running turn (if any) in this process and resolves once its process has exited. */
    cancelSessionTurn(sessionId: string, options?: StopOptions): Promise<{
        cancelled: boolean;
    }>;
    /** Whether a turn of this session is running in this process right now. */
    isSessionTurnRunning(sessionId: string): boolean;
    /**
     * The open session with this id. A session restored from disk reports its persisted id but is filed under the
     * fresh id it was opened with, so the id a session reports is matched too: the same member then keeps one session
     * (and one live process) for as long as this process runs, instead of a new one for every turn.
     */
    getSession(sessionId: string): ConversationalSession | undefined;
    private findSessionEntry;
    listActiveSessions(): ConversationalSession[];
    closeSession(sessionId: string): Promise<boolean>;
    closeAllSessions(): Promise<void>;
}
//# sourceMappingURL=router.d.ts.map