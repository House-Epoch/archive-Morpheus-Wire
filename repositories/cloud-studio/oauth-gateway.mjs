// Shared OAuth 2.1 gateway for the Morpheus Wire and Story Atom MCP resources.
// The gateway stores OAuth state in mwcp_oauth; Story Atom owns the actual bearer tokens.
import { createHash, randomBytes } from 'node:crypto';
import express from 'express';

const SCOPES = ['projects:read', 'projects:write', 'media:read', 'media:write'];
const nonce = () => randomBytes(32).toString('base64url');
const hash = value => createHash('sha256').update(String(value)).digest('hex');
const challenge = value => createHash('sha256').update(String(value)).digest('base64url');
const fail = (status, error) => Object.assign(new Error(error), { status, oauthError: error });
const validId = /^[A-Za-z0-9_-]{43}$/;
const safeJson = async response => response.json().catch(() => ({}));
const providerCallbacks = new Set([
  'https://chatgpt.com/connector_platform_oauth_redirect',
  'https://claude.ai/api/mcp/auth_callback',
  'https://claude.com/api/mcp/auth_callback',
  'https://agent.meta.ai/api/hatch/oauth/callback',
]);
const safeRedirect = value => {
  try {
    const url = new URL(value);
    if (url.username || url.password || url.hash) return null;
    if (url.protocol === 'https:' && providerCallbacks.has(url.href)) return url.href;
    // Existing ChatGPT connections can retain their connection-specific callback.
    if (url.origin === 'https://chatgpt.com' && !url.search && /^\/connector\/oauth\/[A-Za-z0-9_-]{1,256}$/.test(url.pathname)) return url.href;
    if (url.protocol === 'http:' && ['localhost', '127.0.0.1', '[::1]'].includes(url.hostname) && url.port) return url.href;
    return null;
  } catch { return null; }
};

