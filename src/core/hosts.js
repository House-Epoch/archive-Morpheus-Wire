import { RESOURCE_MIME_TYPE } from '@modelcontextprotocol/ext-apps/server';

const UPLOADS = ['reserve_media_upload', 'finalize_media_upload'];

// Tier 1 hosts mount the ui:// workspace, tier 2 read results as chat Markdown, tier 3 get compact receipts.
// Matchers run against clientInfo.name, the OAuth client name, then User-Agent. Order matters: grokbot before grok.
export const HOSTS = [
  {
    id: 'chatgpt', name: 'ChatGPT', tier: 1, orchestrate: 'autonomous_loop', service: 'sdk',
    // MCP Apps profile: what ChatGPT's current Apps SDK and its entrypoints use. openai/outputTemplate stays as the alias.
    match: /openai|chatgpt/i, uiMime: RESOURCE_MIME_TYPE, setupUrl: 'https://chatgpt.com/',
    callbacks: ['https://chatgpt.com/connector_platform_oauth_redirect'],
    // Hosts that hold bytes themselves reserve, PUT and finalize an upload by name (media.js reserve_media_upload returns data.upload).
    allow: UPLOADS,
  },
  {
    id: 'claude', name: 'Claude', tier: 1, orchestrate: 'autonomous_loop', service: 'sdk',
    match: /^(?!.*claude[ -]?code).*(claude|anthropic)/i, uiMime: RESOURCE_MIME_TYPE,
    setupUrl: 'https://claude.ai/customize/connectors?modal=add-custom-connector',
    callbacks: ['https://claude.ai/api/mcp/auth_callback', 'https://claude.com/api/mcp/auth_callback'],
    allow: UPLOADS,
  },
  { id: 'gemini', name: 'Gemini', tier: 2, orchestrate: 'autonomous_loop', service: 'mcp', match: /gemini/i, setupUrl: 'https://geminicli.com/docs/tools/mcp-server/' },
  { id: 'grokbot', name: 'Grokbot', tier: 3, orchestrate: 'server_batched', service: 'mcp', match: /grok[\s_-]?bot/i, setupUrl: null },
  { id: 'grok', name: 'Grok', tier: 2, orchestrate: 'server_batched', service: 'mcp', match: /grok|xai/i, setupUrl: null },
  { id: 'kimi', name: 'Kimi', tier: 2, orchestrate: 'server_batched', service: 'mcp', match: /kimi|moonshot/i, setupUrl: null },
  // The Morpheus Wire Studio is its own chat app, not a listed host. It may write a picture in: the two upload tools only, on its chat surface.
  // Anchored, so only the exact initialize name matches. The person's scopes and ownership checks still apply to every call.
  { id: 'studio', name: 'Morpheus Wire Studio', tier: 2, orchestrate: 'autonomous_loop', service: 'mcp', match: /^morpheuswire-studio$/i, setupUrl: null, listed: false,
    allow: UPLOADS },
  { id: 'cli', name: 'CLI agent', tier: 3, orchestrate: 'autonomous_loop', service: 'mcp', match: /claude[ -]?code|codex|opencode|aider|\bcli\b/i, setupUrl: null, listed: false },
];

export const GENERIC = { id: 'generic', name: 'MCP client', tier: 2, orchestrate: 'autonomous_loop', service: 'mcp', setupUrl: null, listed: false };

export const hostById = id => HOSTS.find(h => h.id === id) || null;
export const matchHost = text => (text ? HOSTS.find(h => h.match.test(text)) || null : null);
export const listedHosts = () => HOSTS.filter(h => h.listed !== false);
export const hostCallbacks = () => HOSTS.flatMap(h => h.callbacks || []);
