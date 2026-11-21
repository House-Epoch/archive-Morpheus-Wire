import { CallmeshRouter } from '../router';
import { FeatureSurface } from '../surface/feature-surface';
import { NameDirectory } from './name-directory';
/** The refusal codes of the model check: a model a fresh complete list lacks, and a model that could not be checked under strict. */
export declare const UNKNOWN_MODEL_CODE = "unknown_model";
export declare const MODEL_UNVERIFIABLE_CODE = "model_unverifiable";
export type ModelCheckFn = (provider: string, model: string) => Promise<{
    status: 'known' | 'unknown' | 'unverifiable';
    models: string[];
    message?: string;
    reason?: 'stale' | 'partial' | 'never_fetched';
    refreshable?: boolean;
}>;
/** What a saved name reports about its model check: the three answers kept apart, and for "cannot tell" the reason. */
export interface ModelCheckReport {
    status: 'known' | 'unknown' | 'unverifiable';
    reason?: 'stale' | 'partial' | 'never_fetched';
    refreshable?: boolean;
}
export declare function createNameSurface(router: CallmeshRouter, names?: NameDirectory, opts?: {
    checkModel?: ModelCheckFn;
    strictModels?: boolean;
}): FeatureSurface & {
    names: NameDirectory;
};
//# sourceMappingURL=name-surface.d.ts.map