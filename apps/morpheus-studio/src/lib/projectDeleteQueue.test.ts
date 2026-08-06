import { afterEach, describe, expect, it, vi } from 'vitest';
import {
  enqueueProjectDeletes,
  isProjectDeletePending,
  pendingProjectDeleteIds,
  resetProjectDeleteQueueForTests,
  subscribeProjectDeletes,
  type ProjectDeleteOutcome,
} from './projectDeleteQueue';

afterEach(() => {
  resetProjectDeleteQueueForTests();
  vi.restoreAllMocks();
});

const target = (id: string) => ({ id, name: `Project ${id}` });

/** A delete that only resolves when the test says so. */
function deferred() {
  let resolve!: () => void;
  let reject!: (error: unknown) => void;
  const promise = new Promise<void>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

describe('enqueueProjectDeletes', () => {
  it('marks targets pending immediately so the list can drop their cards', async () => {
    const gate = deferred();
    const batch = enqueueProjectDeletes([target('a')], { deleteProject: () => gate.promise });

    expect(pendingProjectDeleteIds()).toEqual(['a']);
    expect(isProjectDeletePending('a')).toBe(true);

    gate.resolve();
    await batch;
    expect(pendingProjectDeleteIds()).toEqual([]);
  });

  it('deletes one project at a time — a parallel burst 502s the bridge', async () => {
    const started: string[] = [];
    const gates = new Map([
      ['a', deferred()],
      ['b', deferred()],
    ]);
    const batch = enqueueProjectDeletes([target('a'), target('b')], {
      deleteProject: (id) => {
        started.push(id);
        return gates.get(id)!.promise;
      },
    });

    await Promise.resolve();
    expect(started).toEqual(['a']);

    gates.get('a')!.resolve();
    await vi.waitFor(() => expect(started).toEqual(['a', 'b']));

    gates.get('b')!.resolve();
    await batch;
  });

  it('chains a second batch behind the first instead of racing it', async () => {
    const order: string[] = [];
    const first = deferred();
    const firstBatch = enqueueProjectDeletes([target('a')], {
      deleteProject: (id) => {
        order.push(id);
        return first.promise;
      },
    });
    const secondBatch = enqueueProjectDeletes([target('b')], {
      deleteProject: (id) => {
        order.push(id);
        return Promise.resolve();
      },
    });

    await Promise.resolve();
    expect(order).toEqual(['a']);

    first.resolve();
    await Promise.all([firstBatch, secondBatch]);
    expect(order).toEqual(['a', 'b']);
  });

  it('ignores a repeat confirm on a project already being deleted', async () => {
    const deleteProject = vi.fn(() => Promise.resolve());
    const gate = deferred();
    const first = enqueueProjectDeletes([target('a')], { deleteProject: () => gate.promise });
    const second = await enqueueProjectDeletes([target('a')], { deleteProject });

    expect(second).toEqual([]);
    expect(deleteProject).not.toHaveBeenCalled();

    gate.resolve();
    await first;
  });

  it('reports a failure instead of throwing — no dialog is left to catch it', async () => {
    const settled: ProjectDeleteOutcome[] = [];
    const outcomes = await enqueueProjectDeletes([target('a'), target('b')], {
      deleteProject: (id) => (id === 'a' ? Promise.reject(new Error('boom')) : Promise.resolve()),
      onSettled: (outcome) => settled.push(outcome),
    });

    expect(outcomes.map((outcome) => outcome.ok)).toEqual([false, true]);
    expect(settled).toHaveLength(2);
    expect((settled[0].error as Error).message).toBe('boom');
    // A failed delete must not keep filtering its own card out of the list.
    expect(pendingProjectDeleteIds()).toEqual([]);
  });

  it('clears the pending id before reporting, so a restore is not filtered back out', async () => {
    const pendingAtReport: string[] = [];
    await enqueueProjectDeletes([target('a')], {
      deleteProject: () => Promise.reject(new Error('nope')),
      onSettled: () => pendingAtReport.push(...pendingProjectDeleteIds()),
    });
    expect(pendingAtReport).toEqual([]);
  });

  it('keeps running when a handler throws — one bad callback cannot wedge the queue', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {});
    const deleted: string[] = [];
    await enqueueProjectDeletes([target('a'), target('b')], {
      deleteProject: (id) => {
        deleted.push(id);
        return Promise.resolve();
      },
      onSettled: () => {
        throw new Error('render exploded');
      },
    });
    expect(deleted).toEqual(['a', 'b']);

    // And the chain still accepts work afterwards.
    const after = await enqueueProjectDeletes([target('c')], {
      deleteProject: () => Promise.resolve(),
    });
    expect(after.map((outcome) => outcome.ok)).toEqual([true]);
  });
});

describe('subscribeProjectDeletes', () => {
  it('replays the current set on subscribe so a remount paints correctly', async () => {
    const gate = deferred();
    const batch = enqueueProjectDeletes([target('a')], { deleteProject: () => gate.promise });

    const seen: string[][] = [];
    const unsubscribe = subscribeProjectDeletes((ids) => seen.push(ids));
    expect(seen[0]).toEqual(['a']);

    gate.resolve();
    await batch;
    expect(seen.at(-1)).toEqual([]);

    unsubscribe();
    await enqueueProjectDeletes([target('b')], { deleteProject: () => Promise.resolve() });
    expect(seen.at(-1)).toEqual([]);
  });
});
