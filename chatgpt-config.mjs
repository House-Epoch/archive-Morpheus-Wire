// Origins of the two cloud services, validated: HTTPS, no credentials, no path, query or fragment.
export function serviceConfig(value, name) {
  const u = new URL(value);
  if (u.protocol !== 'https:' || u.username || u.password || u.pathname !== '/' || u.search || u.hash) throw Error('Invalid ' + name);
  return { pluginOrigin: u.origin, mcpUrl: u.origin + '/mcp', installUrl: null };
}

// morpheus-cloud-sdk (ChatGPT and Claude inline app). CHATGPT_PLUGIN_ORIGIN is the older name of the same setting.
export function sdkConfig(env) {
  const value = env.MORPHEUS_SDK_ORIGIN || env.CHATGPT_PLUGIN_ORIGIN;
  return value ? serviceConfig(value, 'MORPHEUS_SDK_ORIGIN') : null;
}

// morpheus-cloud-mcp (general MCP service).
export function cloudConfig(env) {
  return env.MORPHEUS_CLOUD_ORIGIN ? serviceConfig(env.MORPHEUS_CLOUD_ORIGIN, 'MORPHEUS_CLOUD_ORIGIN') : null;
}
