import { CallingBuild, ExecutionResult, PreparedTurn, ProviderId, TurnInput } from '../../types/interaction';
import { CliProviderDriver, ProviderSessionDriver } from '../../providers/provider-contract';
import { ConnectorDescriptor } from '../knowledge';
import { HealthDimension, HealthObservation } from '../health';
import { ClockReading } from '../controller';
export declare function configFingerprintKey(canonicalPath: string): string;
export interface AdmittedConnectorProfile {
    provider: ProviderId;
    principal: string;
    applicationId: string;
    profileId: string;
    workspace: string;
    allowedDirectories: string[];
    binary: {
        path: string;
        sha256: string;
    };
    configFiles: Array<{
        path: string;
        sha256?: string;
        absent?: boolean;
    }>;
    descriptor: ConnectorDescriptor;
    currentFingerprints: Record<string, string>;
    requiredCapabilities: string[];
    cleanupProof: 'root-exit' | 'job-empty' | 'unverified';
    buildFingerprint: string;
    healthScope: string;
    health: Partial<Record<HealthDimension, HealthObservation>>;
}
export interface ConnectorControlOptions {
    profileForBuild(build: CallingBuild): Promise<AdmittedConnectorProfile | undefined>;
    clock?: () => ClockReading;
}
/** Known active configuration paths for the actual worker environment and workspace. */
export declare function connectorConfigPaths(build: CallingBuild, inheritEnv?: readonly string[]): string[];
/** The proof scope binds owner-provided health observations to this exact profile. */
export declare function connectorHealthScope(profile: Omit<AdmittedConnectorProfile, 'healthScope' | 'health'>): string;
/** Digest only. Never return the selected environment or settings. */
export declare function connectorBuildFingerprint(build: CallingBuild, inheritEnv?: readonly string[]): string;
export declare class ConnectorRuntime {
    private readonly options;
    private readonly states;
    private readonly clock;
    constructor(options: ConnectorControlOptions);
    snapshots(): {
        phase: import("../controller").ConnectorPhase;
        reason: string;
        clock: ClockReading;
        retryAtWallMs?: number;
        retryAtMonotonicMs?: number;
        halfOpenProbeInFlight: boolean;
        observations: number;
        transitions: number;
        profileId: string;
        cleanupEvidence: "unknown";
    }[];
    /** Explicitly release a quarantined binding; the next turn still requires complete fresh proof. */
    readmit(profileId: string): void;
    admit(build: CallingBuild, driver: CliProviderDriver, resuming?: boolean, turn?: PreparedTurn): Promise<string>;
    completed(profileId: string, persistent?: boolean, rootExited?: boolean): void;
    failed(profileId: string): void;
}
export declare class ControlledSession implements ProviderSessionDriver {
    private readonly inner;
    private readonly runtime;
    private readonly driver;
    readonly hydrateState?: (id: string, count: number) => void;
    readonly writeMidRunInput?: (text: string) => void | Promise<void>;
    constructor(inner: ProviderSessionDriver, runtime: ConnectorRuntime, driver: CliProviderDriver);
    get sessionId(): string;
    get provider(): ProviderId;
    get build(): CallingBuild;
    get supportsMidRunInput(): boolean | undefined;
    get midRunInputReason(): string | undefined;
    getProviderSessionId(): string | undefined;
    getTurnCount(): number;
    isClosed(): boolean;
    close(): Promise<void>;
    prepareAdmission(turn: PreparedTurn): Promise<void>;
    sendTurn(turn: PreparedTurn, input: TurnInput): Promise<ExecutionResult>;
}
//# sourceMappingURL=index.d.ts.map