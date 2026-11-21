// Local Studio bearer surface: a stateless provider proxy under /studio-api/serve/<provider>/<path>.
//   createBearerVerifier({ internalUrl, serviceToken, audience, connectionFor, fetchImpl, now, cacheMs }) -> verify(req) -> { person, user_id, scopes, resource }
//   supabaseConnectionFor(client) -> connectionFor(hash) over mwcp_tokens and mwcp_connections (hash = sha256 hex of the raw token, as oauth-gateway.mjs)
//   mountLocalServe(app, { verify, keys, fetchImpl, log, now, env }) -> registers the proxy routes
//     keys: { openai, replicate, higgsfield } the cloud keys; a missing key is 503 provider_unavailable.
// Stateless: the bearer is validated read-only, the request is forwarded with the cloud key, and the upstream response is streamed
// back unchanged. Nothing is stored: no rows, no money store, no files, no prompt, body or token in any log line.
// Tokens are Story Atom access tokens checked at /internal/verify_token. They are never logged and never put in an error or a response.
import { createHash } from 'node:crypto';
import { imageGate } from './image-gate.mjs';
import express from 'express';

const BEARER = /^Bearer ([A-Za-z0-9._~+/-]{16,4096}=*)$/;
const VERIFY_CODES = new Set(['invalid_token', 'insufficient_scope', 'invalid_audience', 'local_serve_unavailable', 'auth_unavailable']);
const PROXY_CODES = new Set(['not_allowed', 'provider_unavailable', 'invalid_request', 'payload_too_large', 'rate_limited', 'upstream_unavailable', 'upstream_timeout']);
const CACHE_MAX = 5000;
const RATE_WINDOW_MS = 60000;
const RATE_KEYS_MAX = 10000;
const FORWARD_HEADERS = ['content-type', 'accept', 'idempotency-key', 'prefer'];
const MAX_LOG_PATH = 200;
const sha256 = value => createHash('sha256').update(String(value)).digest('hex');
const apiError = (status, code) => Object.assign(new Error(code), { status, code });

/** Verifies a bearer access token for a local Studio call. Positive results are cached for cacheMs, keyed by sha256(token). */
export function createBearerVerifier({ internalUrl, serviceToken, audience, connectionFor, fetchImpl = fetch, now = Date.now, cacheMs = 60000 }) {
  const cache = new Map();
  return async function verify(req) {
    const match = BEARER.exec(String(req?.headers?.authorization ?? ''));
    if (!match) throw apiError(401, 'invalid_token');
    if (!internalUrl || !serviceToken || !connectionFor) throw apiError(503, 'local_serve_unavailable');
    const key = sha256(match[1]);
    const hit = cache.get(key);
    if (hit && hit.until > now()) return { ...hit.value, scopes: [...hit.value.scopes] };

    let response;
    try {
      response = await fetchImpl(internalUrl + '/internal/verify_token', {
        method: 'POST', signal: AbortSignal.timeout(8000),
        headers: { authorization: 'Bearer ' + serviceToken, 'content-type': 'application/json' },
        body: JSON.stringify({ token: match[1] }),
      });
    } catch { throw apiError(503, 'auth_unavailable'); }
    const status = Number(response?.status);
    if (status >= 500) throw apiError(503, 'auth_unavailable');
    if (!(status >= 200 && status < 300)) throw apiError(401, 'invalid_token');
    const body = await response.json().catch(() => null);
    if (!body || typeof body !== 'object' || body.active !== true || body.token_kind !== 'access') throw apiError(401, 'invalid_token');
    const scopes = Array.isArray(body.scopes) ? body.scopes.filter(s => typeof s === 'string') : [];
    if (!scopes.includes('media:write')) throw apiError(403, 'insufficient_scope');

    let connection;
    try { connection = await connectionFor(key); }
    catch { throw apiError(503, 'auth_unavailable'); }
    if (!connection) throw apiError(401, 'invalid_token');
    if (!audience || !audience.has(connection.resource)) throw apiError(403, 'invalid_audience');

    const value = { person: String(connection.owner_user_id), user_id: body.user_id ?? null, scopes, resource: connection.resource };
    if (cache.size > CACHE_MAX) cache.clear();
    cache.set(key, { value, until: now() + cacheMs });
    return { ...value, scopes: [...scopes] };
  };
}

