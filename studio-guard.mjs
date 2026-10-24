// The Studio is a separate service and is not deployed with this site. Its API routes answer a plain 503 JSON,
// never the page shell, so a client reads "not available" instead of parsing HTML as data.
// When STUDIO_INTERNAL_URL is set, the same routes are streamed to the Studio service instead.
import { Readable } from 'node:stream';
import { pipeline } from 'node:stream/promises';

/** Every path under the Studio API (the SPA fallback must never answer these). */
export const STUDIO_API = /^\/studio-api(?:\/|$)/;

/** The page itself: every route except the JSON API prefixes (the SPA fallback). */
export const SPA_ROUTE = /^(?!\/api\/|\/studio-api(?:\/|$)).*/;

export function studioUnavailable(_req, res) {
  res.status(503).json({ error: 'studio_unavailable' });
}

// Hop-by-hop headers belong to one connection and never cross the proxy. content-length is recomputed by
// the outgoing side; host is the Studio's own.
const HOP_BY_HOP = new Set([
  'connection', 'keep-alive', 'proxy-authenticate', 'proxy-authorization', 'te', 'trailer',
  'transfer-encoding', 'upgrade', 'host', 'content-length',
]);

/**
 * Streams a request under /studio-api to the same path on `target` (method, query, headers, raw body)
 * and streams the answer back chunk by chunk, so SSE reaches the browser as it is written.
 * Bodies and auth headers are never logged; `log` receives metadata only.
 */
export function studioProxy(target, { log = () => {} } = {}) {
  const base = target.replace(/\/+$/, '');
  // Fails at boot on a bad STUDIO_INTERNAL_URL; a request can never move the upstream to another origin.
  const origin = new URL(base).origin;
  return async function forwardToStudio(req, res) {
    let upstreamUrl;
    try { upstreamUrl = new URL(base + req.originalUrl); } catch { /* junk path: refused below */ }
    if (!upstreamUrl || upstreamUrl.origin !== origin) return res.status(400).json({ error: 'bad_request' });

    const headers = new Headers();
    for (const [name, value] of Object.entries(req.headers)) {
      if (value === undefined || HOP_BY_HOP.has(name)) continue;
      headers.set(name, Array.isArray(value) ? value.join(', ') : value);
    }

    // The browser left before the answer was written: stop the upstream work too.
    const controller = new AbortController();
    res.on('close', () => { if (!res.writableFinished) controller.abort(); });

    const hasBody = req.method !== 'GET' && req.method !== 'HEAD';
    let upstream;
    try {
      upstream = await fetch(upstreamUrl, {
        method: req.method,
        headers,
        body: hasBody ? Readable.toWeb(req) : undefined,
        duplex: hasBody ? 'half' : undefined,
        redirect: 'manual',
        signal: controller.signal,
      });
    } catch (error) {
      if (controller.signal.aborted) return;
      log('studio.unreachable', { method: req.method, path: req.path, code: error?.cause?.code || error?.code || 'fetch_failed' });
      if (!res.headersSent) res.status(502).json({ error: 'studio_unreachable' });
      else res.end();
      return;
    }

    // fetch decodes content-encoding, so the length and encoding of the raw answer no longer apply.
    res.status(upstream.status);
    for (const [name, value] of upstream.headers) {
      if (HOP_BY_HOP.has(name) || name === 'content-encoding' || name === 'set-cookie') continue;
      res.setHeader(name, value);
    }
    const cookies = upstream.headers.getSetCookie();
    if (cookies.length) res.setHeader('set-cookie', cookies);
    res.flushHeaders();

    if (!upstream.body) return res.end();
    try {
      await pipeline(Readable.fromWeb(upstream.body), res);
    } catch (error) {
      if (!controller.signal.aborted) log('studio.stream_failed', { method: req.method, path: req.path, code: error?.code || 'stream_error' });
      res.destroy();
    }
  };
}

/** The Studio route for this site: the proxy when STUDIO_INTERNAL_URL is set, otherwise the plain 503. */
export function studioGate(target, options) {
  return target ? studioProxy(target, options) : studioUnavailable;
}
