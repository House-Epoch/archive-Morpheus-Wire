import { createHash, timingSafeEqual } from 'node:crypto';
import { SCOPES } from './config.js';
import { isUserId } from './ids.js';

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

// Constant-time check of a presented service token against the configured one.
export function serviceTokenMatches(presented, expected) {
  if (!presented || !expected) return false;
  return timingSafeEqual(sha(presented), sha(expected));
}

// Express middleware for SA → MW calls: Authorization: Bearer <SERVICE_TOKEN> and X-User-Id: <user id>.
export function serviceAuth(config, { user: needsUser = true } = {}) {
  return (req, res, next) => {
    if (!config.serviceToken) return res.status(404).json({ error: 'not_found' });
    const presented = /^Bearer (\S{1,4096})$/.exec(req.get('authorization') || '')?.[1];
    if (!serviceTokenMatches(presented, config.serviceToken)) return res.status(401).json({ error: 'unauthorized' });
    if (!needsUser) return next();
    const user = req.get(USER_HEADER) || '';
    if (!isUserId(user)) return res.status(400).json({ error: 'invalid_request' });
    res.locals.owner = user;
    next();
  };
}

export function storyAtom({ url, serviceToken, repo, fetchImpl = globalThis.fetch, now = Date.now, timeoutMs = 5000, log = () => {} } = {}) {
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

  async function call(path, body, user = null, callTimeoutMs = timeoutMs) {
    if (!enabled) throw fail('story_atom_not_configured', 503);
    const startedAt = now();
    const signal = AbortSignal.timeout(callTimeoutMs);
    const action = path.startsWith('/internal/') ? path.slice('/internal/'.length) : 'internal_call';
    let response;
    try {
      response = await fetchImpl(url + path, {
        method: 'POST', signal,
        headers: { 'content-type': 'application/json', authorization: 'Bearer ' + serviceToken, ...(user ? { [USER_HEADER]: user } : {}) },
        body: JSON.stringify(body ?? {}),
      });
    } catch {
      log({ event: 'story_atom_call_failed', action, status: null, elapsed_ms: Math.max(0, now() - startedAt),
        error_class: signal.aborted ? 'timeout' : 'network_error' });
      markDown(); throw fail('story_atom_unavailable', 503);
    }
    if (response.status >= 500) {
      log({ event: 'story_atom_call_failed', action, status: response.status, elapsed_ms: Math.max(0, now() - startedAt),
        error_class: 'upstream_5xx' });
      markDown(); throw fail('story_atom_unavailable', 503);
    }
    markUp();
    const data = await response.json().catch(() => null);
    if (!response.ok) {
      // Story Atom's own refusal (a lowercase code, optional plain-language problems) is passed on to the person's agent, never reduced to a generic failure.
      const coded = typeof data?.error === 'string' && /^[a-z_]{1,64}$/.test(data.error);
      const problems = Array.isArray(data?.problems) ? data.problems.filter(x => typeof x === 'string').slice(0, 5).map(x => x.slice(0, 240)) : [];
      throw fail(coded ? data.error : 'story_atom_rejected', response.status === 404 ? 404 : 409, { public: coded, ...(problems.length ? { problems } : {}) });
    }
    return data ?? {};
  }

  // A link goes to Story Atom's media intake (story-atom PR #43, form v1): the link fields plus assign {node} and the tagged copy's
  // id, so Story Atom keeps the clean original and its tagged copy on ONE link record (EJ Q4). A Story Atom without the intake
  // answers 404 (not deployed yet): the same link then goes to /internal/link_media as before, without the intake-only fields,
  // so no link is lost. Every other handoff goes to its own path.
  const INTAKE_ONLY = ['assign', 'tagged_media_id', 'tags', 'request_id'];
  async function deliver(kind, path, payload, user) {
    if (kind !== 'link_media' || !payload.assign) return call(path, payload, user);
    try { return await call(PATHS.media_intake, payload, user); }
    catch (error) {
      if (error.status !== 404) throw error;
      log({ event: 'media_intake_not_deployed', fallback: 'link_media' });
      return call(PATHS.link_media, Object.fromEntries(Object.entries(payload).filter(([k]) => !INTAKE_ONLY.includes(k))), user);
    }
  }

  // MW → SA: deliver now, or hold in the outbox while Story Atom is unreachable (kept in order, never dropped).
  async function sendOrHold(kind, path, user, payload) {
    // Held items go first: while any is waiting, a new one queues behind it so Story Atom sees them in order.
    const waiting = enabled && downSince === null ? (await repo.outbox('pending', { limit: 1 })).items.length > 0 : true;
    if (!waiting) {
      try { const response = await deliver(kind, path, payload, user); return { delivered: true, held: false, ...(kind === 'link_media' ? { response } : {}) }; }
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
        try { await deliver(item.kind, PATHS[item.kind], item.payload, item.owner_user_id); }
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
        const r = await fetchImpl(url + '/internal/health', { headers: { authorization: 'Bearer ' + serviceToken }, signal: AbortSignal.timeout(timeoutMs) });
        // Only an authenticated ok answer is Story Atom being back; a 401/404 (wrong token, wrong service) keeps the outage.
        if (!r.ok) { markDown(); return false; }
        markUp();
        return true;
      } catch { markDown(); return false; }
    },
    // The one shared token: issued by Story Atom, verified there; cached for a minute so a blip does not sign anyone out.
    async verifyToken(token) {
      const key = sha(token).toString('hex');
      const hit = tokens.get(key);
      if (hit && hit.until > now()) return hit.identity;
      let data;
      try { data = await call('/internal/verify_token', { token }); }
      catch (error) { if (error.message === 'story_atom_unavailable' || error.message === 'story_atom_not_configured') throw error; throw fail('unauthorized', 401); }
      if (!data?.active || !isUserId(data.user_id)) throw fail('unauthorized', 401);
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
    // MW → SA: the graph fields a preset route cannot take from the caller (STYLE LINE, location CONTENTS). Story Atom
    // does not expose this endpoint yet (proposed in s5-wire.md); until it does the call fails and the route is refused.
    graphFields: (user, body) => call('/internal/graph_fields', body, user),
    // One storyboard's inputs: the board holding a time point, its cells (verbatim source first), location, cast and props.
    boardInputs: (user, body) => call('/internal/board_inputs', body, user),
    // The workspaces of a project (graceful chat intake, intake.js): [{ workspace_id, name }]. Requested from Story Atom
    // (HANDOFF on the Graceful chat intake card); until it answers, a call without workspace_id is refused plainly.
    // Graph notes (sa-graphnote schema v1, tools/graph-notes.js): the calling agent's chosen path, forwarded as it was given.
    // Requested from Story Atom as internal endpoints with the bodies of story_atom_graph_note_write / _inbox (HANDOFF on the
    // Graph notes from media card).
    graphNoteWrite: (user, body) => call('/internal/graph_note_write', body, user),
    graphNoteInbox: (user, body) => call('/internal/graph_note_inbox', body, user),
    projectWorkspaces: (user, project_id) => call('/internal/project_workspaces', { project_id }, user).then(d => list(d.workspaces)),
    mediaChanged: (user, payload) => call('/internal/media_changed', payload, user),
    workspaceNodes: (user, project_id, workspace_id) => call('/internal/workspace_nodes', { project_id, workspace_id }, user),
    storyMap: (user, project_id) => call('/internal/story_map', { project_id }, user, Math.max(timeoutMs, 30_000)),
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
const PATHS = { link_media: '/internal/link_media', media_intake: '/internal/media_intake', raise_flag: '/internal/raise_flag', frame_flag: '/internal/frame_flag' };
const list = v => (Array.isArray(v) ? v : []);

// No Story Atom configured (local development and the database tests): nothing is reachable, every handoff is held.
export const offlineStoryAtom = repo => storyAtom({ repo });
