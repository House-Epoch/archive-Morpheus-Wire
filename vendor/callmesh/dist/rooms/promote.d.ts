/** How long a promote may hold its repository lease before another holder may take it over. */
export declare const PROMOTE_LEASE_MS: number;
export interface PromoteOptions {
    /** The member whose work is promoted */
    member?: string;
    /** The work to run while the repository lease is held (the merge). Gets the lease's fence: check it at the
     *  target before writing. */
    run?: (ctx: {
        repoKey: string;
        fence: number;
    }) => Promise<unknown> | unknown;
}
export interface PromoteResult {
    repoKey: string;
    fence: number;
    member?: string;
    result?: unknown;
}
/**
 * Runs a promote under its repository lease: lease first, then the work, then the record (`record` takes the room's
 * ledger lock only for its one append), then release. `pauseMs` holds the lease idle first (tests read it from the
 * environment before the first await).
 */
export declare function promoteUnderLease(cd: string, opts: PromoteOptions, pauseMs: number, record: (r: PromoteResult) => Promise<unknown>, leaseDir?: string): Promise<PromoteResult>;
//# sourceMappingURL=promote.d.ts.map