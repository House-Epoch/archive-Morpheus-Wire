/** Matches an authorized connection's client name to an agent; mirrors the cloud services' src/core/hosts.js. */
const MATCH: [string, RegExp][] = [
  ['chatgpt', /openai|chatgpt/i],
  ['claude', /^(?!.*claude[ -]?code).*(claude|anthropic)/i],
  ['gemini', /gemini/i],
  ['grokbot', /grok[\s_-]?bot/i],
  ['grok', /grok|xai/i],
  ['kimi', /kimi|moonshot/i],
];
export const hostOf = (clientName: string) => MATCH.find(([, re]) => re.test(clientName))?.[0] ?? null;

export const MONOGRAM: Record<string, string> = { chatgpt: 'Ch', claude: 'Cl', gemini: 'Ge', grok: 'Gr', kimi: 'Ki', grokbot: 'Gb' };

export const SURFACE: Record<string, { label: string; note: string; color: string }> = {
  inline_app: { label: 'Inline app', note: 'The workspace opens inside the chat', color: '#c4a6ff' },
  chat_exposed: { label: 'Chat tables', note: 'Tables and diagrams in the reply', color: '#8df0ff' },
  compact_receipt: { label: 'Receipt', note: 'Short receipt and a link back here', color: '#ffa6d2' },
};

export const SCOPE_LABEL: Record<string, string> = {
  'projects:read': 'Read your projects, story graph and documents',
  'projects:write': 'Change your projects, story graph and documents',
  'media:read': 'View your media',
  'media:write': 'Upload media to your projects',
};

/**
 * Where Set up sends each agent (checked against each host's docs, 2026-10-15). Only Claude documents a link that
 * opens its add-connector form already filled in; the rest open their own connector page with the link copied.
 * ChatGPT's custom MCP form has no prefill link; once Morpheus Wire is published in its plugin directory,
 * chatgptListing (CHATGPT_PLUGIN_URL) sends people to that listing, where they only Install and Connect.
 */
export function setupFor(id: string, mcpUrl: string, chatgptListing: string | null = null): { url: string | null; prefilled: boolean; steps: string[] } {
  const signIn = 'Sign in to Morpheus Wire once and approve. Next time it reconnects without asking.';
  switch (id) {
    case 'claude':
      return {
        url: 'https://claude.ai/customize/connectors?modal=add-custom-connector&connectorName=' + encodeURIComponent('Morpheus Wire') + '&connectorUrl=' + encodeURIComponent(mcpUrl),
        prefilled: true,
        steps: ['Claude opens its custom connector form with Morpheus Wire already filled in.', 'Select Add, then Connect.', signIn],
      };
    case 'chatgpt':
      if (chatgptListing) return { url: chatgptListing, prefilled: true, steps: ['ChatGPT opens the Morpheus Wire plugin.', 'Select Install plugin, then Connect.', signIn] };
      return {
        url: 'https://chatgpt.com/plugins', prefilled: false,
        steps: ['ChatGPT opens Plugins. Select Add, then Add custom MCP server.', 'Name it Morpheus Wire and paste the link (already copied) under Connection. Authentication stays OAuth.',
          'Tick I understand and want to continue, then Create as a plugin.', signIn],
      };
    case 'gemini':
      return { url: 'https://gemini.google.com/apps', prefilled: false, steps: ['Gemini opens Connected apps. Choose Custom apps and add one.', 'Paste the link (already copied); Gemini signs in with OAuth.', 'In Gemini CLI instead: gemini mcp add --transport http -s user morpheus-wire <link>', signIn] };
    case 'grok':
      return { url: 'https://grok.com/connectors', prefilled: false, steps: ['Grok opens Connectors. Choose New connector, then Custom.', 'Paste the link (already copied).', signIn] };
    case 'kimi':
      return { url: 'https://www.kimi.com/en/help/plugins-and-skills/create', prefilled: false, steps: ['In Kimi, create a custom plugin and paste the link (already copied) as its MCP URL.', 'Kimi Code CLI: add it under mcpServers in ~/.kimi-code/mcp.json, then run /mcp-config login morpheus-wire.', signIn] };
    case 'grokbot':
      return { url: null, prefilled: false, steps: ['In the Grok Bot app, open Connect apps and add a custom MCP server.', 'Paste the link (already copied).', signIn] };
    default:
      return { url: null, prefilled: false, steps: ["Paste the link (already copied) into your agent's custom MCP option.", signIn] };
  }
}

// Setup pages we open in a new tab. Anything else stays copy-only.
const SETUP_HOSTS = new Set(['chatgpt.com', 'claude.ai', 'claude.com', 'geminicli.com', 'gemini.google.com', 'grok.com', 'www.kimi.com']);
export function trustedSetup(value: string | null) {
  if (!value) return null;
  try {
    const u = new URL(value);
    return u.protocol === 'https:' && !u.username && !u.password && !u.port && SETUP_HOSTS.has(u.hostname) ? u.href : null;
  } catch { return null; }
}
