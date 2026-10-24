// The Studio chat's own tool registry. The model sees only these tools (small schemas, short descriptions); each one maps
// to fixed Story Atom / Morpheus calls built here. Nothing that approves, executes or deletes is reachable: the person
// approves spending on the approval card in the chat (their own click, server routes the model cannot call), and a
// pregraph waits for their Approve button.
//   ctx: { person, project, sa(name,args), morpheus(native,args), startPregraph(args), pregraphView(run_id), store,
//          readSkill(name, offset, length), idempotencyKey(), requestImage(args),
//          graphNote: { status(project), resume(project), inbox(project, {kind, text, name}) -> {id, status} } }
import { existsSync, readdirSync, readFileSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

// ---------------------------------------------------------------- skills
const rootOf = (envName, rel) => envName ? path.resolve(envName) : fileURLToPath(new URL(rel, import.meta.url));
const SA_ROOT = rootOf(process.env.STUDIO_SKILL_ROOT_SA, '../../../storyatom/storyatom-cloud-mcp/skill/');
const MW_ROOT = rootOf(process.env.STUDIO_SKILL_ROOT_MW, '../../morpheus-cloud-mcp/');
// The chat's own short guides for the two Story Atom skills it runs (pre-graph, graph note).
const CHAT_ROOT = fileURLToPath(new URL('./chat-skills/', import.meta.url));

function discoverSkills() {
  const out = {
    'pre-graph': path.join(CHAT_ROOT, 'pre-graph.md'),
    'graph-note': path.join(CHAT_ROOT, 'graph-note.md'),
    'story-atom': path.join(SA_ROOT, 'SKILL.md'),
    'story-atom-loop': path.join(SA_ROOT, 'LOOP.md'),
    'story-atom-add-source': path.join(SA_ROOT, 'ADD-SOURCE.md'),
    'morpheus-agents': path.join(MW_ROOT, 'AGENTS.md'),
  };
  let dirs = [];
  try { dirs = readdirSync(path.join(MW_ROOT, 'skills'), { withFileTypes: true }).filter(d => d.isDirectory()).map(d => d.name).sort(); } catch { /* no skills folder */ }
  // Hyphen directories first, so a colliding underscore draft takes the '-draft' suffix.
  dirs.sort((a, b) => Number(a.includes('_')) - Number(b.includes('_')) || a.localeCompare(b));
  for (const dir of dirs) {
    const file = path.join(MW_ROOT, 'skills', dir, 'SKILL.md');
    if (!existsSync(file)) continue;
    const base = dir.replace(/_/g, '-');
    out[base in out ? base + '-draft' : base] = file;
  }
  return out;
}
export const SKILLS = discoverSkills();

/** One slice of a skill file: { name, content, offset, total_characters, next_offset|null }. */
export function readSkillFile(name, offset = 0, length = 8000) {
  const file = Object.hasOwn(SKILLS, name) ? SKILLS[name] : null;
  let text;
  try { if (!file) throw new Error('unknown'); text = readFileSync(file, 'utf8'); } catch { throw new Error('skill_unavailable'); }
  const from = Math.max(0, Math.floor(Number(offset) || 0));
  const size = Math.min(12000, Math.max(1, Math.floor(Number(length) || 8000)));
  const end = Math.min(text.length, from + size);
  return { name, content: text.slice(from, end), offset: from, total_characters: text.length, next_offset: end < text.length ? end : null };
}

// ---------------------------------------------------------------- guard
/** Service tools the registry may never reach: approvals, manual pregraph steps, paid execution, graph writes, reopen. */
export const FORBIDDEN = new Set([
  'story_atom_approval', 'story_atom_approve', 'story_atom_press', 'get_approval_state', 'story_atom_submit', 'story_atom_next', 'story_atom_start',
  'execute_provider_job', 'prepare_provider_job', 'morpheus_execute_provider_job', 'morpheus_prepare_provider_job',
  'save_graph', 'write_document', 'reopen_stage',
  'approve_wave', 'morpheus_approve_wave', 'confirm_wave', 'morpheus_confirm_wave', 'execute_wave', 'morpheus_execute_wave',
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
export function unwrap(result) {
  if (result?.isError) throw new Error((result.content || []).map(c => c.text).filter(Boolean).join(' ') || 'tool_error');
  if (result?.structuredContent !== undefined && result.structuredContent !== null) return result.structuredContent;
  const text = (result?.content || []).filter(c => c.type === 'text').map(c => c.text).join('\n');
  try { return JSON.parse(text); } catch { return text ? { text } : {}; }
}
const clean = o => Object.fromEntries(Object.entries(o).filter(([, v]) => v !== undefined && v !== null));
const needProject = (ctx, args) => {
  const id = args.project_id ?? ctx.project;
  if (!id) throw new Error('project_id_required: open a project or pass project_id');
  return id;
};
const sa = async (ctx, name, args) => unwrap(await ctx.sa(name, args));
const mw = async (ctx, native, args) => unwrap(await ctx.morpheus(native, args));
const fail = (status, message) => Object.assign(new Error(message), { status });

/** Story Atom's project list merged with the Studio's own display names and archive flags. */
export function mergeProjects(saList, storeMap = {}) {
  return (saList || []).map((p, added_rank) => {
    const own = storeMap[p.project_id] || {};
    return {
      project_id: p.project_id, name: own.name || p.name || p.project_id, source_name: p.source_name ?? p.name ?? null,
      cover_media_id: p.cover_media_id ?? null, archived: Boolean(own.archived),
      added_rank, created_at: own.created_at ?? null, opened_at: own.opened_at ?? null,
    };
  });
}
export async function listMerged(ctx) {
  const list = await sa(ctx, 'story_atom_projects', { action: 'list' });
  return mergeProjects(list.projects, await ctx.store.getProjects(ctx.person.id));
}

const PID = { type: 'string', pattern: '^project_[a-z0-9_]{1,160}$' };
const PID_NOTE = { ...PID, description: 'Defaults to the open project.' };
const ATTACHED = { type: 'boolean', description: 'Use the script the person attached in this chat, exactly as attached.' };
/** The person's attached script for the open project; the model never copies it. */
async function attachedSource(ctx) {
  const source = ctx.project ? await ctx.store.getSource(ctx.person.id, ctx.project) : null;
  if (!source?.text) throw new Error('no_attached_script');
  return source;
}
/**
 * A wave as the chat sees it: compact (so it is stored with the message and the card survives a reload) with the
 * binding the approval card needs. The ticket that approves it never exists here: the server mints it on the card.
 */
export function waveCard(out) {
  const d = out && typeof out === 'object' ? out : { result: out };
  const a = d.approve && typeof d.approve === 'object' ? d.approve : null;
  const items = Array.isArray(d.items) ? d.items : null;
  return clean({
    wave_id: d.wave_id ?? a?.wave_id, workspace_id: d.workspace_id ?? a?.workspace_id, wave: d.wave, title: d.title, state: d.state ?? d.status,
    estimate_credits: d.estimate_credits ?? a?.estimate_credits, unit: d.unit, unrouted: d.unrouted, items: items ? items.length : undefined,
    approve: a ? { project_id: a.project_id, workspace_id: a.workspace_id, wave_id: a.wave_id, manifest_hash: a.manifest_hash, expected_version: a.expected_version, estimate_credits: a.estimate_credits } : undefined,
    result: d.result,
    note: a ? 'The person approves on the card shown in the chat. You cannot approve, and a chat reply is not approval.' : undefined,
  });
}
/** A Graph Note loop as the chat sees it: which level runs, which are done or waiting, and where each inbox item is. */
export function graphNoteCard(s) {
  const d = s && typeof s === 'object' ? s : {};
  const levels = list => [...new Set((Array.isArray(list) ? list : []).map(x => x?.level).filter(Number.isInteger))].sort((x, y) => x - y);
  return clean({
    started: d.started, running: d.running, current_level: d.current_level ?? null,
    completed_levels: levels(d.completed), queued_levels: levels(d.queue), failed_levels: levels(d.failed),
    inbox: Array.isArray(d.inbox) ? d.inbox.slice(-5).map(i => clean({ id: i.id, kind: i.kind, status: i.status, levels: i.levels })) : undefined,
  });
}
/** Where a pre-graph run is, in the skill's own step names: Time Graph, Binding, then Graph Note. */
export function pipelineStep(v, events = []) {
  if (v?.status === 'awaiting_approval') return 'waiting_for_approve';
  if (v?.mvg) return 'graph_note';
  const types = new Set((events || []).map(e => e?.type));
  if (types.has('stage2_mode') || types.has('binding_write')) return 'binding';
  return v?.status === 'running' ? 'time_graph' : v?.status;
}
const obj = (properties, required) => ({ type: 'object', properties, ...(required ? { required } : {}), additionalProperties: false });

// ---------------------------------------------------------------- tools
export const TOOLS = [
  {
    name: 'projects',
    description: 'List, open, create, rename, archive or unarchive the person\'s projects. Rename sets the Studio display name only.',
    params: obj({ action: { type: 'string', enum: ['list', 'open', 'create', 'rename', 'archive', 'unarchive'] }, project_id: PID_NOTE,
      name: { type: 'string', maxLength: 120 }, include_archived: { type: 'boolean' } }, ['action']),
    async handler(ctx, a) {
      if (a.action === 'list') {
        const all = await listMerged(ctx);
        return { projects: a.include_archived ? all : all.filter(p => !p.archived) };
      }
      if (a.action === 'create') {
        if (!a.name || !a.name.trim()) throw new Error('name_required');
        return sa(ctx, 'story_atom_projects', { action: 'create', name: a.name.trim() });
      }
      const project_id = needProject(ctx, a);
      if (a.action === 'open') return sa(ctx, 'story_atom_projects', { action: 'open', project_id });
      if (!(await listMerged(ctx)).some(p => p.project_id === project_id)) throw fail(404, 'not_found');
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
    name: 'add_source',
    description: 'Add source text to a project. For a script the person attached, pass attached: true instead of text.',
    params: obj({ project_id: PID_NOTE, text: { type: 'string', minLength: 1, maxLength: 600000 }, attached: ATTACHED }),
    async handler(ctx, a) {
      const project_id = needProject(ctx, a);
      const text = a.attached ? (await attachedSource(ctx)).text : a.text;
      if (!text) throw new Error('text_or_attached_required');
      const out = await sa(ctx, 'story_atom_add_source', { project_id, text });
      return { ...(out && typeof out === 'object' ? out : { result: out }), note: 'To graph it, call build_graph with project_id; the person must approve.' };
    },
  },
  {
    name: 'graph_find',
    description: 'Search the project graph.',
    params: obj({ project_id: PID_NOTE, query: { type: 'string', maxLength: 300 }, kind: { type: 'string', maxLength: 60 }, level: { type: 'string', maxLength: 60 },
      from: { type: 'integer', minimum: 0 }, to: { type: 'integer', minimum: 0 } }),
    handler: (ctx, a) => sa(ctx, 'story_atom_find', clean({ ...a, project_id: needProject(ctx, a) })),
  },
  {
    name: 'graph_node',
    description: 'Read one graph node.',
    params: obj({ project_id: PID_NOTE, node: { type: 'string', minLength: 1, maxLength: 200 } }, ['node']),
    handler: (ctx, a) => sa(ctx, 'story_atom_node', { project_id: needProject(ctx, a), node: a.node }),
  },
  {
    name: 'graph_window',
    description: 'Read a range of time points, from to to.',
    params: obj({ project_id: PID_NOTE, from: { type: 'integer', minimum: 0 }, to: { type: 'integer', minimum: 0 } }, ['from', 'to']),
    handler: (ctx, a) => sa(ctx, 'story_atom_window', { project_id: needProject(ctx, a), from: a.from, to: a.to }),
  },
  {
    name: 'graph_flags',
    description: 'Read the project\'s open flags.',
    params: obj({ project_id: PID_NOTE }),
    handler: (ctx, a) => sa(ctx, 'story_atom_flags', { project_id: needProject(ctx, a) }),
  },
  {
    name: 'build_graph',
    description: "Pre-graph skill (Time Graph, then Binding; Graph Note follows). attached: true builds the open project from the attached script; or name + verbatim text for a new project; or project_id. Waits for the person's Approve press.",
    params: obj({ name: { type: 'string', minLength: 1, maxLength: 160 }, text: { type: 'string', minLength: 1, maxLength: 600000 }, attached: ATTACHED, project_id: PID }),
    async handler(ctx, a) {
      let args;
      if (a.attached && ctx.project && !a.name && a.project_id === undefined) {
        // The open project is the person's: its script goes into it (once), and the graph is built there, never in a copy.
        const source = await attachedSource(ctx);
        const overview = await sa(ctx, 'story_atom_projects', { action: 'open', project_id: ctx.project });
        if (!(Number(overview?.time_points) > 0)) await sa(ctx, 'story_atom_add_source', { project_id: ctx.project, text: source.text });
        args = { project_id: ctx.project };
      } else if (a.attached) {
        const source = await attachedSource(ctx);
        args = { name: a.name || source.name, text: source.text };
      } else if (a.text !== undefined || a.name !== undefined) {
        if (!a.name || !a.text) throw new Error('name_and_text_required');
        args = { name: a.name, text: a.text };
      } else args = { project_id: needProject(ctx, a) };
      const r = await ctx.startPregraph(args);
      return { run_id: r.run_id, project_id: r.project_id, status: 'awaiting_approval', note: 'Waiting for the person to press Approve. It does not start until they do.' };
    },
  },
  {
    name: 'build_graph_status',
    description: 'Status of a build_graph run.',
    params: obj({ run_id: { type: 'string', minLength: 1, maxLength: 80 } }, ['run_id']),
    async handler(ctx, a) {
      const v = await ctx.pregraphView(a.run_id);
      const events = v.events || v.latest || [];
      const project_id = v.project_id ?? v.project;
      const graph_note = v.mvg && ctx.graphNote ? graphNoteCard(await ctx.graphNote.status(project_id).catch(() => null)) : undefined;
      return clean({ run_id: v.run_id ?? v.id, project_id, status: v.status, step: pipelineStep(v, events), result: v.result, started: v.started, finished: v.finished, latest: events.slice(-3), graph_note });
    },
  },
  {
    name: 'graph_note',
    description: "Graph Note skill, after the person approved a graph build: status, resume, or send their story note (or added source text, or attached: true) to its inbox. During the build the note waits and goes in first.",
    params: obj({ action: { type: 'string', enum: ['status', 'resume', 'note', 'add_source'] }, project_id: PID_NOTE,
      text: { type: 'string', minLength: 1, maxLength: 600000 }, attached: ATTACHED, name: { type: 'string', maxLength: 200 } }, ['action']),
    async handler(ctx, a) {
      const project_id = needProject(ctx, a);
      if (a.action === 'status') return graphNoteCard(await ctx.graphNote.status(project_id));
      if (a.action === 'resume') return graphNoteCard(await ctx.graphNote.resume(project_id));
      let text = a.text, name = a.name;
      if (a.action === 'add_source' && a.attached) { const source = await attachedSource(ctx); text = source.text; name = name || source.name; }
      if (!text || !text.trim()) throw new Error('text_required');
      const out = await ctx.graphNote.inbox(project_id, clean({ kind: a.action === 'note' ? 'note' : 'source', text, name }));
      return { ...graphNoteCard(out.status), inbox_id: out.id, queued: out.queued === true,
        note: out.queued ? 'Saved. It goes in as soon as the first version of the graph is ready.' : 'Saved. It goes into the graph shortly.' };
    },
  },
  {
    name: 'workspace',
    description: 'List, create or select a workspace (an output plan over time points).',
    params: obj({ action: { type: 'string', enum: ['list', 'create', 'select'] }, project_id: PID_NOTE, workspace_id: { type: 'string', maxLength: 100 },
      name: { type: 'string', maxLength: 120 }, output: { type: 'string', enum: ['film', 'trailer', 'social', 'comic', 'music_video'] },
      time_points: { type: 'array', items: { type: 'string', maxLength: 40 }, maxItems: 500 } }, ['action']),
    handler: (ctx, a) => sa(ctx, 'story_atom_workspace', clean({ ...a, project_id: needProject(ctx, a) })),
  },
  {
    name: 'media',
    description: 'List a project\'s media, or get a delivery link for one media_id.',
    params: obj({ action: { type: 'string', enum: ['list', 'delivery'] }, project_id: PID_NOTE, media_id: { type: 'string', pattern: '^media_[0-9a-f]{32}$' },
      limit: { type: 'integer', minimum: 1, maximum: 100 }, offset: { type: 'integer', minimum: 0 } }, ['action']),
    async handler(ctx, a) {
      const { action, ...rest } = a;
      const args = clean({ ...rest, project_id: needProject(ctx, a) });
      if (action === 'delivery') { if (!a.media_id) throw new Error('media_id_required'); return mw(ctx, 'get_media_delivery', args); }
      return mw(ctx, 'list_media', args);
    },
  },
  {
    name: 'wave',
    description: 'Estimate a generation wave, request the person\'s approval for it, or read it. The person approves on the card shown in the chat.',
    params: obj({ action: { type: 'string', enum: ['estimate', 'request_approval', 'read'] }, project_id: PID_NOTE, workspace_id: { type: 'string', maxLength: 100 },
      wave: { type: 'string', enum: ['references', 'cover', 'storyboards', 'output', 'rebuild'] }, wave_id: { type: 'string', pattern: '^wave_[0-9a-f]{32}$' },
      include: { type: 'array', items: { type: 'string', maxLength: 100 }, maxItems: 200 }, exclude: { type: 'array', items: { type: 'string', maxLength: 100 }, maxItems: 200 } }, ['action']),
    async handler(ctx, a) {
      const { action, ...rest } = a;
      const args = clean({ ...rest, project_id: needProject(ctx, a) });
      if (action === 'estimate') return mw(ctx, 'estimate_wave', args);
      const out = action === 'read' ? await mw(ctx, 'read_wave', args) : await mw(ctx, 'request_wave_approval', { ...args, idempotency_key: ctx.idempotencyKey() });
      return waveCard(out);
    },
  },
  {
    name: 'read_skill',
    description: 'Load a procedure guide before using it. Load only what the task needs.',
    params: obj({ name: SKILL_NAME_SCHEMA(), offset: { type: 'integer', minimum: 0 }, length: { type: 'integer', minimum: 1, maximum: 12000 } }, ['name']),
    handler: (ctx, a) => ctx.readSkill(a.name, a.offset, a.length),
  },
  {
    name: 'generate_image',
    description: 'Ask to make one image (GPT Image 2.5) from a prompt, optionally from reference media. It shows a card with the cost; nothing is made or spent until the person presses Approve on it.',
    params: obj({ project_id: PID_NOTE, prompt: { type: 'string', minLength: 1, maxLength: 5000 },
      aspect_ratio: { type: 'string', enum: ['auto', '1:1', '3:2', '2:3', '4:3', '3:4', '16:9', '9:16', '21:9'] },
      resolution: { type: 'string', enum: ['1k', '2k'] }, quality: { type: 'string', enum: ['medium', 'high'] },
      reference_media_ids: { type: 'array', items: { type: 'string', pattern: '^media_[0-9a-f]{32}$' }, maxItems: 4 } }, ['prompt']),
    async handler(ctx, a) {
      const v = await ctx.requestImage({ ...a, project_id: needProject(ctx, a) });
      return { image_id: v.image_id, status: v.status, estimate_credits: v.estimate_credits, resolution: v.resolution, quality: v.quality,
        note: 'Waiting for the person to press Approve on the image card. Nothing is made or spent until they do; you cannot approve.' };
    },
  },
  // TODO(editor/comic): studio/editor.mjs only exposes HTTP routes and askOpus, and studio/comic.mjs only HTTP routes;
  // no chat-callable functions exist yet. Add editor/comic tools here once they export them.
];
function SKILL_NAME_SCHEMA() {
  const names = Object.keys(SKILLS);
  return names.length ? { type: 'string', enum: names } : { type: 'string', maxLength: 80 };
}

const byName = new Map(TOOLS.map(t => [t.name, t]));

/** xAI / OpenAI function-tool format. */
export const modelTools = (tools = TOOLS) => tools.map(t => ({ type: 'function', function: { name: t.name, description: t.description, parameters: t.params } }));

/** Runs one model tool call: parse, validate, then the handler against a guarded ctx. Never throws. */
export async function runTool(ctx, name, rawArgsJson, tools = TOOLS) {
  const tool = tools === TOOLS ? byName.get(name) : tools.find(t => t.name === name);
  if (!tool) return { ok: false, data: { error: 'unknown_tool' } };
  let args;
  try { args = typeof rawArgsJson === 'string' ? (rawArgsJson.trim() ? JSON.parse(rawArgsJson) : {}) : (rawArgsJson ?? {}); }
  catch { return { ok: false, data: { error: 'invalid_json_arguments' } }; }
  const v = validateArgs(tool.params, args);
  if (!v.ok) return { ok: false, data: { error: 'invalid_arguments', errors: v.errors } };
  try { return { ok: true, data: await tool.handler(guardCtx(ctx), args) }; }
  catch (error) { return { ok: false, data: { error: error.message || 'tool_error' } }; }
}
