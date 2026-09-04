import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { CHAT_FETCH_TIMEOUT_MS, DEFAULT_FETCH_TIMEOUT_MS } from '../lib/fetchWithTimeout';
import { API, CHAT_TURN_POLL_INTERVAL_MS, configureBackendBase } from './api';

// Live 2026-09-04: Morpheus turns took 44-117 s on the runtime. A single POST
// died twice: first at the Studio's 30 s default deadline, then at the edge
// (~100 s idle) where the browser re-sent it and hit its own idempotency
// row. The send is therefore start-then-poll, and it must never give up at
// the default deadline.

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

describe('chat send as a polled turn', () => {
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

  it('starts a turn, polls until it lands, and returns the reply', async () => {
    const calls: string[] = [];
    let polls = 0;
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      calls.push(`${init?.method || 'GET'} ${url}`);
      if (url.endsWith('/chat/turns') && init?.method === 'POST') {
        return jsonResponse({ turn_id: 't1', conversation_id: 'c1', status: 'running' }, 202);
      }
      if (url.endsWith('/chat/turns/t1')) {
        polls += 1;
        // Lands on the 60th poll: 120 s in, past both the 30 s default and the ~100 s edge window.
        if (polls < 60) return jsonResponse({ turn_id: 't1', conversation_id: 'c1', status: 'running' });
        return jsonResponse({
          turn_id: 't1',
          conversation_id: 'c1',
          status: 'complete',
          response: { id: 'a', role: 'agent', content: 'done', timestamp: '2026-09-04T00:00:00Z' },
        });
      }
      throw new Error(`unexpected ${url}`);
    });
    vi.stubGlobal('fetch', fetchMock);

    const pending = API.chat.sendMessage('film_1', { content: 'hello', mode: 'suggest' });
    await vi.advanceTimersByTimeAsync(CHAT_TURN_POLL_INTERVAL_MS * 61);
    const result = await pending;

    expect(result.response.content).toBe('done');
    expect(result.conversationId).toBe('c1');
    expect(calls[0]).toContain('POST /runtime/film_1/api/projects/film_1/chat/turns');
    expect(polls).toBe(60);
    // Every request stayed short; nothing waited on one long POST.
    expect(calls.some((c) => c.endsWith('/chat') && c.startsWith('POST'))).toBe(false);
  });

  it('surfaces a failed turn as an error with the agent detail', async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith('/chat/turns') && init?.method === 'POST') {
        return jsonResponse({ turn_id: 't2', conversation_id: 'c1', status: 'running' }, 202);
      }
      return jsonResponse({
        turn_id: 't2',
        conversation_id: 'c1',
        status: 'failed',
        error: { error: 'Agent failed', detail: 'XAI_API_KEY missing' },
      });
    });
    vi.stubGlobal('fetch', fetchMock);

    const pending = API.chat.sendMessage('film_1', { content: 'hello', mode: 'suggest' });
    const settled = pending.then(() => 'ok', (e: Error) => e.message);
    await vi.advanceTimersByTimeAsync(CHAT_TURN_POLL_INTERVAL_MS + 10);
    expect(await settled).toBe('XAI_API_KEY missing');
  });

  it('falls back to the synchronous send when the runtime has no turns route', async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith('/chat/turns') && init?.method === 'POST') {
        return jsonResponse({ detail: 'Not Found' }, 404);
      }
      if (url.endsWith('/chat') && init?.method === 'POST') {
        return jsonResponse({ response: { id: 'a', role: 'agent', content: 'sync', timestamp: '2026-09-04T00:00:00Z' }, conversation_id: 'c1' });
      }
      // The 404 rebind probe: answer nothing useful.
      return jsonResponse({}, 404);
    });
    vi.stubGlobal('fetch', fetchMock);

    const pending = API.chat.sendMessage('film_1', { content: 'hello', mode: 'suggest' });
    await vi.advanceTimersByTimeAsync(5_000);
    const result = await pending;
    expect(result.response.content).toBe('sync');
  });
});
