// INTERNAL HANDOFF API - private, over *.railway.internal. Every call: Authorization: Bearer <SERVICE_TOKEN>; calls made
// for a person also carry X-User-Id: user_<name> (Story Atom user ids are authoritative for both services).
// Matches Morpheus Wire src/core/story-atom.js exactly:
//   GET  /internal/health                                                     (service token only)
//   POST /internal/verify_token   {token} → {active, user_id, scopes, ...}   (service token only)
//   POST /internal/required_media {project_id, workspace_id} → {items:[{node, slot, kind, ...}]}
//   POST /internal/stale_set      {project_id, workspace_id} → {items:[{node, media_id, reason}]}
//   POST /internal/graph_fields   {project_id, workspace_id?, node?} → {style_line, media_style, style_ref, story_confirmed, contents?, location?, identity?}
//                                  (the inputs a route needs: STYLE LINE, style reference and story_confirmed (bool, the person confirmed the story
//                                  after the pre-graph; make-references is gated on it); a location's slice; a cast identity's fields)
//   POST /internal/link_media     {project_id, link_id, node, media_id, role, workspace_id, time_point, rebase, slot?}
//   POST /internal/raise_flag     {project_id, source:"system", kind, node, message} → {ok, flag_id}
//   POST /internal/frame_flag     {project_id, workspace_id, time_point, value}
//   POST /internal/verify_press    {press_id, user_id, project_id, workspace_id, action, payload_hash} → {valid:true} | {valid:false, reason}
//                                  (shared press contract: a valid answer marks the press used; X-User-Id must equal user_id)
// web-home (gateway + OAuth surface) issues the shared token through Story Atom:
//   POST /internal/users          {name, email?, auth_subject?, auth_user_id?} → user (service token only)
//   POST /internal/issue_token    {user_id, client_id?, scopes?, ttl_seconds?} → OAuth token response
//   POST /internal/refresh_token  {refresh_token, scopes?}   ·   POST /internal/revoke_token {token}
//   POST /internal/api_keys       {name?, scopes?} (X-User-Id) → {api_key} shown once   ·   /internal/api_keys/list · /revoke {id}
// Errors: {error: <lowercase code>} with 400 (bad request), 401 (bad service token), 404 (not found / not yours), 409.
import { createHash, timingSafeEqual } from 'node:crypto';
import { isId, isUserId } from './ids.mjs';
import { ownedProject, findOrCreateUser } from './projects.mjs';
import { verifyToken, issueToken, refreshToken, revokeToken, createApiKey, listApiKeys } from './auth.mjs';
import { requiredMedia, workspaceNodes, linkMedia, frameFlag } from './media.mjs';
import { graphFields, boardInputs } from './media-inputs.mjs';
import { readStoryMap } from './reads.mjs';
import { mediaIntake } from './media-intake.mjs';
import { markChangedMedia, staleSet } from './stale.mjs';
import { raiseFlag, FLAG_KINDS } from './flags.mjs';
import {verifyApprovalConfirmation} from './approval-confirmation.mjs';
import { verifyPress } from './presses.mjs';

export const USER_HEADER = 'x-user-id';
const sha = s => createHash('sha256').update(String(s)).digest();
export const serviceTokenMatches = (presented, expected) => Boolean(presented && expected) && timingSafeEqual(sha(presented), sha(expected));

class HttpError extends Error { constructor(status, code) { super(code); this.status = status; } }
const bad = code => new HttpError(400, code);
const STATUS = { NO_SUCH_PROJECT: 404, NO_SUCH_WORKSPACE: 404, NO_SUCH_NODE: 404, NO_SUCH_TIME_POINT: 404, NO_SUCH_USER: 404, NO_SUCH_RUN: 404,
  INVALID_GRANT: 400, CONFLICT: 409, AMBIGUOUS_AUTH_USER_MAPPING: 409, AMBIGUOUS_AUTH_SUBJECT_MAPPING: 409, AMBIGUOUS_USER_EMAIL_MAPPING: 409 };