/** connectionFor(hash) over the OAuth tables: the owner, resource and client of a live access token, or null. */
export function supabaseConnectionFor(client) {
  return async hash => {
    const { data, error } = await client.from('mwcp_tokens')
      .select('kind,expires_at,revoked_at,connection:mwcp_connections(owner_user_id,resource,client_id,revoked_at)')
      .eq('hash', hash).maybeSingle();
    if (error) throw apiError(503, 'auth_unavailable');
    const connection = Array.isArray(data?.connection) ? data.connection[0] : data?.connection;
    if (!data || data.kind !== 'access' || data.revoked_at) return null;
    if (!(Date.parse(data.expires_at) > Date.now())) return null;
    if (!connection || connection.revoked_at || connection.owner_user_id == null) return null;
    return { owner_user_id: String(connection.owner_user_id), resource: connection.resource, client_id: connection.client_id };
  };
}

// ---- provider allow-list -------------------------------------------------------------------------------------------
// Each entry matches the raw path after /studio-api/serve/<provider>/ (no decoding, so only these exact characters pass).
//   read:   'none' (GET, no body) | 'raw' (forwarded as sent) | 'json' (must parse; `model` checked) | 'multipart' (`model` field checked)
//   models: the allowed model set for this route, or null for no model check
//   modelFromPath: the model is the first capture group of the path (Replicate predictions)
function buildRoutes(env) {
  const list = name => {
    const items = String(env[name] ?? '').split(',').map(s => s.trim()).filter(Boolean);
    return items.length ? new Set(items) : null;
  };
  // LOCAL_SERVE_OPENAI_MODELS replaces the chat and image set only; transcription stays whisper-1.
  const chatModels = list('LOCAL_SERVE_OPENAI_MODELS') ?? new Set(['gpt-6-luna', 'gpt-image-2']);
  const transcribeModels = new Set(['whisper-1']);
  const replicateModels = list('LOCAL_SERVE_REPLICATE_MODELS') ?? new Set(['prunaai/p-image', 'google/nano-banana-2.1', 'prunaai/z-image-turbo']);
  return {
    openai: [
      { method: 'POST', re: /^v1\/responses$/, read: 'json', models: chatModels },
      { method: 'POST', re: /^v1\/chat\/completions$/, read: 'json', models: chatModels },
      { method: 'POST', re: /^v1\/images\/generations$/, read: 'json', models: chatModels, image: true },
      { method: 'POST', re: /^v1\/images\/edits$/, read: 'multipart', models: chatModels, image: true },
      { method: 'POST', re: /^v1\/audio\/transcriptions$/, read: 'multipart', models: transcribeModels },
    ],
    replicate: [
      { method: 'POST', re: /^v1\/models\/([a-z0-9][a-z0-9-]*\/[a-z0-9][a-z0-9._-]*)\/predictions$/, read: 'raw', models: replicateModels, modelFromPath: true, image: true },
      { method: 'GET', re: /^v1\/predictions\/[a-z0-9]+$/, read: 'none', models: null },
    ],
    higgsfield: [
      { method: 'POST', re: /^marketing-studio\/image\/flare$/, read: 'raw', models: null, image: true },
      { method: 'POST', re: /^files\/generate-upload-url$/, read: 'raw', models: null },
      { method: 'POST', re: /^bytedance\/seedance-2\.5\/reference-to-video$/, read: 'raw', models: null, image: true },
      { method: 'GET', re: /^requests\/[0-9a-f-]{36}\/status$/i, read: 'none', models: null },
    ],
  };
}

const PROVIDERS = {
  openai: { base: 'https://api.openai.com', auth: key => 'Bearer ' + key },
  replicate: { base: 'https://api.replicate.com', auth: key => 'Bearer ' + key },
  higgsfield: { base: 'https://api.higgsfield.ai', auth: key => 'Key ' + key },
};

// ---- helpers --------------------------------------------------------------------------------------------------------

const isObj = v => Boolean(v) && typeof v === 'object' && !Array.isArray(v);

/** The `model` field of a multipart/form-data body, or null when absent. Two or more model fields are refused (ambiguous). */
function multipartModel(buffer, contentType) {
  const type = String(contentType ?? '');
  const boundary = /^multipart\/form-data\s*;.*?boundary=(?:"([^"]+)"|([^;\s]+))/i.exec(type);
  if (!boundary) throw apiError(400, 'invalid_request');
  const delimiter = '--' + (boundary[1] ?? boundary[2]);
  const parts = buffer.toString('latin1').split(delimiter).slice(1);
  let model = null;
  let count = 0;
  for (const part of parts) {
    if (part.startsWith('--')) break;
    const split = part.indexOf('\r\n\r\n');
    if (split < 0) throw apiError(400, 'invalid_request');
    const headers = part.slice(0, split);
    const disposition = /content-disposition:[^\r\n]*/i.exec(headers)?.[0] ?? '';
    if (/;\s*filename=/i.test(disposition) || !/;\s*name="model"/i.test(disposition)) continue;
    count++;
    model = part.slice(split + 4).replace(/\r\n$/, '');
  }
  if (count > 1) throw apiError(403, 'not_allowed');
  return model;
}

