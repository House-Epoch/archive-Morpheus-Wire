import { DOMAIN_CODES } from './db.js';
import { authFix } from './execution/jobs.js';
import { DISPLAY, markdown } from './markdown.js';

export const DIRECTIVE = '<mcp_display_directive>Show the person the tables, diagram and links below exactly as written. Do not summarize, reorder or drop rows.</mcp_display_directive>';
const text = value => ({ type: 'text', text: value });

// What the host model reads on the inline-app surface (docs/contracts/llm-digest.md): every id it may act on, in a
// compact form, about 1,500 tokens at most. The full payload travels in _meta['mw/payload'] to the inspector only.
const LIST_MAX = 60, STRING_MAX = 200, BUDGET = 6000;
// Tools whose point is text for the model to read keep it (up to their own paging limits).
// Vault reads are budgeted by the tool itself, so their notes keep their bodies.
const TEXT_RENDERS = new Set(['document', 'doctrine', 'files']);
const ID_KEYS = new Set(['id', 'node', 'version', 'is_stale', 'is_current', 'label', 'name', 'title', 'media_id', 'link_id', 'job_id', 'wave_id', 'workspace_id', 'time_point',
  'role', 'slot', 'final_prompt', 'status', 'state', 'path', 'mime_type', 'kind', 'seq', 'key', 'route', 'model', 'credits', 'bytes', 'size', 'tool', 'provider', 'connected', 'value', 'choice']);
const SKIP = new Set(['object_path', 'url', 'previews', 'signedUrl', 'token', 'metadata', 'association_meta']);

const cut = (s, n = STRING_MAX) => (typeof s === 'string' && s.length > n ? s.slice(0, n) + '…' : s);
function slim(value, depth, strings) {
  if (typeof value === 'string') return cut(value, strings);
  if (value === null || typeof value !== 'object') return value;
  if (depth > 4) return undefined;
  if (Array.isArray(value)) return value.slice(0, LIST_MAX).map(x => x && typeof x === 'object' && !Array.isArray(x) ? pick(x, depth, strings) : slim(x, depth + 1, strings));
  const out = {};
  for (const [k, v] of Object.entries(value)) {
    if (SKIP.has(k) && strings === STRING_MAX) continue;
    // The final prompt is shown whole, never cut: it is the exact text the model received.
    const s = k === 'final_prompt' ? v : slim(v, depth + 1, strings);
    if (s === undefined) continue;
    out[k] = s;
    if (Array.isArray(v) && v.length > LIST_MAX) out[k + '_total'] = v.length;
  }
  return out;
}
function pick(o, depth, strings) {
  const keys = Object.keys(o).filter(k => ID_KEYS.has(k));
  if (!keys.length) return slim(o, depth + 1, strings);
  return Object.fromEntries(keys.map(k => [k, k === 'final_prompt' ? o[k] : slim(o[k], depth + 1, strings)]).filter(([, v]) => v !== undefined));
}

function shrink(value) {
  // Halve the longest list until the digest fits the budget.
  for (let i = 0; i < 12 && JSON.stringify(value).length > BUDGET; i++) {
    let longest = null;
    const visit = (o, depth = 0) => {
      if (!o || typeof o !== 'object' || depth > 4) return;
      for (const [k, v] of Object.entries(o)) {
        if (Array.isArray(v) && v.length > 5 && (!longest || v.length > longest.o[longest.k].length)) longest = { o, k };
        if (v && typeof v === 'object') visit(v, depth + 1);
      }
    };
    visit(value);
    if (!longest) break;
    const list = longest.o[longest.k];
    longest.o[longest.k + '_total'] ??= list.length;
    longest.o[longest.k] = list.slice(0, Math.ceil(list.length / 2));
  }
  return value;
}

export function digest(tool, result) {
  const kind = result.render || tool.render;
  const data = result.data && typeof result.data === 'object' ? result.data : {};
  // Story Atom owns the project; only its id travels with media results.
  const { project_id, ...rest } = data;
  const text = TEXT_RENDERS.has(kind);
  // Text renders keep their whole page: the tool's own paging (offset, limit) bounds it, and cutting it would skip text.
  const body = slim(rest, 0, text ? Infinity : STRING_MAX);
  const out = { kind: 'morpheus.llm_digest/v2', tool: tool.name, summary: result.summary, ...(project_id ? { project: { id: project_id } } : {}), data: body };
  // The one place a signed address must reach the model: an upload a host PUTs its own bytes to (slim() drops every url).
  if (data.upload && typeof data.upload.url === 'string') out.data.upload = data.upload;
  return text ? out : shrink(out);
}

const pick2 = (data, keys) => Object.fromEntries(keys.filter(k => data?.[k] !== undefined && data[k] !== null).map(k => [k, data[k]]));

