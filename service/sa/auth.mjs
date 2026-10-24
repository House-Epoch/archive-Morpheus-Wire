// SHARED TOKEN - DEPLOYMENT v0.2 (DECIDED Oct 19): Story Atom owns users and issues the ONE shared token for both
// connectors. web-home is the OAuth 2.1 + PKCE + DCR surface (sign-in, consent, code exchange); when it exchanges a
// code it asks Story Atom to issue the token for that user. Morpheus Wire verifies every token with Story Atom
// (POST /internal/verify_token). Claude fallback when OAuth fails: a plain API key, created for the signed-in user
// and pasted into the connector; it verifies through the same call.
// Only a sha256 of each secret is stored (sa_tokens.token_hash); the secret is shown once, never logged.
import { createHash, randomBytes, timingSafeEqual } from 'node:crypto';
import { tokenId, isUserId } from './ids.mjs';

// the same scopes Morpheus Wire accepts (src/core/config.js SCOPES): one token serves both connectors
export const SCOPES = Object.freeze(['projects:read', 'projects:write', 'media:read', 'media:write']);
export const ACCESS_TTL_SECONDS = 3600;
export const REFRESH_TTL_SECONDS = 30 * 24 * 3600;
const PREFIX = { access: 'story_atom_token_', refresh: 'story_atom_refresh_', api_key: 'story_atom_key_' };

const hash = secret => createHash('sha256').update(String(secret)).digest('hex');
const secretOf = kind => PREFIX[kind] + randomBytes(32).toString('base64url');
const later = (seconds, now) => new Date(now + seconds * 1000).toISOString();
const fail = code => { throw new Error(code); };

function scopesOf(requested) {
  if (requested == null) return [...SCOPES];
  const list = Array.isArray(requested) ? requested : String(requested).split(/\s+/).filter(Boolean);
  if (!list.length || !list.every(s => SCOPES.includes(s))) fail('INVALID_SCOPE');
  return [...new Set(list)];
}

async function insertSecret(store, { kind, user_id, client_id, scopes, expires_at, name = null, parent_id = null }) {
  const secret = secretOf(kind);
  const row = await store.insert('sa_tokens', { id: tokenId(), kind, user_id, client_id, scopes, token_hash: hash(secret),
    name, parent_id, expires_at, revoked_at: null });
  return { secret, row };
}

async function needUser(store, user_id) {
  if (!isUserId(user_id) || !(await store.get('sa_users', { id: user_id }))) fail('NO_SUCH_USER');
}

/**
 * Issue the shared token for a signed-in user (called by web-home at the OAuth code exchange).
 * Returns an OAuth token response: {access_token, token_type, expires_in, refresh_token, scope, user_id}.
 */
export async function issueToken(store, { user_id, client_id = 'web_home', scopes, ttl_seconds = ACCESS_TTL_SECONDS, refresh = true }, now = Date.now()) {
  await needUser(store, user_id);
  const list = scopesOf(scopes);
  if (!Number.isInteger(ttl_seconds) || ttl_seconds < 60 || ttl_seconds > 24 * 3600) fail('INVALID_TTL');
  const access = await insertSecret(store, { kind: 'access', user_id, client_id, scopes: list, expires_at: later(ttl_seconds, now) });
  const out = { access_token: access.secret, token_type: 'Bearer', expires_in: ttl_seconds, scope: list.join(' '), user_id };
  if (refresh) {
    const r = await insertSecret(store, { kind: 'refresh', user_id, client_id, scopes: list, expires_at: later(REFRESH_TTL_SECONDS, now), parent_id: access.row.id });
    out.refresh_token = r.secret;
  }
  return out;
}

async function rowOf(store, secret, kind = null) {
  if (typeof secret !== 'string' || secret.length > 512) return null;
  const want = hash(secret);
  const [row] = await store.list('sa_tokens', { token_hash: want }, { limit: 1 });
  if (!row || (kind && row.kind !== kind)) return null;
  // constant-time compare of the stored hash (the lookup itself is by hash, never by the secret)
  return timingSafeEqual(Buffer.from(row.token_hash, 'hex'), Buffer.from(want, 'hex')) ? row : null;
}
const live = (row, now) => row && !row.revoked_at && (!row.expires_at || Date.parse(row.expires_at) > now);

