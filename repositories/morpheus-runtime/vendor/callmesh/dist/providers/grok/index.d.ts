import { CallingBuild, ExecutionResult, MaintenanceOptions, ParsedProviderEvent, PreparedTurn, ProviderDiscoveryResult, TurnInput } from '../../types/interaction';
import { CliProviderDriver, DeliveryLimit, CommandSpec, ProviderModel, ProviderModelList, ProviderSessionDriver } from '../provider-contract';
export declare function parseGrokStreamLine(line: string): ParsedProviderEvent[];
export declare function extractGrokResponseText(events: ParsedProviderEvent[], rawStdout: string, rawStderr?: string): string;
/** Reads the output of `grok models`: the model lines under "Available models:" and the "Default model:" line. */
export declare function parseGrokModels(text: string): ProviderModel[];
export declare class GrokProviderDriver implements CliProviderDriver {
    readonly provider: "grok";
    readonly displayName = "Grok CLI";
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
    /** How a prompt reaches this CLI: a long prompt goes in a --prompt-file; the system prompt is a --system-prompt-override argument. */
    deliveryLimit(launcherPath?: string): DeliveryLimit;
    buildSingleCallCommand(binaryPath: string, build: CallingBuild, turn: PreparedTurn): CommandSpec;
    buildConversationalTurnCommand(binaryPath: string, build: CallingBuild, turn: PreparedTurn, providerSessionId: string): CommandSpec;
    executeSingleCall(build: CallingBuild, turn: PreparedTurn, input: TurnInput): Promise<ExecutionResult>;
    createSession(build: CallingBuild): ProviderSessionDriver;
}
//# sourceMappingURL=index.d.ts.map