import { CliProviderDriver } from '../../providers/provider-contract';
import { ProviderId } from '../../types/interaction';
export type HealthState = 'pass' | 'fail' | 'unknown' | 'not_applicable';
export interface HealthObservation {
    state: HealthState;
    detail: string;
    observedAt?: string;
    expiresAt?: string;
}
export type HealthDimension = 'configuration' | 'authentication' | 'entitlement' | 'protocol' | 'execution' | 'requiredTools' | 'policy';
export interface ConnectorHealth {
    provider: ProviderId;
    installation: HealthObservation;
    configuration: HealthObservation;
    authentication: HealthObservation;
    entitlement: HealthObservation;
    protocol: HealthObservation;
    execution: HealthObservation;
    requiredTools: HealthObservation;
    policy: HealthObservation;
    readiness: HealthObservation;
    binaryPath?: string;
    version?: string;
}
export interface HealthOptions {
    binaryPath?: string;
    observations?: Partial<Record<HealthDimension, HealthObservation>>;
    now?: Date;
}
/** Filesystem-only discovery; never invokes a provider CLI, login, install, update, or a model request. Explicit observations must be scoped by the caller. */
export declare function assessConnector(driver: CliProviderDriver, options?: HealthOptions): Promise<ConnectorHealth>;
//# sourceMappingURL=index.d.ts.map