// refresh rotates: the old refresh token is revoked, a new pair is issued with the same (or fewer) scopes
export async function refreshToken(store, { refresh_token, scopes }, now = Date.now()) {
  const row = await rowOf(store, refresh_token, 'refresh');
  if (!live(row, now)) fail('INVALID_GRANT');
  const list = scopes == null ? row.scopes : scopesOf(scopes);
  if (!list.every(s => row.scopes.includes(s))) fail('INVALID_SCOPE');
  const revoked = await store.update('sa_tokens', { id: row.id }, { revoked_at: new Date(now).toISOString() }, { revoked_at: null });
  if (!revoked) fail('INVALID_GRANT');   // a concurrent refresh used it first
  return issueToken(store, { user_id: row.user_id, client_id: row.client_id, scopes: list }, now);
}

// Claude fallback: a long-lived API key for the user, shown once
export async function createApiKey(store, { user_id, name = 'Claude connector', scopes }) {
  await needUser(store, user_id);
  const { secret, row } = await insertSecret(store, { kind: 'api_key', user_id, client_id: 'api_key', scopes: scopesOf(scopes), expires_at: null, name: String(name).slice(0, 80) });
  return { api_key: secret, id: row.id, name: row.name, scopes: row.scopes };
}

export const listApiKeys = async (store, user_id) => (await store.list('sa_tokens', { user_id, kind: 'api_key', revoked_at: null }, { order: 'created_at.asc' }))
  .map(r => ({ id: r.id, name: r.name, scopes: r.scopes, created_at: r.created_at }));

// revoke by secret, or (owner only) by row id
export async function revokeToken(store, { token, id, user_id }, now = Date.now()) {
  const row = token ? await rowOf(store, token) : id ? await store.get('sa_tokens', { id }) : null;
  if (!row || (id && row.user_id !== user_id)) return { revoked: false };
  await store.update('sa_tokens', { id: row.id }, { revoked_at: new Date(now).toISOString() }, { revoked_at: null });
  // Revoking an OAuth refresh token also revokes the access token it rotated from.
  if (row.kind === 'refresh' && row.parent_id) await store.update('sa_tokens', { id: row.parent_id }, { revoked_at: new Date(now).toISOString() }, { revoked_at: null });
  // revoking an access token also ends its refresh token
  for (const child of await store.list('sa_tokens', { parent_id: row.id, revoked_at: null }))
    await store.update('sa_tokens', { id: child.id }, { revoked_at: new Date(now).toISOString() });
  return { revoked: true };
}

/**
 * Verify a presented bearer secret (an access token or an API key; refresh tokens never authorize a call).
 * Returns {active: true, user_id, scopes, client_id, token_kind, exp} or {active: false}. Shape matches what
 * Morpheus Wire reads from POST /internal/verify_token.
 */
export async function verifyToken(store, token, now = Date.now()) {
  const row = await rowOf(store, token);
  if (!row || row.kind === 'refresh' || !live(row, now)) return { active: false };
  if (!(await store.get('sa_users', { id: row.user_id }))) return { active: false };
  return { active: true, user_id: row.user_id, scopes: row.scopes, client_id: row.client_id, token_kind: row.kind,
    exp: row.expires_at ? Math.floor(Date.parse(row.expires_at) / 1000) : null };
}

// Why a presented secret does not authorize a call (log field only; verifyToken's answer is unchanged).
export async function inactiveReason(store, token, now = Date.now()) {
  const row = await rowOf(store, token);
  if (!row) return 'unknown';
  if (row.kind === 'refresh') return 'refresh_token';
  if (row.revoked_at) return 'revoked';
  if (!live(row, now)) return 'expired';
  if (!(await store.get('sa_users', { id: row.user_id }))) return 'user_gone';
  return 'unknown';
}

// bearer secret from an Authorization header (Bearer only; nothing else is a credential)
export const bearerOf = header => /^Bearer ([A-Za-z0-9_\-.~+/]{16,512}=*)$/.exec(String(header || ''))?.[1] ?? null;
