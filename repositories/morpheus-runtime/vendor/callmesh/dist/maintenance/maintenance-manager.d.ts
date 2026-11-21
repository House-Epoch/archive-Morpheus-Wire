import { CliProviderDriver } from '../providers/provider-contract';
import { MaintenanceOptions, ProviderMaintenanceReport } from '../types/interaction';
/**
 * Runs automatic lifecycle maintenance for an individual CLI provider:
 * 1. Auto-detects installation across known OS install locations & PATH.
 * 2. If missing and `autoInstall === true`, runs the provider's official install command.
 * 3. If `autoUpdate === true`, runs the provider's update command (if already up to date,
 *    it reports `alreadyUpToDate: true` and continues seamlessly).
 * 4. Checks authentication status; if unauthenticated and `autoLogin === true`, runs
 *    the scripted browser confirmation flow and re-verifies readiness.
 */
export declare function ensureProviderMaintained(driver: CliProviderDriver, options?: MaintenanceOptions, customBinaryPath?: string): Promise<ProviderMaintenanceReport>;
//# sourceMappingURL=maintenance-manager.d.ts.map