export function mountOAuthGateway(app, { supabase, personFor, termsVersion, termsTable, env }) {
  const issuer = (env.OAUTH_ISSUER || 'https://morpheuswire.io').replace(/\/+$/, '');
  const storyInternal = (env.STORY_ATOM_INTERNAL_URL || '').replace(/\/+$/, '');
  const serviceToken = env.SERVICE_TOKEN || '';
  const resources = new Set([
    [env.MORPHEUS_CLOUD_ORIGIN, env.STORY_ATOM_SDK_ORIGIN || env.MORPHEUS_SDK_ORIGIN || env.CHATGPT_PLUGIN_ORIGIN].filter(Boolean).map(v => v.replace(/\/+$/, '') + '/mcp'),
    env.STORY_ATOM_ORIGIN ? [env.STORY_ATOM_ORIGIN.replace(/\/+$/, '') + '/mcp'] : [],
  ].flat());
  const internalReady = Boolean(storyInternal && serviceToken);

  const rpc = async (action, p) => {
    const { data, error } = await supabase.rpc('mwcp_oauth', { action, p });
    if (error) {
      const message = String(error.message || 'oauth_unavailable');
      throw fail(message === 'invalid_request' ? 400 : ['invalid_client', 'invalid_grant', 'invalid_scope', 'invalid_target', 'invalid_request'].includes(message) ? 400 : 502, message);
    }
    return data;
  };
  const internal = async (path, body) => {
    if (!internalReady) throw fail(503, 'story_atom_unavailable');
    const response = await fetch(storyInternal + path, {
      method: 'POST', signal: AbortSignal.timeout(8000),
      headers: { Authorization: 'Bearer ' + serviceToken, 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
    const data = await safeJson(response);
    if (!response.ok) throw fail(response.status >= 500 ? 503 : 400, data.error || 'story_atom_unavailable');
    return data;
  };
  const oauthBody = express.urlencoded({ extended: false, limit: '16kb' });
  const jsonBody = express.json({ limit: '16kb' });
  app.use('/oauth', (req, res, next) => {
    res.set('Cache-Control', 'no-store');
    next();
  }, (req, res, next) => {
    const type = req.get('content-type') || '';
    if (req.method === 'POST' && type.startsWith('application/x-www-form-urlencoded')) return oauthBody(req, res, next);
    if (req.method === 'POST' && type.startsWith('application/json')) return jsonBody(req, res, next);
    next();
  });

  const metadata = {
    issuer,
    authorization_response_iss_parameter_supported: true,
    authorization_endpoint: issuer + '/oauth/authorize',
    token_endpoint: issuer + '/oauth/token',
    registration_endpoint: issuer + '/oauth/register',
    revocation_endpoint: issuer + '/oauth/revoke',
    response_types_supported: ['code'],
    grant_types_supported: ['authorization_code', 'refresh_token'],
    token_endpoint_auth_methods_supported: ['none'],
    code_challenge_methods_supported: ['S256'],
    scopes_supported: SCOPES,
  };
  app.get(['/.well-known/oauth-authorization-server', '/.well-known/oauth-authorization-server/mcp'], (_req, res) => res.json(metadata));

  app.post(['/oauth/register', '/register'], async (req, res, next) => {
    try {
      const name = String(req.body?.client_name || 'MCP client').trim();
      const inputRedirects = req.body?.redirect_uris;
      if (!name || name.length > 120 || !Array.isArray(inputRedirects) || !inputRedirects.length || inputRedirects.length > 5 ||
          inputRedirects.some(uri => typeof uri !== 'string' || uri.length > 2048 || !safeRedirect(uri))) throw fail(400, 'invalid_client_metadata');
      const redirects = [...new Set(inputRedirects.map(safeRedirect))];
      const id = nonce();
      await rpc('register', { id, name, redirect_uris: redirects });
      res.status(201).json({ client_id: id, client_name: name, redirect_uris: redirects, token_endpoint_auth_method: 'none',
        grant_types: ['authorization_code', 'refresh_token'], response_types: ['code'] });
    } catch (error) { next(error); }
  });

  app.get('/oauth/authorize', async (req, res, next) => {
    try {
      const p = req.query;
      const clientId = String(p.client_id || '');
      const redirectUri = String(p.redirect_uri || '');
      const resource = String(p.resource || '');
      const state = String(p.state || '');
      const codeChallenge = String(p.code_challenge || '');
      const requested = p.scope === undefined ? SCOPES : String(p.scope).split(/\s+/).filter(Boolean);
      if (p.response_type !== 'code' || !clientId || clientId.length > 256 || !validId.test(codeChallenge) ||
          p.code_challenge_method !== 'S256' || state.length > 512 || !resources.has(resource) ||
          !requested.length || new Set(requested).size !== requested.length || requested.some(s => !SCOPES.includes(s))) {
        throw fail(400, !resources.has(resource) ? 'invalid_target' : 'invalid_request');
      }
      const request = nonce();
      await rpc('authorize', { hash: hash(request), client_id: clientId, redirect_uri: redirectUri, resource, state,
        challenge: codeChallenge, scopes: requested });
      res.redirect(302, issuer + '/#/connectors?request=' + request + '&service=' + encodeURIComponent(resource));
    } catch (error) { next(error); }
  });

  app.get('/oauth/requests/:request', async (req, res, next) => {
    try {
      if (!validId.test(req.params.request)) throw fail(400, 'invalid_request');
      const person = await personFor(req);
      const data = await rpc('request', { hash: hash(req.params.request), ...(person ? { owner: person.id } : {}) });
      let redirect_host = null;
      try { redirect_host = new URL(data.redirect_uri).host; } catch {}
      const { redirect_uri, ...details } = data;
      res.json({ ...details, redirect_host, prior_approval: Boolean(data.prior_approval), issuer });
    } catch (error) { next(error); }
  });

  app.post('/oauth/consent', async (req, res, next) => {
    try {
      const request = String(req.body?.request || '');
      const decision = String(req.body?.decision || '');
      if (!validId.test(request) || !['allow', 'deny'].includes(decision)) throw fail(400, 'invalid_request');
      const person = await personFor(req);
      if (!person) throw fail(401, 'unauthorized');
      if (decision === 'allow') {
        const accepted = await supabase.from(termsTable).select('id').eq('user_id', person.id).eq('terms_version', termsVersion).limit(1);
        if (accepted.error) throw fail(503, 'terms_unavailable');
        if (!accepted.data?.length) throw fail(403, 'terms_required');
        await internal('/internal/users', { name: person.user_metadata?.name || person.email, email: person.email, auth_subject: person.id, auth_user_id: person.id });
      }
      const code = nonce();
      const result = await rpc('consent', { hash: hash(request), owner: person.id, decision, code_hash: hash(code) });
      const redirect = new URL(result.redirect_uri);
      redirect.searchParams.set(decision === 'allow' ? 'code' : 'error', decision === 'allow' ? code : 'access_denied');
      if (result.state) redirect.searchParams.set('state', result.state);
      redirect.searchParams.set('iss', issuer);
      res.json({ redirect: redirect.href });
    } catch (error) { next(error); }
  });

  // The homepage's own calls to the cloud services (connections, media providers, project view, wave approval). They
  // accept only Story Atom tokens, so the signed-in session is exchanged for a short-lived one, never refreshed.
  app.post('/oauth/session', async (req, res, next) => {
    try {
      const person = await personFor(req);
      if (!person) throw fail(401, 'unauthorized');
      const accepted = await supabase.from(termsTable).select('id').eq('user_id', person.id).eq('terms_version', termsVersion).limit(1);
      if (accepted.error) throw fail(503, 'terms_unavailable');
      if (!accepted.data?.length) throw fail(403, 'terms_required');
      const user = await internal('/internal/users', { name: person.user_metadata?.name || person.email, email: person.email, auth_subject: person.id, auth_user_id: person.id });
      const token = await internal('/internal/issue_token', { user_id: user.user_id, client_id: 'web_home', scopes: SCOPES, ttl_seconds: 900, refresh: false });
      res.json({ access_token: token.access_token, expires_in: Number(token.expires_in) || 900 });
    } catch (error) { next(error); }
  });

  app.post(['/oauth/token', '/token'], async (req, res, next) => {
    try {
      const p = req.body || {};
      const grant = String(p.grant_type || '');
      const clientId = String(p.client_id || '');
      const resource = String(p.resource || '');
      if (!clientId || clientId.length > 256 || !resources.has(resource)) throw fail(400, 'invalid_target');
      if (grant === 'authorization_code') {
        const code = String(p.code || '');
        const redirectUri = String(p.redirect_uri || '');
        const verifier = String(p.code_verifier || '');
        if (!code || code.length > 128 || !redirectUri || !/^[A-Za-z0-9._~-]{43,128}$/.test(verifier)) throw fail(400, 'invalid_request');
        const requestedScopes = p.scope === undefined ? undefined : String(p.scope);
        const scopes = requestedScopes ? requestedScopes.split(/\s+/).filter(Boolean) : SCOPES;
        if (!scopes.length || new Set(scopes).size !== scopes.length || scopes.some(s => !SCOPES.includes(s))) throw fail(400, 'invalid_scope');
        // Read the owner and stored scopes from the live, resource-bound authorization code before
        // asking Story Atom to mint the bearer token. The following code exchange consumes the code.
        const owner = await rpc('code_owner', { hash: hash(code), client_id: clientId, redirect_uri: redirectUri,
          resource, challenge: challenge(verifier) });
        const allowed = owner.scopes || [];
        if (scopes.some(s => !allowed.includes(s)) || (requestedScopes && scopes.length !== allowed.length)) throw fail(400, 'invalid_scope');
        const userRow = await internal('/internal/users', { name: 'Morpheus Wire user', auth_subject: owner.owner, auth_user_id: owner.owner });
        const token = await internal('/internal/issue_token', { user_id: userRow.user_id, client_id: clientId, scopes: allowed, ttl_seconds: 900 });
        try {
          const result = await rpc('code', { hash: hash(code), client_id: clientId, redirect_uri: redirectUri, resource,
            challenge: challenge(verifier), access_hash: hash(token.access_token), refresh_hash: hash(token.refresh_token) });
          return res.json({ access_token: token.access_token, refresh_token: token.refresh_token, token_type: 'Bearer', expires_in: token.expires_in, scope: result.scope });
        } catch (error) {
          await internal('/internal/revoke_token', { token: token.access_token }).catch(() => {});
          await internal('/internal/revoke_token', { token: token.refresh_token }).catch(() => {});
          throw error;
        }
      }
      if (grant === 'refresh_token') {
        const oldRefresh = String(p.refresh_token || '');
        if (!oldRefresh || oldRefresh.length > 512) throw fail(400, 'invalid_request');
        const context = await rpc('refresh_context', { hash: hash(oldRefresh), client_id: clientId, resource,
          ...(p.scope === undefined ? {} : { scope: String(p.scope) }) });
        if (context.error) throw fail(400, context.error);
        const token = await internal('/internal/refresh_token', { refresh_token: oldRefresh,
          ...(p.scope === undefined ? {} : { scopes: String(p.scope).split(/\s+/).filter(Boolean) }) });
        try {
          const result = await rpc('refresh', { hash: hash(oldRefresh), client_id: clientId, resource,
            access_hash: hash(token.access_token), refresh_hash: hash(token.refresh_token),
            ...(p.scope === undefined ? {} : { scope: String(p.scope) }) });
          if (result.error) throw fail(400, result.error);
          return res.json({ access_token: token.access_token, refresh_token: token.refresh_token, token_type: 'Bearer', expires_in: token.expires_in, scope: result.scope });
        } catch (error) {
          await internal('/internal/revoke_token', { token: token.access_token }).catch(() => {});
          await internal('/internal/revoke_token', { token: token.refresh_token }).catch(() => {});
          throw error;
        }
      }
      throw fail(400, 'unsupported_grant_type');
    } catch (error) { next(error); }
  });

  app.post(['/oauth/revoke', '/revoke'], async (req, res, next) => {
    try {
      const token = String(req.body?.token || '');
      const clientId = String(req.body?.client_id || '');
      if (!token || token.length > 512 || !clientId || clientId.length > 256) throw fail(400, 'invalid_request');
      // Revoke the OAuth family and the matching Story Atom secret.
      await rpc('revoke', { hash: hash(token), client_id: clientId });
      await internal('/internal/revoke_token', { token });
      res.sendStatus(200);
    } catch (error) { next(error); }
  });

  app.use('/oauth', (error, _req, res, _next) => {
    const status = Number(error?.status) || 500;
    if (status >= 500) console.error(JSON.stringify({ event: 'oauth_gateway_error', code: error?.oauthError || 'dependency' }));
    res.status(status).json({ error: error?.oauthError || 'server_error' });
  });
}