/** Reads the raw body as a Buffer, capped at maxBytes. The rejection carries status 413 or 400. */
function readRaw(req, res, parser) {
  return new Promise((resolve, reject) => parser(req, res, err => {
    if (!err) return resolve(Buffer.isBuffer(req.body) ? req.body : Buffer.alloc(0));
    reject(err.status === 413 || err.type === 'entity.too.large' ? apiError(413, 'payload_too_large') : apiError(400, 'invalid_request'));
  }));
}

const drained = res => new Promise(resolve => {
  const done = () => { res.off('drain', done); res.off('close', done); resolve(); };
  res.on('drain', done);
  res.on('close', done);
});

/** Streams the upstream response to the client chunk by chunk. Status and content-type are kept; returns the bytes sent. */
async function pipeUpstream(upstream, res, ctx) {
  res.status(upstream.status);
  // setHeader, not res.set: Express would append a charset to the upstream type and the type must pass through unchanged.
  const type = upstream.headers?.get?.('content-type');
  if (type) res.setHeader('Content-Type', type);
  res.set('Cache-Control', 'no-store');
  if (!upstream.body) { res.end(); return 0; }
  res.flushHeaders();
  const reader = upstream.body.getReader();
  const cancel = () => { reader.cancel().catch(() => {}); };
  res.once('close', cancel);
  let bytes = 0;
  try {
    for (;;) {
      if (res.destroyed) break;
      const { done, value } = await reader.read();
      if (done) break;
      bytes += value.byteLength;
      if (!res.write(Buffer.from(value.buffer, value.byteOffset, value.byteLength))) await drained(res);
    }
    res.end();
  } catch {
    // Headers are already out: a destroyed socket is the only honest signal of a cut stream.
    ctx.error = 'upstream_stream_failed';
    res.destroy();
  } finally {
    res.off('close', cancel);
  }
  return bytes;
}

// ---- mount ----------------------------------------------------------------------------------------------------------

