import { withProviderSession } from './execution/provider-session.js';
import { createCipheriv, createDecipheriv, randomBytes } from 'node:crypto';
import { challenge, hash, nonce } from './db.js';

// Media providers Morpheus Wire connects to as an OAuth client. Each is a remote MCP server that advertises its
// authorization server through standard discovery (protected-resource metadata, then authorization-server metadata),
// accepts dynamic client registration and requires PKCE S256. Only these fixed origins are ever fetched.
export const PROVIDERS = [
  { id: 'higgsfield', name: 'Higgsfield', mcpUrl: 'https://mcp.higgsfield.ai/mcp', scopes: ['openid', 'email', 'offline_access'], about: 'Image and video generation' },
  { id: 'runway', name: 'Runway', mcpUrl: 'https://mcp.runwayml.com/mcp', scopes: ['api:read_write'], about: 'Video generation and editing' },
];
export const providerById = id => PROVIDERS.find(p => p.id === id) || null;

const fail = (message, status = 400) => Object.assign(Error(message), { status });
const TIMEOUT = 10000;
// Event logging is optional: callers without a logger get a silent one. Provider bodies are kept to their first 300 characters.
const QUIET = { warn() {} };
const excerpt = text => String(text ?? '').slice(0, 300);
const getJson = (obs = QUIET) => async url => {
  const r = await fetch(url, { headers: { accept: 'application/json' }, signal: AbortSignal.timeout(TIMEOUT), redirect: 'error' });
  if (!r.ok) {
    const u = new URL(url);
    obs.warn('provider.call', { step: 'discovery', host: u.host, path: u.pathname, status: r.status, body: excerpt(await r.text().catch(() => '')) });
    throw fail('provider_discovery_failed', 502);
  }
  return r.json();
};

// AES-256-GCM with the service key (PROVIDER_TOKEN_KEY, 32 bytes base64). Output: iv.tag.ciphertext, base64url.
export function sealer(keyText) {
  const key = keyText ? Buffer.from(keyText, 'base64') : null;
  if (key && key.length !== 32) throw Error('PROVIDER_TOKEN_KEY must be 32 bytes, base64');
  return {
    ready: Boolean(key),
    seal(text) {
      if (!key) throw fail('providers_not_configured', 503);
      const iv = randomBytes(12), cipher = createCipheriv('aes-256-gcm', key, iv);
      const body = Buffer.concat([cipher.update(String(text), 'utf8'), cipher.final()]);
      return [iv, cipher.getAuthTag(), body].map(b => b.toString('base64url')).join('.');
    },
    open(sealed) {
      if (!key) throw fail('providers_not_configured', 503);
      const [iv, tag, body] = String(sealed).split('.').map(s => Buffer.from(s, 'base64url'));
      const decipher = createDecipheriv('aes-256-gcm', key, iv);
      decipher.setAuthTag(tag);
      return Buffer.concat([decipher.update(body), decipher.final()]).toString('utf8');
    },
  };
}

// Discovery, cached for ten minutes: the provider's protected-resource metadata names its authorization server.
export function discovery({ obs = QUIET, fetchJson = getJson(obs), ttl = 10 * 60_000 } = {}) {
  const cache = new Map();
  return async provider => {
    const hit = cache.get(provider.id);
    if (hit && hit.until > Date.now()) return hit.value;
    const u = new URL(provider.mcpUrl);
    const prm = await fetchJson(u.origin + '/.well-known/oauth-protected-resource' + u.pathname).catch(() => fetchJson(u.origin + '/.well-known/oauth-protected-resource'));
    const issuer = prm.authorization_servers?.[0];
    if (!issuer || new URL(issuer).protocol !== 'https:') throw fail('provider_discovery_failed', 502);
    const as = await fetchJson(issuer.replace(/\/$/, '') + '/.well-known/oauth-authorization-server')
      .catch(() => fetchJson(issuer.replace(/\/$/, '') + '/.well-known/openid-configuration'));
    if (!as.authorization_endpoint || !as.token_endpoint || !as.registration_endpoint) throw fail('provider_discovery_failed', 502);
    // The resource must stay on the provider's own origin: it is where tokens are sent.
    const resource = prm.resource && new URL(prm.resource).origin === u.origin ? prm.resource : provider.mcpUrl;
    const value = { resource, issuer: as.issuer || issuer, as };
    cache.set(provider.id, { value, until: Date.now() + ttl });
    return value;
  };
}

