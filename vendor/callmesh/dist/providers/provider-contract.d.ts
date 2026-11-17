import { CallingBuild, ConfinementKind, ExecutionResult, MaintenanceOptions, PreparedTurn, ProviderDiscoveryResult, ProviderId, TurnInput } from '../types/interaction';
/** This error is emitted only before provider submission has begun. */
export declare class ConnectorAdmissionError extends Error {
    readonly definiteNoSubmission = true;
    constructor(message: string);
}
export interface ProviderSessionDriver {
    prepareAdmission?(preparedTurn: PreparedTurn): Promise<void>;
    readonly sessionId: string;
    readonly provider: ProviderId;
    readonly build: CallingBuild;
    /** Provider-native session/thread UUID once established on Turn 1 */
    getProviderSessionId(): string | undefined;
    /** Current 0-based count of completed turns */
    getTurnCount(): number;
    /** Hydrate session state when resuming a session from disk across separate CLI operator commands */
    hydrateState?(providerSessionId: string, turnCount: number): void;
    /** Execute the next conversational turn (Turn 1 includes system+operation; Turn 2+ only sends user input + media) */
    sendTurn(preparedTurn: PreparedTurn, input: TurnInput): Promise<ExecutionResult>;
    /** Deterministically close the session and kill any open persistent terminal process */
    close(): Promise<void>;
    /** Whether the session has been closed */
    isClosed(): boolean;
    /**
     * True only when this session's running turn is a live process whose stdin stays open and whose CLI reads a
     * follow-up user message from it while the turn runs. Absent or false means a steer cannot be injected and the
     * caller must queue distinct later input; cancellation does not authorize replay of the running work.
     */
    readonly supportsMidRunInput?: boolean;
    /** Plain-words evidence for `supportsMidRunInput`: why it is true, or exactly why it is false. */
    readonly midRunInputReason?: string;
    /**
     * Writes a follow-up user message into the running turn's live process. Only called while `sendTurn` is in flight
     * and only when `supportsMidRunInput` is true. Throws when there is no live process to write to.
     */
    writeMidRunInput?(text: string): void | Promise<void>;
}
export type SteerMode = 'injected' | 'restarted' | 'unsupported' | 'idle';
export interface SteerResult {
    /** 'injected' = written into the live process; 'restarted' is retained for legacy compatibility and is not emitted by TurnRunner; 'unsupported' = cannot take input mid-run; 'idle' = no turn is running */
    mode: SteerMode;
    reason?: string;
}
export interface ProviderModel {
    id: string;
    name?: string;
    isDefault?: boolean;
    efforts?: string[];
}
export interface ProviderModelList {
    provider: ProviderId;
    models: ProviderModel[];
    /** true = this is the tool's full list, so a model not in it does not exist; false = examples only, the tool accepts other names */
    complete: boolean;
    /** how it was obtained, in plain words, e.g. "grok models" */
    source: string;
    fetchedAt: string;
    note?: string;
}
/** What a driver's command builders return. */
export interface CommandSpec {
    executable: string;
    args: string[];
    stdinText?: string;
    cwd: string;
    env?: Record<string, string>;
    /** Removes temp files the command needs (a long prompt written to a file). Run it once the process has ended. */
    cleanup?: () => void;
}
/** How a driver's prompt reaches its CLI (contract R9). */
export interface DeliveryLimit {
    /** 'argv' = the prompt text is a command-line argument; 'file' = a long prompt is written to a file the CLI reads; 'stdin' = it is written to the CLI's standard input */
    promptRoute: 'argv' | 'file' | 'stdin';
    /** The longest text, in characters, that may travel as one command-line argument (24,000 on Windows) */
    maxArgvChars: number;
    /** True when the system instruction or briefing is itself passed as a command-line argument */
    systemOnArgv: boolean;
    /** The launcher path the driver was given (for example a .cmd shim), or undefined when it does not know one */
    launcherPath: string | undefined;
}
export interface CliProviderDriver {
    readonly provider: ProviderId;
    readonly displayName: string;
    /** Confinement mechanism this CLI supports ('os-sandbox' | 'folder-only' | 'none', R8). */
    readonly confinement?: ConfinementKind;
    /** True when this CLI can load MCP servers for a single call without touching the user's own configuration. */
    readonly mcpCapable?: boolean;
    /** True when `toolless: true` really removes this CLI's ability to act (files, commands, web). */
    readonly supportsToolless?: boolean;
    /** True when this CLI has an option for the reasoning effort level (`build.reasoningEffort`). Without it the level is dropped before the call. */
    readonly supportsEffort?: boolean;
    /**
     * Names of the parent-environment variables this CLI needs for its own sign-in and configuration (for example
     * its config folder or its API key variable). A provider process inherits only the OS basics in
     * `CHILD_ENV_ALLOWLIST` (src/process/child-env.ts), these names, and the keys given explicitly on the build; the
     * driver passes this list as `inheritEnv` on every process it starts.
     */
    readonly inheritEnv?: readonly string[];
    /**
     * Cross-platform auto-detector: locates the CLI installation across Windows, macOS, and Linux
     * common install directories and system PATH.
     */
    discover(customBinaryPath?: string): Promise<ProviderDiscoveryResult>;
    /** Filesystem-only discovery; never starts a CLI or package manager. */
    discoverReadOnly?(customBinaryPath?: string): Promise<ProviderDiscoveryResult>;
    /**
     * Installs the CLI using the official OS-appropriate install command.
     */
    install(onProgress?: (msg: string) => void): Promise<{
        success: boolean;
        output: string;
    }>;
    /**
     * Updates the CLI using its native update command (or re-running installer).
     * If already up to date, reports `alreadyUpToDate: true` and succeeds cleanly.
     */
    update(binaryPath?: string, onProgress?: (msg: string) => void): Promise<{
        success: boolean;
        alreadyUpToDate: boolean;
        output: string;
    }>;
    /**
     * Checks whether the CLI is authenticated and ready to run agent calls.
     */
    checkAuth(binaryPath?: string): Promise<{
        authenticated: boolean;
        detail: string;
        authenticationState?: 'authenticated' | 'unauthenticated' | 'unknown';
        credentialMode?: string;
        entitlementState?: 'available' | 'unavailable' | 'unknown';
    }>;
    /**
     * Runs the scripted browser login / OAuth confirmation flow.
     */
    loginWithBrowser(binaryPath?: string, options?: Pick<MaintenanceOptions, 'openBrowser' | 'onAuthPrompt' | 'onProgress'>): Promise<{
        success: boolean;
        authUrl?: string;
        deviceCode?: string;
        output: string;
    }>;
    /**
     * Declares how a prompt reaches this CLI, so a room can size every turn to fit. Pass the binary path you resolved
     * to have it reported back as `launcherPath`.
     */
    deliveryLimit(launcherPath?: string): DeliveryLimit;
    /**
     * Builds the command and arguments for a single-off call (exposed for testing & auditing).
     */
    buildSingleCallCommand(binaryPath: string, build: CallingBuild, turn: PreparedTurn): CommandSpec;
    /**
     * Builds the command and arguments for a conversational turn (Turn 1 vs Turn 2+).
     */
    buildConversationalTurnCommand(binaryPath: string, build: CallingBuild, turn: PreparedTurn, providerSessionId: string): CommandSpec;
    /**
     * Executes a single-off call, streaming events, and kills the terminal process tree on completion.
     */
    executeSingleCall(build: CallingBuild, turn: PreparedTurn, input: TurnInput): Promise<ExecutionResult>;
    /**
     * Creates a sustained conversational session driver for this provider.
     */
    createSession(build: CallingBuild): ProviderSessionDriver;
    /**
     * Asks this tool for its own family's model list. The list always comes from the tool's own output or
     * configuration; it is never guessed or hard-coded. Throws a clear Error when the tool fails or reports nothing.
     */
    listModels?(binaryPath?: string): Promise<ProviderModelList>;
}
//# sourceMappingURL=provider-contract.d.ts.map