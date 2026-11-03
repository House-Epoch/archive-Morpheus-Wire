// Local OAuth 2.1 connector: gets bearer tokens for the cloud MCP services from the live gateway (morpheuswire.io).
//
// Gateway facts (oauth-gateway.mjs, verified live 2026-10-28):
//  - DCR at /oauth/register accepts http://127.0.0.1:<port>/... redirects (a port is required); public client, no secret.
//  - Tokens are audience-bound PER RESOURCE: /oauth/authorize and /oauth/token each require exactly ONE `resource`
//    equal to <origin>/mcp of Story Atom (sa) or Morpheus cloud (mw). The consent code and refresh token are bound to it.
//    So sa and mw need two separate consents; start({ service }) runs one consent per service.
//  - The sdk origin is NOT an accepted resource (authorize answers 400 invalid_target). token('sdk') therefore
//    reuses the sa token (Story Atom owns the bearer tokens); that the sdk service accepts it is INFERRED, not proven.
//  - Scopes: projects:read projects:write media:read media:write (all granted by default). Access TTL 900 s.
//    Refresh token is rotated on every refresh (a new one is returned and the old one is consumed).
import { createHash, randomBytes } from 'node:crypto';
import { spawn } from 'node:child_process';

const TABLE = 'connector_state';
const SERVICES = ['sa', 'mw', 'sdk'];
const CONSENT = ['sa', 'mw']; // the services the gateway accepts as `resource`
const REFRESH_MARGIN_MS = 120_000;
const PENDING_TTL_MS = 15 * 60_000;
const b64url = buf => Buffer.from(buf).toString('base64url');
const fail = (status, message) => Object.assign(new Error(message), { status });

export function createConnector({
  db, port = 3106, gateway = 'https://morpheuswire.io',
  services = {
    sa: 'https://storyatom-cloud-mcp-production.up.railway.app',
    mw: 'https://morpheus-cloud-mcp-production.up.railway.app',
    sdk: 'https://morpheus-cloud-sdk-production.up.railway.app',
  },
  fetchImpl = fetch, log = line => console.log(line), now = Date.now,
} = {}) {
  const base = String(gateway).replace(/\/+$/, '');
  const redirectUri = `http://127.0.0.1:${port}/oauth/callback`;
  const resourceOf = service => String(services[service] || '').replace(/\/+$/, '') + '/mcp';
  const refreshing = new Map();

  const read = async key => {
    const [row] = await db.select(TABLE, { key }, { limit: 1 });
    if (!row) return null;
    try { return typeof row.value === 'string' ? JSON.parse(row.value) : row.value; } catch { return null; }
  };
  const write = (key, value) => db.upsert(TABLE, { key, value: JSON.stringify(value) }, ['key']);

  async function post(path, body) {
    const response = await fetchImpl(base + path, {
      method: 'POST',
      headers: { 'Content-Type': path.endsWith('/register') ? 'application/json' : 'application/x-www-form-urlencoded', Accept: 'application/json' },
      body: path.endsWith('/register') ? JSON.stringify(body) : new URLSearchParams(body).toString(),
    });
    const data = await response.json().catch(() => ({}));
    return { response, data };
  }

  async function ensureClient() {
    const stored = await read('client');
    if (stored?.client_id && stored.redirect_uri === redirectUri && stored.gateway === base) return stored.client_id;
    const { response, data } = await post('/oauth/register', {
      client_name: 'Morpheus Wire Local Studio', redirect_uris: [redirectUri], token_endpoint_auth_method: 'none',
      grant_types: ['authorization_code', 'refresh_token'], response_types: ['code'],
    });
    if (!response.ok || !data.client_id) throw fail(502, 'connector_registration_failed:' + (data.error || response.status));
    await write('client', { client_id: data.client_id, redirect_uri: redirectUri, gateway: base });
    log('connector: client registered');
    return data.client_id;
  }

  const storeToken = async (service, data, previous) => {
    const record = {
      access_token: data.access_token,
      refresh_token: data.refresh_token || previous?.refresh_token || null,
      expires_at: now() + (Number(data.expires_in) || 900) * 1000,
      resource: resourceOf(service),
      scope: data.scope || previous?.scope || null,
    };
    await write('token:' + service, record);
    return record;
  };

  /** The service whose token a call to `service` uses. */
  const holder = service => (service === 'sdk' ? 'sa' : service);

  async function status() {
    const client = await read('client');
    const resources = {};
    for (const name of SERVICES) {
      const record = await read('token:' + holder(name));
      resources[name] = { connected: Boolean(record?.access_token && (record.refresh_token || record.expires_at > now())), expires_at: record?.expires_at ?? null };
      if (name === 'sdk') resources[name].via = 'sa';
    }
    return {
      connected: CONSENT.every(name => resources[name].connected),
      gateway: base, client_registered: Boolean(client?.client_id), resources, redirect_uri: redirectUri,
    };
  }

  /** Begins ONE consent (one resource per token). Without `service`, the first of sa, mw that is not connected. */
  async function start({ service } = {}) {
    let target = service;
    if (!target) {
      const current = (await status()).resources;
      target = CONSENT.find(name => !current[name].connected) || CONSENT[0];
    }
    if (target === 'sdk') target = 'sa';
    if (!CONSENT.includes(target)) throw fail(400, 'unknown_service');
    const clientId = await ensureClient();
    const verifier = b64url(randomBytes(48));
    const challenge = b64url(createHash('sha256').update(verifier).digest());
    const state = b64url(randomBytes(24));
    await write('pending:' + state, { service: target, verifier, created_at: now() });
    const url = new URL(base + '/oauth/authorize');
    for (const [key, value] of Object.entries({
      response_type: 'code', client_id: clientId, redirect_uri: redirectUri, code_challenge: challenge,
      code_challenge_method: 'S256', state, resource: resourceOf(target),
    })) url.searchParams.set(key, value);
    return { authorize_url: url.href, state, service: target };
  }

  async function callback({ code, state, error } = {}) {
    const key = 'pending:' + state;
    const pending = state ? await read(key) : null;
    if (state) await db.remove(TABLE, { key });
    if (error) throw fail(400, 'authorization_denied:' + error);
    if (!pending || !code || now() - pending.created_at > PENDING_TTL_MS) throw fail(400, 'invalid_state');
    const clientId = (await read('client'))?.client_id;
    if (!clientId) throw fail(400, 'connector_not_registered');
    const { response, data } = await post('/oauth/token', {
      grant_type: 'authorization_code', code, client_id: clientId, redirect_uri: redirectUri,
      code_verifier: pending.verifier, resource: resourceOf(pending.service),
    });
    if (!response.ok || !data.access_token) throw fail(502, 'token_exchange_failed:' + (data.error || response.status));
    await storeToken(pending.service, data);
    log('connector: ' + pending.service + ' connected');
    return { ok: true, service: pending.service };
  }

  async function refresh(service, record) {
    const clientId = (await read('client'))?.client_id;
    if (!record.refresh_token || !clientId) throw fail(401, 'connector_not_connected');
    // The caller's copy may predate a rotation that finished after it read the row. The stored refresh token is the live one, so a
    // stale one is never sent (it is consumed on use, and a 400 for it would delete the live grant).
    const stored = await read('token:' + service);
    if (stored?.access_token && stored.refresh_token !== record.refresh_token) return stored;
    const { response, data } = await post('/oauth/token', {
      grant_type: 'refresh_token', refresh_token: record.refresh_token, client_id: clientId, resource: resourceOf(service),
    });
    if (!response.ok || !data.access_token) {
      if (response.status === 400) await db.remove(TABLE, { key: 'token:' + service });
      throw fail(401, 'connector_not_connected');
    }
    return storeToken(service, data, record);
  }

  /**
   * The bearer for `service`. A forced call refreshes even when the token is still valid (a 401 from the cloud means it is refused).
   * `rejected` is the bearer the caller was refused with: when the stored one differs, someone already rotated it and the stored one is returned.
   */
  async function token(service, { forceRefresh = false, rejected = null } = {}) {
    if (!SERVICES.includes(service)) throw fail(400, 'unknown_service');
    const owner = holder(service);
    const record = await read('token:' + owner);
    if (!record?.access_token) throw fail(401, 'connector_not_connected');
    if (forceRefresh) {
      if (typeof rejected === 'string' && record.access_token !== rejected) return record.access_token;
    } else if (record.expires_at - now() >= REFRESH_MARGIN_MS) return record.access_token;
    if (!refreshing.has(owner)) refreshing.set(owner, refresh(owner, record).finally(() => refreshing.delete(owner)));
    return (await refreshing.get(owner)).access_token;
  }

  return { status, start, callback, token };
}