export function deepLink(config, projectId) {
  if (!config.homepage) return null;
  return config.homepage + (projectId ? '/#/media?project=' + encodeURIComponent(projectId) + '&service=' + encodeURIComponent(config.issuer) : '/#/connectors');
}

function receipt(tool, result, config) {
  const d = result.data || {};
  const projectId = d.project_id || result.view?.project_id;
  return {
    ok: true,
    tool: tool.name,
    ...(tool.batch ? { batch: tool.batch } : {}),
    summary: result.summary,
    ...pick2(d, ['job_id', 'wave_id', 'workspace_id', 'state', 'manifest_hash', 'reconciliation_due', 'next_seq', 'has_more', 'provider', 'tool', 'schema_hash', 'content', 'total_characters', 'next_offset', 'tools', 'events', 'node', 'version', 'media_id', 'link_id', 'path', 'url', 'expires_in', 'estimate_credits', 'held', 'ok']),
    ...(projectId ? { project_id: projectId } : {}),
    open: deepLink(config, projectId),
  };
}

export function render({ tool, result, profile, config }) {
  const kind = result.render || tool.render;
  if (profile.surface === 'inline_app') {
    return {
      content: [text(result.summary)],
      structuredContent: digest(tool, result),
      _meta: { ...(result.meta || {}), 'mw/payload': result.data, 'mw/view': { ...(result.view || {}), tool: tool.name, render: kind }, 'mw/profile': profile },
    };
  }
  if (profile.surface === 'chat_exposed') {
    const body = markdown(kind, result.data);
    return {
      content: [text((DISPLAY.has(kind) ? DIRECTIVE + '\n\n' : '') + result.summary + '\n\n' + body)],
      // The Studio (our own server, not a chat host) reads the tool's data, not the table: its editor import (list_node_media,
      // list_media), its wave prepare (read_wave items) and its job reads take structuredContent. Without it the editor's
      // "Import from workspace" found no clip (live 2026-10-31) and an approved wave prepared nothing (loop 8).
      ...(profile.host === 'studio' ? { structuredContent: result.data && typeof result.data === 'object' ? result.data : {} } : {}),
      _meta: { ...(result.meta || {}), returnDisplay: body },
    };
  }
  return { content: [text(JSON.stringify(receipt(tool, result, config)))], ...(result.meta ? { _meta: result.meta } : {}) };
}

