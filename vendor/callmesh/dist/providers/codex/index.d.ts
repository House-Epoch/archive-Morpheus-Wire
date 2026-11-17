import { CallingBuild, ExecutionResult, MaintenanceOptions, ParsedProviderEvent, PreparedTurn, ProviderDiscoveryResult, TurnInput } from '../../types/interaction';
import { CliProviderDriver, DeliveryLimit, ProviderModel, ProviderModelList, ProviderSessionDriver } from '../provider-contract';
export declare function parseCodexStreamLine(line: string): ParsedProviderEvent[];
export declare function codexCatalogSupports(catalog: unknown, model: string, effort: string): boolean;
export declare function extractCodexResponseText(events: ParsedProviderEvent[], rawStdout: string): string;
/** Reads the parsed JSON of `codex debug models`: slug is the id, display_name the name, supported_reasoning_levels the efforts. */
export declare function parseCodexModels(catalog: unknown): ProviderModel[];
export declare class CodexProviderDriver implements CliProviderDriver {
    readonly provider: "codex";
    readonly displayName = "OpenAI Codex CLI";
    readonly confinement: "os-sandbox";
    /** Parent-environment variables this CLI needs for its own sign-in and configuration (see CHILD_ENV_ALLOWLIST) */
    readonly inheritEnv: readonly string[];
    readonly supportsEffort = true;
    listModels(binaryPath?: string): Promise<ProviderModelList>;
    discoverReadOnly(customBinaryPath?: string): Promise<ProviderDiscoveryResult>;
    discover(customBinaryPath?: string): Promise<ProviderDiscoveryResult>;
    inspectCapability(model: string, effort: string): Promise<{
        binaryPath: string | null;
        version: string | null;
        supported: boolean;
        modelCount: number;
        modelSlugs: string[];
        supportedEfforts: string[];
    }>;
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
    /** How a prompt reaches this CLI: the prompt goes over stdin. */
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
//# sourceMappingURL=index.d.ts.map