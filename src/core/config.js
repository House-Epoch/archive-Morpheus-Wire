import { ROUTES_NOT_READY, CLIP_NEEDS_NATIVE_KEY, VIDEO_RESOLUTION } from './execution/routes.js';
import { OUTPUT_HOSTS } from './execution/provider-output.js';

export const SCOPES = ['projects:read', 'projects:write', 'media:read', 'media:write'];

export function origin(value) {
  const u = new URL(value);
  if (u.protocol !== 'https:' || u.username || u.password || u.search || u.hash || u.pathname !== '/') throw Error('Invalid application origin');
  return u.origin;
}

const LOOPBACK = new Set(['localhost', '127.0.0.1', '[::1]']);

// HTTPS callbacks always; plain-HTTP loopback callbacks (RFC 8252 native apps) only when allowed.
export function callback(value, { loopback = false } = {}) {
  const u = new URL(value);
  const local = loopback && u.protocol === 'http:' && LOOPBACK.has(u.hostname);
  if ((u.protocol !== 'https:' && !local) || u.username || u.password || u.hash) throw Error('Invalid callback');
  return u.href;
}

function jsonList(text, label) {
  const list = JSON.parse(text || '[]');
  if (!Array.isArray(list) || list.some(x => typeof x !== 'string')) throw Error('Invalid ' + label);
  return list;
}

// Extra provider output hosts, {"higgsfield": ["cdn.example.com", ".example.net"]}; added to the built-in list.
function outputHosts(text) {
  const extra = JSON.parse(text || '{}');
  if (!extra || typeof extra !== 'object' || Array.isArray(extra)) throw Error('Invalid provider output hosts');
  const out = { ...OUTPUT_HOSTS };
  for (const [provider, list] of Object.entries(extra)) {
    if (!(provider in OUTPUT_HOSTS) || !Array.isArray(list) || list.some(h => typeof h !== 'string' || !/^\.?[a-z0-9-]+(\.[a-z0-9-]+)+$/.test(h))) throw Error('Invalid provider output hosts');
    out[provider] = [...out[provider], ...list];
  }
  return out;
}

// CLIP_RESOLUTION: unset is 720p (VIDEO_RESOLUTION); 480p, 720p or 1080p otherwise. Anything else is a boot error.
export const CLIP_RESOLUTIONS = Object.freeze(['480p', '720p', '1080p']);
function clipResolutionOf(value) {
  if (value === undefined || value === '') return VIDEO_RESOLUTION;
  if (!CLIP_RESOLUTIONS.includes(value)) throw Error('Invalid CLIP_RESOLUTION');
  return value;
}
// Story Atom's private address (*.railway.internal speaks plain HTTP inside the project network).
function internalUrl(value) {
  if (!value) return null;
  const u = new URL(value);
  if (!['http:', 'https:'].includes(u.protocol) || u.username || u.password || u.search || u.hash) throw Error('Invalid SA_INTERNAL_URL');
  return u.origin + u.pathname.replace(/\/$/, '');
}
// The one shared service token (Railway variable SERVICE_TOKEN), never written in code.
function serviceToken(value) {
  if (!value) return null;
  if (!/^\S{32,4096}$/.test(value)) throw Error('SERVICE_TOKEN must be at least 32 characters without spaces');
  return value;
}

// service: { role: 'sdk' | 'mcp', name, version, defaultOrigin, ui, redirectPolicy: 'allowlist' | 'open' }
export function loadConfig(env, service) {
  const issuer = origin(env.PUBLIC_ORIGIN || env.PLUGIN_ORIGIN || service.defaultOrigin);
  const homepage = env.HOMEPAGE_ORIGIN ? origin(env.HOMEPAGE_ORIGIN) : null;
  const browserOrigins = new Set([...(homepage ? [homepage] : []), ...jsonList(env.HOMEPAGE_ALLOWED_ORIGINS_JSON, 'homepage origin allowlist').map(origin)]);
  const peers = {
    sdk: service.role === 'sdk' ? issuer : env.SDK_ORIGIN ? origin(env.SDK_ORIGIN) : null,
    mcp: service.role === 'mcp' ? issuer : env.MCP_ORIGIN ? origin(env.MCP_ORIGIN) : null,
  };
  return {
    ...service,
    executionEnabled: service.role === 'mcp' && env.PROVIDER_DISPATCH_ENABLED === 'true',
    storyAtomUrl: internalUrl(env.SA_INTERNAL_URL),
    serviceToken: serviceToken(env.SERVICE_TOKEN),
    queueRunner: service.role === 'mcp' && env.QUEUE_RUNNER_ENABLED === 'true',
    // Routes the agent cannot start yet (routes.js ROUTES_NOT_READY): that default (plus clip while HIGGSFIELD_API_KEY is unset), or the comma list ROUTES_NOT_READY names ('' = none).
    routesNotReady: env.ROUTES_NOT_READY === undefined ? (env.HIGGSFIELD_API_KEY ? ROUTES_NOT_READY : new Set([...ROUTES_NOT_READY, CLIP_NEEDS_NATIVE_KEY])) : new Set(env.ROUTES_NOT_READY.split(',').map(s => s.trim()).filter(Boolean)),
    outputHosts: outputHosts(env.PROVIDER_OUTPUT_HOSTS_JSON),
    // The clip resolution (routes.js setClipResolution, applied by app.js). 720p is the default. A resolution with no PRICE_TABLE entry is
    // never refused: its cost is reported as not known (no price blocking, owner decision 2026-11-09).
    clipResolution: clipResolutionOf(env.CLIP_RESOLUTION),
    // The automatic dialogue extension of a clip starts on its own only when AUTO_CLIP_EXTENSION is 'true'. Off by default: with price
    // approval gone, nothing may start a paid extension without this explicit opt-in.
    autoClipExtension: env.AUTO_CLIP_EXTENSION === 'true',
    issuer,
    resource: issuer + '/mcp',
    homepage,
    authorizationIssuer: env.OAUTH_ISSUER ? origin(env.OAUTH_ISSUER) : homepage,
    browserOrigins,
    peers,
    extraRedirects: jsonList(env.OAUTH_REDIRECT_URIS_JSON, 'redirect allowlist').map(x => callback(x, { loopback: true })),
    termsVersion: env.TERMS_VERSION,
    // ChatGPT plugin submission: OpenAI's domain-verification token, served as plain text. Printable, no spaces.
    openaiChallenge: /^[\x21-\x7e]{8,1024}$/.test(env.OPENAI_APPS_CHALLENGE || '') ? env.OPENAI_APPS_CHALLENGE : null,
    supabaseOrigin: env.SUPABASE_URL ? origin(env.SUPABASE_URL) : null,
    test: env.NODE_ENV === 'test',
  };
}
