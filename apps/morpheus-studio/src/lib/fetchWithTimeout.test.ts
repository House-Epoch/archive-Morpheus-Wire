import { afterEach, describe, expect, it, vi } from 'vitest';

import {
  DEFAULT_FETCH_TIMEOUT_MS,
  FetchTimeoutError,
  fetchWithTimeout,
  isFetchTimeoutError,
  UPLOAD_FETCH_TIMEOUT_MS,
} from './fetchWithTimeout';

function stalledFetch(): typeof fetch {
  // A fetch that never resolves on its own but honours abort, like a
  // request parked behind a stalled gateway event loop.
  return vi.fn((_input: RequestInfo | URL, init?: RequestInit) => {
    return new Promise<Response>((_resolve, reject) => {
      init?.signal?.addEventListener('abort', () => {
        const reason = init.signal?.reason;
        reject(reason instanceof Error ? reason : new DOMException('aborted', 'AbortError'));
      });
    });
  }) as unknown as typeof fetch;
}

describe('fetchWithTimeout', () => {
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it('rejects a stalled request with FetchTimeoutError at the deadline', async () => {
    vi.useFakeTimers();
    vi.stubGlobal('fetch', stalledFetch());

    const pending = fetchWithTimeout('/bridge/projects', undefined, 5_000);
    const settled = pending.then(
      () => 'resolved',
      (error: unknown) => error,
    );
    await vi.advanceTimersByTimeAsync(5_001);
    const outcome = await settled;

    expect(outcome).toBeInstanceOf(FetchTimeoutError);
    expect(isFetchTimeoutError(outcome)).toBe(true);
    expect((outcome as FetchTimeoutError).message).toBe('Request timed out after 5s');
    expect((outcome as FetchTimeoutError).url).toBe('/bridge/projects');
  });

  it('keeps the caller abort reason when the caller aborts first', async () => {
    vi.useFakeTimers();
    vi.stubGlobal('fetch', stalledFetch());
    const controller = new AbortController();

    const pending = fetchWithTimeout('/api/profile', { signal: controller.signal }, 5_000);
    const settled = pending.then(
      () => 'resolved',
      (error: unknown) => error,
    );
    controller.abort(new Error('navigated away'));
    const outcome = await settled;

    expect(outcome).toBeInstanceOf(Error);
    expect((outcome as Error).message).toBe('navigated away');
    expect(isFetchTimeoutError(outcome)).toBe(false);
  });

  it('passes a successful response through and clears the timer', async () => {
    vi.useFakeTimers();
    const response = new Response('{"ok":true}', { status: 200 });
    const fetchMock = vi.fn(async () => response);
    vi.stubGlobal('fetch', fetchMock);

    const result = await fetchWithTimeout('/ready', { method: 'GET' }, 1_000);

    expect(result).toBe(response);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const init = fetchMock.mock.calls[0][1] as RequestInit;
    expect(init.signal).toBeInstanceOf(AbortSignal);
    expect(init.method).toBe('GET');
    expect(vi.getTimerCount()).toBe(0);
  });

  it('gives uploads a longer default deadline than JSON requests', () => {
    expect(UPLOAD_FETCH_TIMEOUT_MS).toBeGreaterThan(DEFAULT_FETCH_TIMEOUT_MS);
    expect(DEFAULT_FETCH_TIMEOUT_MS).toBe(30_000);
  });
});
