import { afterEach, expect, it, vi } from 'vitest';
import { API, ApiProblemError, configureBackendBase, setApiAccessToken } from './api';

afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); setApiAccessToken(null); });

it('sends a structurally blocked launch once and retains its recovery and support identity', async () => {
  const projectId = 'schema-blocked-launch';
  configureBackendBase('/runtime/' + projectId);
  setApiAccessToken('test-token');
  const fetch = vi.fn(async (_input: RequestInfo | URL, _init?: RequestInit) => new Response(JSON.stringify({ detail: {
    code: 'checkpoint_schema_not_ready', retryable: false,
    message: 'This step is temporarily unavailable.', projectId,
    phase: 'checkpoint_registry_read', action: 'wait_for_service_repair',
  }, correlationId: '2eb66b09d56c4f6882d9284e53f7c844' }), {
    status: 503, headers: { 'Content-Type': 'application/json' },
  }));
  vi.stubGlobal('fetch', fetch);
  const error = await API.skeleton.generate(projectId).then(() => null, error => error);
  expect(error).toBeInstanceOf(ApiProblemError);
  expect(error.problem).toMatchObject({
    status: 503, code: 'checkpoint_schema_not_ready', retryable: false,
    projectId, phase: 'checkpoint_registry_read', action: 'wait_for_service_repair',
    correlationId: '2eb66b09d56c4f6882d9284e53f7c844',
  });
  expect(error.message).toContain('2eb66b09');
  expect(fetch).toHaveBeenCalledTimes(1);
  expect(String(fetch.mock.calls[0][0])).toContain('/skeleton/generate');
});

it('still retries a transient 503 once with the same mutation identity', async () => {
  vi.useFakeTimers();
  configureBackendBase('/runtime/transient-launch');
  setApiAccessToken('test-token');
  const keys: (string | null)[] = [];
  const fetch = vi.fn(async (_input: RequestInfo | URL, init?: RequestInit) => {
    keys.push(new Headers(init?.headers).get('idempotency-key'));
    return new Response(JSON.stringify(keys.length === 1 ? { detail: 'Temporarily busy' } : { status: 'queued' }), {
      status: keys.length === 1 ? 503 : 200, headers: { 'Content-Type': 'application/json' },
    });
  });
  vi.stubGlobal('fetch', fetch);
  const pending = API.skeleton.generate('transient-launch');
  await vi.runAllTimersAsync();
  expect(await pending).toEqual({ status: 'queued' });
  expect(fetch).toHaveBeenCalledTimes(2);
  expect(keys[0]).toBeTruthy();
  expect(keys[1]).toBe(keys[0]);
});

