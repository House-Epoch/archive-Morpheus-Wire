// SAMO 01§3, 03§0, 08 ownership override, 09 ownership override.
// Port of Morpheus core/oauth.js: one Story Atom authority, two resources.
// Supabase authenticates credentials only; repository.identity returns sa_users.id.
import { createHash, randomBytes } from 'node:crypto';

export const AUTHENTICATION_SCOPES = Object.freeze(['projects:read', 'projects:write', 'media:read', 'media:write']);
export const authenticationHash = value => createHash('sha256').update(value).digest('hex');
export const proofKeyChallenge = value => createHash('sha256').update(value).digest('base64url');
const secret = prefix => prefix + '_' + randomBytes(32).toString('hex');
const failure = (code, status = 400) => Object.assign(new Error(code), { code, status });
const callbacks = [
  'https://chatgpt.com/connector_platform_oauth_redirect',
  'https://claude.ai/api/mcp/auth_callback',
  'https://claude.com/api/mcp/auth_callback',
];
const plain = value => value && typeof value === 'object' && !Array.isArray(value);
const bounded = (value, max = 256) => typeof value === 'string' && value.length > 0 && value.length <= max;
const scopes = value => {
  const list = value === undefined ? [...AUTHENTICATION_SCOPES] : typeof value === 'string' ? value.split(' ').filter(Boolean) : [];
  if (!list.length || new Set(list).size !== list.length || list.some(item => !AUTHENTICATION_SCOPES.includes(item))) throw failure('invalid_scope');
  return list;
};
function publicOrigin(value) {
  let url;
  try { url = new URL(value); } catch { throw failure('invalid_authentication_configuration', 503); }
  if (url.protocol !== 'https:' || url.username || url.password || url.search || url.hash || url.pathname !== '/') throw failure('invalid_authentication_configuration', 503);
  return url.origin;
}
function callbackUrl(value) {
  let url;
  try { url = new URL(value); } catch { throw failure('invalid_redirect_uri'); }
  if (url.protocol !== 'https:' || url.username || url.password || url.hash) throw failure('invalid_redirect_uri');
  return url.href;
}
export function bearerToken(header) {
  const match = /^Bearer ([A-Za-z0-9._~-]{1,8192})$/.exec(header || '');
  if (!match) throw failure('unauthorized', 401);
  return match[1];
}
export function authenticationFailure(error) {
  // Database, transport and parsing errors may contain submitted secrets.
  const allowed = new Set(['invalid_client_metadata', 'invalid_redirect_uri', 'invalid_client', 'invalid_request',
    'invalid_scope', 'invalid_target', 'invalid_grant', 'unauthorized', 'insufficient_scope',
    'project_not_found', 'not_found', 'invalid_origin', 'terms_required', 'authentication_unavailable',
    'invalid_authentication_configuration', 'request_too_large', 'unsupported_media_type']);
  const code = allowed.has(error?.code) ? error.code : allowed.has(error?.message) ? error.message : 'authentication_unavailable';
  return { status: code === 'unauthorized' ? 401 : ['project_not_found', 'not_found'].includes(code) ? 404 :
    ['insufficient_scope', 'invalid_origin', 'terms_required'].includes(code) ? 403 :
    code === 'request_too_large' ? 413 : code === 'unsupported_media_type' ? 415 :
    ['authentication_unavailable', 'invalid_authentication_configuration'].includes(code) ? 503 : 400, error: code };
}

