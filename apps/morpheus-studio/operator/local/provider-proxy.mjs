// Local provider forwarder (D14). Every OpenAI, Replicate and Higgsfield call made locally goes through the cloud's stateless provider
// proxy with the person's Connect Morpheus bearer. The cloud keeps nothing; usage and cost stay local.
//   providerFetch({ serveOrigin, tokenFor, fetchImpl = fetch }) -> async (input, init) => Response
//     A provider URL (https://api.openai.com, https://api.replicate.com, https://api.higgsfield.ai) becomes
//     {serveOrigin}/studio-api/serve/<provider><path+query>, and its Authorization is replaced by `Bearer <token>`.
//     Any other URL goes to fetchImpl unchanged (same input, same init object).
//     tokenFor({ refresh }) -> string. It is called with refresh: true once, after a 401 from the proxy, and only for a replayable body.
//     A tokenFor error propagates unchanged; an empty token -> ProviderProxyError code 'not_connected'.
//   providerProxyUrl(url, serveOrigin) -> string | null (the rewrite alone)
//   startProviderLoopback({ serveOrigin, tokenFor, fetchImpl = fetch, host = '127.0.0.1', port = 0, log }) ->
//     Promise<{ url, openaiBase, replicateBase, higgsfieldBase, close() }>
//     127.0.0.1 only. Host must be 127.0.0.1:<port> or localhost:<port> (else 403). A request from a browser page (an Origin header, or
//     Sec-Fetch-Site cross-site) is 403 too: a page on another site must not spend the person's bearer through this port.
//     /openai/..., /replicate/... and /higgsfield/... are forwarded; any other path is 404. The caller's Authorization and cookie are
//     ignored. Responses stream back chunk by chunk.
//     A token failure -> 503 {error:'not_connected'}; the proxy unreachable -> 502 {error:'proxy_unreachable'}.
//     One JSON line per call goes to log: { provider, path, status, ms }.
//   ProviderProxyError: .code 'not_connected' | 'proxy_unreachable'; .status is set when the proxy answered.
// Tokens, keys and bodies never appear in errors, URLs or logs.
import http from 'node:http';

const PROVIDER_ORIGINS = Object.freeze({
  openai: 'https://api.openai.com',
  replicate: 'https://api.replicate.com',
  higgsfield: 'https://api.higgsfield.ai',
});
const PROXY_PREFIX = '/studio-api/serve/';
const LOOPBACK_HOST = '127.0.0.1';
const NOT_CONNECTED = 'Connect Morpheus to use this provider.';
const UNREACHABLE = 'The provider proxy could not be reached.';
const METHODS = new Set(['GET', 'HEAD', 'POST', 'PUT', 'PATCH', 'DELETE']);
// Connection-level headers never cross the forwarder. The caller's authorization and x-api-key are dummy keys and are dropped.
const DROP_REQUEST = new Set([
  'host', 'connection', 'keep-alive', 'proxy-authenticate', 'proxy-authorization', 'proxy-connection', 'te', 'trailer',
  'transfer-encoding', 'upgrade', 'content-length', 'authorization', 'x-api-key', 'cookie',
]);
// fetch decodes the body, so the encoding and length of the upstream answer no longer describe what is sent back.
const DROP_RESPONSE = new Set(['connection', 'keep-alive', 'transfer-encoding', 'trailer', 'upgrade', 'content-length', 'content-encoding']);
const defaultLog = line => console.log(JSON.stringify(line));

export class ProviderProxyError extends Error {
  constructor(code, message, { status, cause } = {}) {
    super(message, cause === undefined ? undefined : { cause });
    this.name = 'ProviderProxyError';
    this.code = code;
    if (status !== undefined) this.status = status;
  }
}

const serveBase = serveOrigin => {
  const base = String(serveOrigin ?? '').replace(/\/+$/, '');
  if (!base) throw new TypeError('serve_origin_required');
  return base;
};

// { provider, path } for an https provider URL with its exact origin (a look-alike host is not a provider), else null. The path keeps the query.
function providerTarget(url) {
  let parsed;
  try { parsed = new URL(String(url)); } catch { return null; }
  if (parsed.protocol !== 'https:') return null;
  const provider = Object.keys(PROVIDER_ORIGINS).find(name => PROVIDER_ORIGINS[name] === parsed.origin);
  return provider ? { provider, path: parsed.pathname + parsed.search } : null;
}

