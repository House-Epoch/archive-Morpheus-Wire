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

// Setup pages we open in a new tab. Anything else stays copy-only.
const SETUP_HOSTS = new Set(['chatgpt.com', 'claude.ai', 'claude.com', 'geminicli.com']);
export function trustedSetup(value: string | null) {
  if (!value) return null;
  try {
    const u = new URL(value);
    return u.protocol === 'https:' && !u.username && !u.password && !u.port && SETUP_HOSTS.has(u.hostname) ? u.href : null;
  } catch { return null; }
}
