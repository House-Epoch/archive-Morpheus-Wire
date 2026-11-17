import { CallingBuild, ExecutionResult, MaintenanceOptions, ParsedProviderEvent, PreparedTurn, ProviderDiscoveryResult, TurnInput } from '../../types/interaction';
import { CliProviderDriver, DeliveryLimit, CommandSpec, ProviderModel, ProviderModelList, ProviderSessionDriver } from '../provider-contract';
export declare function parseKimiStreamLine(line: string): ParsedProviderEvent[];
export declare function extractKimiResponseText(events: ParsedProviderEvent[], rawStdout: string, rawStderr?: string): string;
/** Reads the tool's own config.toml: every `[models."<id>"]` table is a model; top-level `default_model = "<id>"` marks the default. */
export declare function parseKimiModels(tomlText: string): ProviderModel[];
export declare class KimiProviderDriver implements CliProviderDriver {
    readonly provider: "kimi";
    readonly displayName = "Kimi Code CLI";
    readonly confinement: "folder-only";
    /** Parent-environment variables this CLI needs for its own sign-in and configuration (see CHILD_ENV_ALLOWLIST) */
    readonly inheritEnv: readonly string[];
    readonly supportsEffort = false;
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
    /** How a prompt reaches this CLI: the prompt is the -p argument only (no file or stdin option); a long or cmd-cut one becomes a pointer to a file. */
    deliveryLimit(launcherPath?: string): DeliveryLimit;
    buildSingleCallCommand(binaryPath: string, build: CallingBuild, turn: PreparedTurn): CommandSpec;
    buildConversationalTurnCommand(binaryPath: string, build: CallingBuild, turn: PreparedTurn, providerSessionId: string): CommandSpec;
    executeSingleCall(build: CallingBuild, turn: PreparedTurn, input: TurnInput): Promise<ExecutionResult>;
    createSession(build: CallingBuild): ProviderSessionDriver;
}
//# sourceMappingURL=index.d.ts.map