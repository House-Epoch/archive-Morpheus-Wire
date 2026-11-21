import type { ProgressEvent } from '../rooms/room-progress';
import type { SelectionReceipt, SelectionRequest } from '../selection/resolve';
import type { AccessReceipt } from '../process/access';
/** The six drivers that ship with callmesh. */
export type BuiltInProviderId = 'claude' | 'codex' | 'agy' | 'grok' | 'kimi' | 'muse';
/**
 * Any provider registered on the router: a built-in or an extension's id (see docs/EXTENSION-PLAYBOOK.md).
 * The live list is `router.listProviders()`; never hard-code it.
 */
export type ProviderId = BuiltInProviderId | (string & {});
export type LifecycleMode = 'single-call' | 'conversational';
export type ContinuityMode = 'initial' | 'native_resume' | 'history_replayed';
/** How a conversational turn kept continuity with the conversation's earlier turns. */
export interface ConversationContinuity {
    /** 'initial' = Turn 1; 'native_resume' = resumed the provider's own session; 'history_replayed' = replayed saved turns in the prompt */
    mode: ContinuityMode;
    /** The provider's own session id used when mode is 'native_resume' */
    providerSessionId?: string;
    /** Number of earlier turns replayed in the prompt when mode is 'history_replayed' */
    replayedTurns: number;
}
/**
 * A program's own reasoning level name, exactly as the program spells it (for example high, max, xhigh). It is what a
 * driver launches. It is never the owner's effort word: low, normal and high are resolved to this by src/selection/resolve.ts.
 */
export type ReasoningEffort = string;
export type SandboxPolicy = 'read-only' | 'workspace-write' | 'danger-full-access';
export type ConfinementKind = 'os-sandbox' | 'folder-only' | 'none';
export type MediaKind = 'image' | 'audio' | 'video' | 'document' | 'file';
export interface MediaAttachment {
    /** Existing local file path (preferred) */
    filePath?: string;
    /** Raw Buffer, base64 string, or data URL that callmesh will stage to a local file path */
    data?: Buffer | string;
    /** Optional filename hint when staging raw data (e.g., 'screenshot.png') */
    fileName?: string;
    /** Media category hint */
    kind?: MediaKind;
    /** Optional description/context for the agent */
    label?: string;
}
export interface ResolvedMediaFile {
    /** Canonical absolute path on the local filesystem */
    absolutePath: string;
    /** Parent directory to automatically grant read/tool permissions for */
    parentDir: string;
    /** Detected or specified media kind */
    kind: MediaKind;
    /** Optional human-readable label */
    label?: string;
    /** True if callmesh wrote this file to its staging directory and owns cleanup */
    stagedByRouter: boolean;
}
export interface OperationFraming {
    /** Short identifier for the operation (e.g., 'code-review', 'visual-qa', 'json-extractor') */
    operationType?: string;
    /** Operational instructions or rules for how the session/call should behave */
    instructions?: string;
    /** Optional JSON Schema object for structured output validation */
    jsonSchema?: Record<string, unknown>;
}
export interface CallingBuild {
    /** Unique identifier for this custom calling build */
    id: string;
    /** Target provider CLI ('claude' | 'codex' | 'agy' | 'grok' | 'kimi' | 'muse') */
    provider: ProviderId;
    /**
     * 'single-call': Spawns CLI for a single operation and kills the terminal on completion.
     * 'conversational': Sends systemInstruction + operation once on Turn 1 and sustains an open rolling session.
     */
    mode: LifecycleMode;
    /** 1. System Instruction (sent once at session start in conversational mode, or per call in single-call) */
    systemInstruction?: string;
    /** 2. Operation Framing (defines what the operation/session type does) */
    operation?: OperationFraming;
    /** The program's own model id. With `selection` it is an exact model asked for (the router resolves it); without, it is launched as given. */
    model?: string;
    /** The program's own reasoning level, already resolved. A driver emits it as given and never interprets effort words. */
    reasoningEffort?: ReasoningEffort;
    /**
     * What the caller asked for in the owner's words (exact model, family and weight, effort low|normal|high, or a program's
     * own level as nativeEffort). The router resolves it once (src/selection/resolve.ts) into `model` and `reasoningEffort`
     * and removes it; a build without it is launched exactly as given.
     */
    selection?: SelectionRequest;
    /** Set by the router: the receipt of the resolution that produced `model` and `reasoningEffort` */
    selectionReceipt?: SelectionReceipt;
    /** 1 on a build whose model and level were resolved under the selection contract; absent on a build written before it (its level is the program's own) */
    selectionContract?: 1;
    /** Target working directory (`cd` / `cwd`) for the CLI session or call */
    cd?: string;
    /** Working directory for the CLI invocation (alias for `cd`) */
    cwd?: string;
    /** Automatically create the target `cd`/`cwd` directory if it does not exist yet */
    createCwdIfMissing?: boolean;
    /** Additional environment variables */
    env?: Record<string, string>;
    /** Automatically unlock file/directory permissions & tool execution (default: false) */
    autoGrantPermissions?: boolean;
    /** Pre-authorized extra directories the agent can always access */
    allowedDirs?: string[];
    /** Custom binary path override if you want to bypass auto-detection */
    binaryPath?: string;
    /** Request provider-specific isolation from personal CLI configuration. Enforcement varies by provider. Default: true. This does not select a different login. */
    isolated?: boolean;
    /**
     * Request hooks off, isolated or not. Room members set this request; support varies by provider and is not
     * guaranteed. See hooksOffArgs in src/process/isolation.ts. Default: false.
     */
    noHooks?: boolean;
    /** Pure text worker: disable all built-in tools (no file, shell or web access). Default: false */
    toolless?: boolean;
    /** Sandbox policy for tool execution ('read-only' | 'workspace-write' | 'danger-full-access', R8). */
    sandboxPolicy?: SandboxPolicy;
    /** Minimum confinement level required from the provider driver ('os-sandbox' | 'folder-only' | 'none', R8). */
    confinement?: ConfinementKind;
    /** MCP servers requested for this call (stdio launch specs); support and isolation vary by provider. */
    mcpServers?: Record<string, McpServerSpec>;
    /** Extra CLI flags to append for this build */
    extraArgs?: string[];
    /** Provider-specific custom options (e.g. preferPersistentStdio, sandboxMode, etc.) */
    providerOptions?: Record<string, unknown>;
    /** Execution timeout per call/turn in milliseconds */
    timeoutMs?: number;
    /**
     * How long a stopped process gets to end by itself before its whole process tree is killed, in milliseconds
     * (default 3000, or CALLMESH_STOP_GRACE_MS). See `src/process/stop-contract.ts`.
     */
    stopGraceMs?: number;
}
/** What a caller may say when it stops a running turn. */
export interface StopOptions {
    /** Why the turn is stopped, in a word or two: 'cancel', 'timeout', 'close', 'steer-restart', ... */
    reason?: string;
    /** Grace period for this stop in milliseconds; overrides the build's and the default */
    graceMs?: number;
}
/**
 * The one `stopped` event of a stopped process or turn. It is reported exactly once, after the process has exited.
 */
