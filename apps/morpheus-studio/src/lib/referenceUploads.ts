// Reference-image uploads that run in the background, and the approve lock
// they hold while they do.
//
// Dropping one photograph on a cast card can occupy every state of an age
// branch, and each of those is a file write on the backend. Blocking the
// operator behind that — a modal they cannot dismiss, a panel they cannot
// leave — turned a bulk convenience into the slowest way to do the job. The
// uploads now run detached, so the one thing that must NOT happen is the
// pipeline being approved past a reference that is still in the air: the gate
// would render a generated interpretation of a person whose photograph was
// seconds from landing, which is the exact failure applying-to-many exists to
// prevent.
//
// So the queue is not bookkeeping — it is the interlock. Entries live only in
// memory (never persisted); a reload drops them, which is correct, because a
// reload also drops the in-flight requests they describe.

export interface PendingReferenceUpload {
  /** Queue entry id. Doubles as the sonner toast id for this upload. */
  id: string;
  /** Project the upload belongs to — the lock is per project, not global. */
  projectId: string;
  entityId: string;
  /** "Nadia — casual", for the toast and the approve button's tooltip. */
  label: string;
  /**
   * State cards this single upload occupies: 1 for the dropped card alone,
   * more when the operator fanned it out across the branch.
   */
  stateCount: number;
}

/** Uploads still in flight for one project. */
export function pendingUploadsForProject(
  uploads: PendingReferenceUpload[] | undefined,
  projectId: string | null | undefined,
): PendingReferenceUpload[] {
  if (!projectId) return [];
  return (uploads || []).filter((upload) => upload.projectId === projectId);
}

/** State cards the in-flight uploads are still writing, across all of them. */
export function pendingStateCount(uploads: PendingReferenceUpload[]): number {
  return uploads.reduce((total, upload) => total + Math.max(1, upload.stateCount), 0);
}

/**
 * Why the approve button is locked, in one line.
 *
 * Names the count rather than saying "please wait": an operator who dropped
 * one image on an eight-state branch should see that eight cards are landing,
 * so the wait reads as their own instruction finishing rather than the studio
 * stalling.
 */
export function referenceUploadLockTitle(uploads: PendingReferenceUpload[]): string {
  if (uploads.length === 0) return '';
  const states = pendingStateCount(uploads);
  const subject =
    uploads.length === 1
      ? `Uploading ${uploads[0].label}`
      : `Uploading ${uploads.length} references`;
  const detail = states > uploads.length ? ` (${states} state cards)` : '';
  return `${subject}${detail} — approve unlocks when the upload finishes`;
}