export const statusOf = e => e instanceof HttpError ? e.status : STATUS[e?.message] ?? (/^[A-Z][A-Z0-9_]*$/.test(e?.message || '') && e.message !== 'STORE_ERROR' && e.message !== 'INTERNAL_ERROR' ? 400 : 500);
// A refusal says why: the code, plus the plain-language problems the graph code attached (never on a 5xx).
export const errorBody = e => statusOf(e) >= 500 ? { error: 'unavailable' }
  : { error: String(e.message).toLowerCase(), ...(Array.isArray(e.problems) && e.problems.length ? { problems: e.problems.filter(x => typeof x === 'string').slice(0, 5).map(x => x.slice(0, 240)) } : {}) };

const str = v => (typeof v === 'string' ? v : null);
const need = (cond, code) => { if (!cond) throw bad(code); };

// MW sends any snake_case kind; the FLAG FORM kind is an enum, so an unknown kind is kept as `other` + its name first
export function flagFromMorpheus(body) {
  const kind = str(body.kind);
  need(kind && isId(kind) && kind.length <= 60, 'invalid_kind');
  need(typeof body.message === 'string' && body.message.trim() && body.message.length <= 2000, 'invalid_message');
  need(body.node == null || (isId(body.node) && body.node.length <= 160), 'invalid_node');
  need(body.source == null || body.source === 'system' || body.source === 'user', 'invalid_source');
  const known = FLAG_KINDS.includes(kind);
  return { project_id: body.project_id, source: body.source || 'system', kind: known ? kind : 'other', node: body.node ?? null,
    message: known ? body.message.trim() : `[${kind}] ${body.message.trim()}` };
}

/**
 * Handle one internal request. ctx: {store, serviceToken}. Returns {status, body}.
 */
