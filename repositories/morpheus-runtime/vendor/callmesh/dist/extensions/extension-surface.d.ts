import type { CallmeshRouter } from '../router';
import { FeatureSurface } from '../surface/feature-surface';
/**
 * Reads the extension playbook. The compiled file lives in `dist/extensions/` or `.build-extensions/extensions/`
 * (and the source in `src/extensions/`), all two levels below the repository root.
 */
export declare function readPlaybook(): string;
export declare function createExtensionSurface(router: CallmeshRouter): FeatureSurface;
//# sourceMappingURL=extension-surface.d.ts.map