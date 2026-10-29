// LOCAL DEVELOPMENT ONLY: the dev internal link between a dev-mode Story Atom and a local Morpheus Wire.
//
// Production links the two services with the one shared SERVICE_TOKEN, and a SERVICE_TOKEN turns dev mode (SA_DEV_USER,
// token-less MCP calls) off. A local run needs both at once: the Studio's token-less calls AND the private handoffs
// (/internal/* both ways: required_media, graph_fields, link_media, verify_press, the APPROVE forward). So in dev mode a
// separate token, SA_DEV_INTERNAL_TOKEN (or SA_DEV_INTERNAL_TOKEN_FILE, a file holding it), stands in for SERVICE_TOKEN on
// the internal link only:
//   - inbound  /internal/* accept Authorization: Bearer <that token> (sa/internal.mjs, unchanged rules otherwise);
//   - outbound the Morpheus client (presses), the SDK media reads and the native media bridge send it to MW_INTERNAL_URL.
// SERVICE_TOKEN stays unset, so dev mode (identify, the SDK bridge, SA_DEV_STORE_FILE) is unchanged.
//
// Refused (DEV_INTERNAL_TOKEN_REFUSED) unless this is a dev-mode run on this machine: with SERVICE_TOKEN set, without a
// valid SA_DEV_USER, next to a Supabase database, under NODE_ENV=production or on Railway, or with an MW_INTERNAL_URL that
// is not a loopback http(s) origin (the token never leaves this machine). The token is never logged or returned.
import { readFileSync } from 'node:fs';
import { isUserId } from './ids.mjs';

const LOOPBACK = new Set(['localhost', '127.0.0.1', '[::1]']);
const RAILWAY = ['RAILWAY_ENVIRONMENT', 'RAILWAY_ENVIRONMENT_NAME', 'RAILWAY_PROJECT_ID', 'RAILWAY_SERVICE_ID'];
const refuse = why => { throw new Error('DEV_INTERNAL_TOKEN_REFUSED: ' + why); };

// A loopback origin (http or https, any port, no path, query or credentials).
export function loopbackOrigin(value) {
  let u;
  try { u = new URL(String(value)); } catch { return false; }
  return ['http:', 'https:'].includes(u.protocol) && LOOPBACK.has(u.hostname) && !u.username && !u.password && !u.search && !u.hash && u.pathname === '/';
}

/** env with SA_DEV_INTERNAL_TOKEN read from SA_DEV_INTERNAL_TOKEN_FILE when only the file is given (server start). */
export function withDevInternalToken(env, { readFile = readFileSync } = {}) {
  if (!env.SA_DEV_INTERNAL_TOKEN_FILE || env.SA_DEV_INTERNAL_TOKEN) return env;
  let token;
  try { token = String(readFile(env.SA_DEV_INTERNAL_TOKEN_FILE, 'utf8')).trim(); }
  catch { refuse('SA_DEV_INTERNAL_TOKEN_FILE cannot be read'); }
  return { ...env, SA_DEV_INTERNAL_TOKEN: token };
}

/** The dev internal link token, or null when none is set. Throws DEV_INTERNAL_TOKEN_REFUSED outside local dev mode. */
export function devInternalToken(env = {}) {
  const token = env.SA_DEV_INTERNAL_TOKEN;
  if (!token) return null;
  if (env.SERVICE_TOKEN) refuse('local development only, never with SERVICE_TOKEN set');
  if (!env.SA_DEV_USER || !isUserId(env.SA_DEV_USER)) refuse('dev mode only (SA_DEV_USER=user_<name>)');
  if (env.SUPABASE_URL || env.SUPABASE_SECRET_KEY) refuse('never next to a Supabase database');
  if (env.NODE_ENV === 'production' || RAILWAY.some(k => env[k])) refuse('never in a deployment');
  if (!/^\S{32,4096}$/.test(token)) refuse('the token must be at least 32 characters without spaces');
  if (env.MW_INTERNAL_URL && !loopbackOrigin(env.MW_INTERNAL_URL.replace(/\/+$/, '') + '/')) refuse('MW_INTERNAL_URL must be a loopback origin (http://127.0.0.1:<port>)');
  return token;
}

/** The token of the internal link: SERVICE_TOKEN in production, the dev internal token in a local dev-mode run, else null.
 *  A dev internal token next to a SERVICE_TOKEN is refused, never silently ignored. */
export function linkToken(env) {
  const dev = devInternalToken(env || {});
  return env?.SERVICE_TOKEN || dev || null;
}
