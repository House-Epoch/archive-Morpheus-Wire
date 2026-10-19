// SAMO 08: two resource servers and one web-home authorization surface.
export function serviceConfig(value, name) {
  const url = new URL(value);
  if (url.protocol !== 'https:' || url.username || url.password || url.pathname !== '/' || url.search || url.hash) throw Error('Invalid ' + name);
  return { name, pluginOrigin: url.origin, mcpUrl: url.origin + '/mcp' };
}
export function connectorConfig(env) {
  return {
    story_atom: serviceConfig(env.STORY_ATOM_ORIGIN, 'Story Atom'),
    morpheus_wire: serviceConfig(env.MORPHEUS_CLOUD_ORIGIN, 'Morpheus Wire'),
  };
}
export function authorizationOrigin(env) {
  return serviceConfig(env.HOMEPAGE_ORIGIN, 'authorization origin').pluginOrigin;
}