const postForm = async (url, body, headers = {}, obs = QUIET) => {
  const r = await fetch(url, { method: 'POST', headers: { 'content-type': 'application/x-www-form-urlencoded', accept: 'application/json', ...headers }, body: new URLSearchParams(body), signal: AbortSignal.timeout(TIMEOUT), redirect: 'error' });
  const text = await r.text().catch(() => '');
  let data = {};
  try { data = JSON.parse(text) || {}; } catch { data = {}; }
  if (!r.ok) {
    obs.warn('provider.call', { step: 'token', host: new URL(url).host, status: r.status, body: excerpt(text) });
    throw Object.assign(fail(data.error === 'invalid_grant' ? 'provider_grant_invalid' : 'provider_token_failed', 502), { detail: data.error });
  }
  return data;
};

// Calls a provider MCP endpoint with JSON-RPC; accepts plain JSON or a one-message SSE response.
async function rpc(url, token, method, params, session, obs = QUIET) {
  const r = await fetch(url, {
    method: 'POST', signal: AbortSignal.timeout(TIMEOUT),
    headers: { 'content-type': 'application/json', accept: 'application/json, text/event-stream', authorization: 'Bearer ' + token, 'mcp-protocol-version': '2025-06-18', ...(session ? { 'mcp-session-id': session } : {}) },
    body: JSON.stringify({ jsonrpc: '2.0', id: method, method, params }),
  });
  const host = new URL(url).host;
  if (r.status === 401) { obs.warn('provider.call', { step: 'rpc', method, host, status: 401 }); throw fail('provider_unauthorized', 401); }
  if (!r.ok) { obs.warn('provider.call', { step: 'rpc', method, host, status: r.status, body: excerpt(await r.text().catch(() => '')) }); throw fail('provider_unavailable', 502); }
  const text = await r.text();
  const payload = r.headers.get('content-type')?.includes('text/event-stream')
    ? text.split('\n').filter(l => l.startsWith('data:')).map(l => l.slice(5).trim()).filter(Boolean).pop()
    : text;
  const message = JSON.parse(payload || '{}');
  if (message.error) {
    obs.warn('provider.call', { step: 'rpc', method, host, status: r.status, rpc_code: message.error.code, error: excerpt(message.error.message) });
    throw fail('provider_rpc_error', 502);
  }
  return { result: message.result, session: r.headers.get('mcp-session-id') || session };
}

const notify = (url, token, method, session) => fetch(url, {
  method: 'POST', signal: AbortSignal.timeout(TIMEOUT),
  headers: { 'content-type': 'application/json', accept: 'application/json, text/event-stream', authorization: 'Bearer ' + token, 'mcp-protocol-version': '2025-06-18', ...(session ? { 'mcp-session-id': session } : {}) },
  body: JSON.stringify({ jsonrpc: '2.0', method }),
}).then(r => r.body?.cancel(), () => undefined);