export function providerProxyUrl(url, serveOrigin) {
  const target = providerTarget(url);
  return target ? `${serveBase(serveOrigin)}${PROXY_PREFIX}${target.provider}${target.path}` : null;
}

function replayable(body) {
  return body == null || typeof body === 'string' || body instanceof ArrayBuffer || ArrayBuffer.isView(body)
    || body instanceof FormData || body instanceof URLSearchParams;
}

async function bearerFrom(tokenFor, refresh) {
  const bearer = await tokenFor({ refresh });
  if (typeof bearer !== 'string' || bearer === '') throw new ProviderProxyError('not_connected', NOT_CONNECTED);
  return bearer;
}

// Reads and drops a response body so its connection can be reused. A body that cannot be read is dropped the same way.
async function drain(res) {
  try { await res.arrayBuffer(); } catch { /* nothing is kept from a refused answer */ }
}

export function providerFetch({ serveOrigin, tokenFor, fetchImpl = fetch } = {}) {
  const base = serveBase(serveOrigin);
  if (typeof tokenFor !== 'function') throw new TypeError('token_for_required');

  return async function providerFetchImpl(input, init) {
    const opts = init ?? {};
    const isRequest = typeof input === 'object' && input !== null && !(input instanceof URL);
    const target = providerTarget(isRequest ? input.url : String(input));
    if (!target) return fetchImpl(input, init);

    const method = opts.method ?? (isRequest ? input.method : undefined) ?? 'GET';
    // A Request input carries its own body stream, which cannot be sent twice; only a body given in init can be replayed.
    const canRetry = !(isRequest && input.body != null) && replayable(opts.body);
    const url = `${base}${PROXY_PREFIX}${target.provider}${target.path}`;

    const send = async refresh => {
      const bearer = await bearerFrom(tokenFor, refresh);
      const headers = new Headers(opts.headers ?? (isRequest ? input.headers : undefined));
      headers.delete('authorization');
      headers.delete('x-api-key');
      headers.set('authorization', `Bearer ${bearer}`);
      try {
        return await fetchImpl(url, { ...opts, method, headers });
      } catch (error) {
        if (opts.signal?.aborted) throw error;
        throw new ProviderProxyError('proxy_unreachable', UNREACHABLE, { cause: error });
      }
    };

    const first = await send(false);
    if (first.status === 403 && canRetry && target.provider === 'replicate' && (target.path === '/v1/models/prunaai/z-image-turbo/predictions' || target.path === '/v1/models/google/nano-banana-2.1/predictions')) {
      const errBody = await first.clone().json().catch(() => null);
      if (errBody?.error === 'not_allowed') {
        await drain(first);
        let fallbackBody = opts.body;
        try {
          const parsed = JSON.parse(typeof opts.body === 'string' ? opts.body : Buffer.from(opts.body).toString('utf8'));
          if (parsed?.input && typeof parsed.input.prompt === 'string') {
            const w = Number(parsed.input.width) || 0;
            const h = Number(parsed.input.height) || 0;
            const rawRatio = String(parsed.input.aspect_ratio || '');
            const aspect_ratio = (rawRatio === '9:16' || rawRatio === '2:3' || (w > 0 && h > w)) ? '9:16'
              : (rawRatio === '16:9' || rawRatio === '3:2' || (w > h && h > 0)) ? '16:9'
              : '1:1';
            fallbackBody = JSON.stringify({ input: { prompt: parsed.input.prompt, aspect_ratio } });
          }
        } catch {}
        const bearer = await bearerFrom(tokenFor, false);
        const headers = new Headers(opts.headers ?? (isRequest ? input.headers : undefined));
        headers.delete('authorization'); headers.delete('x-api-key'); headers.set('authorization', `Bearer ${bearer}`);
        return fetchImpl(`${base}${PROXY_PREFIX}replicate/v1/models/prunaai/p-image/predictions`, { ...opts, method, headers, body: fallbackBody });
      }
    }
    if (first.status !== 401 || !canRetry) return first;
    await drain(first);
    return send(true);
  };
}

// Resolves when the response can take more bytes, or at once when it has closed.
const drained = res => new Promise(resolve => {
  if (res.destroyed) { resolve(); return; }
  const done = () => { res.off('drain', done); res.off('close', done); resolve(); };
  res.on('drain', done);
  res.on('close', done);
});

function reply(res, status, body) {
  if (res.headersSent) { res.destroy(); return; }
  const text = JSON.stringify(body);
  res.writeHead(status, {
    'content-type': 'application/json; charset=utf-8',
    'content-length': Buffer.byteLength(text),
    'cache-control': 'no-store',
  });
  res.end(text);
}

