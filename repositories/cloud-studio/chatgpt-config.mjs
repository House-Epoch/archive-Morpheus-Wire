// Origins of the two cloud services, validated: HTTPS, no credentials, no path, query or fragment.
export function serviceConfig(value, name) {
  const u = new URL(value);
  if (u.protocol !== 'https:' || u.username || u.password || u.pathname !== '/' || u.search || u.hash) throw Error('Invalid ' + name);
  return { pluginOrigin: u.origin, mcpUrl: u.origin + '/mcp', installUrl: null };
}

// The published Morpheus Wire listing in ChatGPT's plugin directory, e.g. https://chatgpt.com/plugins/plugin_asdk_app_…
export function chatgptListing(value) {
  if (!value) return null;
  const u = new URL(value);
  if (u.protocol !== 'https:' || u.host !== 'chatgpt.com' || !/^\/plugins\/plugin_[A-Za-z0-9_]{8,128}$/.test(u.pathname) || u.search || u.hash) throw Error('Invalid CHATGPT_PLUGIN_URL');
  return u.href;
}

// The Story Atom SDK (ChatGPT and Claude inline app). MORPHEUS_SDK_ORIGIN and CHATGPT_PLUGIN_ORIGIN are older names of the same setting.
// installUrl: ChatGPT's Set up opens this listing (Install, then Connect) instead of the custom MCP form.
export function sdkConfig(env) {
  const value = env.STORY_ATOM_SDK_ORIGIN || env.MORPHEUS_SDK_ORIGIN || env.CHATGPT_PLUGIN_ORIGIN;
  return value ? { ...serviceConfig(value, 'STORY_ATOM_SDK_ORIGIN'), installUrl: chatgptListing(env.CHATGPT_PLUGIN_URL) } : null;
}

// morpheus-cloud-mcp (general MCP service).
export function cloudConfig(env) {
  return env.MORPHEUS_CLOUD_ORIGIN ? serviceConfig(env.MORPHEUS_CLOUD_ORIGIN, 'MORPHEUS_CLOUD_ORIGIN') : null;
}

// Independent Story Atom connector. Homepage is the shared sign-in surface, not an MCP proxy.
export function storyAtomConfig(env) {
  return env.STORY_ATOM_ORIGIN ? serviceConfig(env.STORY_ATOM_ORIGIN, 'STORY_ATOM_ORIGIN') : null;
}