export async function handleInternal(ctx, { method, path, headers, body }) {
  const { store } = ctx;
  if (!ctx.serviceToken) return { status: 404, body: { error: 'not_found' } };
  const presented = /^Bearer (\S{1,4096})$/.exec(headers.authorization || '')?.[1];
  if (!serviceTokenMatches(presented, ctx.serviceToken)) return { status: 401, body: { error: 'unauthorized' } };
  try {
    if (method === 'GET' && path === '/internal/health') return { status: 200, body: { status: 'ok', service: 'story_atom', store: store.kind } };
    if (method !== 'POST') return { status: 404, body: { error: 'not_found' } };
    const b = body && typeof body === 'object' && !Array.isArray(body) ? body : null;
    if (!b) throw bad('invalid_request');

    // service-to-service calls with no person
    if (path === '/internal/verify_token') return { status: 200, body: await verifyToken(store, str(b.token) || '') };
    if (path === '/internal/users') {
      need(str(b.name) || str(b.email), 'name_or_email_required');
      const u = await findOrCreateUser(store, { name: str(b.name), email: str(b.email), auth_subject: str(b.auth_subject), auth_user_id: str(b.auth_user_id) });
      return { status: 200, body: { user_id: u.id, name: u.display_name, email: u.email } };
    }
    if (path === '/internal/issue_token') return { status: 200, body: await issueToken(store, { user_id: str(b.user_id), client_id: isId(b.client_id) ? b.client_id : 'web_home',
      scopes: b.scopes, ...(b.ttl_seconds !== undefined ? { ttl_seconds: b.ttl_seconds } : {}), refresh: b.refresh !== false }) };
    if (path === '/internal/refresh_token') return { status: 200, body: await refreshToken(store, { refresh_token: str(b.refresh_token), scopes: b.scopes }) };
    if (path === '/internal/revoke_token') return { status: 200, body: await revokeToken(store, { token: str(b.token) }) };

    // calls made for a person: X-User-Id, and the project must be theirs
    const user = headers[USER_HEADER] || '';
    if (!isUserId(user)) throw bad('invalid_request');
    if (!(await store.get('sa_users', { id: user }))) return { status: 404, body: { error: 'not_found' } };
    if (path === '/internal/api_keys') return { status: 200, body: await createApiKey(store, { user_id: user, ...(str(b.name) ? { name: b.name } : {}), scopes: b.scopes }) };
    if (path === '/internal/api_keys/list') return { status: 200, body: { items: await listApiKeys(store, user) } };
    if (path === '/internal/api_keys/revoke') return { status: 200, body: await revokeToken(store, { id: str(b.id), user_id: user }) };

    if (path === '/internal/verify_press') {
      if (b.user_id !== user) return { status: 200, body: { valid: false, reason: 'mismatch' } };
      return { status: 200, body: await verifyPress(store, { press_id: str(b.press_id), user_id: user, project_id: str(b.project_id), workspace_id: str(b.workspace_id),
        action: str(b.action), payload_hash: str(b.payload_hash) }) };
    }

    const project = await ownedProject(store, user, b.project_id);
    const project_id = project.id;
    b.project_id = project_id;
    if(path==='/internal/verify_approval_confirmation')return {status:200,body:await verifyApprovalConfirmation(store,user,b)};
    if (path === '/internal/workspace_nodes') { need(isId(b.workspace_id), 'invalid_workspace_id'); return { status: 200, body: await workspaceNodes(store, project_id, b.workspace_id) }; }
    if (path === '/internal/story_map') return { status: 200, body: await readStoryMap(store, project_id, { include_details: true }) };
    if (path === '/internal/required_media') { need(isId(b.workspace_id), 'invalid_workspace_id'); return { status: 200, body: { items: await requiredMedia(store, project_id, b.workspace_id) } }; }
    // the inputs for a route: {media_style, style_ref (media id), style_line} + contents / location slice, or identity fields for a cast node
    if (path === '/internal/graph_fields') {
      need(b.workspace_id == null || isId(b.workspace_id), 'invalid_workspace_id');
      need(b.node == null || isId(b.node), 'invalid_node');
      return { status: 200, body: await graphFields(store, { project_id, workspace_id: b.workspace_id ?? null, node: b.node ?? null }) };
    }
    // one storyboard's inputs: the board holding time_point, its time points (verbatim source first), location, cast and props
    if (path === '/internal/board_inputs') {
      need(isId(b.workspace_id), 'invalid_workspace_id'); need(isId(b.time_point), 'invalid_time_point');
      return { status: 200, body: await boardInputs(store, { project_id, workspace_id: b.workspace_id, time_point: b.time_point }) };
    }
    if (path === '/internal/stale_set') { need(isId(b.workspace_id), 'invalid_workspace_id'); return { status: 200, body: { items: await staleSet(store, project_id, b.workspace_id) } }; }
    if (path === '/internal/media_changed') {
      const list = v => (Array.isArray(v) ? v.filter(isId) : []);
      need(b.node === undefined || isId(b.node), 'invalid_node');
      return { status: 200, body: await markChangedMedia(store, { project_id, node: b.node, slots: list(b.slots), time_points: list(b.time_points), reason: str(b.reason) || 'media changed' }) };
    }
    if (path === '/internal/link_media') {
      need(isId(b.node), 'invalid_node');
      return { status: 200, body: await linkMedia(store, { project_id, link_id: b.link_id ?? null, node: b.node, media_id: b.media_id, role: b.role,
        workspace_id: b.workspace_id ?? null, time_point: b.time_point ?? null, rebase: b.rebase ?? false, slot: b.slot ?? null }) };
    }
    // B5 media intake: the form MW sends with submitted media (tag, storage split, assignment); see media-intake.mjs
    if (path === '/internal/media_intake') return { status: 200, body: await mediaIntake(store, { ...b, project_id }) };
    // graph notes for morpheus-media: the same answers as the MCP tools (skills/sa-graphnote), run as X-User-Id
    if (path === '/internal/graph_note_write' || path === '/internal/graph_note_inbox') {
      const { callTool } = await import('./tools.mjs');   // lazily: tools.mjs imports the engine
      return { status: 200, body: await callTool({ store, deps: ctx.deps }, user, path === '/internal/graph_note_write' ? 'story_atom_graph_note_write' : 'story_atom_graph_note_inbox', b) };
    }
    if (path === '/internal/raise_flag') { const f = await raiseFlag(store, flagFromMorpheus(b)); return { status: 200, body: { ok: true, flag_id: f.id } }; }
    if (path === '/internal/frame_flag') return { status: 200, body: await frameFlag(store, { project_id, workspace_id: b.workspace_id, time_point: b.time_point, value: b.value }) };
    return { status: 404, body: { error: 'not_found' } };
  } catch (e) {
    return { status: statusOf(e), body: errorBody(e) };
  }
}
