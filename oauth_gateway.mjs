// SAMO 08/09: a fixed OAuth gateway, never an MCP or product-operation router.
const privateHeader = 'x-story-atom-service-token';
const paths = new Map([
  ['/.well-known/oauth-authorization-server', 'GET'], ['/.well-known/oauth-authorization-server/mcp', 'GET'],
  ['/oauth/authorize', 'GET'], ['/authorize', 'GET'],
  ['/oauth/register', 'POST'], ['/register', 'POST'],
  ['/oauth/token', 'POST'], ['/token', 'POST'], ['/oauth/revoke', 'POST'], ['/revoke', 'POST'],
  ['/oauth/consent', 'POST'], ['/oauth/connections', 'GET'], ['/oauth/connections/revoke', 'POST'],
]);
export function createOAuthGateway({ internalUrl, homepageOrigin, serviceToken, fetch: request = globalThis.fetch, allowLoopbackForTests = false }) {
  const upstream = new URL(internalUrl), homepage = new URL(homepageOrigin);
  const local = allowLoopbackForTests && ['127.0.0.1', 'localhost', '[::1]'].includes(upstream.hostname);
  if ((!/^[a-z0-9-]+\.railway\.internal$/.test(upstream.hostname) && !local) ||
    !['http:', 'https:'].includes(upstream.protocol) || upstream.username || upstream.password || upstream.search || upstream.hash || upstream.pathname !== '/' ||
    homepage.protocol !== 'https:' || homepage.username || homepage.password || homepage.search || homepage.hash || homepage.pathname !== '/' ||
    typeof serviceToken !== 'string' || serviceToken.length < 32) throw Error('invalid_authentication_configuration');
  const counters = new Map();
  return async (req, res) => {
    const url = new URL(req.url, homepage), path = url.pathname;
    const expected = paths.get(path) || (/^\/oauth\/requests\/authorization_request_[a-f0-9]{64}$/.test(path) ? 'GET' : null);
    const isOAuth = expected || path.startsWith('/oauth/') || path.startsWith('/.well-known/oauth-authorization-server');
    if (!isOAuth) return false;
    const send = (status, error) => { res.writeHead(status, { 'Content-Type': 'application/json', 'Cache-Control': 'no-store', Pragma: 'no-cache' }); res.end(JSON.stringify({ error })); return true; };
    if (!expected) return send(404, 'not_found');
    if (req.method !== expected) return send(405, 'method_not_allowed');
    // Never accept an arbitrary destination or service credential from the browser.
    const browserPath = path.startsWith('/oauth/requests/') || path === '/oauth/consent' || path.startsWith('/oauth/connections');
    if (browserPath && req.headers.origin && req.headers.origin !== homepage.origin) return send(403, 'invalid_origin');
    const now = Date.now(), key = req.ip || req.socket?.remoteAddress || 'unknown';
    for (const [address, counter] of counters) if (counter.until <= now) counters.delete(address);
    if (counters.size >= 10000 && !counters.has(key)) return send(429, 'rate_limited');
    const counter = counters.get(key) || { count: 0, until: now + 60000 };
    counter.count++; counters.set(key, counter);
    if (counter.count > 40) return send(429, 'rate_limited');
    try {
      let body;
      if (req.method === 'POST') {
        const chunks = []; let length = 0;
        for await (const chunk of req) {
          length += chunk.length;
          if (length > 16384) return send(413, 'request_too_large');
          chunks.push(chunk);
        }
        body = Buffer.concat(chunks);
      }
      const headers = { [privateHeader]: serviceToken, Origin: homepage.origin };
      if (req.headers['content-type']) headers['Content-Type'] = req.headers['content-type'];
      if (req.headers.authorization && (path.startsWith('/oauth/requests/') || path === '/oauth/consent' || path.startsWith('/oauth/connections'))) headers.Authorization = req.headers.authorization;
      const response = await request(new URL(path + url.search, upstream), {
        method: req.method, redirect: 'manual', headers, ...(body ? { body } : {}), signal: AbortSignal.timeout(10000),
      });
      const output = await response.text();
      if (Buffer.byteLength(output) > 262144) return send(503, 'authentication_unavailable');
      const responseHeaders = { 'Content-Type': response.headers.get('content-type') || 'application/json', 'Cache-Control': 'no-store', Pragma: 'no-cache' };
      if (response.headers.has('location')) responseHeaders.Location = response.headers.get('location');
      res.writeHead(response.status, responseHeaders); res.end(output); return true;
    } catch { return send(503, 'authentication_unavailable'); }
  };
}
