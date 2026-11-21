import type { CallmeshRouter } from '../router';
import { PROVIDER_ID_PATTERN } from '../providers/driver-schema';
export { PROVIDER_ID_PATTERN };
/**
 * Lists everything wrong with a driver object against the versioned driver schema (src/providers/driver-schema.ts).
 * An empty list means it has every `CliProviderDriver` member with the right type, a valid provider id, a display
 * name, correctly typed capability fields and no unknown data field. Never starts a process.
 */
export declare function staticContractProblems(driver: unknown): string[];
export interface ConformanceCheck {
    key: string;
    title: string;
    status: 'pass' | 'fail' | 'skip';
    detail: string;
}
export interface ConformanceReport {
    id: string;
    passed: boolean;
    live: boolean;
    checks: ConformanceCheck[];
}
/**
 * Runs the uniform conformance bar against one registered driver. Static checks never start a process. Live checks
 * (`opts.live`) start the real command-line tool.
 */
export declare function checkExtension(router: CallmeshRouter, id: string, opts?: {
    live?: boolean;
    cd?: string;
    timeoutMs?: number;
}): Promise<ConformanceReport>;
/** One line per check: PASS/FAIL/SKIP, key, title and detail; then one result line. */
export declare function formatConformanceReport(report: ConformanceReport): string;
//# sourceMappingURL=conformance.d.ts.map