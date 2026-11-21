import type { CallmeshRouter } from '../router';
import type { ProviderModelList } from '../providers/provider-contract';
export interface CachedModelList extends ProviderModelList {
    /** true when the tool could not be asked just now and this is the last list it gave */
    stale?: boolean;
    /** why the tool could not be asked, set together with `stale` */
    error?: string;
}
/** Why a model could not be checked: its list is old, the tool gives only examples, or no list was ever obtained. */
export type UnverifiableReason = 'stale' | 'partial' | 'never_fetched';
/**
 * The answer of a model check, always one of three:
 *  - known: the model is listed (in any list, however old or partial).
 *  - unknown: a fresh, complete list does not contain it. Only this answer may be refused as an unknown model.
 *  - unverifiable ("cannot tell"): the list is stale, partial, or was never fetched; `reason` says which.
 */
export interface ModelCheck {
    status: 'known' | 'unknown' | 'unverifiable';
    models: string[];
    message?: string;
    /** with status 'unverifiable': why */
    reason?: UnverifiableReason;
    /** with reason 'stale': when the list was fetched */
    since?: string;
    /** with status 'unverifiable': true when asking the tool again (a refresh) could settle it */
    refreshable?: boolean;
}
/**
 * Default age after which a saved list no longer proves a model is missing (a stale list answers 'unverifiable', never 'unknown').
 * A list older than the daily refresh interval can only be in hand because the tool could not be asked again.
 */
export declare const DEFAULT_PROOF_MAX_AGE_MS: number;
/**
 * Remembers each family's model list on disk (`<state dir>/models.json`) so the tools are asked at most once a day.
 * The lists themselves always come from the tools; nothing here is hard-coded.
 */
export declare class ModelCatalog {
    private readonly router;
    private readonly file;
    private readonly maxAgeMs;
    private readonly proofMaxAgeMs;
    /**
     * `maxAgeMs`: how long a saved list is used before the tool is asked again (default one day).
     * `proofMaxAgeMs`: how old a saved list may be and still prove a model does not exist (default DEFAULT_PROOF_MAX_AGE_MS).
     */
    constructor(router: CallmeshRouter, opts?: {
        stateDir?: string;
        maxAgeMs?: number;
        proofMaxAgeMs?: number;
    });
    private load;
    private save;
    /**
     * Runs `fn` while this process holds the catalog's lock (`models.json.lock`, the engine's lock ticket): the one place the
     * read, merge and save of models.json happen, so no other process can save between this one's read and its write.
     * A ticket whose owner is gone, whose lease ran out or whose pid was reused is taken over at once (staleTicket).
     */
    private withLock;
    /** Puts one provider's list into models.json: read, merge and save as one unit across processes. */
    private store;
    private fresh;
    get(provider: string, opts?: {
        refresh?: boolean;
    }): Promise<CachedModelList>;
    all(opts?: {
        refresh?: boolean;
    }): Promise<Record<string, CachedModelList | {
        error: string;
    }>>;
    /** True when the list cannot prove a model missing: the tool could not be asked again just now, or it is older than the proof age limit. */
    private tooOldToProve;
    /** True when the provider's driver can be asked for its models (so a refresh is worth suggesting). */
    private canRefresh;
    check(provider: string, model: string): Promise<ModelCheck>;
}
//# sourceMappingURL=model-catalog.d.ts.map