// The OAuth client flows. store = repository.provider (the mwcp_provider SQL function).
export function providerClient({ config, store, sealed, obs = QUIET, discover = discovery({ obs }) }) {
  const redirectFor = provider => config.issuer + '/providers/' + provider.id + '/callback';
  const form = (url, body) => postForm(url, body, {}, obs);

  async function client(provider, d) {
    const redirect_uri = redirectFor(provider);
    const known = await store('client_get', { provider: provider.id, authorization_server: d.issuer, redirect_uri });
    if (known) return { client_id: known.client_id, client_secret: known.client_secret_enc ? sealed.open(known.client_secret_enc) : null, redirect_uri };
    const r = await fetch(d.as.registration_endpoint, {
      method: 'POST', headers: { 'content-type': 'application/json', accept: 'application/json' }, signal: AbortSignal.timeout(TIMEOUT), redirect: 'error',
      body: JSON.stringify({ client_name: 'Morpheus Wire', client_uri: config.homepage || config.issuer, redirect_uris: [redirect_uri], grant_types: ['authorization_code', 'refresh_token'],
        response_types: ['code'], token_endpoint_auth_method: 'none', scope: provider.scopes.join(' ') }),
    });
    const reg = await r.json().catch(() => ({}));
    if (!r.ok || !reg.client_id) {
      // Only the OAuth error fields are kept: a registration response may carry a client secret.
      obs.warn('provider.call', { step: 'register', host: new URL(d.as.registration_endpoint).host, status: r.status,
        body: excerpt(JSON.stringify({ error: reg.error, error_description: reg.error_description })) });
      throw fail('provider_registration_failed', 502);
    }
    await store('client_put', { provider: provider.id, authorization_server: d.issuer, redirect_uri, client_id: reg.client_id, client_secret_enc: reg.client_secret ? sealed.seal(reg.client_secret) : null });
    return { client_id: reg.client_id, client_secret: reg.client_secret || null, redirect_uri };
  }
  const secretAuth = c => (c.client_secret ? { client_secret: c.client_secret } : {});

  return {
    // Step 1: the homepage asks for an authorize URL for the signed-in person. returnOrigin is the homepage address
    // they started on, so the callback lands back on that address's sign-in.
    async start(provider, owner, returnOrigin = null) {
      if (!sealed.ready) throw fail('providers_not_configured', 503);
      const d = await discover(provider);
      const c = await client(provider, d);
      const state = nonce(), verifier = nonce();
      await store('auth_put', { state_hash: hash(state), owner, provider: provider.id, authorization_server: d.issuer, client_id: c.client_id, redirect_uri: c.redirect_uri,
        verifier_enc: sealed.seal(verifier), return_origin: returnOrigin });
      const url = new URL(d.as.authorization_endpoint);
      for (const [k, v] of Object.entries({ response_type: 'code', client_id: c.client_id, redirect_uri: c.redirect_uri, scope: provider.scopes.join(' '), state, code_challenge: challenge(verifier), code_challenge_method: 'S256', resource: d.resource })) url.searchParams.set(k, v);
      return { url: url.href };
    },
    // Step 2: the provider redirects back. take() spends the state (single use) and says who started and where;
    // exchange() trades the code for tokens and keeps them sealed.
    take: (provider, state) => store('auth_take', { state_hash: hash(state), provider: provider.id }),
    async exchange(provider, auth, code) {
      const d = await discover(provider);
      const c = await client(provider, d);
      const t = await form(d.as.token_endpoint, { grant_type: 'authorization_code', code, redirect_uri: auth.redirect_uri, client_id: auth.client_id, code_verifier: sealed.open(auth.verifier_enc), resource: d.resource, ...secretAuth(c) });
      if (!t.access_token) throw fail('provider_token_failed', 502);
      await store('conn_put', { owner: auth.owner_user_id, provider: provider.id, authorization_server: d.issuer, client_id: auth.client_id, access_enc: sealed.seal(t.access_token),
        refresh_enc: t.refresh_token ? sealed.seal(t.refresh_token) : null, expires_at: t.expires_in ? new Date(Date.now() + t.expires_in * 1000).toISOString() : null, scope: t.scope || provider.scopes.join(' ') });
      return { owner: auth.owner_user_id };
    },
    // A current access token, refreshed when it is within a minute of expiry.
    async token(provider, owner) {
      const row = await store('conn_get', { owner, provider: provider.id });
      if (!row) throw fail('provider_not_connected', 404);
      if (!row.expires_at || new Date(row.expires_at).getTime() > Date.now() + 60_000) return sealed.open(row.access_enc);
      if (!row.refresh_enc) throw fail('provider_reconnect_required', 401);
      const d = await discover(provider);
      const c = await client(provider, d);
      const t = await form(d.as.token_endpoint, { grant_type: 'refresh_token', refresh_token: sealed.open(row.refresh_enc), client_id: row.client_id, resource: d.resource, ...secretAuth(c) });
      await store('conn_put', { owner, provider: provider.id, authorization_server: row.authorization_server, client_id: row.client_id, access_enc: sealed.seal(t.access_token),
        refresh_enc: t.refresh_token ? sealed.seal(t.refresh_token) : null, expires_at: t.expires_in ? new Date(Date.now() + t.expires_in * 1000).toISOString() : null, scope: t.scope || row.scope });
      return t.access_token;
    },
    // Verification: sign in to the provider's MCP server with the stored token and list its tools.
    async check(provider, owner) {
      const token = await this.token(provider, owner);
      const url = (await discover(provider)).resource;
      const init = await rpc(url, token, 'initialize', { protocolVersion: '2025-06-18', capabilities: {}, clientInfo: { name: 'morpheus-wire', version: config.version } }, undefined, obs);
      await notify(url, token, 'notifications/initialized', init.session);
      const tools = await rpc(url, token, 'tools/list', {}, init.session, obs);
      return { provider: provider.id, server: init.result?.serverInfo?.name || null, tools: (tools.result?.tools || []).map(t => t.name) };
    },
    // Execution uses the SDK transport, not the legacy connection-check parser.
    async session(provider, owner, operation) {
      const token = await this.token(provider, owner);
      const url = (await discover(provider)).resource;
      return withProviderSession({ url, token, version: config.version }, operation);
    },
    list: owner => store('conn_list', { owner }),
    async disconnect(provider, owner) {
      const row = await store('conn_delete', { owner, provider: provider.id });
      return { provider: provider.id, removed: Boolean(row) };
    },
  };
}