/** Registers the proxy on the Studio app. Order: verify, provider and path allow-list, key, rate limit, body, model, upstream. */
export function mountLocalServe(app, { verify, keys = {}, fetchImpl = fetch, log = () => {}, now = Date.now, env = process.env }) {
  const maxBytes = intEnv(env, 'LOCAL_SERVE_MAX_BYTES', 25 * 1024 * 1024);
  const ratePerMin = intEnv(env, 'LOCAL_SERVE_RATE_PER_MIN', 120);
  const timeoutMs = intEnv(env, 'LOCAL_SERVE_TIMEOUT_MS', 600000);
  const routes = buildRoutes(env);
  const parser = rawParser(maxBytes);
  const hits = new Map();

  // Sliding window per token hash. Returns { ok } or { ok: false, retryAfter } in whole seconds.
  const rateCheck = key => {
    const t = now();
    const recent = (hits.get(key) ?? []).filter(x => x > t - RATE_WINDOW_MS);
    if (recent.length >= ratePerMin) {
      hits.set(key, recent);
      return { ok: false, retryAfter: Math.max(1, Math.ceil((recent[0] + RATE_WINDOW_MS - t) / 1000)) };
    }
    recent.push(t);
    hits.set(key, recent);
    if (hits.size > RATE_KEYS_MAX) {
      for (const [k, list] of hits) if (!list.length || list[list.length - 1] <= t - RATE_WINDOW_MS) hits.delete(k);
    }
    return { ok: true };
  };

  const proxy = async (req, res, ctx) => {
    let auth;
    try { auth = await verify(req); }
    catch (error) {
      const code = VERIFY_CODES.has(error?.message) ? error.message : 'auth_unavailable';
      const status = Number.isInteger(error?.status) && error.status >= 400 && error.status < 600 ? error.status : 503;
      if (status === 401) res.set('WWW-Authenticate', `Bearer error="${code}"`);
      throw apiError(status, code);
    }
    ctx.person = auth.person;

    const raw = String(req.path ?? '');
    const match = /^\/studio-api\/serve\/([^/]+)\/(.+)$/.exec(raw);
    const provider = match ? match[1] : '';
    const rest = match ? match[2] : '';
    ctx.provider = provider.slice(0, MAX_LOG_PATH);
    ctx.path = rest.slice(0, MAX_LOG_PATH);
    const known = Object.hasOwn(PROVIDERS, provider) && Object.hasOwn(routes, provider);
    const spec = known ? PROVIDERS[provider] : null;
    const hit = known ? matchRoute(routes[provider], req.method, rest) : null;
    if (!hit) throw apiError(403, 'not_allowed');

    const key = typeof keys[provider] === 'string' ? keys[provider].trim() : '';
    if (!key) throw apiError(503, 'provider_unavailable');

    const verdict = rateCheck(sha256(bearerOf(req)));
    if (!verdict.ok) {
      res.set('Retry-After', String(verdict.retryAfter));
      throw apiError(429, 'rate_limited');
    }

    const { route } = hit;
    let body;
    if (route.read !== 'none') body = await readRaw(req, res, parser);

    let model = hit.model;
    if (route.read === 'json') {
      let parsed;
      try { parsed = JSON.parse(body.toString('utf8')); }
      catch { throw apiError(400, 'invalid_request'); }
      if (!isObj(parsed)) throw apiError(400, 'invalid_request');
      model = typeof parsed.model === 'string' ? parsed.model : null;
    } else if (route.read === 'multipart') {
      model = multipartModel(body, req.headers['content-type']);
    }
    ctx.model = typeof model === 'string' ? model.slice(0, MAX_LOG_PATH) : null;
    if (route.models && !(typeof model === 'string' && route.models.has(model))) throw apiError(403, 'not_allowed');

    const headers = { authorization: spec.auth(key) };
    for (const name of FORWARD_HEADERS) if (req.headers[name] !== undefined) headers[name] = req.headers[name];
    const init = { method: req.method, headers };
    if (route.read !== 'none') init.body = body;

    // Image submissions wait their turn at the image gate (6 at once, 10 s apart); the timeout starts when the request goes out.
    const send = () => fetchImpl(spec.base + '/' + rest, { ...init, signal: AbortSignal.timeout(timeoutMs) });
    let upstream;
    try { upstream = await (route.image ? imageGate.run(send) : send()); }
    catch (error) {
      if (error?.name === 'TimeoutError' || error?.name === 'AbortError') throw apiError(504, 'upstream_timeout');
      throw apiError(502, 'upstream_unavailable');
    }
    ctx.bytes = await pipeUpstream(upstream, res, ctx);
  };

  // One log line per request: provider, path, model, status, ms, bytes. Never the token, prompt or body.
  const handler = async (req, res) => {
    const started = Date.now();
    const ctx = { person: null, provider: null, path: null, model: null, bytes: 0, error: null };
    try { await proxy(req, res, ctx); }
    catch (error) {
      const code = PROXY_CODES.has(error?.code) || VERIFY_CODES.has(error?.code) ? error.code : 'server_error';
      const status = code === 'server_error' ? 500 : error.status;
      ctx.error = code;
      if (!res.headersSent) send(res, status, { error: code });
      else res.destroy();
    }
    log({
      event: 'local_serve', provider: ctx.provider, path: ctx.path, model: ctx.model, status: res.statusCode,
      ms: Date.now() - started, bytes: ctx.bytes,
      ...(ctx.error && { error: ctx.error }),
      person_hash: ctx.person ? sha256(ctx.person).slice(0, 16) : null,
    });
  };

  app.all(/^\/studio-api\/serve\//, handler);
}

function intEnv(env, name, fallback) {
  const raw = env[name];
  if (raw === undefined || raw === '') return fallback;
  const n = Number(raw);
  if (!Number.isSafeInteger(n) || n <= 0) throw new Error(`${name} must be a positive integer`);
  return n;
}

function matchRoute(list, method, rest) {
  for (const route of list) {
    if (route.method !== method) continue;
    const m = route.re.exec(rest);
    if (m) return { route, model: route.modelFromPath ? m[1] : null };
  }
  return null;
}

function bearerOf(req) {
  const m = BEARER.exec(String(req?.headers?.authorization ?? ''));
  if (!m) throw apiError(401, 'invalid_token');
  return m[1];
}

function send(res, status, body) {
  res.set('Cache-Control', 'no-store');
  return res.status(status).json(body);
}

// The raw parser is built once per mount so the size cap is fixed for every request.
function rawParser(limit) {
  return express.raw({ type: () => true, limit });
}
