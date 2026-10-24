import { createHash, timingSafeEqual } from 'node:crypto';
import { SCOPES } from './config.js';
import { isUserId } from './ids.js';
import { traceHeaders } from './obs.js';

// Story Atom ⇄ Morpheus Wire handoffs (docs/samo 01 §3, 07, 12 DEPLOYMENT v0.2). Both directions authenticate with the one
// shared SERVICE_TOKEN (Railway env, never in code) plus the acting person's user id, over *.railway.internal.
//   SA → MW  required_media(workspace_id) → [{node, slot, kind}]          pulled: POST {SA}/internal/required_media
//   SA → MW  stale_set(workspace_id)      → [{node, media_id, reason}]    pulled: POST {SA}/internal/stale_set
//   MW → SA  link_media {node, media_id, role, workspace_id, time_point, rebase}
//   MW → SA  raise_flag {project_id, source:"system", kind, node, message}
//   MW → SA  frame_flag {time_point, value: regenerate|edit|keep}
//   SA → MW  rebase_choices {"rebase":[{node, choice}], base_version, press_id}  pushed: POST {MW}/internal/rebase_choices
// Story Atom also issues the one shared sign-in token; Morpheus verifies it there (POST {SA}/internal/verify_token).
//   MW → SA  verify_press {press_id, user_id, project_id, workspace_id, action, payload_hash} → {valid}   (press contract, press.js)
//
// Story Atom down (07): a running job finishes and its result is stored and held; nothing new starts; after one minute a
// flag is held for each affected project; when Story Atom returns the held links and flags are delivered in order.
export const USER_HEADER = 'x-user-id';
export const DOWN_FLAG_AFTER_MS = 60_000;
const TOKEN_CACHE_MS = 60_000;
const fail = (message, status, extra = {}) => Object.assign(Error(message), { status, ...extra });
const sha = s => createHash('sha256').update(String(s)).digest();
// Event logging is optional: callers without a logger get a silent one.
const QUIET = { info() {}, warn() {}, error: () => null };
// Bodies of these calls carry tokens or user text, so only their status is logged.
const QUIET_BODY = new Set(['/internal/verify_token', '/internal/verify_press', '/internal/verify_approval_confirmation']);
const excerpt = text => String(text ?? '').slice(0, 300);

// Constant-time check of a presented service token against the configured one.
export function serviceTokenMatches(presented, expected) {
  if (!presented || !expected) return false;
  return timingSafeEqual(sha(presented), sha(expected));
}

// Express middleware for SA → MW calls: Authorization: Bearer <SERVICE_TOKEN> and X-User-Id: <user id>.
export function serviceAuth(config, { user: needsUser = true, obs = QUIET } = {}) {
  return (req, res, next) => {
    if (!config.serviceToken) return res.status(404).json({ error: 'not_found' });
    const presented = /^Bearer (\S{1,4096})$/.exec(req.get('authorization') || '')?.[1];
    if (!serviceTokenMatches(presented, config.serviceToken)) {
      obs.warn('auth.refused', { why: presented ? 'bad_service_token' : 'no_service_token', path: req.path });
      return res.status(401).json({ error: 'unauthorized' });
    }
    if (!needsUser) return next();
    const user = req.get(USER_HEADER) || '';
    if (!isUserId(user)) {
      obs.warn('auth.refused', { why: 'invalid_user', path: req.path });
      return res.status(400).json({ error: 'invalid_request' });
    }
    res.locals.owner = user;
    next();
  };
}