export interface StoppedEvent {
    /** Why it was stopped ('cancel', 'timeout', 'aborted', 'close', ...) */
    reason: string;
    /**
     * 'graceful' = the process ended by itself inside the grace period after the stop request;
     * 'killed' = it did not, so its whole process tree was killed;
     * 'unreported' = a turn ended after a stop request, but its driver did not stop a process through the shared
     * stop contract (a driver that manages its own process), so how it ended is not known.
     */
    outcome: 'graceful' | 'killed' | 'unreported';
    pid?: number;
    /** true = the process is confirmed gone */
    exited: boolean;
    exitCode: number | null;
    signal: string | null;
    /** The grace period that applied (0 when no polite stop could be delivered, so the kill was immediate) */
    graceMs: number;
    /** From the stop request to the exit */
    durationMs: number;
}
export interface TurnInput {
    /** 3. The user input for this call or conversational turn */
    userInput: string;
    /** Optional target directory (`cd` / `cwd`) override for this call or turn */
    cd?: string;
    /** Alias for `cd` */
    cwd?: string;
    /** Media/files attached to this turn (strings are treated as filePaths) */
    media?: (string | MediaAttachment)[];
    /** Optional extra directories to grant tool access to on this turn */
    extraDirs?: string[];
    /** Optional process supervision callbacks */
    onProcessStart?: (pid: number, stillOwned?: () => boolean) => void;
    /** Called after the full prompt has been flushed to the provider process stdin */
    onInputSubmitted?: () => void;
    /** Optional streaming callbacks */
    onStdoutChunk?: (chunk: string) => void;
    onStderrChunk?: (chunk: string) => void;
    onEvent?: (event: ParsedProviderEvent) => void;
    /** Live progress events in the unified room ProgressEvent shape `{ seq, member, kind, text, at }` */
    onProgress?: (event: ProgressEvent) => void;
    /** Optional abort signal */
    signal?: AbortSignal;
    /** Called exactly once when this call or turn was stopped (cancel, abort, timeout), after its process has exited */
    onStopped?: (event: StoppedEvent) => void;
}
export interface PreparedTurn {
    /** 1-based turn index (always 1 for single-call; 1, 2, 3... for conversational) */
    turnNumber: number;
    /** Canonical absolute working directory (`cd`/`cwd`) where the terminal opens */
    cwd: string;
    /** Whether this turn includes the initial System Instruction and Operation Framing */
    includeSystemAndOperation: boolean;
    /** Raw system instruction (only populated when includeSystemAndOperation is true) */
    systemInstruction?: string;
    /** Raw operation framing (only populated when includeSystemAndOperation is true) */
    operation?: OperationFraming;
    /** Formatted combined system + operation block for providers that take a single system string */
    combinedSystemBlock?: string;
    /** Raw user input for this turn */
    userInput: string;
    /** User input combined with attached media file path manifest */
    userPromptWithMedia: string;
    /** Full fallback prompt (System + Operation + UserInput + Media) for providers that inject system on Turn 1 via prompt */
    fullPromptEnvelope: string;
    /** Resolved local media files for this turn */
    mediaFiles: ResolvedMediaFile[];
    /** Unique deduplicated parent directories that require read/tool permission */
    allowedDirs: string[];
}
export interface ParsedProviderEvent {
    provider: ProviderId;
    type: 'text_delta' | 'message' | 'tool_use' | 'session_init' | 'result' | 'raw' | 'error';
    text?: string;
    sessionId?: string;
    raw: unknown;
}
export interface ExecutionResult {
    provider: ProviderId;
    buildId: string;
    model?: string;
    reasoningEffort?: ReasoningEffort;
    /** The receipt of the model and effort resolution, when the call asked in the owner's words */
    selection?: SelectionReceipt;
    /** What access was in force for this call (see src/process/access.ts): the level asked for and in force, how it is held, whether prompts were skipped, the MCP servers' names */
    access?: AccessReceipt;
    mode: LifecycleMode;
    turnNumber: number;
    /** How continuity with earlier turns was kept on a conversational turn */
    continuity?: ConversationContinuity;
    /** Extracted clean assistant text response */
    text: string;
    /** Outcome: 'ok', 'needs_auth' (CLI installed but not signed in) or 'error'. On failure text is empty. */
    status?: 'ok' | 'needs_auth' | 'error';
    /** Failure detail when status is not 'ok' */
    error?: {
        kind: 'needs_auth' | 'provider_error';
        message: string;
    };
    /** Raw stdout captured from the terminal */
    rawStdout: string;
    /** Raw stderr captured from the terminal */
    rawStderr: string;
    /** Structured events parsed from NDJSON/stream output */
    events: ParsedProviderEvent[];
    /** Provider-native session or thread ID if emitted */
    providerSessionId?: string;
    /** Native process identifier while executing or after exit */
    processId?: number;
    /** Exit code of the process (0 for success or active persistent turn completion) */
    exitCode: number | null;
    /** Duration of the call/turn in milliseconds */
    durationMs: number;
    /** True if the terminal process tree was deterministically killed after this call */
    processKilled: boolean;
    /** Resolved media files that were attached and granted path permissions */
    mediaFiles: ResolvedMediaFile[];
    /** Directories granted access during this turn */
    grantedDirs: string[];
    /** Exact command & arguments executed (useful for debugging/auditing) */
    commandSpec: {
        executable: string;
        args: string[];
        cwd: string;
        env?: Record<string, string>;
    };
}
export interface ProviderDiscoveryResult {
    provider: ProviderId;
    installed: boolean;
    binaryPath?: string;
    detectedVia?: 'custom-override' | 'known-os-path' | 'system-path' | 'package-manager';
    version?: string;
    Platform: NodeJS.Platform;
    searchedPaths: string[];
}
export interface MaintenanceOptions {
    /** Automatically install if the CLI binary is not found (default: false) */
    autoInstall?: boolean;
    /** Automatically run the provider's update command (default: false) */
    autoUpdate?: boolean;
    /** Automatically verify auth and trigger browser login if unauthenticated (default: false unless requested) */
    autoLogin?: boolean;
    /** Open the browser automatically when a login URL is emitted (default: false) */
    openBrowser?: boolean;
    /** Callback when a browser login URL or device code is emitted */
    onAuthPrompt?: (info: {
        provider: ProviderId;
        url?: string;
        deviceCode?: string;
        rawOutput: string;
    }) => void;
    /** Callback for maintenance progress logs */
    onProgress?: (step: string, detail?: string) => void;
}
export interface ProviderMaintenanceReport {
    provider: ProviderId;
    installed: boolean;
    binaryPath?: string;
    versionBefore?: string;
    versionAfter?: string;
    installAttempted: boolean;
    installSucceeded?: boolean;
    installOutput?: string;
    updateAttempted: boolean;
    updateSucceeded?: boolean;
    alreadyUpToDate: boolean;
    updateOutput?: string;
    authenticated?: boolean;
    loginAttempted: boolean;
    authUrl?: string;
    ready: boolean;
    error?: string;
}
export interface ConversationTurnRecord {
    turnNumber: number;
    timestamp: string;
    userInput: string;
    mediaFiles: ResolvedMediaFile[];
    result: ExecutionResult;
}
/** A stdio MCP server a CLI call can launch. */
export interface McpServerSpec {
    command: string;
    args?: string[];
    env?: Record<string, string>;
}
/** The app's provider button: not_installed -> INSTALL, needs_auth -> AUTHORIZE, connected -> CONNECTED / MANAGE. */
export interface ProviderStatus {
    provider: ProviderId;
    name: string;
    state: 'not_installed' | 'needs_auth' | 'connected';
    /** Can load MCP servers per call (needed for the tool-driven project chat and Stage 2) */
    mcp?: boolean;
    /** Has an option for the reasoning effort level; without it a requested level is dropped before the call */
    effort?: boolean;
    binaryPath?: string;
    version?: string;
    detail?: string;
}
//# sourceMappingURL=interaction.d.ts.map