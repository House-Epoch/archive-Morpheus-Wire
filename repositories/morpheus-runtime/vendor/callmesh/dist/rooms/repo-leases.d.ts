/**
 * The promote gate (R3). Promoting work into a repository holds one lease per repository, keyed by the real path of
 * the repository's git common directory, so every folder of one repository (a subfolder, another package, a linked
 * worktree) waits behind the same lease, across rooms and across processes. Lock order: this lease first, the room's
 * ledger lock after; the merge itself runs outside the ledger lock. A member's death record never takes this lease.
 *
 * The lease is a ticket file (lock-ticket.ts: {pid, startMs, leaseUntilMs, fence}) at
 * <lease dir>/repo/<hash of key>.lock, next to a .fence file holding the last fence ever granted for the key, so
 * fences only grow. A holder in this process renews its ticket while it holds it.
 *
 * `acquire` waits while the ticket is held. It does not take over a lease whose holder process still runs past its
 * lease (that is `takeover`); a lease whose holder process is gone is taken once the holder's whole tree is confirmed
 * gone. `takeover` takes an expired lease: it proves the holder is the process it claimed ({pid, startMs}), kills its
 * whole tree, confirms every process of it is gone, and only then writes fence + 1.
 */
export interface LeaseHolder {
    pid: number;
    startMs: number;
}
export interface LeaseOptions {
    /** Where the lease files live (default: <state dir>/rooms/leases) */
    dir?: string;
    /** false = never renew (default: renewed while held when the holder is this process) */
    renew?: boolean;
}
export interface RepoLease {
    fence: number;
    /** True while this lease is still the current one (its ticket, and no higher fence since) */
    held(): boolean;
    /** Writes `data` to `file` only while this lease is current: a holder taken over is refused (code fenced_out). */
    fencedWrite(file: string, data: string | Buffer): void;
    release(): void;
}
/** One key per repository: the real path of its git common directory (lower-cased on Windows). A folder outside
 *  any repository is its own key. */
export declare function canonicalRepoKey(cd: string): string;
export declare function acquireRepoLease(key: string, holder: LeaseHolder, ttlMs: number, opts?: LeaseOptions): Promise<RepoLease>;
/** Takes over an expired lease (see the module note). Refuses a live one with code lease_live. */
export declare function takeover(key: string, holder: LeaseHolder, ttlMs?: number, opts?: LeaseOptions): Promise<RepoLease>;
//# sourceMappingURL=repo-leases.d.ts.map