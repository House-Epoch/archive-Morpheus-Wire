// SAMO 01§3 and 08/09 overrides. Morpheus verifies with Story Atom on every call.
// No token minting, cached authorization, Supabase credential fallback, or owner inference.
import { createHash, timingSafeEqual } from 'node:crypto';
const HEADER = 'x-story-atom-service-token';
const failure = (code, status) => Object.assign(new Error(code), { code, status });
const canonical = (value, prefix) => typeof value === 'string' && new RegExp('^' + prefix + '_[a-z0-9]+(?:_[a-z0-9]+)*$').test(value);
const scopeNames = ['projects:read', 'projects:write', 'media:read', 'media:write'];
const digest = value => createHash('sha256').update(value).digest();

export function createStoryAtomAuthenticator({ internalUrl, serviceToken, resource, fetch: request = globalThis.fetch, allowLoopbackForTests = false }) {
  const internal = new URL(internalUrl), audience = new URL(resource);
  const privateHost = /^[a-z0-9-]+\.railway\.internal$/.test(internal.hostname);
  const loopback = allowLoopbackForTests && ['localhost', '127.0.0.1', '[::1]'].includes(internal.hostname);
  if ((!privateHost && !loopback) || !['http:', 'https:'].includes(internal.protocol) || internal.username || internal.password || internal.search || internal.hash || internal.pathname !== '/' ||
    audience.protocol !== 'https:' || audience.username || audience.password || audience.search || audience.hash || audience.pathname !== '/mcp' ||
    typeof serviceToken !== 'string' || serviceToken.length < 32) throw failure('invalid_authentication_configuration', 503);
  const call = async (path, input) => {
    let response, data;
    try {
      response = await request(new URL(path, internal), { method: 'POST', redirect: 'error',
        headers: { 'Content-Type': 'application/json', [HEADER]: serviceToken }, body: JSON.stringify(input),
        signal: AbortSignal.timeout(5000) });
      data = await response.json();
    } catch { throw failure('authentication_unavailable', 503); }
    if (!response.ok) {
      const code = [401, 403, 404].includes(response.status) ? response.status === 401 ? 'unauthorized' : response.status === 403 ? 'insufficient_scope' : 'project_not_found' : 'authentication_unavailable';
      throw failure(code, [401, 403, 404].includes(response.status) ? response.status : 503);
    }
    return data;
  };
  const api = {
    async authenticate(authorization, { scope, project_id } = {}) {
      const token = /^Bearer (access_token_[a-f0-9]{64})$/.exec(authorization || '')?.[1];
      if (!token) throw failure('unauthorized', 401);
      if (scope !== undefined && !scopeNames.includes(scope)) throw failure('insufficient_scope', 403);
      if (project_id !== undefined && !canonical(project_id, 'project')) throw failure('project_not_found', 404);
      const context = await call('/internal/authentication/verify', { token, resource: audience.href, ...(scope ? { scope } : {}), ...(project_id ? { project_id } : {}) });
      if (!canonical(context?.owner_user_id, 'user') || !Array.isArray(context.scopes) ||
        context.scopes.some(value => !scopeNames.includes(value)) || (scope && !context.scopes.includes(scope)) ||
        !Number.isFinite(Date.parse(context.expires_at)) || Date.parse(context.expires_at) <= Date.now() ||
        (project_id && context.project_id !== project_id)) throw failure('unauthorized', 401);
      // An explicit safe projection prevents secrets/extra fields crossing into tools.
      return Object.freeze({ owner_user_id: context.owner_user_id, client_id: context.client_id, client_name: context.client_name,
        scopes: [...context.scopes], expires_at: context.expires_at, ...(project_id ? { project_id } : {}) });
    },
    verifyServiceToken(headers) {
      const actual = headers instanceof Headers ? headers.get(HEADER) : headers?.[HEADER];
      if (typeof actual !== 'string' || actual.length > 8192 || !timingSafeEqual(digest(actual), digest(serviceToken))) throw failure('unauthorized', 401);
    },
    async authorizeServiceProject(headers, { owner_user_id, project_id }) {
      api.verifyServiceToken(headers);
      if (!canonical(owner_user_id, 'user') || !canonical(project_id, 'project')) throw failure('project_not_found', 404);
      // SERVICE_TOKEN authenticates the sender; SA still establishes product ownership.
      const result = await call('/internal/authentication/project', { owner_user_id, project_id });
      if (result?.owner_user_id !== owner_user_id || result?.project_id !== project_id) throw failure('project_not_found', 404);
      return Object.freeze({ owner_user_id, project_id });
    },
    protectedResource(issuer) {
      const authorization = new URL(issuer);
      if (authorization.protocol !== 'https:' || authorization.username || authorization.password || authorization.pathname !== '/' || authorization.search || authorization.hash) throw failure('invalid_authentication_configuration', 503);
      return { resource: audience.href, authorization_servers: [authorization.origin], scopes_supported: [...scopeNames], bearer_methods_supported: ['header'] };
    },
  };
  return Object.freeze(api);
}
