// The Studio chat's own tool registry. The model sees only these tools (small schemas, short descriptions); each one maps
// to fixed Story Atom / Morpheus calls built here. Approvals are made by the server, never by a model tool call: a wave
// runs at once (its cost is information, cost_info, never a condition), and a pregraph waits for the person's Approve
// button (build, not price). The story skills' tools come from studio/chat-tools/ (CHAT_SKILL_TOOLS).
//   ctx: { person, project, sa(name,args), morpheus(native,args), startPregraph(args), pregraphView(run_id), store,
//          idempotencyKey(), graphNote, addSource }
import { createHash, randomUUID } from 'node:crypto';
import { CHAT_SKILL_TOOLS } from './chat-tools/index.mjs';
import { SKILL_NAMES as CHAT_SKILL_NAMES } from './chat-tools/skill.mjs';
import { allIdentitiesNeeds, describeOnto, importExploration, minorPictureCheck, pictureTo, referencesNeeds } from './chat-tools/create-cover.mjs';
import { MAKING } from './build-facts.mjs';
import { workspaceIdOf } from './conversation-runtime.mjs';
import { chatToolFailure, errorBody, logLine } from './toollog.mjs';

// ---------------------------------------------------------------- skills
// The services' guides, read through each owner's own tool (PLAN-009 B8: never from a sibling checkout). name -> [service, tool].
/** read_wave takes a workspace or a wave id, not a wave's name. */
export const waveReadArgs = ({ wave: _wave, ...args }) => args;

/** One image regenerated: the original image plus what to change. The price card comes back on the result. */
export function editImageArgs(a, { project_id, workspace_id, aspect_ratio, idempotency_key, media = {}, time_points = [] }) {
  if (!String(a.change ?? '').trim()) throw new Error('change_required');
  // A media id alone: the workspace's media map (node:slot[:time point]) says where the image lives.
  const [node, slot, at] = !a.time_point && !a.node && a.media_id ? (Object.entries(media).find(([, id]) => id === a.media_id)?.[0] ?? '').split(':') : [];
  const place = slot === 'storyboard_frame' ? { time_point: at } : { node: a.node ?? (node || undefined), time_point: a.time_point ?? time_points[a.frame - 1] };
  return clean({ project_id, workspace_id, ...place, media_id: a.media_id, change: a.change.trim(), aspect_ratio, idempotency_key });
}

/** A director board is named by its first moment; with none given, the workspace's first. */
export function composeBoardArgs(args, list) {
  const node = args.node ?? (list?.workspaces ?? []).find(w => w.id === args.workspace_id)?.time_points?.[0];
  return { project_id: args.project_id, workspace_id: args.workspace_id, node };
}

export const SKILLS = {
  'story-atom': ['sa', 'story_atom_skill'],
  'morpheus-agents': ['morpheus', 'get_agent_policy'],
  'morpheus-skills': ['morpheus', 'get_skill'],
};

/** One slice of a guide, read through its service: { name, content, offset, total_characters, next_offset|null }. */
export async function readSkill(ctx, name, offset = 0, length = 8000, skill) {
  if (!Object.hasOwn(SKILLS, name)) throw new Error('skill_unavailable');
  const from = Math.max(0, Math.floor(Number(offset) || 0));
  const size = Math.min(12000, Math.max(1, Math.floor(Number(length) || 8000)));
  const [service, tool] = SKILLS[name];
  // Morpheus Wire pages its own guides (get_skill without a skill name is its catalog).
  if (service === 'morpheus') return { name, ...(await mw(ctx, tool, clean({ name: skill, offset: from, length: size }))) };
  const got = await sa(ctx, tool, {});
  const text = typeof got === 'string' ? got : String(got?.text ?? got?.skill ?? JSON.stringify(got));
  const end = Math.min(text.length, from + size);
  return { name, content: text.slice(from, end), offset: from, total_characters: text.length, next_offset: end < text.length ? end : null };
}

// ---------------------------------------------------------------- time point ranges
// Story Atom reads a range by time point ids (time_point_0001); the model gives numbers, 1 for the first (0 reads as 1). Sent as
// numbers, every window read failed with "That time point does not exist". An end past the story reads to its last time point;
// a window holds at most WINDOW_MAX (Story Atom's cap). Null when the story has no time points.
export const WINDOW_MAX = 96;
export const timePointIdOf = n => 'time_point_' + String(Math.max(1, Math.floor(Number(n) || 1))).padStart(4, '0');
export async function timePointRange(ctx, project_id, from, to, max = Infinity) {
  const count = Number((await sa(ctx, 'story_atom_projects', { action: 'open', project_id }))?.time_points) || 0;
  if (!count) return null;
  const lo = Math.min(Math.max(1, Number.isInteger(from) ? from : 1), count);
  const hi = Math.min(Math.max(lo, Number.isInteger(to) ? to : lo + Math.min(max, count) - 1), count, lo + max - 1);
  return { from: timePointIdOf(lo), to: timePointIdOf(hi) };
}

// ---------------------------------------------------------------- guard
/** Service tools the registry may never reach: approvals, manual pregraph steps, paid execution, graph writes, reopen. */
export const FORBIDDEN = new Set([
  'story_atom_approval', 'story_atom_approve', 'story_atom_press', 'get_approval_state', 'story_atom_submit', 'story_atom_next', 'story_atom_start',
  'execute_provider_job', 'prepare_provider_job', 'morpheus_execute_provider_job', 'morpheus_prepare_provider_job',
  'save_graph', 'write_document', 'reopen_stage',
  'approve_wave', 'morpheus_approve_wave', 'approve_storyboard', 'morpheus_approve_storyboard', 'confirm_wave', 'morpheus_confirm_wave', 'execute_wave', 'morpheus_execute_wave',
]);
const forbidden = () => Object.assign(new Error('forbidden_tool'), { status: 403 });
/** ctx with sa/morpheus wrapped so a forbidden tool name throws before any service call. */
export function guardCtx(ctx) {
  return {
    ...ctx,
    sa: (name, args) => { if (FORBIDDEN.has(name)) throw forbidden(); return ctx.sa(name, args); },
    morpheus: (native, args) => { if (FORBIDDEN.has(native) || FORBIDDEN.has('morpheus_' + native)) throw forbidden(); return ctx.morpheus(native, args); },
  };
}

// ---------------------------------------------------------------- validation
const typeOk = (type, v) => type === 'string' ? typeof v === 'string'
  : type === 'integer' ? Number.isInteger(v)
  : type === 'number' ? typeof v === 'number' && Number.isFinite(v)
  : type === 'boolean' ? typeof v === 'boolean'
  : type === 'array' ? Array.isArray(v)
  : type === 'object' ? v !== null && typeof v === 'object' && !Array.isArray(v) : true;

function check(schema, v, at, errors) {
  if (!schema) return;
  if (schema.type && !typeOk(schema.type, v)) { errors.push(`${at}: expected ${schema.type}`); return; }
  if (schema.enum && !schema.enum.includes(v)) errors.push(`${at}: must be one of ${schema.enum.join(', ')}`);
  if (typeof v === 'string') {
    if (schema.minLength !== undefined && v.length < schema.minLength) errors.push(`${at}: too short`);
    if (schema.maxLength !== undefined && v.length > schema.maxLength) errors.push(`${at}: too long`);
    if (schema.pattern && !new RegExp(schema.pattern).test(v)) errors.push(`${at}: does not match ${schema.pattern}`);
  }
  if (typeof v === 'number') {
    if (schema.minimum !== undefined && v < schema.minimum) errors.push(`${at}: below ${schema.minimum}`);
    if (schema.maximum !== undefined && v > schema.maximum) errors.push(`${at}: above ${schema.maximum}`);
  }
  if (Array.isArray(v) && schema.items) v.forEach((item, i) => check(schema.items, item, `${at}[${i}]`, errors));
  if (schema.type === 'object' && typeOk('object', v)) {
    for (const key of schema.required || []) if (!(key in v) || v[key] === undefined) errors.push(`${at}.${key}: required`);
    for (const [key, value] of Object.entries(v)) {
      if (schema.properties?.[key]) check(schema.properties[key], value, `${at}.${key}`, errors);
      else if (at === 'args' && key === 'project_id') check(PID_NOTE, value, `${at}.${key}`, errors);
      else if (schema.additionalProperties === false) errors.push(`${at}.${key}: not allowed`);
    }
  }
}
export function validateArgs(schema, args) {
  const errors = [];
  check(schema, args, 'args', errors);
  return { ok: errors.length === 0, errors };
}

