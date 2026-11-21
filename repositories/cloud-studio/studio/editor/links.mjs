// Signed, short-lived file links: token = base64url(JSON {u,k,i,e}) + '.' + base64url(HMAC-SHA256). The secret lives in memory.
import { createHmac, randomBytes, timingSafeEqual } from 'node:crypto';

const KINDS = new Set(['media', 'render']);

export function createLinks({ secret = randomBytes(32), ttlMs = 7 * 24 * 60 * 60 * 1000, now = Date.now } = {}) {
  const mac = body => createHmac('sha256', secret).update(body).digest();
  return {
    ttlMs,
    sign({ user, kind, id }) {
      if (!KINDS.has(kind)) throw new Error('invalid_kind');
      const body = Buffer.from(JSON.stringify({ u: user, k: kind, i: id, e: now() + ttlMs })).toString('base64url');
      return body + '.' + mac(body).toString('base64url');
    },
    verify(token) {
      if (typeof token !== 'string' || token.length > 1024) return null;
      const [body, sig, extra] = token.split('.');
      if (!body || !sig || extra !== undefined) return null;
      const given = Buffer.from(sig, 'base64url'), want = mac(body);
      if (given.length !== want.length || !timingSafeEqual(given, want)) return null;
      let p;
      try { p = JSON.parse(Buffer.from(body, 'base64url').toString('utf8')); } catch { return null; }
      if (!p || typeof p.u !== 'string' || !KINDS.has(p.k) || typeof p.i !== 'string' || !(p.e > now())) return null;
      return { user: p.u, kind: p.k, id: p.i };
    },
  };
}

export const FILE_PREFIX = '/studio-api/editor/file/';
export const linkUrl = token => FILE_PREFIX + token;