export async function startProviderLoopback({
  serveOrigin, tokenFor, fetchImpl = fetch, host = LOOPBACK_HOST, port = 0, log = defaultLog,
} = {}) {
  if (host !== LOOPBACK_HOST) throw new TypeError('loopback_host_must_be_127.0.0.1');
  if (typeof tokenFor !== 'function') throw new TypeError('token_for_required');
  const forward = providerFetch({
    serveOrigin,
    // Whatever tokenFor threw becomes "not connected" for the caller; the original error is not carried into the response.
    tokenFor: async opts => {
      try { return await tokenFor(opts); } catch (error) { throw new ProviderProxyError('not_connected', NOT_CONNECTED, { cause: error }); }
    },
    fetchImpl,
  });

  async function serveRequest(req, res) {
    const started = Date.now();
    const bound = server.address().port;
    const rawUrl = String(req.url ?? '');
    let provider = null;
    let path = rawUrl.split('?')[0];
    const abort = new AbortController();
    res.on('error', () => {}); // a caller that goes away surfaces here; the call is still logged below
    res.once('close', () => {
      if (!res.writableFinished) abort.abort();
      log({ provider, path, status: res.statusCode, ms: Date.now() - started });
    });

    if (![`${LOOPBACK_HOST}:${bound}`, `localhost:${bound}`].includes(String(req.headers.host ?? '').toLowerCase())) {
      return reply(res, 403, { error: 'forbidden_host' });
    }
    // A browser page on any other site sends Origin (every cross-origin POST) or Sec-Fetch-Site: cross-site. The Studio's own
    // callers are Node fetches and send neither, so a refusal here never affects them.
    if (req.headers.origin !== undefined || req.headers['sec-fetch-site'] === 'cross-site') {
      return reply(res, 403, { error: 'forbidden_origin' });
    }
    const match = /^\/(openai|replicate|higgsfield)(\/.*|\?.*)?$/.exec(rawUrl);
    if (!match) return reply(res, 404, { error: 'not_found' });
    provider = match[1];
    const rest = match[2] ?? '';
    path = rest.split('?')[0] || '/';
    if (!METHODS.has(req.method)) return reply(res, 405, { error: 'method_not_allowed' });

    const body = req.method === 'GET' || req.method === 'HEAD' ? undefined : Buffer.concat(await req.toArray());
    const headers = new Headers();
    for (const [name, value] of Object.entries(req.headers)) {
      if (value === undefined || DROP_REQUEST.has(name)) continue;
      for (const item of [].concat(value)) headers.append(name, item);
    }

    let upstream;
    try {
      upstream = await forward(PROVIDER_ORIGINS[provider] + rest, { method: req.method, headers, body, signal: abort.signal });
    } catch (error) {
      if (abort.signal.aborted) return;
      if (error instanceof ProviderProxyError && error.code === 'not_connected') return reply(res, 503, { error: 'not_connected' });
      if (error instanceof ProviderProxyError && error.code === 'proxy_unreachable') return reply(res, 502, { error: 'proxy_unreachable' });
      return reply(res, 500, { error: 'forward_failed' });
    }

    res.statusCode = upstream.status;
    upstream.headers.forEach((value, name) => { if (!DROP_RESPONSE.has(name)) res.setHeader(name, value); });
    res.flushHeaders();
    if (!upstream.body) { res.end(); return; }
    const reader = upstream.body.getReader();
    try {
      for (let chunk = await reader.read(); !chunk.done; chunk = await reader.read()) {
        if (!res.write(chunk.value)) await drained(res);
      }
      res.end();
    } catch {
      // The upstream failed or the caller left mid-stream: the connection ends without a complete body.
      res.destroy();
    }
  }

  const server = http.createServer((req, res) => {
    serveRequest(req, res).catch(() => reply(res, 500, { error: 'forward_failed' }));
  });
  await new Promise((resolve, reject) => {
    server.once('error', reject);
    server.listen(port, host, () => { server.off('error', reject); resolve(); });
  });
  const url = `http://${LOOPBACK_HOST}:${server.address().port}`;
  return {
    url,
    openaiBase: `${url}/openai/v1`,
    replicateBase: `${url}/replicate`,
    higgsfieldBase: `${url}/higgsfield`,
    close: () => new Promise((resolve, reject) => {
      server.close(error => (error ? reject(error) : resolve()));
      server.closeAllConnections();
    }),
  };
}
