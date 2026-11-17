import { CallingBuild, ExecutionResult, MaintenanceOptions, ParsedProviderEvent, PreparedTurn, ProviderDiscoveryResult, TurnInput } from '../../types/interaction';
import { CliProviderDriver, DeliveryLimit, ProviderModel, ProviderModelList, ProviderSessionDriver } from '../provider-contract';
export declare function parseClaudeStreamLine(line: string): ParsedProviderEvent[];
/**
 * A text block that says nothing by itself: a bare pass, or a one-word closing line such as the acknowledgement a
 * model writes after a hook round ("Done.", "Acknowledged."). On its own it is the turn's answer; after real text it
 * is only the sign-off.
 */
export declare function isBareClosingText(text: string): boolean;
/**
 * The text of one Claude turn.
 *
 * The stream's `result` event carries only the turn's LAST assistant message. A turn can hold several (text, a tool
 * call, more text; or the answer, then a hook round that ends in a bare "PASS"), so the last one alone can lose the
 * answer. The turn's text is therefore every text block the assistant wrote in the turn, in order; closing blocks
 * that say nothing (see isBareClosingText) are dropped when real text came before them. A turn whose only text is a
 * bare "PASS" still reads "PASS".
 *
 * The `result` event is used as it is when the turn failed (`is_error`), when a JSON schema shaped the answer
 * (`structured`: the caller parses the final message), and when the stream holds no assistant text at all.
 */
export declare function extractClaudeResponseText(events: ParsedProviderEvent[], rawStdout: string, opts?: {
    structured?: boolean;
}): string;
/**
 * Reads the quoted aliases (for example 'fable', 'opus', 'sonnet') out of the `--model <model>` entry of `claude --help`.
 * The entry may wrap over several lines; it ends at the next option line.
 */
export declare function parseClaudeModelAliases(helpText: string): ProviderModel[];
export declare class ClaudeProviderDriver implements CliProviderDriver {
    readonly provider: "claude";
    readonly displayName = "Claude Code CLI";
    readonly confinement: "folder-only";
    /** Parent-environment variables this CLI needs for its own sign-in and configuration (see CHILD_ENV_ALLOWLIST) */
    readonly inheritEnv: readonly string[];
    readonly supportsEffort = true;
    listModels(binaryPath?: string): Promise<ProviderModelList>;
    discoverReadOnly(customBinaryPath?: string): Promise<ProviderDiscoveryResult>;
    discover(customBinaryPath?: string): Promise<ProviderDiscoveryResult>;
    install(onProgress?: (msg: string) => void): Promise<{
        success: boolean;
        output: string;
    }>;
    update(binaryPath?: string, onProgress?: (msg: string) => void): Promise<{
        success: boolean;
        alreadyUpToDate: boolean;
        output: string;
    }>;
    checkAuth(binaryPath?: string): Promise<{
        authenticated: boolean;
        detail: string;
        authenticationState?: 'authenticated' | 'unauthenticated' | 'unknown';
        credentialMode?: string;
        entitlementState?: 'available' | 'unavailable' | 'unknown';
    }>;
    loginWithBrowser(binaryPath?: string, options?: Pick<MaintenanceOptions, 'openBrowser' | 'onAuthPrompt' | 'onProgress'>): Promise<{
        success: boolean;
        authUrl?: string;
        deviceCode?: string;
        output: string;
    }>;
    /** How a prompt reaches this CLI: the prompt goes over stdin; the system prompt is a --system-prompt argument. */
    deliveryLimit(launcherPath?: string): DeliveryLimit;
    buildSingleCallCommand(binaryPath: string, build: CallingBuild, turn: PreparedTurn): {
        executable: string;
        args: string[];
        stdinText?: string;
        cwd: string;
        env?: Record<string, string>;
    };
    buildConversationalTurnCommand(binaryPath: string, build: CallingBuild, turn: PreparedTurn, providerSessionId: string): {
        executable: string;
        args: string[];
        stdinText?: string;
        cwd: string;
        env?: Record<string, string>;
    };
    executeSingleCall(build: CallingBuild, turn: PreparedTurn, input: TurnInput): Promise<ExecutionResult>;
    createSession(build: CallingBuild): ProviderSessionDriver;
}
/** One stream-json input line carrying a user message, as `claude --input-format stream-json` reads it from stdin. */
export declare function claudeUserMessageLine(text: string): string;
//# sourceMappingURL=index.d.ts.map