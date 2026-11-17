import { AdmissionStore } from '../ops/admission';
import { CallmeshRouter } from '../router';
import { FeatureSurface } from '../surface/feature-surface';
import { NameDirectory } from '../names/name-directory';
import type { OpSchema } from '../ops/registry';
import { JobManager } from './job-manager';
import { BeadsSource } from '../rooms/opstead-beads';
import { policyEvidence } from '../process/policy-evidence';
/** Job kinds a caller may start directly. Every other kind belongs to a feature and is started only by that feature. */
export declare const DEFAULT_PUBLIC_JOB_KINDS: string[];
export declare const START_PROPERTIES: Record<string, OpSchema>;
/** Fields every door may send besides the job's own: the retry key's other names, the old conversation id, the MCP token. */
export declare const START_ENVELOPE: string[];
export declare function createJobSurface(router: CallmeshRouter, jobs?: JobManager, opts?: {
    publicKinds?: string[];
    names?: NameDirectory;
    admissions?: AdmissionStore;
    beadsSource?: BeadsSource;
    policyEvidence?: () => ReturnType<typeof policyEvidence>;
}): FeatureSurface & {
    jobs: JobManager;
};
//# sourceMappingURL=job-surface.d.ts.map