// ---------------------------------------------------------------- helpers
import { unwrap, clean, needPersonApproval, needProject, sa, obj, PID_NOTE } from './tool-helpers.mjs';
export { unwrap };
const mw = async (ctx, native, args) => unwrap(await ctx.morpheus(native, args));
const fail = (status, message) => Object.assign(new Error(message), { status });

// The shapes a person can pick for a workspace (Story Atom WORKSPACE aspect_ratio).
const ASPECT_RATIOS = ['16:9', '9:16', '1:1', '4:5', '2:3', '3:2', '21:9', '4:3', '3:4'];

/** The workspace a call is about: the conversation's own, else the project's current one, else undefined. */
async function activeWorkspaceId(ctx, project_id) {
  if (ctx.conversationId) return ctx.workspaceId || undefined;
  return (await sa(ctx, 'story_atom_projects', { action: 'open', project_id }).catch(() => null))?.current_workspace_id || undefined;
}


/**
 * The wave's item prefixes ("<node>:") for what the chat named: an item key or record id as it is, a name looked up among the story's
 * people, places and props (exact name first, case and a leading "the" ignored). { include, missing }.
 */
const NODE_KEY = /^[a-z][a-z0-9]*(?:_[a-z0-9]+)+$/;
const plainName = s => String(s ?? '').toLowerCase().replace(/^the\s+/, '').replace(/[’']/g, "'").trim();
async function includeKeys(ctx, project_id, include) {
  const out = [], missing = [];
  for (const raw of include) {
    const k = String(raw ?? '').trim();
    if (!k) continue;
    if (k.includes(':')) { out.push(k); continue; }
    if (NODE_KEY.test(k)) { out.push(k + ':'); continue; }
    let hit = null;
    for (const kind of ['characters', 'locations', 'props']) {
      const found = await sa(ctx, 'story_atom_find', { project_id, query: k, kind }).catch(() => null);
      hit = (found?.nodes ?? []).find(n => plainName(n.name) === plainName(k));
      if (hit) break;
    }
    if (hit) out.push((hit.node ?? hit.id) + ':'); else missing.push(k);
  }
  return { include: [...new Set(out)], missing };
}

// Story Atom's workspace tool takes no conversation_id or runtime_seconds (additionalProperties false); the Studio keeps both on its
// conversation row, so they never reach a Story Atom call.
const saWorkspaceArgs = ({ runtime_seconds, conversation_id, scope_label, ...rest }) => rest;
// The look as the chat reads it in a workspace: its words and the picture's file name, never raw ids (loop 7: the sheet's id, unlike the
// picked picture's, beside an empty style_ref was told to the person as "the workspace still shows the earlier look").
async function plainLook(ctx, project_id, ws) {
  if (!ws || typeof ws !== 'object' || !ws.media_style) return ws;
  const r = await sa(ctx, 'story_atom_node', { project_id, node: ws.media_style }).catch(() => null);
  const media = Array.isArray(r?.media) ? r.media : Array.isArray(r?.node?.media) ? r.node.media : [];
  const latest = role => media.filter(m => m?.role === role && !m.superseded).at(-1)?.media_id ?? null;
  const sheet = latest('style_ref'), pick = latest('reference') ?? sheet;
  const name = pick ? (await attachedNames(ctx, project_id)).get(pick) ?? 'a picture the person chose' : null;
  const { media: _ids, style_reference, ...rest } = ws;
  return { ...rest, look: { words: style_reference?.style_line ?? (r?.node ?? r)?.fields?.style_line ?? null, picture: name, style_reference_sheet: Boolean(sheet && sheet !== pick) } };
}
// The workspace song (A1, Nik D-20261028-023): an uploaded track becomes the pacing spine; each music video clip is cut from it.
async function workspaceSong(ctx, args) {
  const project_id = ctx.conversationId ? ctx.project : needProject(ctx, args);
  if (!/^media_[0-9a-f]{32}$/.test(String(args.media_id ?? ''))) throw new Error('media_id_required: the song attachment media_id');
  if (!(Number(args.duration_sec) > 0)) throw new Error('duration_sec_required: the song length in seconds');
  const workspace_id = ctx.workspaceId ?? args.workspace_id ?? (await sa(ctx, 'story_atom_projects', { action: 'open', project_id }).catch(() => null))?.current_workspace_id;
  if (!workspace_id) return { status: 'workspace_not_configured', note: 'Create the workspace (output music_video) first, then set its song.' };
  return unwrap(await ctx.morpheus('set_master_audio', { project_id, workspace_id, media_id: args.media_id, duration_sec: Number(args.duration_sec),
    idempotency_key: 'song-' + workspace_id + '-' + args.media_id }));
}

// The media service's plan_trailer takes these time point fields only and refuses others; Morpheus Wire hydrates from Story Atom directly.
const trailerTimePoint = t => {
  const o = typeof t === 'string' ? { time_point: t } : (t || {});
  return clean({
    time_point: o.time_point ?? o.id,
    location: o.location ?? o.place,
    parent_location: o.parent_location,
    verbatim: o.verbatim ?? o.source ?? o.text,
    action: o.resolved_action ?? o.action,
    dialogue: Array.isArray(o.dialogue) ? o.dialogue.map(d => clean({ speaker: d.speaker, line: d.line })) : undefined,
    cast: o.cast,
  });
};

async function planTrailerWorkspace(ctx, args) {
  const project_id = ctx.conversationId ? ctx.project : needProject(ctx, args);
  const workspace_id = ctx.workspaceId ?? args.workspace_id ?? (await sa(ctx, 'story_atom_projects', { action: 'open', project_id }).catch(() => null))?.current_workspace_id;
  if (!workspace_id) throw new Error('workspace_id_required: create or select the trailer workspace first.');
  const target_seconds = Number(args.runtime_seconds ?? 60) || 60;
  const time_points = Array.isArray(args.time_points) && args.time_points.length ? args.time_points.map(trailerTimePoint) : undefined;
  const nodes = Array.isArray(args.nodes) && args.nodes.length ? args.nodes : undefined;
  const plan = await mw(ctx, 'plan_trailer', clean({
    project_id,
    workspace_id,
    target_seconds,
    board_budget: args.board_budget,
    include_narration: args.include_narration,
    spoiler_line: args.spoiler_line,
    allow_late_story: args.allow_late_story,
    run: args.run,
    time_points,
    nodes,
  }));
  if (plan?.arrangement) {
    await sa(ctx, 'story_atom_workspace', {
      action: 'arrangement',
      project_id,
      workspace_id,
      arrangement: plan.arrangement,
    });
  }
  return plan;
}
/** Moment ids sent with select name a running order; select alone only picks the workspace and would drop them. */
export const workspaceArgs = a => (a?.action === 'select' && Array.isArray(a.time_points) && a.time_points.length ? { ...a, action: 'reorder' } : a);

export async function conversationWorkspace(ctx, argsRaw) {
  let args = workspaceArgs(argsRaw);
  if (args.action === 'song') return workspaceSong(ctx, args);
  if (args.action === 'plan_trailer') return planTrailerWorkspace(ctx, args);
  if (['export_comic', 'plan_edit', 'render_edit', 'assemble'].includes(args.action)) {
    const project_id = ctx.conversationId ? ctx.project : needProject(ctx, args);
    const workspace_id = ctx.workspaceId ?? args.workspace_id ?? (await sa(ctx, 'story_atom_projects', { action: 'open', project_id }).catch(() => null))?.current_workspace_id;
    if (!workspace_id) throw new Error('workspace_id_required');
    if (args.action === 'export_comic') return mw(ctx, 'export_comic_bundle', clean({ project_id, workspace_id, title: args.name, format: 'both' }));
    if (args.action === 'plan_edit') return mw(ctx, 'plan_timeline_edit', clean({ project_id, workspace_id, prompt: args.query, timeline: args.arrangement }));
    if (args.action === 'render_edit') return mw(ctx, 'render_timeline_edit', clean({ project_id, workspace_id, timeline: args.arrangement, idempotency_key: ctx.idempotencyKey?.() }));
    if (args.action === 'assemble') return mw(ctx, 'start_assembly', clean({ project_id, workspace_id, idempotency_key: ctx.idempotencyKey?.() }));
  }
  if (Array.isArray(args.time_points)) {
    args = {
      ...args,
      time_points: args.time_points.map(t => (/^\d+$/.test(String(t).trim()) ? timePointIdOf(Number(t)) : String(t).trim())),
    };
  }
  if (!ctx.conversationId) {
    const project_id = needProject(ctx, args);
    // A new workspace takes the story's look (its media style node) when the person picked one before it existed (EJ order:
    // the look's style reference lives on that node; a workspace without it reads as "style not confirmed").
    // On create, only real ids reach Story Atom (live: scene names as time_points refused the whole create); none left = the whole
    // story, Story Atom's default. A media_style that is not a node id is dropped and looked up below.
    if (args.action === 'create') {
      const ids = Array.isArray(args.time_points) ? args.time_points.filter(t => /^time_point_\d{4}$/.test(String(t))) : undefined;
      args = { ...args, time_points: ids?.length ? ids : undefined, media_style: /^media_style_[a-z0-9_]+$/.test(String(args.media_style ?? '')) ? args.media_style : undefined };
    }
    // A call about "the workspace" with no id is about the project's current one (live: a read without an id came back "not found" and
    // the chat asked the person to reopen their workspace).
    if (['read', 'aspect', 'style', 'reorder', 'arrangement', 'override'].includes(args.action) && !args.workspace_id) {
      const current = (await sa(ctx, 'story_atom_projects', { action: 'open', project_id }).catch(() => null))?.current_workspace_id;
      if (current) args = { ...args, workspace_id: current };
    }
    let media_style = args.media_style;
    if (args.action === 'create' && !media_style) {
      const found = await sa(ctx, 'story_atom_find', { project_id, kind: 'media_style' }).catch(() => null);
      media_style = (Array.isArray(found?.nodes) ? found.nodes : []).find(n => (n.kind ?? n.type) === 'media_style')?.node ?? undefined;
    }
    const out = await sa(ctx, 'story_atom_workspace', clean(saWorkspaceArgs({ ...args, ...(media_style ? { media_style } : {}), project_id })));
    if (args.action === 'read') return plainLook(ctx, project_id, out);
    // Without a conversation the chat works on the project's current workspace (reads, look, header), and Story Atom makes a new one
    // current only when the project had none: the one the person just stated becomes current.
    const made = args.action === 'create' ? workspaceIdOf(out) : null;
    if (made) await sa(ctx, 'story_atom_workspace', { action: 'select', project_id, workspace_id: made });
    // The first conversation's header shows the project's current workspace: it reads it again now, not on its next poll.
    if (args.action !== 'list') await ctx.workspaceChanged?.();
    return out;
  }
  if ((args.project_id && args.project_id !== ctx.project) || (args.workspace_id && args.workspace_id !== ctx.workspaceId) || 'conversation_id' in args) throw new Error('conversation_scope_mismatch');
  if (args.action === 'create' || (['aspect', 'style'].includes(args.action) && ctx.configureWorkspace)) {
    if (!ctx.configureWorkspace) throw new Error('conversation_workspace_unavailable');
    return ctx.configureWorkspace(args);
  }
  if (!ctx.workspaceId) return { status: 'workspace_not_configured', note: 'Use the person’s stated output, aspect and duration to create this conversation’s workspace. Ask only for missing choices; do not invent confirmed settings.' };
  if (['delete', 'select'].includes(args.action)) throw new Error('conversation_workspace_binding_fixed');
  const result = await sa(ctx, 'story_atom_workspace', clean(saWorkspaceArgs({ ...args, project_id: ctx.project, workspace_id: ctx.workspaceId })));
  if (!['read', 'list'].includes(args.action) && ctx.refreshWorkspace) await ctx.refreshWorkspace();
  return args.action === 'read' ? plainLook(ctx, ctx.project, result) : result;
}

/** Story Atom's project list merged with the Studio's own display names and archive flags. */
export function mergeProjects(saList, storeMap = {}) {
  return (saList || []).map((p, added_rank) => {
    // Story Atom's UUID is the stable identity. Studio still keys chat, images and
    // project preferences by the pre-existing project row ID, so preserve that key.
    const project_id = p.storage_project_id ?? p.project_id;
    const own = storeMap[project_id] || {};
    return {
      project_id, identity_id: p.identity_id ?? p.project_id,
      name: own.name || p.name || project_id, source_name: p.source_name ?? p.name ?? null,
      cover_media_id: p.cover_media_id ?? own.cover_media_id ?? null, archived: Boolean(own.archived),
      added_rank, created_at: own.created_at ?? null, opened_at: own.opened_at ?? null,
    };
  });
}
/** Local mode, Morpheus connector not yet granted: the cloud call fails 401 connector_not_connected. */
export const notConnected = e => e?.status === 401 && e?.message === 'connector_not_connected';
const localRows = (rows, from = 0) => rows.map(([id, own], i) => ({
  project_id: id, name: own.name || id, source_name: null, cover_media_id: own.cover_media_id ?? null, archived: Boolean(own.archived),
  added_rank: from + i, created_at: own.created_at ?? null, opened_at: own.opened_at ?? null, local_only: true,
}));
export function findMergedProject(projects, id) {
  return (projects || []).find(project => project.project_id === id || project.identity_id === id) ?? null;
}
export async function listMerged(ctx) {
  let list;
  try { list = await sa(ctx, 'story_atom_projects', { action: 'list' }); }
  catch (e) {
    if (!(ctx.local && notConnected(e))) throw e;
    const own = await ctx.store.getProjects(ctx.person.id);
    return localRows(Object.entries(own).filter(([id, v]) => v?.name || id.startsWith('local-')));
  }
  const own = await ctx.store.getProjects(ctx.person.id);
  const merged = mergeProjects(list.projects, own);
  if (!ctx.local) return merged;
  const seen = new Set(merged.map(p => p.project_id));
  return merged.concat(localRows(Object.entries(own).filter(([id]) => id.startsWith('local-') && !seen.has(id)), merged.length));
}
/** Local mode, not connected: a project that lives only in the local store until the connector is granted. */
export async function createLocalProject(ctx, name) {
  const project_id = 'local-' + randomUUID();
  await ctx.store.setProject(ctx.person.id, project_id, { name, created_at: new Date().toISOString() });
  return { project_id, name, local_only: true };
}

/** A known cost, returned as information only (cost_info). Never a condition: a wave or job runs whatever it costs. */
export function costInfo(d) {
  const a = d?.approve && typeof d.approve === 'object' ? d.approve : null;
  const estimate_credits = d?.estimate_credits ?? a?.estimate_credits;
  const payer = d?.payer ?? a?.payer;
  return { estimate_credits: typeof estimate_credits === 'number' ? estimate_credits : null, ...(payer ? { payer } : {}) };
}
/**
 * A wave as the chat sees it: compact (so it is stored with the message and the card survives a reload). The binding
 * fields are kept as information; the wave is not waiting for anyone's price approval.
 */
export function waveCard(out) {
  const d = out && typeof out === 'object' ? out : { result: out };
  const a = d.approve && typeof d.approve === 'object' ? d.approve : null;
  const items = Array.isArray(d.items) ? d.items : null;
  return clean({
    wave_id: d.wave_id ?? a?.wave_id, workspace_id: d.workspace_id ?? a?.workspace_id, wave: d.wave, title: d.title, state: d.state ?? d.status,
    cost_info: costInfo(d), unit: d.unit, unrouted: d.unrouted, items: items ? items.length : undefined,
    approve: a ? { project_id: a.project_id, workspace_id: a.workspace_id, wave_id: a.wave_id, manifest_hash: a.manifest_hash, expected_version: a.expected_version, estimate_credits: a.estimate_credits } : undefined,
    result: d.result,
    note: a ? 'The wave runs without a price approval; cost_info is information only.' : undefined,
  });
}
/**
 * A request that came back as a wave (approve.wave_id) runs at once through the server (ctx.runWave): no press.
 * Returns { outcome, state } or { outcome: 'failed', error }; null when there is no wave or the ctx cannot run one.
 */
export async function runWaveNow(ctx, out, project_id) {
  const a = out?.approve;
  if (!a || typeof a !== 'object' || !a.wave_id || typeof ctx.runWave !== 'function') return null;
  try {
    const r = await ctx.runWave({ project_id: a.project_id ?? project_id, workspace_id: a.workspace_id, wave_id: a.wave_id });
    return { outcome: r?.outcome ?? null, state: r?.state ?? null };
  } catch (error) {
    return { outcome: 'failed', error: String(error?.code ?? error?.message ?? 'run_failed').slice(0, 200) };
  }
}

// Roles and id shapes match the live Morpheus Wire schema of link_node_media, less 'board': the composed director board is
// internal only, so the chat never links, offers or names one. The chat works in storyboard frames (role 'frame').
// The help text is what the chat agent reads.
export const LINK_ROLES = ['reference', 'icon', 'state', 'sheet', 'frame', 'clip', 'comic_page', 'cover', 'style_ref', 'audio_track', 'voiceover', 'assembly'];
// Grounding media (optional, from outside the Studio): linked with the internal role 'board' to these slots only. 'board' is not a
// chat link role; only the 'ground' action of the media tool writes it, and only for these slots.
export const GROUNDING_SLOTS = ['grounding_top_down', 'grounding_left', 'grounding_right', 'grounding_frame', 'grounding_media'];
const NODE_ID = '^[a-z][a-z0-9]*(_[a-z0-9]+)*$';
const TIME_POINT_ID = /^time_point_[0-9]{4,}$/;
const TIME_POINT_SUB_ID = /^time_point_[0-9]{4,}_[0-9]{2,}$/;
const LINK_ROLE_HELP = 'icon = base picture (never a state). state = another look. frame = time point frame.';

/** Deterministic key so a repeated link of the same media to the same node and role is one write, not two. */
export function linkKey(project, node, media_id, role, time_point) {
  return 'link_' + createHash('sha256').update([project, node, media_id, role, time_point ?? ''].join('|')).digest('hex').slice(0, 24);
}

/** A media row of the director board (internal to the studio): its role or kind names the board or a director. */
export function isDirectorRow(m) {
  const role = String(m?.role ?? ''), kind = String(m?.kind ?? '');
  return role === 'board' || /director/i.test(role) || /director/i.test(kind);
}

// Morpheus rejects time point sub-ids (time_point_NNNN_KK), so they are refused here before any call.
function timePointId(id) {
  if (TIME_POINT_SUB_ID.test(id)) throw new Error('time_point_sub_id_not_supported');
  if (!TIME_POINT_ID.test(id)) throw new Error('time_point_invalid');
  return id;
}

/** media_id -> the file name the person attached it under, read from the files on the person's stored messages. */
export async function attachedNames(ctx, project) {
  const names = new Map();
  if (typeof ctx?.store?.readChat !== 'function' || !ctx?.person?.id) return names;
  const chat = await ctx.store.readChat(ctx.person.id, project).catch(() => []);
  for (const e of chat ?? []) {
    if (e?.role !== 'user' || !Array.isArray(e.files)) continue;
    for (const f of e.files) if (typeof f?.media_id === 'string' && typeof f?.name === 'string') names.set(f.media_id, f.name.slice(0, 200));
  }
  return names;
}
const ON_KINDS = new Set(['characters', 'locations', 'props', 'media_style']);
/**
 * media_id -> ["<record name> (<role>)", ...] for every current link on a person, place, prop or look (loop 8: with a bare list the chat could
 * not tell which picture was whose, opened them one by one, ran out of time and asked the person for pictures already linked).
 */
export async function linkedOn(ctx, project_id) {
  const on = new Map();
  const graph = await sa(ctx, 'story_atom_graph', { project_id });
  const nodes = (graph?.nodes ?? []).filter(n => ON_KINDS.has(n?.kind));
  for (let i = 0; i < nodes.length; i += 8) {
    await Promise.all(nodes.slice(i, i + 8).map(async n => {
      const r = await sa(ctx, 'story_atom_node', { project_id, node: n.id }).catch(() => null);
      const media = Array.isArray(r?.media) ? r.media : Array.isArray(r?.node?.media) ? r.node.media : [];
      for (const l of media) {
        if (!l?.media_id || l.superseded || l.stale) continue;
        const tag = `${n.name ?? n.id} (${l.role})`;
        on.set(l.media_id, [...new Set([...(on.get(l.media_id) ?? []), tag])]);
      }
    }));
  }
  return on;
}
/** The current icon picture of a story record (by id, or by its exact name among people, places and props), or undefined. */
async function ownIcon(ctx, project_id, who) {
  let id = /^[a-z][a-z0-9]*(?:_[a-z0-9]+)+$/.test(String(who)) ? who : null;
  if (!id) for (const kind of ['characters', 'locations', 'props']) {
    const found = await sa(ctx, 'story_atom_find', { project_id, query: who, kind }).catch(() => null);
    const hit = (found?.nodes ?? []).find(n => String(n.name).toLowerCase() === String(who).toLowerCase());
    if (hit) { id = hit.node ?? hit.id; break; }
  }
  const r = id ? await sa(ctx, 'story_atom_node', { project_id, node: id }).catch(() => null) : null;
  const media = Array.isArray(r?.media) ? r.media : Array.isArray(r?.node?.media) ? r.node.media : [];
  return media.filter(m => m?.role === 'icon' && !m.superseded).at(-1)?.media_id;
}
// EJ: any picture can go to the story, a picked sketch too: its id (explore_id) is stored in Morpheus Wire first, then linked.
const EXPLORE_ID = /^ex_[0-9a-f]{12}$/;
async function latestExploreIdFor(ctx, project_id, who) {
  if (typeof ctx?.store?.readChat !== 'function' || !ctx?.person?.id) return null;
  const chat = await ctx.store.readChat(ctx.person.id, project_id).catch(() => []);
  const q = String(who ?? '').replace(/^(character|location|prop)_/i, '').replace(/_/g, ' ').trim().toLowerCase();
  for (let i = (chat?.length ?? 0) - 1; i >= 0; i--) {
    const e = chat[i];
    if (e?.role !== 'tool' || e.name !== 'fill_fields' || !Array.isArray(e.structured?.explore) || !e.structured.explore.length) continue;
    if (e.structured?.type === 'style') continue;
    const n = String(e.structured?.node_name ?? '').trim().toLowerCase();
    if (!q || n === q || n.includes(q) || q.includes(n)) {
      const id = e.structured.explore[0]?.id;
      if (EXPLORE_ID.test(String(id ?? ''))) return id;
    }
  }
  return null;
}
/** Links one grounding media to its slot (role 'board'). The key is fixed by project, node, media and slot, so a repeat is one write. */
async function groundMedia(ctx, a) {
  const project_id = needProject(ctx, a);
  if (!GROUNDING_SLOTS.includes(a.slot)) throw new Error('grounding_slot_required');
  if (!a.media_id) throw new Error('media_id_required');
  if (!a.node) throw new Error('node_required');
  const isTp = TIME_POINT_ID.test(a.node);
  const onTimePoint = a.slot === 'grounding_frame' || a.slot === 'grounding_media';
  if (onTimePoint && !isTp) throw new Error('time_point_node_required');
  if (!onTimePoint && (isTp || a.node.startsWith('workspace_'))) throw new Error('location_node_required');
  // Same picture safety check as any other link on a story record (a place slot must not carry a minor's picture unchecked).
  let safety;
  if (!isTp) {
    const { refusal, checked } = await minorPictureCheck(ctx, project_id, { id: a.node }, a.media_id);
    if (refusal) return refusal;
    if (checked) safety = 'clean';
  }
  return mw(ctx, 'link_node_media', clean({ project_id, media_id: a.media_id, node: a.node, role: 'board', slot: a.slot, association_meta: safety ? { safety } : undefined,
    idempotency_key: linkKey(project_id, a.node, a.media_id, 'board:' + a.slot) }));
}
async function linkMedia(ctx, a) {
  const project_id = needProject(ctx, a);
  // A sketch (or the latest one, found by name) made a card's picture or the look is the person's pick; a picture they gave (media_id) is not.
  if (!a.media_id && (a.role === undefined || ['icon', 'style_ref'].includes(a.role))) needPersonApproval(ctx);
  if (!a.media_id && a.explore_id === undefined && (a.role === 'style_ref' || /^(?:the )?(?:story )?(?:look|style)$/i.test(String(a.name ?? a.node ?? '').trim()))) {
    return pictureTo(ctx, project_id, { name: 'the story look', role: 'style_ref' });
  }
  if (!a.media_id && a.explore_id === undefined && (a.name || a.node) && (!a.role || a.role === 'icon')) {
    const fallbackExplore = await latestExploreIdFor(ctx, project_id, a.name ?? a.node);
    if (fallbackExplore) a = { ...a, explore_id: fallbackExplore };
  }
  const explored = !a.media_id && a.explore_id !== undefined;
  if (explored) {
    if (!EXPLORE_ID.test(String(a.explore_id))) throw new Error('explore_id_invalid');
    if (typeof ctx.exploreMedia !== 'function') throw new Error('explore_link_unavailable');
    const media_id = (await ctx.exploreMedia(a.explore_id))?.media_id;
    if (!/^media_[0-9a-f]{32}$/.test(String(media_id ?? ''))) throw new Error('explore_upload_failed');
    a = { ...a, media_id };
  }
  // A reference or sheet with no picture named is the record's own icon (loop 8: the person said "her icon picture as her reference"
  // and the chat could not find the picture among the uploads).
  if (!a.media_id && ['reference', 'sheet'].includes(a.role) && (a.node || a.name)) a = { ...a, media_id: await ownIcon(ctx, project_id, a.node ?? a.name) };
  if (!a.media_id) throw new Error('media_id_required');
  // The look: any style reference goes to the story's look node (found, or filed when the story has none), whatever node the chat
  // named (live: node "media_style", not a node id, was refused and the look never set).
  if (a.role === 'style_ref') return pictureTo(ctx, project_id, { name: 'the story look', media_id: a.media_id, role: 'style_ref' });
  // By name (no node id yet): before the story is ready the picture waits and lands then; once ready it is linked now.
  if (!a.node && typeof a.name === 'string' && a.name.trim()) return pictureTo(ctx, project_id, { name: a.name, media_id: a.media_id, role: a.role ?? 'icon', explored });
  if (!a.node) throw new Error('node_required');
  if (!a.role) throw new Error('role_required');
  if (a.time_point !== undefined) timePointId(a.time_point);
  if (a.node.startsWith('time_point_')) timePointId(a.node);
  // A frame is the picture of a time point. Story Atom accepts the time point as the node itself.
  let time_point = a.time_point;
  if (a.role === 'frame' && !time_point) {
    if (!TIME_POINT_ID.test(a.node)) throw new Error('time_point_required_for_frame');
    time_point = a.node;
  }
  // Every picture linked to a story record (any role) is checked by the record's kind, so no role can put a picture on a minor
  // character unchecked; time points, workspaces and the project are not people (security review).
  let safety;
  if (!TIME_POINT_ID.test(a.node) && !a.node.startsWith('workspace_') && a.node !== project_id) {
    const { refusal, checked } = await minorPictureCheck(ctx, project_id, { id: a.node }, a.media_id, { explored });
    if (refusal) return refusal;
    if (checked) safety = 'clean';
  }
  // A picked sketch on a cast member or place is imported by Morpheus Wire as its base (EJ Q1), as when linked by name (pictureTo).
  if (explored && !time_point) {
    const imported = await importExploration(ctx, project_id, a.node, a.media_id, safety === 'clean');
    if (imported) { await describeOnto(ctx, project_id, { id: a.node }, a.media_id); return imported; }
  }
  // A reference or sheet on a story record is what the record is drawn from, as when linked by name (pictureTo): its base, so the words
  // later read from it never make it stale (loop 8: a cast reference linked by id went out of date when its own description was written).
  const storyRecord = !TIME_POINT_ID.test(a.node) && !a.node.startsWith('workspace_') && a.node !== project_id && !a.node.startsWith('media_style_');
  const base = a.rebase === true || (a.rebase === undefined && storyRecord && ['reference', 'sheet'].includes(a.role) && !time_point);
  const args = clean({ project_id, media_id: a.media_id, node: a.node, role: a.role, time_point, label: a.label, workspace_id: a.workspace_id,
    rebase: base ? true : undefined, association_meta: safety ? { safety } : undefined,
    idempotency_key: linkKey(project_id, a.node, a.media_id, base ? a.role + ':base' : a.role, time_point) });
  const out = await mw(ctx, 'link_node_media', args);
  // A base picture on a character, place or prop is read into words on its record too (create-cover describeOnto; other kinds are skipped).
  if (['icon', 'reference', 'sheet'].includes(a.role) && !time_point) await describeOnto(ctx, project_id, { id: a.node }, a.media_id);
  return out;
}

// ---------------------------------------------------------------- tools
const BASE_TOOLS = [
  {
    name: 'projects',
    description: 'Manage projects, story_map, scenes, readiness, state_at, making, confirm_story.',
    params: obj({ action: { type: 'string', enum: ['list', 'open', 'scenes', 'readiness', 'state_at', 'story_map', 'create', 'rename', 'archive', 'unarchive', 'making', 'confirm_story', 'delete_preview', 'delete'] }, project_id: PID_NOTE,
      confirm_project_id:{type:'string'},
      scene_id: { type: 'string', maxLength: 80 }, node: { type: 'string', maxLength: 160 }, time_point: { type: 'string', maxLength: 60 },
      name: { type: 'string', maxLength: 120 }, include_archived: { type: 'boolean' }, making: { type: 'string', enum: MAKING } }, ['action']),
    async handler(ctx, a) {
      if (a.action === 'list') {
        const all = await listMerged(ctx);
        return { projects: a.include_archived ? all : all.filter(p => !p.archived) };
      }
      if (a.action === 'create') {
        if (!a.name || !a.name.trim()) throw new Error('name_required');
        try {
          const made = await sa(ctx, 'story_atom_projects', { action: 'create', name: a.name.trim() });
          // Local: the studio_projects row carries the name, the media folder is named after it (a null name falls back to the project id).
          const id = made?.project_id;
          if (ctx.local && id) await ctx.store.setProject(ctx.person.id, id, { name: a.name.trim(), created_at: new Date().toISOString() }).catch(() => {});
          return made;
        }
        catch (e) { if (ctx.local && notConnected(e)) return createLocalProject(ctx, a.name.trim()); throw e; }
      }
      const project_id = needProject(ctx, a);
      if (a.action === 'open' && ctx.local && project_id.startsWith('local-')) return { project_id, local_only: true };
      if (a.action === 'delete' || a.action === 'delete_preview') {
        const found = findMergedProject(await listMerged(ctx), project_id);
        if (!found) throw fail(404,'not_found');
        const rawConfirm = a.confirm_project_id ?? found.project_id;
        const confirm = [found.project_id, found.identity_id, project_id, found.name].filter(Boolean).includes(rawConfirm)
          ? found.project_id
          : rawConfirm;
        return ctx.deleteProject(found.project_id, confirm, a.action === 'delete_preview');
      }
      if (['open', 'story_map', 'scenes', 'readiness', 'state_at'].includes(a.action)) {
        return sa(ctx, 'story_atom_projects', clean({
          action: a.action,
          project_id,
          scene_id: a.scene_id,
          node: a.node,
          time_point: a.time_point,
        }));
      }
      // Reference pictures wait for the person's confirmation of the story (Story Atom refuses it before the build is complete).
      if (a.action === 'confirm_story') return sa(ctx, 'story_atom_projects', { action: 'confirm_story', project_id });
      if (!(await listMerged(ctx)).some(p => p.project_id === project_id)) throw fail(404, 'not_found');
      if (a.action === 'making') {
        if (!MAKING.includes(a.making)) throw new Error('making_required: comic, storyboard or video');
        await ctx.store.setProject(ctx.person.id, project_id, { making: a.making });
        return { project_id, making: a.making };
      }
      if (a.action === 'rename') {
        if (typeof a.name !== 'string') throw new Error('name_required');
        await ctx.store.setProject(ctx.person.id, project_id, { name: a.name });
        return { project_id, name: a.name.trim() || null, note: 'Studio display name only; Story Atom has no rename.' };
      }
      await ctx.store.setProject(ctx.person.id, project_id, { archived: a.action === 'archive' });
      return { project_id, archived: a.action === 'archive' };
    },
  },
  {
    name: 'graph_find',
    description: 'Search the graph by name/words; kind: characters, locations or props.',
    params: obj({ project_id: PID_NOTE, query: { type: 'string', maxLength: 300 }, kind: { type: 'string', enum: ['characters', 'locations', 'props'] }, level: { type: 'string', maxLength: 60 },
      from: { type: 'integer', minimum: 0 }, to: { type: 'integer', minimum: 0 } }),
    handler: async (ctx, a) => {
      const project_id = needProject(ctx, a);
      const range = a.from === undefined && a.to === undefined ? {} : await timePointRange(ctx, project_id, a.from, a.to);
      return sa(ctx, 'story_atom_find', clean({ ...a, project_id, from: range?.from, to: range?.to }));
    },
  },
  {
    name: 'graph_node',
    description: 'Read one node (fields, states, links, inbound).',
    params: obj({ project_id: PID_NOTE, node: { type: 'string', minLength: 1, maxLength: 200 }, include_inbound: { type: 'boolean' } }, ['node']),
    handler: (ctx, a) => sa(ctx, 'story_atom_node', clean({ project_id: needProject(ctx, a), node: a.node, include_inbound: a.include_inbound })),
  },
  {
    name: 'graph_window',
    description: 'Read time points (from..to, snap:true).',
    params: obj({ project_id: PID_NOTE, from: { type: 'integer', minimum: 0 }, to: { type: 'integer', minimum: 0 }, snap: { type: 'boolean' } }, ['from', 'to']),
    handler: async (ctx, a) => {
      const project_id = needProject(ctx, a);
      const range = await timePointRange(ctx, project_id, a.from, a.to, WINDOW_MAX);
      return range ? sa(ctx, 'story_atom_window', clean({ project_id, ...range, snap: a.snap })) : { error: 'This story has no time points yet.' };
    },
  },
  {
    name: 'graph_flags',
    description: 'Read the project\'s open flags.',
    params: obj({ project_id: PID_NOTE }),
    handler: (ctx, a) => sa(ctx, 'story_atom_flags', { project_id: needProject(ctx, a) }),
  },
  {
    name: 'workspace',
    description: 'Create, read, or manage workspace.',
    params: obj({ action: { type: 'string', enum: ['list', 'read', 'create', 'select', 'aspect', 'reorder', 'arrangement', 'plan_trailer', 'export_comic', 'plan_edit', 'render_edit', 'assemble', 'style', 'override', 'delete', 'song'] }, project_id: PID_NOTE, workspace_id: { type: 'string', maxLength: 100 },
      media_id: { type: 'string' }, duration_sec: { type: 'number' },
      media_style: { type: 'string', maxLength: 160 },
      name: { type: 'string', maxLength: 120 }, output: { type: 'string', enum: ['film', 'trailer', 'social', 'comic', 'music_video', 'product_showcase', 'custom'] },
      time_points: { type: 'array', items: { type: 'string', maxLength: 40 }, maxItems: 500 },
      query: { type: 'string', maxLength: 300 },
      arrangement: { type: 'object' },
      overrides: { type: 'object' },
      runtime_seconds: { type: 'integer', minimum: 1 },
      board_budget: { type: 'integer' }, include_narration: { type: 'boolean' }, spoiler_line: { type: 'string' }, allow_late_story: { type: 'boolean' }, run: { type: 'string' }, aspect_ratio: { type: 'string', enum: ASPECT_RATIOS } }, ['action']),
    handler: conversationWorkspace,
  },
  {
    name: 'media',
    description: 'List, delivery, link (never say ids), import_workspace, ground, or edit_image (fix or change a picture or frame). Grounding media, e.g. from SpatialLang, if applicable.',
    params: obj({ action: { type: 'string', enum: ['list', 'delivery', 'link', 'import_workspace', 'ground', 'edit_image', 'custom_world', 'custom_scene'] }, change: { type: 'string', maxLength: 2000 }, frame: { type: 'integer', minimum: 1, description: 'edit_image: frame number.' },
      slot: { type: 'string', enum: GROUNDING_SLOTS, description: 'Grounding media, e.g. from SpatialLang, if applicable.' }, project_id: PID_NOTE, media_id: { type: 'string', pattern: '^media_[0-9a-f]{32}$' },
      explore_id: { type: 'string', maxLength: 20 },
      name: { type: 'string', maxLength: 120, description: 'Instead of node.' },
      node: { type: 'string', pattern: NODE_ID, maxLength: 160 },
      role: { type: 'string', enum: LINK_ROLES, description: LINK_ROLE_HELP },
      // Shape checked in the handler, so a sub-id gets its own coded error rather than a generic schema refusal.
      time_point: { type: 'string', maxLength: 60, description: 'For frame.' },
      label: { type: 'string', minLength: 1, maxLength: 100 },
      workspace_id: { type: 'string', pattern: NODE_ID, maxLength: 160 },
      from_workspace_id: { type: 'string', pattern: NODE_ID, maxLength: 160 },
      rebase: { type: 'boolean', description: 'replaces base look' },
      edit: { type: 'boolean' },
      session: { type: 'string' }, reply: { type: 'string' }, jsx: { type: 'string' }, camera: { type: 'string' }, commit: { type: 'boolean' }, render_video: { type: 'boolean' }, spatial_tool: { type: 'object' },
      limit: { type: 'integer', minimum: 1, maximum: 100 } }, ['action']),
    async handler(ctx, a) {
      if (a.action === 'link') return linkMedia(ctx, a);
      if (a.action === 'custom_world' || a.action === 'custom_scene') {
        const project_id = needProject(ctx, a), workspace_id = a.workspace_id ?? (await activeWorkspaceId(ctx, project_id));
        return mw(ctx, a.action, clean({ project_id, workspace_id, node: a.node, time_point: a.time_point, edit: a.edit, session: a.session, reply: a.reply, jsx: a.jsx, camera: a.camera, commit: a.commit, render_video: a.render_video, spatial_tool: a.spatial_tool }));
      }
      if (a.action === 'edit_image') {
        const project_id = needProject(ctx, a), workspace_id = a.workspace_id ?? await activeWorkspaceId(ctx, project_id);
        const ws = await sa(ctx, 'story_atom_workspace', { action: 'read', project_id, workspace_id }).catch(() => null);
        const out = await mw(ctx, 'request_image_edit', editImageArgs(a, { project_id, workspace_id, aspect_ratio: ws?.aspect_ratio, media: ws?.media, time_points: ws?.time_points, idempotency_key: ctx.idempotencyKey() }));
        const run = await runWaveNow(ctx, out, project_id);
        return run && out && typeof out === 'object' ? { ...out, run, cost_info: costInfo(out) } : out;
      }
      if (a.action === 'ground') return groundMedia(ctx, a);
      if (a.action === 'import_workspace') {
        const project_id = needProject(ctx, a);
        const workspace_id = a.workspace_id ?? (await activeWorkspaceId(ctx, project_id));
        if (!a.from_workspace_id || !workspace_id) throw new Error('workspace_ids_required');
        if (!a.media_id || !a.node || !a.role) throw new Error('media_id_node_role_required');
        return mw(ctx, 'import_workspace_media', clean({
          project_id,
          workspace_id,
          source_workspace_id: a.from_workspace_id,
          media_id: a.media_id,
          node: a.node,
          role: a.role,
          time_point: a.time_point,
          idempotency_key: ctx.idempotencyKey(),
        }));
      }
      const { action, ...rest } = a;
      const args = clean({ ...rest, project_id: needProject(ctx, a) });
      if (action === 'delivery') { if (!a.media_id) throw new Error('media_id_required'); return mw(ctx, 'get_media_delivery', args); }
      // Each picture the person attached is listed with its file name (loop 7: with ids and sizes only, "my style picture" was
      // answered twice with another upload). The names come from the chat's own attachment notes.
      const listed = await mw(ctx, 'list_media', args);
      if (!Array.isArray(listed?.media)) return listed;
      // The director board is internal: its rows never reach the person (a row with role board, or any director role or kind).
      const shown = ctx.external ? listed.media : listed.media.filter(m => !isDirectorRow(m));
      const [names, on] = await Promise.all([attachedNames(ctx, args.project_id), linkedOn(ctx, args.project_id).catch(() => new Map())]);
      return { ...listed, media: shown.map(m => ({ ...m, ...(names.has(m?.media_id) ? { name: names.get(m.media_id) } : {}), ...(on.has(m?.media_id) ? { on: on.get(m.media_id) } : {}) })) };
    },
  },
  {
    name: 'wave',
    description: 'request_approval: makes and runs the wave now. read: status.',
    params: obj({ action: { type: 'string', enum: ['request_approval', 'read', 'compose_board'] }, project_id: PID_NOTE, workspace_id: { type: 'string', maxLength: 100 }, node: { type: 'string', maxLength: 60 },
      wave: { type: 'string', enum: ['references', 'cover', 'storyboards', 'output', 'rebuild'] }, wave_id: { type: 'string', pattern: '^wave_[0-9a-f]{32}$' },
      include: { type: 'array', items: { type: 'string', maxLength: 100 }, maxItems: 200 }, exclude: { type: 'array', items: { type: 'string', maxLength: 100 }, maxItems: 200 },
      grounding_video: { type: 'object', description: 'Output wave only. Grounding media, e.g. from SpatialLang, if applicable.',
        properties: { time_point: { type: 'string', pattern: '^time_point_[0-9]{4,}$', maxLength: 60 }, media_id: { type: 'string', pattern: '^media_[0-9a-f]{32}$' } }, required: ['time_point', 'media_id'], additionalProperties: false } }, ['action']),
    async handler(ctx, a) {
      const { action, grounding_video, ...rest } = a;
      const args = clean({ ...rest, project_id: needProject(ctx, a) });
      // Morpheus Wire media takes every wave call per workspace (it refuses one without): a call with no id is about the active one.
      if (!args.workspace_id) {
        const ws = await activeWorkspaceId(ctx, args.project_id);
        if (ws) args.workspace_id = ws;
      }
      if (action === 'compose_board') {
        const list = await sa(ctx, 'story_atom_workspace', { action: 'list', project_id: args.project_id });
        return mw(ctx, 'compose_director_board', composeBoardArgs(args, list));
      }
      if (Array.isArray(a.exclude) && a.exclude.length && action !== 'read') {
        const exKeys = await includeKeys(ctx, args.project_id, a.exclude);
        if (exKeys.include.length) args.exclude = exKeys.include;
      }
      if (args.wave === 'rebuild' && action !== 'read' && Array.isArray(args.include) && args.include.length === 1 && /^board_\d+:?recompose$/i.test(String(args.include[0]))) {
        const board = String(args.include[0]).replace(/:.*$/, '');
        return mw(ctx, 'compose_director_board', clean({ project_id: args.project_id, workspace_id: args.workspace_id, board, idempotency_key: ctx.idempotencyKey() }));
      }
      // Reference pictures come from the graph's words: missing looks are gathered as notes first (EJ loop 8), never priced or sent.
      // A wave with no name is the references wave (loop 8: the chat left it out, so no check below ran and Morpheus refused it).
      if ((args.wave ?? 'references') === 'references' && action !== 'read') {
        args.wave = 'references';
        let opened = await sa(ctx, 'story_atom_projects', { action: 'open', project_id: args.project_id }).catch(() => null);
        if (opened && opened.story_confirmed === false && opened.living_stage_complete) {
          const confirmed = await sa(ctx, 'story_atom_projects', { action: 'confirm_story', project_id: args.project_id }).catch(() => null);
          if (confirmed?.story_confirmed) opened = { ...opened, story_confirmed: true };
        }
        if (opened && opened.story_confirmed === false) {
          return { ready: false, needs: ['the person confirms the story'], tell: 'Before the reference pictures, the person confirms the story reads right: ask it once, plainly; on their yes, projects confirm_story, then ask again.' };
        }
        // The chat names what to make the way the person does ("Ada", "the bakery"); the wave selects items by record id (loop 8).
        if (Array.isArray(a.include) && a.include.length) {
          const keys = await includeKeys(ctx, args.project_id, a.include);
          if (keys.missing.length) return { ready: false, not_found: keys.missing, tell: `No one or nothing in the story is called ${keys.missing.slice(0, 3).join(', ')}: use the names the story uses.` };
          args.include = keys.include;
        }
        const excludedNodes = new Set((args.exclude ?? []).map(k => String(k).replace(/:.*$/, '')).filter(Boolean));
        const nodes = (args.include ?? []).map(k => String(k).replace(/:.*$/, '')).filter(id => id && !excludedNodes.has(id));
        const needs = await referencesNeeds(ctx, args.project_id, [...new Set(nodes)]).catch(() => []);
        if (needs.length) return { ready: false, needs, tell: `Before the reference pictures, the story needs: ${needs.slice(0, 4).join('; ')}. Propose each from the story (and any picture the person gave), save it, then ask again.` };
        if (!args.include?.length && !Array.isArray(args.kinds)) args.kinds = ['cast', 'location', 'state'];
      }
      if ((args.wave === 'storyboards' || args.wave === 'output') && action !== 'read' && ctx.checkIdentities) {
        const idCheck = await allIdentitiesNeeds(ctx, args.project_id, args.workspace_id).catch(() => ({ cast: [], locations: [], needs: [], ready: true }));
        if ((idCheck.cast.length > 0 || idCheck.locations.length > 0) && !idCheck.ready) {
          return {
            ready: false,
            needs: idCheck.needs,
            tell: `Before moving to storyboards or final output movement, every cast and location node must have a locked identity picture: ${idCheck.needs.slice(0, 5).join(', ')}. Show and lock each identity picture first (fill_fields explore -> media link), then ask again.`,
          };
        }
      }
      if (grounding_video && action !== 'read') {
        if (args.wave !== 'output') throw new Error('grounding_video_needs_output_wave');
        await groundMedia(ctx, { project_id: args.project_id, node: grounding_video.time_point, slot: 'grounding_media', media_id: grounding_video.media_id });
      }
      const out = action === 'read' ? await mw(ctx, 'read_wave', waveReadArgs(args)) : await mw(ctx, 'request_wave_approval', { ...args, idempotency_key: ctx.idempotencyKey() });
      const card = waveCard(out);
      const run = action === 'read' ? null : await runWaveNow(ctx, out, args.project_id);
      return run ? { ...card, run } : card;
    },
  },
  {
    name: 'review',
    description: 'results: the wave as one list, one total. submit: keep or redo each item; only rejected items are redone, as one wave that runs at once. Video only after the storyboard is approved. REVIEW ASSIST: judge each item vs verbatim text, sheets, style reference, continuity, final_prompt; advise keep or redo; the person decides, never auto-keep.',
    params: obj({ action: { type: 'string', enum: ['results', 'submit'] }, project_id: PID_NOTE,
      wave_id: { type: 'string', pattern: '^wave_[0-9a-f]{32}$' },
      keep_all_clean: { type: 'boolean' },
      decisions: { type: 'array', maxItems: 500,
        items: obj({ item: { type: 'string', maxLength: 200 }, decision: { type: 'string', enum: ['keep', 'redo'] }, note: { type: 'string', maxLength: 500 } }, ['item', 'decision']) } }, ['action']),
    async handler(ctx, a) {
      const project_id = needProject(ctx, a);
      if (!a.wave_id) throw new Error('wave_id_required');
      if (a.action === 'results') {
        if (a.decisions !== undefined) throw new Error('decisions_only_for_submit');
        return mw(ctx, 'review_results', { project_id, wave_id: a.wave_id });
      }
      if (!a.decisions?.length && !a.keep_all_clean) throw new Error('decisions_required');
      if (a.decisions?.length && new Set(a.decisions.map(d => d.item)).size !== a.decisions.length) throw new Error('duplicate_item');
      const out = await mw(ctx, 'submit_review', clean({ project_id, wave_id: a.wave_id, decisions: a.decisions, keep_all_clean: a.keep_all_clean }));
      // When all reviewed storyboard frames of a board are kept (0 rejected), record the board's storyboard approval on the server so video clips can run next.
      if (out && typeof out === 'object' && !out.approve && (!a.decisions?.length || a.decisions.every(d => d.decision === 'keep')) && typeof ctx.approveStoryboard === 'function') {
        const wsId = out.workspace_id ?? (await activeWorkspaceId(ctx, project_id).catch(() => null));
        const boards = [...new Set((a.decisions ?? []).map(d => String(d?.item ?? '').split(':')[0]).filter(b => /^board_[a-z0-9_]+$/i.test(b)))];
        const approvedBoards = [];
        for (const board of boards) {
          const app = await ctx.approveStoryboard({ project_id, workspace_id: wsId, board }).catch(() => null);
          if (app?.approved) approvedBoards.push(board);
        }
        if (approvedBoards.length) return { ...out, storyboard_approved: true, approved_boards: approvedBoards };
      }
      // A redo wave runs at once, like every wave; its cost is information (cost_info).
      if (out && typeof out === 'object' && out.approve) {
        const run = await runWaveNow(ctx, out, project_id);
        return { ...out, ...waveCard(out), ...(run ? { run } : {}) };
      }
      return out;
    },
  },
  {
    name: 'read_skill',
    description: 'Story Atom and Morpheus Wire guides. Studio skills load with skill.',
    params: obj({ name: SKILL_NAME_SCHEMA(), skill: { type: 'string', description: 'morpheus-skills name (none lists all).' },
      offset: { type: 'integer' }, length: { type: 'integer' } }, ['name']),
    handler: (ctx, a) => readSkill(ctx, a.name, a.offset, a.length, a.skill),
  },
  {
    name: 'states',
    description: 'Once the graph is complete, suggest looks per character in plain words; the person chooses. Never read ids aloud.',
    params: obj({ action: { type: 'string', enum: ['list', 'suggest', 'accept', 'decline', 'confirm', 'drop', 'add', 'swap'] }, project_id: PID_NOTE,
      suggestions: { type: 'array', items: { type: ['integer', 'string'] }, maxItems: 50 },
      decide: { type: 'boolean' },
      states: { type: 'array', items: { type: 'string', maxLength: 100 }, maxItems: 50 },
      state: { type: 'string', maxLength: 100 },
      of_node: { type: 'string', pattern: NODE_ID, maxLength: 160, description: 'Target id (add).' },
      differences: { type: 'string', minLength: 1, maxLength: 500 },
      time_points: { type: 'array', items: { type: 'string', maxLength: 60 }, maxItems: 200, description: 'Required for add.' } }, ['action']),
    handler: (ctx, a) => sa(ctx, 'story_atom_states', clean({ ...a, project_id: needProject(ctx, a) })),
  },
  // TODO(editor/comic): studio/editor.mjs only exposes HTTP routes and askOpus, and studio/comic.mjs only HTTP routes;
  // no chat-callable functions exist yet. Add editor/comic tools here once they export them.
];
/** Base tools plus the skill modules' tools; a skill module's tool replaces a base tool of the same name. */
export function mergeToolLists(base, skill) {
  const names = new Set(skill.map(t => t.name));
  return [...base.filter(t => !names.has(t.name)), ...skill];
}
export const TOOLS = mergeToolLists(BASE_TOOLS, CHAT_SKILL_TOOLS);
function SKILL_NAME_SCHEMA() { return { type: 'string', enum: Object.keys(SKILLS) }; }

const byName = new Map(TOOLS.map(t => [t.name, t]));

/** Function-tool format (the OpenAI caller flattens it for the Responses API). */
// Tools kept out of the model list (none today: review is the chat's own walk of a finished wave, EJ run NK-20261026).
export const MODEL_HIDDEN = new Set([]);
// The size limits of the arguments (lengths, counts, ranges) stay in each tool's own check (validateArgs) and are left out of what the
// model is sent, so the tool list stays within the chat cap (12,500): a call past a limit comes back with the limit named.
const SIZE_KEYS = new Set(['maxLength', 'minLength', 'maxItems', 'minItems', 'minimum', 'maximum']);
const withoutSizes = schema => JSON.parse(JSON.stringify(schema), (k, v) => (v && typeof v === 'object' && !Array.isArray(v)
  ? Object.fromEntries(Object.entries(v).filter(([key]) => !SIZE_KEYS.has(key))) : v));
export const modelTools = (tools = TOOLS.filter(t => !MODEL_HIDDEN.has(t.name))) => tools.map(t => ({ type: 'function', function: { name: t.name, description: t.description, parameters: withoutSizes(t.params) } }));

// The tools each NOW phase can use (N30). A phase sends only its own list plus ANY_PHASE; a phase that is not listed here (or no phase)
// sends every model tool. The phase keys are the ones chat.mjs phaseKey returns. runTool still runs any tool by name.
const ANY_PHASE = ['graph_note', 'graph_find', 'projects', 'skill', 'read_skill'];
// The workspace too (EJ order: what we make, its scope and shape are set first, even while the story builds).
const GRAPH_TOOLS = ['cover', 'fill_fields', 'graph_node', 'build_graph_status', 'workspace'];
const BUILD_TOOLS = ['build_graph', 'build_graph_status'];
const PHASE_ONLY = {
  // build_graph_status too: a build started in this turn is read by the next call of the same turn (the phase is read once per turn).
  STORY: ['add_source', 'build_graph', 'build_graph_status', 'fill_fields', 'workspace', 'graph_node', 'graph_window'],
  UNFINISHED: [...GRAPH_TOOLS, 'build_graph'],
  STOPPED: ['add_source', 'build_graph', 'build_graph_status', 'fill_fields'],
  GRAPH_WAIT: GRAPH_TOOLS,
  GRAPH_BUILD: GRAPH_TOOLS,
};
// Phases after a finished graph: every tool except the build tools.
const PHASE_WITHOUT = { FINISHED: BUILD_TOOLS, COVER: BUILD_TOOLS };
/** The model tools for a NOW phase key (see chat.mjs phaseKey); the same list as modelTools() when the phase is unknown. */
export function toolsFor(phase, tools = TOOLS) {
  const visible = tools.filter(t => !MODEL_HIDDEN.has(t.name));
  if (PHASE_ONLY[phase]) {
    const names = new Set([...PHASE_ONLY[phase], ...ANY_PHASE]);
    return visible.filter(t => names.has(t.name));
  }
  if (PHASE_WITHOUT[phase]) return visible.filter(t => !PHASE_WITHOUT[phase].includes(t.name));
  return visible;
}

/** One stderr line for a failed call (argument text is never logged). ctx.logLine injects the sink; tests use it. */
function logFailure(ctx, tool, step, error, extra = {}) {
  logLine(chatToolFailure({ tool, step, error, project: ctx.project, user: ctx.person?.id, ...extra }), ctx.logLine);
}

/** Runs one model tool call: parse, validate, then the handler against a guarded ctx. Never throws. */
export async function runTool(ctx, name, rawArgsJson, tools = TOOLS) {
  const tool = tools === TOOLS ? byName.get(name) : tools.find(t => t.name === name);
  if (!tool) { logFailure(ctx, name, 'lookup', 'unknown_tool'); return { ok: false, data: { error: 'unknown_tool' } }; }
  let args;
  try { args = typeof rawArgsJson === 'string' ? (rawArgsJson.trim() ? JSON.parse(rawArgsJson) : {}) : (rawArgsJson ?? {}); }
  catch { logFailure(ctx, name, 'parse', 'invalid_json_arguments'); return { ok: false, data: { error: 'invalid_json_arguments' } }; }
  // A Studio skill name read with read_skill is that skill's steps (live: "read_skill pre-graph" failed and cost the turn a call).
  if (name === 'read_skill' && tools === TOOLS && CHAT_SKILL_NAMES.includes(args?.name)) return runTool(ctx, 'skill', JSON.stringify({ action: 'load', name: args.name }), tools);
  // And the other way: a guide name (story-atom, morpheus-...) loaded with the skill tool is read with read_skill.
  if (name === 'skill' && tools === TOOLS && args?.action === 'load' && !CHAT_SKILL_NAMES.includes(args?.name) && Object.hasOwn(SKILLS, args?.name ?? '')) return runTool(ctx, 'read_skill', JSON.stringify({ name: args.name }), tools);
  if (name === 'skill' && tools === TOOLS && args?.action === 'load' && /^morpheus_/i.test(String(args?.name ?? ''))) return runTool(ctx, 'read_skill', JSON.stringify({ name: 'morpheus-skills', skill: args.name }), tools);
  if (name === 'read_skill' && tools === TOOLS && /^morpheus_/i.test(String(args?.name ?? ''))) return runTool(ctx, 'read_skill', JSON.stringify({ name: 'morpheus-skills', skill: args.name }), tools);
  const v = validateArgs(tool.params, args);
  if (!v.ok) { logFailure(ctx, name, 'validate', 'invalid_arguments: ' + v.errors.slice(0, 3).join('; ')); return { ok: false, data: { error: 'invalid_arguments', errors: v.errors } }; }
  try { return { ok: true, data: await tool.handler(guardCtx(ctx), args) }; }
  catch (error) {
    logFailure(ctx, name, 'handler', error.message || 'tool_error', { status: error.status, body: errorBody(error) });
    return { ok: false, data: { error: error.message || 'tool_error' } };
  }
}
