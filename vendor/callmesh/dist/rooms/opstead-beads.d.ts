import type { HoldSnapshot } from './opstead-coordination';
export type BeadsComment = {
    id?: string;
    text: string;
    author?: string;
};
export type BeadsIssue = {
    id: string;
    dependencies?: {
        id: string;
        dependency_type: string;
    }[];
};
export interface BeadsCapture {
    revision: string;
    consistent: boolean;
    admissionFence: boolean;
    show(ref: string): Promise<BeadsIssue>;
    comments(ref: string): Promise<BeadsComment[]>;
    dependents?(ref: string): Promise<{
        id: string;
        dependency_type: string;
    }[]>;
    currentRevision(): Promise<string | null>;
}
export interface BeadsSource {
    capture(): Promise<BeadsCapture>;
}
export type JournalEvidence = {
    target: string;
    hold_id: string;
    operation_key_hash: string;
    payload_digest: string;
    comment_id: string | null;
    actor: string;
    previous_operation_key_hash?: string;
};
export type LoadedHoldSnapshot = HoldSnapshot & {
    work_ref: string;
    reason?: string;
    admission_fence: boolean;
    consistency: 'non_atomic_verified' | 'atomic_snapshot' | 'unknown';
    journal_events: JournalEvidence[];
};
/** Kernel owns generation and receipts. Managed Beads writes must first fence
 * admission and reconcile journal outcome before generation is released. */
export type ManagedHoldFence = {
    work_ref: string;
    generation: number;
    snapshot_revision: string;
    consistency: 'non_atomic_verified' | 'atomic_snapshot';
};
export declare function checkManagedHoldFence(snapshot: LoadedHoldSnapshot, expected: ManagedHoldFence, currentGeneration: number): boolean;
/** Concrete bounded read adapter. Its individual CLI calls are NOT an atomic snapshot. */
export declare class BeadsCliSource implements BeadsSource {
    private executable;
    private cwd;
    constructor(executable: string, cwd: string);
    capture(): Promise<BeadsCapture>;
}
export declare function loadHoldSnapshot(source: BeadsSource, workRef: string, maxIssues?: number): Promise<LoadedHoldSnapshot>;
export declare function verifyHoldSnapshot(source: BeadsSource, snapshot: LoadedHoldSnapshot): Promise<boolean>;
export type AffectedSnapshot = {
    target: string;
    available: boolean;
    complete: boolean;
    revision: string;
    affected_dependants: string[];
    consistency: 'non_atomic_verified' | 'unknown';
    reason?: string;
};
export declare function loadAffectedSnapshot(source: BeadsSource, target: string, maxIssues?: number): Promise<AffectedSnapshot>;
//# sourceMappingURL=opstead-beads.d.ts.map