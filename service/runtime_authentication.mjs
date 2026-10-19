// SAMO 08/09. Credential verification is remote; product ownership belongs to Story Atom.
import { createSupabaseRpc } from './storage.mjs';
import { createTimelineStorage } from './timeline_placement.mjs';
import { createAuthentication, createAuthenticationHandler, bearerToken, authenticationFailure } from './authentication.mjs';
import { createAuthenticationRepository } from './authentication_repository.mjs';
import { createPrivateServiceHandler, requireServiceToken } from './private_service.mjs';

const fail = (code, status = 503) => Object.assign(Error(code), { code, status });
const origin = value => {
  const url = new URL(value);
  if (url.protocol !== 'https:' || url.username || url.password || url.search || url.hash || url.pathname !== '/') throw fail('invalid_authentication_configuration');
  return url.origin;
};
export function createCredentialVerifier({ url, secret, fetch: request = globalThis.fetch }) {
  const base = origin(url);
  if (!secret) throw fail('invalid_authentication_configuration');
  const adminHeaders = { apikey: secret, ...(!secret.startsWith('sb_secret_') ? { Authorization: 'Bearer ' + secret } : {}) };
  return {
    async verifyCredential(token) {
      if (typeof token !== 'string' || token.length > 8192) return { error: { message: 'unauthorized' } };
      const response = await request(base + '/auth/v1/user', {
        headers: { apikey: secret, Authorization: 'Bearer ' + token }, redirect: 'error', signal: AbortSignal.timeout(10000),
      });
      if (response.status === 401 || response.status === 403) return { error: { message: 'unauthorized' } };
      if (!response.ok) throw fail('authentication_unavailable');
      return { data: { user: await response.json() } };
    },
    async verifyTerms({ auth_subject, terms_version }) {
      const target = new URL('/rest/v1/beta_terms_acceptances', base);
      target.search = new URLSearchParams({ select: 'id', user_id: 'eq.' + auth_subject, terms_version: 'eq.' + terms_version, limit: '1' });
      const response = await request(target, { headers: adminHeaders, redirect: 'error', signal: AbortSignal.timeout(10000) });
      if (!response.ok) throw fail('authentication_unavailable');
      const rows = await response.json();
      if (!Array.isArray(rows)) throw fail('authentication_unavailable');
      return rows.length > 0;
    },
  };
}
export function createRuntimeAuthentication({ env = process.env, storage, rpc, verifyCredential, verifyTerms, fetch } = {}) {
  const publicOrigin = origin(env.PUBLIC_ORIGIN), homepage = origin(env.HOMEPAGE_ORIGIN);
  rpc ??= createSupabaseRpc({ url: env.SUPABASE_URL, secret: env.SUPABASE_SECRET_KEY, ...(fetch ? { fetch } : {}) });
  storage ??= createTimelineStorage({ rpc });
  if (!verifyCredential) ({ verifyCredential, verifyTerms } = createCredentialVerifier({ url: env.SUPABASE_URL, secret: env.SUPABASE_SECRET_KEY, ...(fetch ? { fetch } : {}) }));
  const repository = createAuthenticationRepository({ rpc, storage, verifyCredential, verifyTerms });
  const resource = publicOrigin + '/mcp';
  const authority = createAuthentication({ repository, issuer: homepage, homepage,
    resources: { story_atom: resource, morpheus_wire: origin(env.MORPHEUS_CLOUD_ORIGIN) + '/mcp' },
    extraRedirects: JSON.parse(env.OAUTH_REDIRECT_URIS_JSON || '[]'), termsVersion: env.TERMS_VERSION || undefined,
  });
  const oauth = createAuthenticationHandler(authority, { resource });
  const privateService = createPrivateServiceHandler({ authority, repository, serviceToken: env.SERVICE_TOKEN });
  const privateHandler = async (request, response) => {
    try {
      requireServiceToken(request.headers, env.SERVICE_TOKEN);
      if (await privateService(request, response)) return;
      if (await oauth(request, response)) return;
      response.writeHead(404, { 'Content-Type': 'application/json' }); response.end('{"error":"not_found"}');
    } catch (error) {
      const result = authenticationFailure(error);
      response.writeHead(result.status, { 'Content-Type': 'application/json', 'Cache-Control': 'no-store' });
      response.end(JSON.stringify({ error: result.error }));
    }
  };
  return Object.freeze({ storage, rpc, repository, authority, publicOrigin, resource, homepage, privateHandler,
    authenticate: (authorization, options = {}) => authority.verifyAccess({ ...options, token: bearerToken(authorization), resource }),
  });
}