/** Opens a URL in the default browser without passing it through a shell (an & in the URL is safe). */
export function defaultOpenBrowser(url) {
  const [cmd, args] = process.platform === 'win32' ? ['rundll32', ['url.dll,FileProtocolHandler', url]]
    : process.platform === 'darwin' ? ['open', [url]] : ['xdg-open', [url]];
  const child = spawn(cmd, args, { stdio: 'ignore', detached: true });
  child.on('error', () => {});
  child.unref();
}

const escapeHtml = text => String(text).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
const page = (status, message) => ({ status, html: `<!doctype html><meta charset="utf-8"><title>Morpheus Wire</title><body style="font-family:sans-serif;padding:2rem"><p>${escapeHtml(message)}</p></body>` });

export function registerConnectorRoutes(app, connector, { openBrowser = defaultOpenBrowser } = {}) {
  app.get('/studio-api/connector/status', async (_req, res) => {
    try { res.json(await connector.status()); } catch (error) { res.status(error.status || 500).json({ error: error.message }); }
  });
  app.post('/studio-api/connector/start', async (req, res) => {
    try {
      const service = typeof req.body?.service === 'string' ? req.body.service : undefined;
      const { authorize_url, service: target } = await connector.start({ service });
      if (openBrowser) openBrowser(authorize_url);
      res.json({ authorize_url, service: target });
    } catch (error) { res.status(error.status || 500).json({ error: error.message }); }
  });
  app.get('/oauth/callback', async (req, res) => {
    try {
      const { code, state, error } = req.query;
      await connector.callback({ code: code && String(code), state: state && String(state), error: error && String(error) });
      // Chain any remaining unconnected consent service (e.g., mw after sa) in the same browser tab so a single click connects all resources.
      const current = await connector.status();
      if (!current.connected && typeof res.redirect === 'function') {
        const next = await connector.start();
        return res.redirect(302, next.authorize_url);
      }
      const done = page(200, 'Connected. You can close this tab.');
      res.status(done.status).type('html').send(done.html);
    } catch (error) {
      const out = page(error.status || 500, 'Connection failed: ' + error.message);
      res.status(out.status).type('html').send(out.html);
    }
  });
}
