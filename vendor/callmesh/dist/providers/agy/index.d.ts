import { CallingBuild, ExecutionResult, MaintenanceOptions, ParsedProviderEvent, PreparedTurn, ProviderDiscoveryResult, TurnInput } from '../../types/interaction';
import { CliProviderDriver, DeliveryLimit, CommandSpec, ProviderModel, ProviderModelList, ProviderSessionDriver } from '../provider-contract';
/**
 * How the prompt reaches agy. A short prompt is the -p argument. A long one goes over standard input as one
 * stream-json user message (`--input-format stream-json`; agy runs that turn and exits when input ends).
 */
export declare function agyPromptRoute(prompt: string): {
    args: string[];
    stdinText?: string;
};
export declare function parseAgyStreamLine(line: string): ParsedProviderEvent[];
export declare function extractAgyResponseText(events: ParsedProviderEvent[], rawStdout: string): string;
/** Reads the output of `agy models`: one `id<TAB>Display Name` line per model; anything else (progress text) is ignored. */
export declare function parseAgyModels(text: string): ProviderModel[];
export declare class AgyProviderDriver implements CliProviderDriver {
    readonly provider: "agy";
    readonly displayName = "Antigravity CLI (agy)";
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
    /** How a prompt reaches this CLI: a short prompt is the -p argument; a long one switches to stdin (stream-json). */
    deliveryLimit(launcherPath?: string): DeliveryLimit;
    buildSingleCallCommand(binaryPath: string, build: CallingBuild, turn: PreparedTurn): CommandSpec;
    buildConversationalTurnCommand(binaryPath: string, build: CallingBuild, turn: PreparedTurn, providerSessionId: string): CommandSpec;
    executeSingleCall(build: CallingBuild, turn: PreparedTurn, input: TurnInput): Promise<ExecutionResult>;
    createSession(build: CallingBuild): ProviderSessionDriver;
}
//# sourceMappingURL=index.d.ts.map