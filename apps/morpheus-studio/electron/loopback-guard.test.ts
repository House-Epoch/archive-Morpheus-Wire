import { createRequire } from 'node:module';
import { describe, expect, it } from 'vitest';

const { allowRequest, guardResponse, isLocalOrigin, isLocalHost } = createRequire(import.meta.url)('./loopback-guard.cjs');
const req = (remoteAddress: string, origin?: string, host: string | null = 'localhost:5173') =>
  ({ socket: { remoteAddress }, headers: { ...(origin ? { origin } : {}), ...(host === null ? {} : { host }) } });

describe('loopback guard', () => {
  it('allows loopback peers with no or a localhost Origin', () => {
    for (const addr of ['127.0.0.1', '::1', '::ffff:127.0.0.1']) expect(allowRequest(req(addr))).toBe(true);
    expect(allowRequest(req('127.0.0.1', 'http://localhost:5173'))).toBe(true);
    expect(allowRequest(req('::1', 'http://127.0.0.1:5173'))).toBe(true);
  });
  it('rejects LAN peers and foreign or malformed Origins', () => {
    expect(allowRequest(req('192.168.1.20'))).toBe(false);
    expect(allowRequest(req(''))).toBe(false);
    expect(allowRequest(req('127.0.0.1', 'http://evil.example'))).toBe(false);
    expect(isLocalOrigin('null')).toBe(false);
    expect(isLocalOrigin('http://localhost.evil.example')).toBe(false);
  });
  it('checks the Host header (DNS rebinding)', () => {
    expect(allowRequest(req('127.0.0.1', undefined, 'evil.example:5173'))).toBe(false);
    expect(allowRequest(req('127.0.0.1', undefined, null))).toBe(false);
    expect(allowRequest(req('127.0.0.1', undefined, 'localhost:5173'))).toBe(true);
    expect(allowRequest(req('127.0.0.1', undefined, '127.0.0.1:5173'))).toBe(true);
    expect(allowRequest(req('::1', undefined, '[::1]:5173'))).toBe(true);
    expect(isLocalHost('localhost.evil.example')).toBe(false);
    expect(isLocalHost('bad host/x')).toBe(false);
  });
  it('answers 403 when blocked', () => {
    const res: any = { headers: {} as Record<string, string>, setHeader(k: string, v: string) { this.headers[k] = v; }, end(b: string) { this.body = b; } };
    expect(guardResponse(req('10.0.0.5'), res)).toBe(false);
    expect(res.statusCode).toBe(403);
    expect(guardResponse(req('127.0.0.1'), { statusCode: 200 })).toBe(true);
  });
});
