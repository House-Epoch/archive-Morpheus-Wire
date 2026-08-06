// Project deletion, run behind the directory instead of in front of it.
//
// A delete cascades: user_projects, every morpheuswire_* row keyed on the
// project, both Storage buckets, and the /data volume copy. On a project with
// a finished render that is tens of seconds, and a bulk sweep multiplies it.
// The confirm dialog used to sit open for all of it, so the operator paid for
// housekeeping with their whole session — and the one thing they gained by
// watching was nothing, because the outcome is a card that disappears.
//
// So the confirmation closes on the answer and the work continues here. Two
// consequences shape this module:
//
//   - The queue outlives the screen. It is module state, not component state,
//     so opening a project mid-sweep (or bouncing HomeScreen for any other
//     reason) neither cancels the deletes nor loses track of them. A remounted
//     directory subscribes and sees exactly what is still in flight.
//   - Deletes run one at a time. Not an implementation detail: a parallel
//     burst of cascading deletes has produced 502s from the bridge before.
//     Concurrent enqueues chain onto the same runner rather than racing.
//
// The caller supplies the delete function, so this module stays independent of
// the bridge client (and testable without it).

export interface ProjectDeleteTarget {
  id: string;
  /** Display name, for the settled-report copy. */
  name: string;
}

export interface ProjectDeleteOutcome {
  target: ProjectDeleteTarget;
  ok: boolean;
  error?: unknown;
}

export interface ProjectDeleteRun {
  /** Deletes one project. Reject to report that delete as failed. */
  deleteProject: (projectId: string) => Promise<unknown>;
  /** Fires per project as it settles, so the list can react immediately. */
  onSettled?: (outcome: ProjectDeleteOutcome) => void;
  /** Fires once when this enqueued batch is fully done. */
  onBatchSettled?: (outcomes: ProjectDeleteOutcome[]) => void;
}

type PendingListener = (pendingIds: string[]) => void;

const pending = new Map<string, ProjectDeleteTarget>();
const listeners = new Set<PendingListener>();
// The tail of the run chain. Every enqueue appends to it, which is what
// serialises concurrent batches without a lock.
let chain: Promise<void> = Promise.resolve();

/**
 * Run a caller's callback without letting it take the queue down with it.
 *
 * Everything reported out of here lands in React state or a toast, and a
 * throw from one of those would abandon the loop mid-batch, leaving the
 * remaining projects pending forever with nothing running to clear them.
 */
function safeCall(label: string, fn: () => void): void {
  try {
    fn();
  } catch (error) {
    console.error(`Project delete queue ${label} handler threw:`, error);
  }
}

function notify(): void {
  const ids = [...pending.keys()];
  for (const listener of listeners) {
    safeCall('subscriber', () => listener(ids));
  }
}

/** Ids of projects whose delete has been accepted but has not settled yet. */
export function pendingProjectDeleteIds(): string[] {
  return [...pending.keys()];
}

export function isProjectDeletePending(projectId: string): boolean {
  return pending.has(projectId);
}

/**
 * Watch the in-flight set. Returns an unsubscribe.
 *
 * Fires immediately with the current set so a directory that mounts in the
 * middle of a sweep renders the right thing on its first paint rather than
 * after the next settle.
 */
export function subscribeProjectDeletes(listener: PendingListener): () => void {
  listeners.add(listener);
  listener(pendingProjectDeleteIds());
  return () => {
    listeners.delete(listener);
  };
}

/**
 * Queue `targets` for deletion and return when this batch has settled.
 *
 * Already-pending ids are dropped: a second confirm on a card that is already
 * being deleted is the operator repeating themselves, not asking for a second
 * DELETE. The returned promise resolves with one outcome per accepted target
 * and never rejects — a failed delete is reported, not thrown, because by the
 * time it fails there is no dialog left to catch it.
 */
export function enqueueProjectDeletes(
  targets: ProjectDeleteTarget[],
  run: ProjectDeleteRun,
): Promise<ProjectDeleteOutcome[]> {
  // Deduped within the batch as well as against what is already pending. Both
  // checks read `pending` before anything is written to it, so a repeated id in
  // one call would otherwise pass twice: two DELETEs for one project, the first
  // settle clearing the pending entry while the second is still in flight, and
  // that second failing into a false failure and a spurious restore.
  const seen = new Set<string>();
  const accepted = targets.filter((target) => {
    if (!target.id || pending.has(target.id) || seen.has(target.id)) return false;
    seen.add(target.id);
    return true;
  });
  if (accepted.length === 0) {
    safeCall('batch-settled', () => run.onBatchSettled?.([]));
    return Promise.resolve([]);
  }
  for (const target of accepted) {
    pending.set(target.id, target);
  }
  notify();

  const batch = chain.then(async () => {
    const outcomes: ProjectDeleteOutcome[] = [];
    for (const target of accepted) {
      let outcome: ProjectDeleteOutcome;
      try {
        await run.deleteProject(target.id);
        outcome = { target, ok: true };
      } catch (error) {
        console.error('Background project delete failed:', target.id, error);
        outcome = { target, ok: false, error };
      }
      // Clear before reporting: onSettled restores a failed card into the
      // list, and it must not be filtered back out as still-deleting.
      pending.delete(target.id);
      notify();
      outcomes.push(outcome);
      safeCall('settled', () => run.onSettled?.(outcome));
    }
    safeCall('batch-settled', () => run.onBatchSettled?.(outcomes));
    return outcomes;
  });

  // The chain must survive a throw in a caller's callback, or one bad handler
  // would wedge every future delete behind a rejected tail.
  chain = batch.then(
    () => undefined,
    () => undefined,
  );
  return batch;
}

/** Test seam — drops all queue state. Never call this from the app. */
export function resetProjectDeleteQueueForTests(): void {
  pending.clear();
  listeners.clear();
  chain = Promise.resolve();
}