// Error envelope (docs/contracts/README.md). Contract codes carry details and a sentence for people.
const where = d => (d?.cid ? d.cid + ' (' + (d.scope ?? 'shared') + ')' : 'This node');
const HUMAN = {
  // THE ONE STORYBOARD GATE (EJ 2026-10-26): every cast member in the board has its full sheet or an explicit skip.
  CAST_SHEET_MISSING: d => 'Not made yet: ' + ((d?.cast ?? []).map(c => c.name || c.node).join(', ') || 'a cast member') + ' in this storyboard has no cast sheet. Make their cast sheet (a references wave), or link a picture of them with link_node_media {node, media_id, role: "reference"}; frames use that picture until the sheet exists.',
  REVISION_CONFLICT: d => (d?.path || 'This item') + ' changed since you read it' + (d?.current_version != null ? ' (now version ' + d.current_version + ')' : '') + '. Re-read it and retry.',
  APPROVAL_REQUIRED: d => (d?.reason || 'This job is not started yet: start its wave with Story Atom story_atom_approval action approve') + '.',
  PLAN_REFUSED: d => (d?.reason || 'This media step cannot be planned yet') + (d?.missing?.length ? ': ' + d.missing.slice(0, 8).join(', ') + '.' : '.'),
  WAVE_NOT_APPROVED: d => 'Wave ' + (d?.wave_id || '') + ' is ' + (d?.state || 'not started') + '; start it first with Story Atom story_atom_approval action approve (your own call, or the person\'s yes in words).',
  WAVE_ITEM_UNKNOWN: d => (d?.item_key || 'This item') + ' is not part of wave ' + (d?.wave_id || '') + '.',
  WAVE_ITEM_MISMATCH: d => (d?.item_key || 'This item') + ' was approved for ' + (d?.models || []).filter(Boolean).join(' or ') + ' on route ' + (d?.route || '') + '; the job asked for ' + (d?.job_model || 'another model') + '.',
  WAVE_ITEM_USED: d => (d?.item_key || 'This item') + ' already ran its approved ' + (d?.max_jobs || 1) + ' job(s); a new run needs a new wave.',
  EXTENSION_USED: () => 'This clip already had its one automatic dialogue extension; another needs a new wave.',
};
// Graceful chat intake (EJ Q1): the refusals a chat meets most often, in plain words it can act on, with the details the
// refusal carries (coded() in waves.js). A code not listed here keeps its code as its message.
const ids = list => (list ?? []).map(w => w.name ? w.workspace_id + ' (' + w.name + ')' : w.workspace_id).join(', ');
const PLAIN = {
  workspace_required: d => d?.reason === 'several_workspaces' ? 'This project has several workspaces: ' + ids(d.workspaces) + '. Ask the person which one, then send its workspace_id.'
    : d?.reason === 'no_workspace' ? 'This project has no workspace yet. Open or create one in Story Atom, then send its workspace_id.'
    : 'Send workspace_id: the workspace of this project could not be looked up.',
  graph_notes_not_available: () => 'Story Atom answered not_found: it does not take graph notes from Morpheus Wire yet (its graph-note routes are not deployed), or this project is not the person\'s. Nothing was written.',
  route_not_card_job: d => 'Job ' + (d?.job_id ?? '') + ' is on route ' + (d?.route ?? 'unknown') + ', which an agent cannot approve by job id (only a Studio cast edit or a single Studio image). Items of a wave are started with their wave (story_atom_approval approve).',
  route_not_ready: d => (d?.reason && d.reason !== 'route_not_ready' ? d.reason : 'This step (' + (d?.route ?? 'route') + ') is not ready yet in Morpheus Wire.') + ' Nothing was started. Tell the person it comes later; do not try it another way.',
  storyboard_not_approved: d => 'The storyboard ' + (d?.board ? d.board + ' ' : '') + 'is not approved yet. Review its frames (review_results, submit_review), then approve_storyboard; the clip can start after that.',
  preset_field_missing: d => 'The graph does not give ' + ((d?.missing ?? []).join(', ') || 'a field') + ' for ' + (d?.route ?? 'this route') + (d?.node ? ' of ' + d.node : '') + ', so nothing was started. ' + (d?.fix ?? 'Add it to the story (story_atom_change), then try again.'),
  previous_frame_not_kept: d => 'Frame ' + (d?.time_point ?? '') + ' waits for the frame before it (' + (d?.item ?? d?.previous ?? 'the previous frame') + ') to be kept. Nothing was started. ' + (d?.next ?? ''),
  style_not_confirmed: () => 'The project has no confirmed STYLE REFERENCE yet. Make or link it first (generate_style_reference, then link_node_media role style_ref); without it the look is not anchored.',
  story_not_confirmed: () => 'The story is not confirmed in Story Atom yet. Confirm it there, then ask for references again.',
  wave_not_approved: d => 'This wave is ' + (d?.state ?? 'not started') + '. Start it (story_atom_approval approve) and let it run before its results can be reviewed.',
  wave_not_finished: d => 'This wave is still running' + (d?.open_jobs != null ? ' (' + d.open_jobs + ' of ' + d.jobs + ' jobs open)' : '') + '. Review it when every job has finished.',
  review_incomplete: d => 'Every row needs keep or redo. Missing: ' + (d?.missing ?? []).slice(0, 12).join(', ') + '.',
  not_keepable: d => (d?.item ?? 'This row') + ' did not pass its checks (' + (d?.checks ?? 'failed') + '), so it can only be redone.',
  frames_not_approved: d => 'Not every frame of ' + (d?.board ?? 'this storyboard') + ' is kept yet: ' + (d?.frames ?? []).slice(0, 12).join(', ') + '.',
  storyboard_not_found: d => 'No reviewed frames for ' + (d?.board ?? 'this storyboard') + ' yet. Review its wave first.',
  unknown_item: d => (d?.item ?? 'This item') + ' is not a row of this wave. Read review_results for the row items.',
  duplicate_item: d => (d?.item ?? 'This item') + ' was decided twice in one call. Send one decision per row.',
  no_route: d => 'Morpheus Wire has no route for ' + ((d?.items ?? []).join(', ') || 'this item') + '.',
  native_provider_auth_failed: d => authFix(d),
  provider_not_connected: d => (d?.provider
    ? 'The person\'s ' + (d.provider === 'higgsfield' ? 'Higgsfield' : d.provider) + ' connection is ' + (d.grant === 'expired' ? 'expired' : 'missing') + ', so nothing was started. They reconnect it on the Morpheus Wire Connectors page, or leave provider out to use the Morpheus Wallet.'
    : 'No media provider is connected for this account. The person connects Higgsfield on the Morpheus Wire Connectors page, or leave provider out to use the Morpheus Wallet.'),
  provider_not_supported: d => 'Morpheus Wire cannot make media on ' + (d?.provider === 'runway' ? 'Runway' : (d?.provider ?? 'that provider')) + ' yet, so nothing was started. Leave provider out to use the Morpheus Wallet, or choose Higgsfield if it is connected.',
  provider_dispatch_disabled: () => 'Provider jobs are switched off on this server, so nothing was sent and nothing was spent.',
  higgsfield_generation_refused: d => 'Higgsfield refused the picture' + (d?.reason ? ': ' + d.reason : '') + '. Nothing was made.',
  higgsfield_generation_failed: d => 'Higgsfield could not make the picture' + (d?.reason ? ': ' + d.reason : ' (it gave no reason)') + '. Try again with a new idempotency_key, or change the words.',
  higgsfield_generation_timeout: d => 'Higgsfield has not finished the picture yet (job ' + (d?.job_id ?? 'unknown') + '). It may still arrive in the person\'s Higgsfield library; do not start it again at once.',
  story_atom_unavailable: () => 'Story Atom is reconnecting. Nothing new was started; try again in a minute.',
  not_found: () => 'Not found for this person and project. Check the ids (project_id, workspace_id, wave_id, job_id, media_id).',
  idempotency_conflict: () => 'This idempotency_key was already used for a different request. Use a new key for a new request.',
  input_node_required: () => 'A tagged reference picture was sent without its node: name the node (the character, place or prop it belongs to) on the input - its name is burned into the copy sent to the model - then prepare again.',
  input_node_not_linked: d => 'This picture is not linked to ' + (d?.node ?? 'that node') + ' under a tag role, so it cannot carry that name. Link it first with link_node_media (that node, this media, role reference, icon, state, sheet or style_ref), then prepare again.',
};
// The plain sentence for a refusal code, or null when none is written (the caller then shows the code).
export const plainOf = (code, details) => (PLAIN[code] ? PLAIN[code](details) : null);
// The parts of error.details that are shown (preset refusals: route and missing; review refusals: item, checks, missing;
// input refusals: node, role, input). Plain objects only, bounded: keys are snake_case words, values are short strings, numbers,
// booleans or small lists/objects of those (3 levels at most), the whole at most 2000 characters. Keys that can carry raw provider
// text or secrets are never passed on.
const HIDDEN_KEY = /^(raw|body|response|stack|token|secret|authorization|headers?|url|uri|text|prompt|provider_.*|.*_(token|secret|key|url|text|body|response))$/;
const cleanString = v => v.replace(/[\u0000-\u001f]/g, ' ').slice(0, 200);
function cleanDetail(v, depth) {
  if (typeof v === 'string') return cleanString(v);
  if (typeof v === 'number') return Number.isFinite(v) ? v : undefined;
  if (typeof v === 'boolean' || v === null) return v;
  if (depth >= 3) return undefined;
  if (Array.isArray(v)) return v.slice(0, 20).map(x => cleanDetail(x, depth + 1)).filter(x => x !== undefined);
  if (v && typeof v === 'object' && Object.getPrototypeOf(v) === Object.prototype) {
    const out = {};
    for (const [k, x] of Object.entries(v).slice(0, 20)) {
      if (!/^[a-z][a-z0-9_]{0,39}$/.test(k) || HIDDEN_KEY.test(k)) continue;
      const c = cleanDetail(x, depth + 1);
      if (c !== undefined) out[k] = c;
    }
    return out;
  }
  return undefined;
}
export function detailsOf(error) {
  const d = error?.details;
  if (!d || typeof d !== 'object' || Array.isArray(d)) return undefined;
  const clean = cleanDetail(d, 0);
  if (!clean || !Object.keys(clean).length || JSON.stringify(clean).length > 2000) return undefined;
  return clean;
}
export function envelope(code, error) {
  if (!DOMAIN_CODES[code]) {
    const details = error?.details && typeof error.details === 'object' ? error.details : undefined;
    return { kind: 'morpheus.error/v1', code, message: PLAIN[code] ? PLAIN[code](details) : code, retryable: /revision_conflict/.test(code), ...(details ? { details } : {}) };
  }
  const details = error?.details || {};
  return { kind: 'morpheus.error/v1', code, message: HUMAN[code](details), retryable: code === 'REVISION_CONFLICT', details };
}

export function renderError({ tool, message, profile, challenge, error }) {
  const meta = challenge ? { 'mcp/www_authenticate': [challenge] } : {};
  const env = envelope(message, error);
  const plain = DOMAIN_CODES[message] || PLAIN[message];
  const line = plain ? message + ': ' + env.message : message;
  const body = profile?.surface === 'compact_receipt' ? JSON.stringify({ ok: false, tool: tool?.name, error: message, ...(plain ? { message: env.message, details: env.details } : {}) }) : line;
  return { isError: true, content: [text(body)], structuredContent: env, _meta: meta };
}
