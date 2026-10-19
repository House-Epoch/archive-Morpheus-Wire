// SAMO 01§3, 08/09 overrides. Mount only on the private service listener.
// Every call authenticates SERVICE_TOKEN, then checks Story Atom ownership.
import { createHash, timingSafeEqual } from 'node:crypto';
import { authenticationFailure, readAuthenticationBody } from './authentication.mjs';

export const SERVICE_TOKEN_HEADER = 'x-story-atom-service-token';
const failure = (code, status) => Object.assign(new Error(code), { code, status });
const digest = value => createHash('sha256').update(value).digest();
export function requireServiceToken(headers, expected) {
  if (typeof expected !== 'string' || expected.length < 32) throw failure('authentication_unavailable', 503);
  const actual = headers instanceof Headers ? headers.get(SERVICE_TOKEN_HEADER) : headers?.[SERVICE_TOKEN_HEADER];
  if (typeof actual !== 'string' || actual.length > 8192 || !timingSafeEqual(digest(actual), digest(expected))) throw failure('unauthorized', 401);
}
export function createPrivateServiceHandler({ authority, repository, serviceToken }) {
  if (typeof serviceToken !== 'string' || serviceToken.length < 32) throw failure('authentication_unavailable', 503);
  return async (request, response) => {
    const path = new URL(request.url, 'http://private.invalid').pathname;
    if (!path.startsWith('/internal/authentication/')) return false;
    const send = (status, value) => {
      response.writeHead(status, { 'Content-Type': 'application/json', 'Cache-Control': 'no-store', Pragma: 'no-cache' });
      response.end(JSON.stringify(value)); return true;
    };
    try {
      requireServiceToken(request.headers, serviceToken);
      if (request.method !== 'POST') return send(405, { error: 'method_not_allowed' });
      const body = await readAuthenticationBody(request);
      if (path === '/internal/authentication/verify') {
        if (Object.keys(body).some(key => !['token', 'resource', 'scope', 'project_id'].includes(key))) return send(400, { error: 'invalid_request' });
        // Owner comes exclusively from the stored token's Story Atom grant.
        const context = await authority.verifyAccess(body);
        return send(200, context);
      }
      if (path === '/internal/authentication/project') {
        if (Object.keys(body).some(key => !['owner_user_id', 'project_id'].includes(key))) return send(400, { error: 'invalid_request' });
        return send(200, await repository.assertProjectOwner(body));
      }
      return send(404, { error: 'not_found' });
    } catch (error) {
      const result = authenticationFailure(error);
      return send(result.status, { error: result.error });
    }
  };
}