export function createAuthentication({ repository, issuer, homepage = issuer, resources, extraRedirects = [], termsVersion }) {
  if (!repository?.oauth || !repository?.identity || !repository?.context) throw failure('invalid_authentication_configuration', 503);
  issuer = publicOrigin(issuer); homepage = publicOrigin(homepage);
  if (!plain(resources) || Object.keys(resources).length !== 2 || !resources.story_atom || !resources.morpheus_wire) throw failure('invalid_authentication_configuration', 503);
  const resourceUrls = Object.values(resources).map(value => {
    let url;
    try { url = new URL(value); } catch { throw failure('invalid_authentication_configuration', 503); }
    if (url.protocol !== 'https:' || url.username || url.password || url.search || url.hash || url.pathname !== '/mcp') throw failure('invalid_authentication_configuration', 503);
    return url.href;
  });
  if (new Set(resourceUrls).size !== 2) throw failure('invalid_authentication_configuration', 503);
  const allowedRedirects = new Set([...callbacks, ...extraRedirects].map(callbackUrl));
  const resourceOf = value => {
    let url;
    try { url = new URL(value); } catch { throw failure('invalid_target'); }
    if (url.username || url.password || url.hash || !resourceUrls.includes(url.origin + url.pathname)) throw failure('invalid_target');
    // Preserve the existing hosts' optional ?client= hint without changing audience.
    return url.origin + url.pathname;
  };
  const redirectOf = value => {
    const url = callbackUrl(value);
    if (!allowedRedirects.has(url)) throw failure('invalid_redirect_uri');
    return url;
  };
  const rpc = async (action, input) => {
    try { return await repository.oauth(action, input); }
    catch (error) { const result = authenticationFailure(error); throw failure(result.error, result.status); }
  };
  const identity = async (token, terms) => {
    if (!bounded(token, 8192)) throw failure('unauthorized', 401);
    return repository.identity(token, terms);
  };
  const authServer = Object.freeze({
    issuer, authorization_response_iss_parameter_supported: true,
    authorization_endpoint: issuer + '/oauth/authorize', token_endpoint: issuer + '/oauth/token',
    registration_endpoint: issuer + '/oauth/register', revocation_endpoint: issuer + '/oauth/revoke',
    response_types_supported: ['code'], grant_types_supported: ['authorization_code', 'refresh_token'],
    token_endpoint_auth_methods_supported: ['none'], code_challenge_methods_supported: ['S256'],
    scopes_supported: [...AUTHENTICATION_SCOPES],
  });
  return {
    issuer, homepage, authServer,
    protectedResource(resource) {
      return { resource: resourceOf(resource), authorization_servers: [issuer], scopes_supported: [...AUTHENTICATION_SCOPES], bearer_methods_supported: ['header'] };
    },
    async register(input) {
      if (!plain(input) || !Array.isArray(input.redirect_uris) || input.redirect_uris.length < 1 || input.redirect_uris.length > 5 ||
        (input.client_name !== undefined && (typeof input.client_name !== 'string' || !input.client_name.trim() || input.client_name.trim().length > 120))) throw failure('invalid_client_metadata');
      const redirect_uris = input.redirect_uris.map(redirectOf), client_name = input.client_name?.trim() || 'MCP client';
      const client_id = secret('oauth_client');
      await rpc('register', { id: client_id, name: client_name, redirect_uris });
      return { client_id, client_name, redirect_uris, token_endpoint_auth_method: 'none', grant_types: ['authorization_code', 'refresh_token'], response_types: ['code'] };
    },
    async authorize(input) {
      if (!plain(input) || !bounded(input.client_id) || input.response_type !== 'code' ||
        input.code_challenge_method !== 'S256' || !/^[A-Za-z0-9_-]{43}$/.test(input.code_challenge || '') ||
        (input.state !== undefined && (typeof input.state !== 'string' || input.state.length > 512))) throw failure('invalid_request');
      if (input.resource !== undefined) resourceOf(input.resource);
      const redirect_uri = redirectOf(input.redirect_uri), requested = scopes(input.scope), request = secret('authorization_request');
      await rpc('authorize', { hash: authenticationHash(request), client_id: input.client_id, redirect_uri,
        resources: resourceUrls, state: input.state || '', challenge: input.code_challenge, scopes: requested });
      const url = new URL(homepage + '/');
      url.hash = '/connectors?' + new URLSearchParams({ request, service: issuer });
      return { redirect: url.href };
    },
    async request(request, sessionToken) {
      if (!/^authorization_request_[a-f0-9]{64}$/.test(request || '')) throw failure('invalid_request');
      let owner;
      if (sessionToken) { try { owner = await identity(sessionToken); } catch { owner = undefined; } }
      const details = await rpc('request', { hash: authenticationHash(request), ...(owner ? { owner } : {}) });
      const { redirect_uri, ...safe } = details;
      return { ...safe, redirect_host: new URL(redirect_uri).host, issuer, prior_approval: Boolean(details.prior_approval) };
    },
    async consent(input, sessionToken) {
      if (!plain(input) || Object.keys(input).some(key => !['request', 'decision'].includes(key)) ||
        !/^authorization_request_[a-f0-9]{64}$/.test(input.request || '') || !['allow', 'deny'].includes(input.decision)) throw failure('invalid_request');
      const owner = await identity(sessionToken, input.decision === 'allow' ? termsVersion : undefined);
      const code = secret('authorization_code');
      const result = await rpc('consent', { hash: authenticationHash(input.request), owner, decision: input.decision,
        code_hash: authenticationHash(code), connection_id: secret('oauth_connection') });
      const url = new URL(result.redirect_uri);
      url.searchParams.set(input.decision === 'allow' ? 'code' : 'error', input.decision === 'allow' ? code : 'access_denied');
      if (result.state) url.searchParams.set('state', result.state);
      url.searchParams.set('iss', issuer);
      return { redirect: url.href };
    },
    async exchange(input) {
      if (!plain(input) || !bounded(input.client_id) || !['authorization_code', 'refresh_token'].includes(input.grant_type)) throw failure('invalid_request');
      const resource = input.resource === undefined ? resourceUrls[0] : resourceOf(input.resource);
      if (input.grant_type === 'authorization_code' && (!/^authorization_code_[a-f0-9]{64}$/.test(input.code || '') ||
        !bounded(input.redirect_uri, 2048) || !/^[A-Za-z0-9._~-]{43,128}$/.test(input.code_verifier || ''))) throw failure('invalid_request');
      if (input.grant_type === 'refresh_token' && !/^refresh_token_[a-f0-9]{64}$/.test(input.refresh_token || '')) throw failure('invalid_request');
      if (input.scope !== undefined) scopes(input.scope);
      const access = secret('access_token'), refresh = secret('refresh_token');
      const result = await rpc(input.grant_type === 'authorization_code' ? 'code' : 'refresh', {
        hash: authenticationHash(input.grant_type === 'authorization_code' ? input.code : input.refresh_token),
        client_id: input.client_id, redirect_uri: input.redirect_uri, resource,
        ...(input.scope === undefined ? {} : { scope: input.scope }),
        challenge: input.code_verifier ? proofKeyChallenge(input.code_verifier) : undefined,
        access_hash: authenticationHash(access), refresh_hash: authenticationHash(refresh), family_id: secret('oauth_family'),
      });
      if (result.error) throw failure(result.error);
      return { access_token: access, refresh_token: refresh, token_type: 'Bearer', expires_in: result.expires_in, scope: result.scope };
    },
    async revoke(input) {
      if (!plain(input) || !bounded(input.token, 128) || !bounded(input.client_id) ||
        (input.token_type_hint !== undefined && !['access_token', 'refresh_token'].includes(input.token_type_hint))) throw failure('invalid_request');
      await rpc('revoke', { hash: authenticationHash(input.token), client_id: input.client_id });
      return {};
    },
    async connections(sessionToken) { return rpc('connections', { owner: await identity(sessionToken) }); },
    async disconnect(input, sessionToken) {
      if (!plain(input) || !/^oauth_connection_[a-f0-9]{64}$/.test(input.id || '')) throw failure('invalid_request');
      return rpc('disconnect', { owner: await identity(sessionToken), id: input.id });
    },
    async verifyAccess({ token, resource, scope, project_id }) {
      if (!/^access_token_[a-f0-9]{64}$/.test(token || '')) throw failure('unauthorized', 401);
      resource = resourceOf(resource);
      if (scope !== undefined && !AUTHENTICATION_SCOPES.includes(scope)) throw failure('invalid_scope');
      if (project_id !== undefined && !/^project_[a-z0-9]+(?:_[a-z0-9]+)*$/.test(project_id)) throw failure('project_not_found', 404);
      try { return await repository.context(authenticationHash(token), resource, scope, project_id); }
      catch (error) { const result = authenticationFailure(error); throw failure(result.error, result.status); }
    },
  };
}