export function storyAtom({ url, serviceToken, repo, fetchImpl = globalThis.fetch, now = Date.now, timeoutMs = 5000, log = () => {}, obs = QUIET } = {}) {
  const enabled = Boolean(url && serviceToken);
  let downSince = null;
  const flagged = new Set();
  const tokens = new Map();
  let flushing = null;

  const markUp = () => {
    if (downSince === null) return;
    downSince = null;
    flagged.clear();
    log({ event: 'story_atom_reconnected' });
    void flush().catch(() => {});
  };
  const markDown = () => { if (downSince === null) { downSince = now(); log({ event: 'story_atom_unreachable' }); } };

  async function call(path, body, user = null) {
    if (!enabled) throw fail('story_atom_not_configured', 503);
    let response;
    try {
      response = await fetchImpl(url + path, {
        method: 'POST', signal: AbortSignal.timeout(timeoutMs),
        headers: { 'content-type': 'application/json', authorization: 'Bearer ' + serviceToken, ...(user ? { [USER_HEADER]: user } : {}), ...traceHeaders() },
        body: JSON.stringify(body ?? {}),
      });
    } catch (error) { obs.warn('sa.call', { path, error: excerpt(error?.message || error) }); markDown(); throw fail('story_atom_unavailable', 503); }
    if (response.status >= 500) {
      obs.warn('sa.call', { path, status: response.status, ...(QUIET_BODY.has(path) ? {} : { body: excerpt(await response.text().catch(() => '')) }) });
      markDown(); throw fail('story_atom_unavailable', 503);
    }
    markUp();
    const text = await response.text().catch(() => '');
    let data = null;
    try { data = JSON.parse(text); } catch { data = null; }
    if (!response.ok) obs.warn('sa.call', { path, status: response.status, ...(QUIET_BODY.has(path) ? {} : { body: excerpt(text) }) });
    if (!response.ok) throw fail(typeof data?.error === 'string' && /^[a-z_]{1,64}$/.test(data.error) ? data.error : 'story_atom_rejected', response.status === 404 ? 404 : 409);
    return data ?? {};
  }

  // MW → SA: deliver now, or hold in the outbox while Story Atom is unreachable (kept in order, never dropped).
  async function sendOrHold(kind, path, user, payload) {
    // Held items go first: while any is waiting, a new one queues behind it so Story Atom sees them in order.
    const waiting = enabled && downSince === null ? (await repo.outbox('pending', { limit: 1 })).items.length > 0 : true;
    if (!waiting) {
      try { await call(path, payload, user); return { delivered: true, held: false }; }
      catch (error) { if (error.message !== 'story_atom_unavailable') throw error; }
    }
    await repo.outbox('hold', { owner_user_id: user, project_id: payload.project_id ?? null, kind, payload });
    return { delivered: false, held: true };
  }

  async function flush() {
    if (!enabled || downSince !== null) return { delivered: 0 };
    if (flushing) return flushing;
    flushing = (async () => {
      let delivered = 0, rejected = 0;
      const { items } = await repo.outbox('pending', { limit: 200 });
      for (const item of items) {
        try { await call(PATHS[item.kind], item.payload, item.owner_user_id); }
        catch (error) {
          await repo.outbox('failed', { outbox_id: item.outbox_id, error: error.message });
          // Unreachable again: the rest stay held, in order, for the next return. Rejected: kept with its error, the rest go on.
          if (error.message === 'story_atom_unavailable') break;
          rejected++;
          continue;
        }
        await repo.outbox('delivered', { outbox_id: item.outbox_id });
        if (item.kind === 'link_media' && item.payload.link_id) await repo.media(item.owner_user_id, 'synced', { project_id: item.payload.project_id, link_ids: [item.payload.link_id] }).catch(() => {});
        delivered++;
      }
      return { delivered, rejected };
    })().finally(() => { flushing = null; });
    return flushing;
  }

  return {
    enabled,
    isDown: () => enabled && downSince !== null,
    status: () => ({ state: !enabled ? 'not_configured' : downSince === null ? 'connected' : 'reconnecting', down_since: downSince === null ? null : new Date(downSince).toISOString(),
      down_for_ms: downSince === null ? 0 : now() - downSince }),
    async probe() {
      if (!enabled) return false;
      try {
        const r = await fetchImpl(url + '/internal/health', { headers: { authorization: 'Bearer ' + serviceToken, ...traceHeaders() }, signal: AbortSignal.timeout(timeoutMs) });
        // Only an authenticated ok answer is Story Atom being back; a 401/404 (wrong token, wrong service) keeps the outage.
        if (!r.ok) { obs.warn('sa.call', { path: '/internal/health', status: r.status }); markDown(); return false; }
        markUp();
        return true;
      } catch (error) { obs.warn('sa.call', { path: '/internal/health', error: excerpt(error?.message || error) }); markDown(); return false; }
    },
    // The one shared token: issued by Story Atom, verified there; cached for a minute so a blip does not sign anyone out.
    async verifyToken(token) {
      const key = sha(token).toString('hex');
      const hit = tokens.get(key);
      if (hit && hit.until > now()) return hit.identity;
      let data;
      try { data = await call('/internal/verify_token', { token }); }
      catch (error) { if (error.message === 'story_atom_unavailable' || error.message === 'story_atom_not_configured') throw error; obs.warn('auth.refused', { why: 'invalid_token', source: 'story_atom' }); throw fail('unauthorized', 401); }
      if (!data?.active || !isUserId(data.user_id)) { obs.warn('auth.refused', { why: 'invalid_token', source: 'story_atom' }); throw fail('unauthorized', 401); }
      const scopes = Array.isArray(data.scopes) ? data.scopes.filter(s => SCOPES.includes(s)) : [...SCOPES];
      const identity = { owner: data.user_id, client_id: 'story_atom', client_name: 'Story Atom', scopes };
      if (tokens.size > 5000) tokens.clear();
      tokens.set(key, { identity, until: now() + TOKEN_CACHE_MS });
      return identity;
    },
    // A widget press handed over by Story Atom: valid only on Story Atom's own {valid:true}; Story Atom marks it used.
    verifyApprovalConfirmation:(user,binding)=>call('/internal/verify_approval_confirmation',binding,user),
    verifyPress: (user, binding) => call('/internal/verify_press', binding, user),
    requiredMedia: (user, project_id, workspace_id) => call('/internal/required_media', { project_id, workspace_id }, user).then(d => list(d.items)),
    staleSet: (user, project_id, workspace_id) => call('/internal/stale_set', { project_id, workspace_id }, user).then(d => list(d.items)),
    linkMedia: (user, payload) => sendOrHold('link_media', PATHS.link_media, user, payload),
    raiseFlag: (user, payload) => sendOrHold('raise_flag', PATHS.raise_flag, user, { source: 'system', ...payload }),
    frameFlag: (user, payload) => sendOrHold('frame_flag', PATHS.frame_flag, user, payload),
    flush,
    // After a minute unreachable, one held flag per affected project for this outage (07).
    async noteOutage(user, project_id) {
      if (!enabled || downSince === null || now() - downSince < DOWN_FLAG_AFTER_MS) return false;
      const key = user + ':' + project_id;
      if (flagged.has(key)) return false;
      flagged.add(key);
      await repo.outbox('hold', { owner_user_id: user, project_id, kind: 'raise_flag', payload: { project_id, source: 'system', kind: 'story_atom_unreachable', node: null,
        message: 'Story Atom could not be reached for more than a minute. Morpheus Wire finished the work already running and held its results; nothing new started until it came back.' } });
      return true;
    },
  };
}
const PATHS = { link_media: '/internal/link_media', raise_flag: '/internal/raise_flag', frame_flag: '/internal/frame_flag' };
const list = v => (Array.isArray(v) ? v : []);

// No Story Atom configured (local development and the database tests): nothing is reachable, every handoff is held.
export const offlineStoryAtom = repo => storyAtom({ repo });
