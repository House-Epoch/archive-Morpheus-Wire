// SAMO 08 section 3: port of Morpheus core/hosts.js and router.js detection.
// This remembers client capabilities only. It never binds a chat or project.
const UI_MIME = 'text/html;profile=mcp-app';
export const HOSTS = [
  { id: 'chatgpt', name: 'ChatGPT', tier: 1, orchestrate: 'autonomous_loop', match: /openai|chatgpt/i },
  { id: 'claude', name: 'Claude', tier: 1, orchestrate: 'autonomous_loop', match: /^(?!.*claude[ -]?code).*(claude|anthropic)/i },
  { id: 'gemini', name: 'Gemini', tier: 2, orchestrate: 'autonomous_loop', match: /gemini/i },
  { id: 'grokbot', name: 'Grokbot', tier: 3, orchestrate: 'server_batched', match: /grok[\s_-]?bot/i },
  { id: 'grok', name: 'Grok', tier: 2, orchestrate: 'server_batched', match: /grok|xai/i },
  { id: 'kimi', name: 'Kimi', tier: 2, orchestrate: 'server_batched', match: /kimi|moonshot/i },
  { id: 'cli', name: 'CLI agent', tier: 3, orchestrate: 'autonomous_loop', match: /claude[ -]?code|codex|opencode|aider|\bcli\b/i },
];
export const GENERIC = { id: 'generic', name: 'MCP client', tier: 2, orchestrate: 'autonomous_loop' };
export function clientMemory({ ttl = 30 * 60_000, max = 5000 } = {}) {
  const seen = new Map();
  return {
    remember(key, value) {
      if (!key || !value) return;
      if (seen.size >= max) seen.delete(seen.keys().next().value);
      seen.set(key, { ...value, until: Date.now() + ttl });
    },
    recall(key) {
      const hit = key && seen.get(key);
      if (!hit) return null;
      if (hit.until < Date.now()) { seen.delete(key); return null; }
      return hit;
    },
  };
}
export function negotiate({ clientInfo, capabilities, oauthClientName, userAgent, scopes = [], service }) {
  let host, signal;
  for (const [name, value] of [['initialize', clientInfo?.name], ['oauth_client', oauthClientName], ['user_agent', userAgent]]) {
    host = typeof value === 'string' && HOSTS.find(candidate => candidate.match.test(value));
    if (host) { signal = name; break; }
  }
  host ||= GENERIC;
  const uiCapable = host.tier === 1 || capabilities?.extensions?.['io.modelcontextprotocol/ui']?.mimeTypes?.includes(UI_MIME);
  const surface = service.ui && uiCapable ? 'inline_app' : host.tier === 3 ? 'compact_receipt' : 'chat_exposed';
  return Object.freeze({ host: host.id, host_name: host.name, tier: host.tier, surface, orchestrate: host.orchestrate,
    media_drive: surface === 'inline_app' && scopes.includes('media:write') ? 'stream_and_sync' : 'reference_only',
    reasoning: scopes.includes('projects:write') ? 'read_write' : 'read_only',
    ui_mime: surface === 'inline_app' ? UI_MIME : null, signals: signal ? [signal] : [] });
}
