import { afterEach, expect, it, vi } from 'vitest';
import { webcrypto } from 'node:crypto';
import { API, configureBackendBase, setApiAccessToken } from './api';
import { resetEditCommandState } from './checkpointEdits';

afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); setApiAccessToken(null); });

it.each([true, false])('waits for the same command with a bounded retry count (completes=%s)', async (completes) => {
  vi.useFakeTimers();
  // This test exercises HTTP retry timers; the real digest is covered by the
  // checkpoint command tests and can complete outside the fake timer queue.
  vi.stubGlobal('crypto', {
    randomUUID: webcrypto.randomUUID.bind(webcrypto),
    subtle: { digest: vi.fn(async () => new Uint8Array(32).buffer) },
  });
  sessionStorage.clear(); resetEditCommandState();
  configureBackendBase('/runtime/pending-project');
  setApiAccessToken('test-token');
  const keys: (string | null)[] = [];
  vi.stubGlobal('fetch', vi.fn(async (_url, init) => {
    keys.push(new Headers(init.headers).get('idempotency-key'));
    const done = completes && keys.length === 2;
    return new Response(JSON.stringify(done ? { status: 'queued' } : { error: 'idempotent_request_pending' }), {
      status: done ? 200 : 409, headers: { 'Content-Type': 'application/json', 'Retry-After': '5' },
    });
  }));
  const pending = API.productionRuns.approveStage('pending-project', {
    user_id: 'owner', run_id: 'run', version: 1, context: { authoring_revision: 'source' },
  } as Parameters<typeof API.productionRuns.approveStage>[1], 'frames', {
    command_id: '11111111-1111-4111-8111-111111111111', revision: 1, required_gate: 'script', source_assets: [],
  });
  const observed = pending.then(value => ({ value }), error => ({ error }));
  await vi.runAllTimersAsync();
  const outcome = await observed;
  if (completes) expect(outcome).toEqual({ value: { status: 'queued' } });
  else expect(outcome).toHaveProperty('error');
  expect(keys).toHaveLength(completes ? 2 : 3);
  expect(keys[0]).toBeTruthy();
  expect(new Set(keys).size).toBe(1);
});
