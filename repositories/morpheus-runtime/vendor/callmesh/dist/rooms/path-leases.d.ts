/**
 * Shared-space path leases (R3). In a room whose members all work in one folder (sharedCwd), a member that is about
 * to write claims the paths it will write as globs. Two claims of different holders whose globs can match a common
 * path never hold at the same time; claims on disjoint paths hold in parallel. Claims are served in arrival order.
 * Reads and posts never take a path lease.
 *
 * Every claim is a ticket file (lock-ticket.ts: {pid, startMs, leaseUntilMs, fence} plus holder and globs) in the
 * table's folder, named so that names sort by arrival. Any process that uses the same folder shares the table. A
 * claim holds when no earlier live claim of another holder overlaps it. A claim whose process is gone, or whose lease
 * ran out, is removed only after its holder's whole process tree is confirmed gone (holder-tree.ts).
 *
 * Glob dialect: '/'-separated segments; '**' matches any number of segments; '*' and '?' match within a segment.
 * Overlap is decided conservatively: when it cannot be ruled out, the globs overlap.
 */
export interface PathLease {
    /** The claim's id (its ticket name): any process may release it by id */
    id: string;
    /** True while this claim's ticket is still in the table (not taken over) */
    held(): boolean;
    /** Writes `data` to `file` only while the claim is held: a claim taken over is refused (code fenced_out). */
    fencedWrite(file: string, data: string | Buffer): void;
    release(): void;
}
/** True when some path could match both globs. */
export declare function globsOverlap(a: string, b: string): boolean;
export declare class PathLeaseTable {
    readonly dir: string;
    private readonly own;
    private readonly pollMs;
    /** `dir` = the table's folder (shared by every process that names it); none = a private table of its own. */
    constructor(dir?: string, opts?: {
        pollMs?: number;
    });
    /** Resolves once no earlier live claim of another holder overlaps `globs`. */
    acquire(globs: string[], holder: string, opts?: {
        leaseMs?: number;
        waitMs?: number;
    }): Promise<PathLease>;
    /** Releases a claim by id, from any process. False when there is no such claim. */
    releaseById(id: string): boolean;
    /** The claims now holding, oldest first (for progress views and tests). */
    held(): Array<{
        holder: string;
        globs: string[];
        pid: number;
    }>;
    private names;
    private blocked;
}
/** The table for a shared folder, kept in `leaseDir` (default <state dir>/rooms/leases): rooms and processes that
 *  share the folder share its table. */
export declare function pathLeaseTableFor(folder: string, leaseDir?: string): PathLeaseTable;
//# sourceMappingURL=path-leases.d.ts.map