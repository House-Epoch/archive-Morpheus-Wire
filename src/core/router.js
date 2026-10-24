import { getUiCapability, RESOURCE_MIME_TYPE } from '@modelcontextprotocol/ext-apps/server';
import { GENERIC, hostById, matchHost } from './hosts.js';

// Streamable HTTP runs stateless here, so initialize's clientInfo is remembered per caller for later requests.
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

const supportsUi = capabilities => Boolean(getUiCapability(capabilities)?.mimeTypes?.includes(RESOURCE_MIME_TYPE));

// Resolves the four permission buckets for one request.
// Signals in priority order: ?client= hint, initialize clientInfo, OAuth client name, User-Agent.
export function negotiate({ hint, clientInfo, capabilities, oauthClientName, userAgent, scopes, service }) {
  const signals = [];
  let host = null;
  for (const [signal, find] of [
    ['query', () => hostById(String(hint || '').toLowerCase())],
    ['initialize', () => matchHost(clientInfo?.name)],
    ['oauth_client', () => matchHost(oauthClientName)],
    ['user_agent', () => matchHost(userAgent)],
  ]) {
    host = find();
    if (host) { signals.push(signal); break; }
  }
  host ||= GENERIC;
  const uiCapable = host.tier === 1 || supportsUi(capabilities);
  const surface = service.ui && uiCapable ? 'inline_app' : host.tier === 3 ? 'compact_receipt' : 'chat_exposed';
  const granted = scopes || [];
  return {
    host: host.id,
    host_name: host.name,
    surface,
    orchestrate: host.orchestrate,
    media_drive: surface === 'inline_app' && granted.includes('media:write') ? 'stream_and_sync' : 'reference_only',
    reasoning: granted.includes('projects:write') ? 'read_write' : 'read_only',
    ui_mime: surface === 'inline_app' ? host.uiMime || RESOURCE_MIME_TYPE : null,
    // App-only tools this host may still call outside the inline app (see hosts.js allow).
    allow_tools: host.allow || [],
    signals,
  };
}
