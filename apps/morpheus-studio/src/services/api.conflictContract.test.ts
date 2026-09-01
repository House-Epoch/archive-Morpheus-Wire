import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
  API,
  configureBackendBase,
  isDeadLetteredJobError,
  setApiAccessToken,
} from './api';

const WORKER_ID = 'atom_outline';

/**
 * A 409 is the server describing state it understood, and the UI is built on
 * two of them: `job_dead_lettered` (clear the failure, then retry) and
 * `authoring_revision_mismatch` (replan). Both have to survive the trip to the
 * caller.
 *
 * They did not. 409 was in the rebind-retry status list, and the rebind retry
 * re-sends the same Idempotency-Key, so the second attempt collided with the
 * first attempt's own pending row and came back `idempotent_request_pending`.
 * WorkersAPI.retry then saw an unknown error, skipped the automatic
 * clear-failure, and reported "Could not retry project" on a project that
 * stayed stalled -- retry being the only affordance that could free it
 * (live 2026-08-21).
 *
 * The fetch stub below models the gateway's real idempotency rule -- a repeated
 * (path, Idempotency-Key) pair answers `idempotent_request_pending` -- so a
 * same-key replay is punished here exactly as it is in production.
 */
type Reply = { status: number; body: unknown };

let requests: { path: string; key: string | null }[] = [];
/** A fresh project per test: rebind cooldowns are module state keyed by id. */
let projectId = '';
let projectCounter = 0;

function respondInOrder(replies: Reply[]): void {
  let index = 0;
  const claimed = new Set<string>();

  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const path = new URL(String(input), 'http://studio.test').pathname;
      const headers = new Headers(init?.headers || {});
      const key = headers.get('idempotency-key');
      const json = (status: number, body: unknown) =>
        new Response(JSON.stringify(body), {
          status,
          headers: { 'Content-Type': 'application/json' },
        });

      // The rebind healer's own call. Always available, so the 409 rebind path
      // is genuinely reachable and the test is not passing for want of a token.
      if (path.endsWith('/select')) {
        return json(200, { apiBaseUrl: `/runtime/${projectId}` });
      }

      requests.push({ path, key });

      if (key) {
        const claim = `${path}::${key}`;
        if (claimed.has(claim)) {
          return json(409, { error: 'idempotent_request_pending' });
        }
        claimed.add(claim);
      }

      const reply = replies[Math.min(index, replies.length - 1)];
      index += 1;
      return json(reply.status, reply.body);
    }),
  );
}

const DEAD_LETTERED: Reply = {
  status: 409,
  body: {
    code: 'job_dead_lettered',
    detail: "Worker 'atom_outline' is dead-lettered.",
    action: 'clear_failure',
  },
};

const OK: Reply = { status: 200, body: {} };

const retryCalls = () => requests.filter((request) => request.path.endsWith('/retry'));

beforeEach(() => {
  requests = [];
  projectCounter += 1;
  projectId = `conflict_contract_${projectCounter}`;
  setApiAccessToken('test-token');
  configureBackendBase(`/runtime/${projectId}`);
});

afterEach(() => {
  vi.unstubAllGlobals();
  setApiAccessToken(null);
});

describe('a 409 reaches the caller with its own code', () => {
  it('sends the retry directly without redundant spend preflights', async () => {
    respondInOrder([OK]);

    await API.workers.retry(projectId, 'video_generation');

    expect(requests.map((request) => request.path)).toEqual([
      `/runtime/${projectId}/api/projects/${projectId}/workers/video_generation/retry`,
    ]);
  });

  it('recovers a dead-lettered job by clearing the failure and re-issuing', async () => {
    respondInOrder([DEAD_LETTERED, OK, OK]);

    await API.workers.retry(projectId, WORKER_ID);

    const paths = requests.map((request) => request.path);
    expect(paths.filter((path) => path.endsWith('/clear-failure'))).toHaveLength(1);
    expect(retryCalls()).toHaveLength(2);
  });

  it('does not re-send the same idempotency key after a conflict', async () => {
    respondInOrder([DEAD_LETTERED, OK, OK]);

    await API.workers.retry(projectId, WORKER_ID);

    const keys = retryCalls().map((request) => request.key);
    expect(keys).toHaveLength(2);
    expect(keys[0]).toBeTruthy();
    expect(keys[0]).not.toBe(keys[1]);
  });

  it('hands the dead-letter problem to the caller, not a pending conflict', async () => {
    // The classification the recovery above depends on. A same-key replay
    // replaces this code with `idempotent_request_pending` and the retry
    // button stops being able to clear a dead-letter at all.
    //
    // A job still dead-lettered after the clear, so the re-issued retry raises
    // it again and the caller can be asked what it received.
    respondInOrder([DEAD_LETTERED, OK, DEAD_LETTERED]);

    await expect(API.workers.retry(projectId, WORKER_ID)).rejects.toSatisfy(
      (err: unknown) => isDeadLetteredJobError(err) || failWith(err),
    );
  });

  it('keeps a revision mismatch classifiable by the caller', async () => {
    respondInOrder([
      {
        status: 409,
        body: {
          code: 'authoring_revision_mismatch',
          detail: 'Story changes were detected.',
          action: 'replan',
        },
      },
    ]);

    await expect(API.workers.retry(projectId, WORKER_ID)).rejects.toMatchObject({
      code: 'authoring_revision_mismatch',
    });
    expect(retryCalls()).toHaveLength(1);
  });
});

/** Surfaces the code we actually got, so a failure names the regression. */
function failWith(err: unknown): never {
  const code = (err as { code?: string })?.code;
  throw new Error(`expected job_dead_lettered to reach the caller, got ${code}`);
}
