// PRESSES - the widget press contract (SA-3). This channel for APPROVE, frame regenerate and REBASE requires
// a person's widget press in THIS channel. Saved-wave conversation confirmation is separate (approval-confirmation.mjs).
//   1. A model-callable tool may only PREVIEW or RECORD. Its result carries a widget ticket in `_meta` only (HOST CONTRACT
//      §5: `_meta` is widget-only; the model never sees it). The ticket binds {user_id, project_id, workspace_id, action}.
//   2. The widget presses through story_atom_press, an app-only tool (hidden from the model's tool list) that needs the
//      person's token AND the ticket. On that press only, Story Atom mints a one-time press token:
//      press_<32 hex>, bound to {user_id, project_id, workspace_id, action, payload_hash}, single use, 10 minutes, in sa_presses.
//   3. Story Atom forwards to Morpheus Wire with press_id. Morpheus calls POST /internal/verify_press and proceeds only on
//      {valid:true}; that call marks the press used.
// payload_hash = sha256 hex of the canonical JSON (keys sorted at every depth, no spaces) of the exact body forwarded to
// Morpheus, without press_id. Morpheus recomputes it from the body it received.
import { createHash, createHmac, randomBytes, timingSafeEqual } from 'node:crypto';
import { isId, isUserId } from './ids.mjs';

export const PRESS_ACTIONS = Object.freeze(['approve', 'frame_regenerate', 'rebase']);
export const PRESS_TTL_MS = 10 * 60 * 1000;
export const TICKET_TTL_MS = 60 * 60 * 1000;
export const PRESS_ID_RE = /^press_[0-9a-f]{32}$/;
const HASH_RE = /^[0-9a-f]{64}$/;
const fail = code => { throw new Error(code); };

// canonical JSON: object keys sorted at every depth; arrays keep their order
export const canonical = v => Array.isArray(v) ? '[' + v.map(canonical).join(',') + ']'
  : v && typeof v === 'object' ? '{' + Object.keys(v).sort().filter(k => v[k] !== undefined).map(k => JSON.stringify(k) + ':' + canonical(v[k])).join(',') + '}'
  : JSON.stringify(v ?? null);
export const payloadHash = body => { const { press_id, ...rest } = body || {}; return createHash('sha256').update(canonical(rest)).digest('hex'); };

/**
 * Mint a one-time press token. Called ONLY from the widget press (story_atom_press). Returns the stored row.
 */
export async function mintPress(store, { user_id, project_id, workspace_id, action, payload_hash, id, now = Date.now() }) {
  if (!isUserId(user_id) || !isId(project_id) || !isId(workspace_id) || !PRESS_ACTIONS.includes(action) || !HASH_RE.test(String(payload_hash)) || (id!==undefined&&!PRESS_ID_RE.test(id))) fail('INVALID_PRESS');
  return store.insert('sa_presses', { id: id || 'press_' + randomBytes(16).toString('hex'), user_id, project_id, workspace_id, action, payload_hash,
    expires_at: new Date(now + PRESS_TTL_MS).toISOString(), used_at: null });
}

/**
 * POST /internal/verify_press. {valid:true} only when the press exists, is unused and unexpired, and every bound field
 * matches; then it is marked used (single use; the used_at match makes a race lose). Otherwise {valid:false, reason}.
 */
export async function verifyPress(store, { press_id, user_id, project_id, workspace_id, action, payload_hash }, now = Date.now()) {
  if (!PRESS_ID_RE.test(String(press_id || ''))) return { valid: false, reason: 'unknown' };
  const p = await store.get('sa_presses', { id: press_id });
  if (!p) return { valid: false, reason: 'unknown' };
  if (p.used_at) return { valid: false, reason: 'used' };
  if (Date.parse(p.expires_at) <= now) return { valid: false, reason: 'expired' };
  if (p.user_id !== user_id || p.project_id !== project_id || p.workspace_id !== workspace_id || p.action !== action || p.payload_hash !== payload_hash)
    return { valid: false, reason: 'mismatch' };
  const used = await store.update('sa_presses', { id: press_id }, { used_at: new Date(now).toISOString() }, { used_at: null });
  if (!used) return { valid: false, reason: 'used' };
  return { valid: true, press_id, action, project_id, workspace_id };
}

// --- widget tickets: proof that a press comes from a widget the person was shown (never from the model) ---------------
const processSecret = randomBytes(32);
export const ticketSecret = env => env?.SA_PRESS_SECRET ? Buffer.from(env.SA_PRESS_SECRET)
  : env?.SERVICE_TOKEN ? createHmac('sha256', env.SERVICE_TOKEN).update('story_atom_press_ticket').digest() : processSecret;
const b64 = s => Buffer.from(s).toString('base64url');
const mac = (secret, body) => createHmac('sha256', secret).update(body).digest('base64url');

export function issueTicket(secret, { user_id, project_id, workspace_id, action, frame_review }, now = Date.now()) {
  const body = b64(JSON.stringify({ u: user_id, p: project_id, w: workspace_id, a: action, e: now + TICKET_TTL_MS, ...(frame_review?{f:frame_review}:{}) }));
  return body + '.' + mac(secret || processSecret, body);
}

// → {user_id, project_id, workspace_id, action}; throws PRESS_NOT_FROM_WIDGET on anything forged, expired or someone else's
export function readTicket(secret, ticket, user_id, now = Date.now(), {allowExpired=false}={}) {
  const [body, sig] = String(ticket || '').split('.');
  const want = body ? mac(secret || processSecret, body) : '';
  if (!body || !sig || sig.length !== want.length || !timingSafeEqual(Buffer.from(sig), Buffer.from(want))) fail('PRESS_NOT_FROM_WIDGET');
  let t; try { t = JSON.parse(Buffer.from(body, 'base64url').toString('utf8')); } catch { fail('PRESS_NOT_FROM_WIDGET'); }
  if (t.u !== user_id || (!allowExpired && !(t.e > now)) || !PRESS_ACTIONS.includes(t.a)) fail('PRESS_NOT_FROM_WIDGET');
  return { user_id: t.u, project_id: t.p, workspace_id: t.w, action: t.a, expires_at:t.e, ...(t.f?{frame_review:t.f}:{}) };
}