// Native node:http adapter; the existing server remains unmodified until integration review.
export function createAuthenticationHandler(authority, { resource }) {
  const browserPaths = ['/oauth/requests/', '/oauth/consent', '/oauth/connections'];
  return async (request, response) => {
    const url = new URL(request.url, authority.issuer), path = url.pathname;
    const known = path.startsWith('/oauth/') || ['/authorize', '/register', '/token', '/revoke',
      '/.well-known/oauth-protected-resource', '/.well-known/oauth-protected-resource/mcp',
      '/.well-known/oauth-authorization-server', '/.well-known/oauth-authorization-server/mcp'].includes(path);
    if (!known) return false;
    const headers = { 'Content-Type': 'application/json', 'Cache-Control': 'no-store', Pragma: 'no-cache' };
    const send = (status, result) => { response.writeHead(status, headers); response.end(JSON.stringify(result)); return true; };
    try {
      if (browserPaths.some(prefix => path.startsWith(prefix))) {
        if (request.headers.origin !== authority.homepage) throw failure('invalid_origin', 403);
        Object.assign(headers, { 'Access-Control-Allow-Origin': authority.homepage, Vary: 'Origin',
          'Access-Control-Allow-Headers': 'Authorization, Content-Type', 'Access-Control-Allow-Methods': 'GET, POST, OPTIONS' });
        if (request.method === 'OPTIONS') return send(204, undefined);
      }
      if (request.method === 'GET' && path.startsWith('/.well-known/oauth-protected-resource')) return send(200, authority.protectedResource(resource));
      if (request.method === 'GET' && path.startsWith('/.well-known/oauth-authorization-server')) return send(200, authority.authServer);
      if (request.method === 'GET' && ['/authorize', '/oauth/authorize'].includes(path)) {
        const result = await authority.authorize(Object.fromEntries(url.searchParams));
        response.writeHead(302, { ...headers, Location: result.redirect }); response.end(); return true;
      }
      if (request.method === 'GET' && path.startsWith('/oauth/requests/')) return send(200, await authority.request(path.slice('/oauth/requests/'.length), request.headers.authorization ? bearerToken(request.headers.authorization) : undefined));
      if (request.method === 'GET' && path === '/oauth/connections') return send(200, await authority.connections(bearerToken(request.headers.authorization)));
      if (request.method !== 'POST') return send(405, { error: 'method_not_allowed' });
      const body = await readAuthenticationBody(request);
      if (['/register', '/oauth/register'].includes(path)) return send(201, await authority.register(body));
      if (['/token', '/oauth/token'].includes(path)) return send(200, await authority.exchange(body));
      if (['/revoke', '/oauth/revoke'].includes(path)) return send(200, await authority.revoke(body));
      if (path === '/oauth/consent') return send(200, await authority.consent(body, bearerToken(request.headers.authorization)));
      if (path === '/oauth/connections/revoke') return send(200, await authority.disconnect(body, bearerToken(request.headers.authorization)));
      return send(404, { error: 'not_found' });
    } catch (error) { const result = authenticationFailure(error); return send(result.status, { error: result.error }); }
  };
}

export async function readAuthenticationBody(request) {
  let length = 0, chunks = [];
  for await (const chunk of request) {
    length += chunk.length;
    if (length > 16384) throw failure('request_too_large', 413);
    chunks.push(chunk);
  }
  const text = Buffer.concat(chunks).toString('utf8'), type = (request.headers['content-type'] || '').split(';')[0];
  if (type === 'application/x-www-form-urlencoded') return Object.fromEntries(new URLSearchParams(text));
  if (type !== 'application/json') throw failure('unsupported_media_type', 415);
  try { const value = JSON.parse(text); if (plain(value)) return value; } catch {}
  throw failure('invalid_request');
}
