/**
 * Test 1: Replicate API Client — callNanoBanana2
 *
 * Tests payload construction, Prefer: wait header, polling fallback,
 * error handling, and timeout behavior.
 *
 * All fetch() calls are mocked — no real API traffic.
 */

import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';

// We need to mock fetch globally and set env before importing the module
const originalFetch = globalThis.fetch;
let mockFetch: ReturnType<typeof vi.fn>;

beforeEach(() => {
  process.env.REPLICATE_API_TOKEN = 'test-token-abc123';
  mockFetch = vi.fn();
  globalThis.fetch = mockFetch as unknown as typeof fetch;
});

afterEach(() => {
  globalThis.fetch = originalFetch;
  delete process.env.REPLICATE_API_TOKEN;
  vi.restoreAllMocks();
});

// Dynamic import to pick up mocked fetch each time
async function importReplicate() {
  // Clear module cache to get fresh import with current mocks
  const mod = await import('../../src/services/replicate.js');
  return mod;
}

// ─── Helpers ────────────────────────────────────────────────────────────────

function jsonResponse(data: unknown, status = 200): Response {
  return new Response(JSON.stringify(data), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

// ─── Tests ──────────────────────────────────────────────────────────────────

describe('01 — Replicate API Client', () => {

  it('constructs correct payload with prompt, image_input, aspect_ratio, output_format', async () => {
    mockFetch.mockResolvedValueOnce(jsonResponse({
      output: ['https://replicate.delivery/result.jpg'],
      status: 'succeeded',
    }, 201));

    const { callNanoBanana2 } = await importReplicate();
    await callNanoBanana2('test prompt', ['data:image/png;base64,abc'], '1:1');

    expect(mockFetch).toHaveBeenCalledOnce();
    const [url, opts] = mockFetch.mock.calls[0];

    expect(url).toContain('nano-banana-2/predictions');

    const body = JSON.parse(opts.body);
    expect(body.input.prompt).toBe('test prompt');
    expect(body.input.image_input).toEqual(['data:image/png;base64,abc']);
    expect(body.input.aspect_ratio).toBe('1:1');
    expect(body.input.output_format).toBe('jpg');
  });

  it('sets Prefer: wait and Authorization headers', async () => {
    mockFetch.mockResolvedValueOnce(jsonResponse({
      output: 'https://replicate.delivery/result.jpg',
      status: 'succeeded',
    }));

    const { callNanoBanana2 } = await importReplicate();
    await callNanoBanana2('prompt', [], '16:9');

    const [, opts] = mockFetch.mock.calls[0];
    expect(opts.headers['Prefer']).toBe('wait');
    expect(opts.headers['Authorization']).toBe('Bearer test-token-abc123');
    expect(opts.headers['Content-Type']).toBe('application/json');
  });

  it('defaults aspect_ratio to 16:9 when not provided', async () => {
    mockFetch.mockResolvedValueOnce(jsonResponse({
      output: ['https://replicate.delivery/result.jpg'],
    }));

    const { callNanoBanana2 } = await importReplicate();
    await callNanoBanana2('prompt', []);

    const body = JSON.parse(mockFetch.mock.calls[0][1].body);
    expect(body.input.aspect_ratio).toBe('16:9');
  });

  it('returns success when output is a string', async () => {
    mockFetch.mockResolvedValueOnce(jsonResponse({
      output: 'https://replicate.delivery/single.jpg',
    }));

    const { callNanoBanana2 } = await importReplicate();
    const result = await callNanoBanana2('prompt', []);

    expect(result.success).toBe(true);
    expect(result.outputUrl).toBe('https://replicate.delivery/single.jpg');
    expect(result.error).toBeNull();
  });

  it('returns success when output is an array', async () => {
    mockFetch.mockResolvedValueOnce(jsonResponse({
      output: ['https://replicate.delivery/arr.jpg', 'https://extra.jpg'],
    }));

    const { callNanoBanana2 } = await importReplicate();
    const result = await callNanoBanana2('prompt', []);

    expect(result.success).toBe(true);
    expect(result.outputUrl).toBe('https://replicate.delivery/arr.jpg');
  });

  it('polls when response status is processing', async () => {
    // Initial POST returns processing with poll URL
    mockFetch.mockResolvedValueOnce(jsonResponse({
      status: 'processing',
      urls: { get: 'https://api.replicate.com/v1/predictions/abc123' },
    }, 201));

    // First poll — still processing
    mockFetch.mockResolvedValueOnce(jsonResponse({
      status: 'processing',
    }));

    // Second poll — succeeded
    mockFetch.mockResolvedValueOnce(jsonResponse({
      status: 'succeeded',
      output: ['https://replicate.delivery/polled.jpg'],
    }));

    const { callNanoBanana2 } = await importReplicate();
    const result = await callNanoBanana2('prompt', []);

    expect(result.success).toBe(true);
    expect(result.outputUrl).toBe('https://replicate.delivery/polled.jpg');
    // 1 initial POST + 2 poll GETs
    expect(mockFetch).toHaveBeenCalledTimes(3);
  });

  it('polls when response status is starting', async () => {
    mockFetch.mockResolvedValueOnce(jsonResponse({
      status: 'starting',
      urls: { get: 'https://api.replicate.com/v1/predictions/xyz' },
    }, 201));

    mockFetch.mockResolvedValueOnce(jsonResponse({
      status: 'succeeded',
      output: 'https://replicate.delivery/started.jpg',
    }));

    const { callNanoBanana2 } = await importReplicate();
    const result = await callNanoBanana2('prompt', []);

    expect(result.success).toBe(true);
    expect(result.outputUrl).toBe('https://replicate.delivery/started.jpg');
  });

  it('returns error when prediction fails during polling', async () => {
    mockFetch.mockResolvedValueOnce(jsonResponse({
      status: 'processing',
      urls: { get: 'https://api.replicate.com/v1/predictions/fail' },
    }, 201));

    mockFetch.mockResolvedValueOnce(jsonResponse({
      status: 'failed',
      error: 'Model crashed',
    }));

    const { callNanoBanana2 } = await importReplicate();
    const result = await callNanoBanana2('prompt', []);

    expect(result.success).toBe(false);
    expect(result.error).toContain('Model crashed');
  });

  it('returns error when prediction is canceled', async () => {
    mockFetch.mockResolvedValueOnce(jsonResponse({
      status: 'processing',
      urls: { get: 'https://api.replicate.com/v1/predictions/cancel' },
    }, 201));

    mockFetch.mockResolvedValueOnce(jsonResponse({
      status: 'canceled',
    }));

    const { callNanoBanana2 } = await importReplicate();
    const result = await callNanoBanana2('prompt', []);

    expect(result.success).toBe(false);
    expect(result.error).toContain('canceled');
  });

  it('returns error on HTTP error without output', async () => {
    mockFetch.mockResolvedValueOnce(jsonResponse({
      error: 'Unauthorized',
    }, 401));

    const { callNanoBanana2 } = await importReplicate();
    const result = await callNanoBanana2('prompt', []);

    expect(result.success).toBe(false);
    expect(result.error).toContain('Unauthorized');
  });

  it('returns error on network/fetch failure', async () => {
    mockFetch.mockRejectedValueOnce(new Error('Network timeout'));

    const { callNanoBanana2 } = await importReplicate();
    const result = await callNanoBanana2('prompt', []);

    expect(result.success).toBe(false);
    expect(result.error).toContain('Network timeout');
    expect(result.rawResponse).toBeNull();
  });

  it('handles empty output array gracefully', async () => {
    mockFetch.mockResolvedValueOnce(jsonResponse({
      output: [],
    }));

    const { callNanoBanana2 } = await importReplicate();
    const result = await callNanoBanana2('prompt', []);

    expect(result.success).toBe(false);
    expect(result.outputUrl).toBeNull();
  });

  it('throws when REPLICATE_API_TOKEN is not set', async () => {
    delete process.env.REPLICATE_API_TOKEN;

    const { callNanoBanana2 } = await importReplicate();

    // getToken() throws before the try block
    await expect(callNanoBanana2('prompt', []))
      .rejects.toThrow('REPLICATE_API_TOKEN not set');
  });
});
