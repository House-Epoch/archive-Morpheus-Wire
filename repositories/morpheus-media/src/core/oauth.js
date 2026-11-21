import { logLine } from './log.js';
import { z } from 'zod';
import { SCOPES, callback } from './config.js';
import { challenge, hash, nonce } from './db.js';
import { hostCallbacks } from './hosts.js';

const bounded = z.string().min(1).max(256);
const requestId = z.string().regex(/^[A-Za-z0-9_-]{43}$/);
const tokenBody = z.object({
  grant_type: z.enum(['authorization_code', 'refresh_token']), client_id: bounded, resource: z.string().url().optional(),
  code: z.string().max(128).optional(), redirect_uri: z.string().url().optional(), code_verifier: z.string().regex(/^[A-Za-z0-9._~-]{43,128}$/).optional(),
  scope: z.string().max(100).optional(), refresh_token: z.string().max(128).optional(),
}).strip();

// OAuth 2.1 authorization server for this MCP resource. Sign-in and consent happen on the homepage;
// the homepage asks /oauth/requests first and skips the consent screen when the person already approved this client.
export function oauthRoutes(app, repo, config) {
  const { issuer, resource } = config;
  const open = config.redirectPolicy === 'open';
  const allowlist = new Set([...hostCallbacks(), ...config.extraRedirects].map(x => callback(x, { loopback: true })));
  const redirectAllowed = uri => { try { const u = callback(uri, { loopback: open }); return open || allowlist.has(u) ? u : null; } catch { return null; } };
  // Clients may send the resource with the ?client= hint they connected with; the resource is the path.
  const sameResource = value => { try { const u = new URL(value); return u.origin + u.pathname === resource; } catch { return false; } };

  // Shared-token mode: the shared homepage owns sign-in, so this service must not present itself as the authorization server.
  const sharedAs = config.sharedToken && config.homepage ? (config.authorizationIssuer || config.homepage) : null;
  const authServer = {
    issuer, authorization_response_iss_parameter_supported: true,
    authorization_endpoint: issuer + '/oauth/authorize', token_endpoint: issuer + '/oauth/token',
    registration_endpoint: issuer + '/oauth/register', revocation_endpoint: issuer + '/oauth/revoke',
    response_types_supported: ['code'], grant_types_supported: ['authorization_code', 'refresh_token'],
    token_endpoint_auth_methods_supported: ['none'], code_challenge_methods_supported: ['S256'], scopes_supported: SCOPES,
  };
  const protectedResource = { resource, authorization_servers: [sharedAs || issuer], scopes_supported: SCOPES, bearer_methods_supported: ['header'], resource_name: config.name };
  app.get(['/.well-known/oauth-protected-resource', '/.well-known/oauth-protected-resource/mcp'], (_q, s) => s.json(protectedResource));
  app.get(['/.well-known/oauth-authorization-server', '/.well-known/oauth-authorization-server/mcp'], (_q, s) => (sharedAs ? s.redirect(302, sharedAs + '/.well-known/oauth-authorization-server') : s.json(authServer)));
  const handOff = status => (req, res, next) => (sharedAs ? res.redirect(status, sharedAs + req.originalUrl) : next());

  const browser = (req, res, next) => {
    if (!config.browserOrigins.has(req.get('origin'))) return res.status(403).json({ error: 'invalid_origin' });
    res.set({ 'Access-Control-Allow-Origin': req.get('origin'), Vary: 'Origin', 'Access-Control-Allow-Headers': 'Authorization, Content-Type', 'Access-Control-Allow-Methods': 'GET, POST, OPTIONS' });
    if (req.method === 'OPTIONS') return res.sendStatus(204);
    next();
  };
  app.use(['/oauth/requests', '/oauth/consent', '/oauth/connections'], browser);
  const bearer = req => {
    const m = /^Bearer ([A-Za-z0-9._~-]{1,8192})$/.exec(req.get('authorization') || '');
    if (!m) throw Object.assign(Error('unauthorized'), { status: 401 });
    return m[1];
  };

  // Rejections are logged with the callback's origin and path (never codes, states or tokens) so a host's new
  // callback shape shows up in the logs instead of as a bare 400.
  const where = uri => { try { const u = new URL(uri); return (u.origin + u.pathname).slice(0, 200); } catch { return String(uri).slice(0, 80); } };
  const rejected = (step, error, detail) => { if (!config.test) logLine({ event: 'oauth_rejected', step, error, ...detail }); };

  // Dynamic registration. Every client is public and uses PKCE, whatever auth method it asked for.
  app.post(['/oauth/register', '/register'], handOff(307), async (req, res) => {
    const parsed = z.object({ client_name: z.string().trim().min(1).max(120).default('MCP client'), redirect_uris: z.array(z.string()).min(1).max(5) }).strip().safeParse(req.body);
    if (!parsed.success) {
      rejected('register', 'invalid_client_metadata', { fields: parsed.error.issues.map(i => i.path.join('.') || 'body').slice(0, 5) });
      return res.status(400).json({ error: 'invalid_client_metadata' });
    }
    const p = parsed.data;
    const redirects = p.redirect_uris.map(redirectAllowed);
    if (redirects.some(x => !x)) {
      rejected('register', 'invalid_redirect_uri', { client_name: p.client_name.slice(0, 60), redirect_uris: p.redirect_uris.map(where) });
      return res.status(400).json({ error: 'invalid_redirect_uri' });
    }
    const id = nonce();
    await repo.oauth('register', { id, name: p.client_name, redirect_uris: redirects });
    res.status(201).json({ client_id: id, client_name: p.client_name, redirect_uris: redirects, token_endpoint_auth_method: 'none', grant_types: ['authorization_code', 'refresh_token'], response_types: ['code'] });
  });

  app.get(['/oauth/authorize', '/authorize'], handOff(302), async (req, res) => {
    if (!config.homepage) return res.status(503).json({ error: 'homepage_not_configured' });
    const parsed = z.object({
      client_id: bounded, redirect_uri: z.string(), resource: z.string().optional(), response_type: z.literal('code'), state: z.string().max(512).default(''),
      code_challenge: z.string().regex(/^[A-Za-z0-9_-]{43}$/), code_challenge_method: z.literal('S256'), scope: z.string().max(200).optional(),
    }).strip().safeParse(req.query);
    if (!parsed.success) {
      rejected('authorize', 'invalid_request', { fields: parsed.error.issues.map(i => i.path.join('.') || 'query').slice(0, 5) });
      return res.status(400).json({ error: 'invalid_request' });
    }
    const p = parsed.data;
    if (p.resource !== undefined && !sameResource(p.resource)) { rejected('authorize', 'invalid_target', { resource: where(p.resource) }); return res.status(400).json({ error: 'invalid_target' }); }
    const redirect = redirectAllowed(p.redirect_uri);
    if (!redirect) { rejected('authorize', 'invalid_redirect_uri', { redirect_uri: where(p.redirect_uri) }); return res.status(400).json({ error: 'invalid_redirect_uri' }); }
    const requested = p.scope ? p.scope.split(' ').filter(Boolean) : SCOPES;
    if (!requested.length || requested.some(s => !SCOPES.includes(s)) || new Set(requested).size !== requested.length) {
      rejected('authorize', 'invalid_scope', { scope: p.scope.slice(0, 200) });
      return res.status(400).json({ error: 'invalid_scope' });
    }
    const request = nonce();
    await repo.oauth('authorize', { hash: hash(request), client_id: p.client_id, redirect_uri: redirect, resource, state: p.state, challenge: p.code_challenge, scopes: requested });
    res.redirect(302, config.homepage + '/#/connectors?request=' + request + '&service=' + encodeURIComponent(issuer));
  });

  // The homepage shows this before consent. With the person's session it also reports prior_approval,
  // which lets the homepage approve at once instead of asking again.
  app.get('/oauth/requests/:request', async (req, res) => {
    const request = requestId.parse(req.params.request);
    let owner;
    if (req.get('authorization')) { try { owner = await repo.identity(bearer(req)); } catch { owner = undefined; } }
    const details = await repo.oauth('request', { hash: hash(request), ...(owner ? { owner } : {}) });
    let redirect_host = null;
    try { redirect_host = new URL(details.redirect_uri).host; } catch {}
    const { redirect_uri, ...rest } = details;
    res.json({ ...rest, redirect_host, prior_approval: Boolean(details.prior_approval), issuer });
  });

  app.post('/oauth/consent', async (req, res) => {
    const p = z.object({ request: requestId, decision: z.enum(['allow', 'deny']) }).strict().parse(req.body);
    const owner = await repo.identity(bearer(req), p.decision === 'allow' ? config.termsVersion : undefined);
    const code = nonce();
    const result = await repo.oauth('consent', { hash: hash(p.request), owner, decision: p.decision, code_hash: hash(code) });
    const redirect = new URL(result.redirect_uri);
    redirect.searchParams.set(p.decision === 'allow' ? 'code' : 'error', p.decision === 'allow' ? code : 'access_denied');
    if (result.state) redirect.searchParams.set('state', result.state);
    redirect.searchParams.set('iss', issuer);
    res.json({ redirect: redirect.href });
  });

  app.post(['/oauth/token', '/token'], async (req, res) => {
    const p = tokenBody.parse(req.body);
    // Shared-token mode: Story Atom owns the tokens, so no local grant is honored and the client re-signs in.
    if (config.sharedToken) { rejected('token', 'invalid_grant', { grant_type: p.grant_type }); return res.status(400).json({ error: 'invalid_grant' }); }
    if (p.resource !== undefined && !sameResource(p.resource)) return res.status(400).json({ error: 'invalid_target' });
    if (p.grant_type === 'authorization_code' && (!p.code || !p.redirect_uri || !p.code_verifier)) return res.status(400).json({ error: 'invalid_request' });
    if (p.grant_type === 'refresh_token' && !p.refresh_token) return res.status(400).json({ error: 'invalid_request' });
    const access = nonce(), refresh = nonce();
    const result = await repo.oauth(p.grant_type === 'authorization_code' ? 'code' : 'refresh', {
      hash: hash(p.code || p.refresh_token), client_id: p.client_id, redirect_uri: p.redirect_uri, resource,
      ...(p.scope === undefined ? {} : { scope: p.scope }), challenge: p.code_verifier ? challenge(p.code_verifier) : undefined,
      access_hash: hash(access), refresh_hash: hash(refresh),
    }).catch(error => { if (error.message === 'invalid_grant') return { error: 'invalid_grant' }; throw error; });
    if (result.error) return res.status(400).json({ error: result.error });
    res.set('Cache-Control', 'no-store').json({ access_token: access, refresh_token: refresh, token_type: 'Bearer', expires_in: 900, scope: result.scope });
  });

  app.post(['/oauth/revoke', '/revoke'], async (req, res) => {
    const p = z.object({ token: z.string().min(1).max(128), client_id: bounded, token_type_hint: z.enum(['access_token', 'refresh_token']).optional() }).strict().parse(req.body);
    await repo.oauth('revoke', { hash: hash(p.token), client_id: p.client_id });
    res.sendStatus(200);
  });

  app.get('/oauth/connections', async (req, res) => {
    const { connections } = await repo.oauth('connections', { owner: await repo.identity(bearer(req)) });
    res.json({ issuer, connections: connections.filter(c => !c.resource || c.resource === resource) });
  });
  app.post('/oauth/connections/revoke', async (req, res) => {
    const p = z.object({ id: z.uuid() }).strict().parse(req.body);
    res.json(await repo.oauth('disconnect', { owner: await repo.identity(bearer(req)), id: p.id }));
  });

  return { authServer, protectedResource };
}
