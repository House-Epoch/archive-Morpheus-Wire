import { createHmac } from 'node:crypto';
import { createRequire } from 'node:module';
import { describe, expect, it } from 'vitest';

const { verifyOperator, authorizeProxied, launch } = createRequire(import.meta.url)('./operator-process.cjs');

const SECRET = 'a'.repeat(64);
const mac = (nonce: string, secret = SECRET) => createHmac('sha256', secret).update(nonce).digest('hex');
type Call = { url: string; init: { headers?: Record<string, string> } };
const fake = (reply: (nonce: string) => unknown, calls: Call[] = [], ok = true) =>
  async (url: string, init: Call['init']) => {
    calls.push({ url, init });
    return { ok, json: async () => reply(new URL(url).searchParams.get('nonce') as string) };
  };

describe('operator launch verification (HMAC)', () => {
  it('passes a listener that returns the correct mac, and sends no secret or header', async () => {
    const calls: Call[] = [];
    expect(await verifyOperator({ port: 1, secret: SECRET, fetchImpl: fake((n) => ({ mac: mac(n) }), calls) })).toBe(true);
    expect(calls).toHaveLength(1);
    expect(calls[0].init.headers).toBeUndefined();
    expect(calls[0].url).not.toContain(SECRET);
  });
  it('rejects a squatter that only echoes the nonce', async () => {
    expect(await verifyOperator({ port: 1, secret: SECRET, fetchImpl: fake((n) => ({ launch_ok: true, nonce: n })) })).toBe(false);
  });
  it('rejects a wrong or malformed mac, a non-OK status and a network error', async () => {
    expect(await verifyOperator({ port: 1, secret: SECRET, fetchImpl: fake((n) => ({ mac: mac(n, 'b'.repeat(64)) })) })).toBe(false);
    expect(await verifyOperator({ port: 1, secret: SECRET, fetchImpl: fake(() => ({ mac: 'short' })) })).toBe(false);
    expect(await verifyOperator({ port: 1, secret: SECRET, fetchImpl: fake((n) => ({ mac: mac(n) }), [], false) })).toBe(false);
    expect(await verifyOperator({ port: 1, secret: SECRET, fetchImpl: async () => { throw new Error('ECONNREFUSED'); } })).toBe(false);
  });
  it('uses a fresh nonce for every check', async () => {
    const nonces: string[] = [];
    const fetchImpl = fake((n) => { nonces.push(n); return { mac: mac(n) }; });
    await verifyOperator({ port: 1, secret: SECRET, fetchImpl });
    await verifyOperator({ port: 1, secret: SECRET, fetchImpl });
    expect(nonces[0]).not.toBe(nonces[1]);
  });
  it('has a random 64-hex launch secret, unverified at start, and adds the header only after verification', () => {
    expect(launch.secret).toMatch(/^[0-9a-f]{64}$/);
    expect(launch.verified).toBe(false);
    const headers: Record<string, string> = {};
    const proxyReq = { setHeader: (k: string, v: string) => { headers[k] = v; } };
    const res: any = { setHeader() {}, end(b: string) { this.body = b; } };
    launch.error = 'port 3106 is held by another process; close it and restart';
    expect(authorizeProxied(proxyReq, res)).toBe(false);
    expect(res.statusCode).toBe(503);
    expect(headers['X-Studio-Launch']).toBeUndefined();
    launch.verified = true;
    expect(authorizeProxied(proxyReq, res)).toBe(true);
    expect(headers['X-Studio-Launch']).toBe(launch.secret);
    launch.verified = false;
  });
});
