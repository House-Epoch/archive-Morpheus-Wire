import type { CliProviderDriver } from '../../providers/provider-contract';
import type { CallingBuild, ProviderDiscoveryResult } from '../../types/interaction';
/** Only the managed gate stamps this after validating the exact native executable. */
export declare function markManagedExecutable(build: CallingBuild): void;
/** Existing unmanaged driver overrides retain their discovery contract. Managed execution uses its admitted path. */
export declare function discoverForExecution(driver: CliProviderDriver, build: CallingBuild): Promise<ProviderDiscoveryResult>;
//# sourceMappingURL=marker.d.ts.map