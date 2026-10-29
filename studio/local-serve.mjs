// Local Studio bearer surface: POST /studio-api/serve/explore-images. Stateless.
//   createBearerVerifier({ internalUrl, serviceToken, audience, connectionFor, fetchImpl, now, cacheMs }) -> verify(req) -> { person, user_id, scopes, resource }
//   supabaseConnectionFor(client) -> connectionFor(hash) over mwcp_tokens and mwcp_connections (hash = sha256 hex of the raw token, as oauth-gateway.mjs)
//   memoryExploreStore() -> { store, take }: an in-process collector for one request; nothing is written anywhere
//   mountLocalServe(app, { verify, makeExplore, log }) -> registers the route; makeExplore({ person, project, prompts, store }) gets a fresh memory store per request
// Stateless: the bearer is validated read-only, the images are generated and returned inline as base64, and nothing is kept.
// Nothing is persisted: no usage rows, no cloud image store, no files, no project id, prompt or image. The project id is passed through in memory only.
// The caller keeps its own cost log from the usd field of each image.
// Tokens are Story Atom access tokens checked at /internal/verify_token. They are never logged and never put in an error or a response.
import { createHash } from 'node:crypto';
import express from 'express';

const BEARER = /^Bearer ([A-Za-z0-9._~+/-]{16,4096}=*)$/;
const BASE64 = /^[A-Za-z0-9+/]+={0,2}$/;
const REF_MIME = new Set(['image/png', 'image/jpeg', 'image/webp']);
const VERIFY_CODES = new Set(['invalid_token', 'insufficient_scope', 'invalid_audience', 'local_serve_unavailable', 'auth_unavailable']);
const CACHE_MAX = 5000;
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

const isStr = (v, max, required) => v === undefined ? !required : typeof v === 'string' && v.length <= max && (!required || v.trim() !== '');
const isObj = v => Boolean(v) && typeof v === 'object' && !Array.isArray(v);

/** The validated request, or null. References are decoded to { bytes, mime_type }. */
function explorePacket(body) {
  if (!isObj(body) || !isStr(body.project, 200, true)) return null;
  if (!Array.isArray(body.prompts) || body.prompts.length < 1 || body.prompts.length > 6) return null;
  const prompts = [];
  for (const p of body.prompts) {
    if (!isObj(p) || !isStr(p.label, 200, false) || !isStr(p.prompt, 4000, true)) return null;
    if (!isStr(p.size, 200, false) || !isStr(p.subject, 200, false) || !isStr(p.iteration_of, 200, false)) return null;
    if (p.first_base !== undefined && typeof p.first_base !== 'boolean') return null;
    let references;
    if (p.references !== undefined) {
      if (!Array.isArray(p.references) || p.references.length > 4) return null;
      references = [];
      for (const r of p.references) {
        if (!isObj(r) || !REF_MIME.has(r.mime_type) || typeof r.data_base64 !== 'string' || !BASE64.test(r.data_base64)) return null;
        const bytes = Buffer.from(r.data_base64, 'base64');
        if (!bytes.length) return null;
        references.push({ bytes, type: r.mime_type, mime_type: r.mime_type });
      }
    }
    prompts.push({ label: p.label, prompt: p.prompt, size: p.size, first_base: p.first_base, subject: p.subject, iteration_of: p.iteration_of, references });
  }
  return { project: body.project.trim(), prompts };
}

const send = (res, status, body) => { res.set('Cache-Control', 'no-store'); return res.status(status).json(body); };

/** A per-request collector for makeExplore. Saved PNG bytes live in this process's memory only; take(id) hands one out and drops it. */
export function memoryExploreStore() {
  const map = new Map();
  return {
    store: {
      save: async ({ id, png, usd }) => { map.set(id, { png, usd: usd ?? null }); },
      usedToday: async () => 0,
      read: async () => null,
    },
    take: id => {
      const value = map.get(id) ?? null;
      map.delete(id);
      return value;
    },
  };
}

/** Registers the local route on the Studio app. Verification runs before the body is read. */
export function mountLocalServe(app, { verify, makeExplore, log = () => {} }) {
  const parseJson = express.json({ limit: '20mb' });
  const readJson = (req, res) => new Promise((resolve, reject) => parseJson(req, res, err => (err ? reject(err) : resolve())));

  // Answers the refusal and returns null, or returns the verified owner.
  const authorize = async (req, res, ctx) => {
    try {
      const auth = await verify(req);
      ctx.person = auth.person;
      return auth;
    } catch (error) {
      const code = VERIFY_CODES.has(error?.message) ? error.message : 'auth_unavailable';
      const status = Number.isInteger(error?.status) && error.status >= 400 && error.status < 600 ? error.status : 503;
      if (status === 401) res.set('WWW-Authenticate', `Bearer error="${code}"`);
      send(res, status, { error: code });
      return null;
    }
  };

  const exploreImages = async (req, res, ctx) => {
    const auth = await authorize(req, res, ctx);
    if (!auth) return;
    try { await readJson(req, res); }
    catch (err) {
      if (err?.status === 413) return send(res, 413, { error: 'payload_too_large' });
      return send(res, 400, { error: 'invalid_request' });
    }
    const packet = explorePacket(req.body);
    if (!packet) return send(res, 400, { error: 'invalid_request' });

    const collector = memoryExploreStore();
    const made = await makeExplore({ person: auth.person, project: packet.project, prompts: packet.prompts, store: collector.store });
    const images = [];
    for (const item of made) {
      const saved = collector.take(item.id);
      if (!saved?.png) throw Object.assign(new Error('explore image missing after save'), { code: 'explore_failed' });
      images.push({
        id: item.id, label: item.label, prompt: item.prompt,
        ...(item.subject !== undefined && { subject: item.subject }),
        ...(item.iteration_of !== undefined && { iteration_of: item.iteration_of }),
        mime_type: 'image/png', data_base64: Buffer.from(saved.png).toString('base64'), usd: saved.usd,
      });
    }
    ctx.count = images.length;
    send(res, 200, { images });
  };

  // One log line per request: no token, no prompt. Errors map by code only; upstream messages are never echoed.
  const serve = (route, handler) => async (req, res) => {
    const started = Date.now();
    const ctx = { person: null, count: undefined };
    try { await handler(req, res, ctx); }
    catch (error) {
      const [status, code] = error?.code === 'explore_unavailable' ? [503, 'explore_unavailable']
        : error?.code === 'explore_failed' ? [502, 'explore_failed'] : [500, 'server_error'];
      if (!res.headersSent) send(res, status, { error: code });
      ctx.error = code;
    }
    log({
      event: 'local_serve', route, status: res.statusCode, ms: Date.now() - started,
      ...(ctx.count !== undefined && { count: ctx.count }),
      ...(ctx.error && { error: ctx.error }),
      person_hash: ctx.person ? sha256(ctx.person).slice(0, 16) : null,
    });
  };

  app.post('/studio-api/serve/explore-images', serve('explore_images', exploreImages));
}
