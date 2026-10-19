export const SCOPES = ['projects:read', 'projects:write', 'media:read', 'media:write'];
export function origin(value) {
  const url = new URL(value);
  if (url.protocol !== 'https:' || url.username || url.password || url.search || url.hash || url.pathname !== '/') throw Error('Invalid application origin');
  return url.origin;
}
export function callback(value, { loopback = false } = {}) {
  const url = new URL(value);
  const local = loopback && url.protocol === 'http:' && ['localhost', '127.0.0.1', '[::1]'].includes(url.hostname);
  if ((url.protocol !== 'https:' && !local) || url.username || url.password || url.hash) throw Error('Invalid callback');
  return url.href;
}
export function loadConfig(env, service = {}) {
  const publicOrigin = origin(env.PUBLIC_ORIGIN || service.defaultOrigin);
  return Object.freeze({
    ...service, publicOrigin, resource: publicOrigin + '/mcp',
    authorizationIssuer: origin(env.HOMEPAGE_ORIGIN),
    storyAtomInternalUrl: env.STORY_ATOM_INTERNAL_URL,
    test: env.NODE_ENV === 'test',
  });
}
