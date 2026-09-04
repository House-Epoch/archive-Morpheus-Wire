import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { CHAT_FETCH_TIMEOUT_MS, DEFAULT_FETCH_TIMEOUT_MS } from '../lib/fetchWithTimeout';
import { API, configureBackendBase } from './api';

// Live 2026-09-04: a plain Morpheus turn took 49 s on the runtime while the
// Studio gave up at the 30 s default and printed "I could not reach the
// Morpheus runtime: Request timed out after 30s". The chat POST must carry
// its own, much longer deadline.

function jsonResponse(body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { 'content-type': 'application/json' },
  });
}

describe('chat send deadline', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    configureBackendBase('/runtime/film_1');
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it('gives the agent turn far longer than the default fetch deadline', () => {
    expect(CHAT_FETCH_TIMEOUT_MS).toBeGreaterThanOrEqual(DEFAULT_FETCH_TIMEOUT_MS * 10);
  });

  it('does not abort a chat POST at the 30s default', async () => {
    let aborted = false;
    const fetchMock = vi.fn((_: RequestInfo | URL, init?: RequestInit) => {
      return new Promise<Response>((resolve) => {
        init?.signal?.addEventListener('abort', () => {
          aborted = true;
        });
        // The runtime answers well past the default deadline.
        setTimeout(() => {
          resolve(jsonResponse({ response: { id: 'a', role: 'agent', content: 'done', timestamp: '2026-09-04T00:00:00Z' }, conversation_id: 'c1' }));
        }, 49_000);
      });
    });
    vi.stubGlobal('fetch', fetchMock);

    const pending = API.chat.sendMessage('film_1', { content: 'hello', mode: 'suggest' });
    await vi.advanceTimersByTimeAsync(DEFAULT_FETCH_TIMEOUT_MS + 1_000);
    expect(aborted).toBe(false);
    await vi.advanceTimersByTimeAsync(20_000);
    const result = await pending;
    expect(result.response.content).toBe('done');
    expect(result.conversationId).toBe('c1');
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
});
