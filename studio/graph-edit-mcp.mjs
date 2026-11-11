// MCP-backed Graph Edit, Enrichment, and Media Skill Dispatchers for Cloud Studio.
// Delegates all graph operations and enrichment strictly to Story Atom MCP tools.
import { mkdir, readFile, writeFile, rename as fsRename } from 'node:fs/promises';
import path from 'node:path';
import { sa } from './tool-helpers.mjs';
import { runTool, validateArgs } from './tools.mjs';

const env = process.env;
export const CONFIG = {
  provider: (env.PREGRAPH_PROVIDER || 'openai') === 'openai' ? 'openai' : 'replicate',
  replicateToken: env.REPLICATE_API_TOKEN || '',
  openaiKey: env.OPENAI_API_KEY || '',
  openaiBase: (env.OPENAI_BASE_URL || 'https://api.openai.com/v1').replace(/\/+$/, ''),
};

export function providerReady(config = CONFIG) {
  const name = config.provider === 'openai' ? 'OPENAI_API_KEY' : 'REPLICATE_API_TOKEN';
  return (config.provider === 'openai' ? config.openaiKey : config.replicateToken) ? { ok: true } : { ok: false, missing_key_name: name };
}

export const statusOf = r => r.blocked && r.abort ? 'failed' : r.done
  ? r.graph_status === 'satisfied' ? 'done' : r.graph_status === 'empty' ? 'graph_missing' : 'graph_unverified'
  : r.needs_repair ? 'needs_repair' : r.stage1_done ? 'stage1_done' : r.blocked ? 'blocked' : 'stopped';

export function fileStateStore(dir, project) {
  const file = path.join(dir, project + '.json');
  return {
    file,
    async load() { try { return JSON.parse(await readFile(file, 'utf8')); } catch { return null; } },
    async save(state) { await mkdir(dir, { recursive: true }); const tmp = file + '.tmp'; await writeFile(tmp, JSON.stringify(state, null, 1), 'utf8'); await fsRename(tmp, file); },
  };
}

export async function callModel() {
  throw new Error('pregraph_model_moved_to_story_atom');
}

export async function stage1Windows() {
  return { windows: [], calls: [], summary: { calls: 0, failed: 0, time_points: 0 } };
}

// ---------------------------------------------------------------- Graph Enrichment (MCP-backed)
const enrichInvalid = () => Object.assign(new Error('invalid_request'), { code: 'invalid_request' });
const enrichSleepFor = (ms, signal) => new Promise(resolve => {
  const t = setTimeout(resolve, ms);
  signal?.addEventListener('abort', () => { clearTimeout(t); resolve(); }, { once: true });
});
const enrichTransient = e => !e?.rpcError && e?.status !== 401 && e?.status !== 403 && e?.name !== 'AbortError';

export const shouldAutostartEnrichment = ({ status, env: e = {} } = {}) => status === 'done' && e.GRAPH_ENRICH_AUTOSTART !== '0';

export async function startEnrichment({ client, project_id, force = false, report = () => undefined, signal, pollMs = 5000, sleep = enrichSleepFor,
  outageMs = 60000, graceMs = 30000, maxResumes = 3, now = Date.now } = {}) {
  if (!client || typeof client.call !== 'function' || typeof project_id !== 'string' || !project_id) throw enrichInvalid();
  const startArgs = { project_id, ...(force ? { force: true } : {}) };
  const started = await client.call('story_atom_enrich_start', startArgs);
  let run = started?.run;
  if (!run) throw new Error('story_atom_enrich_start: no run');
  report({ type: 'enrich_started', run, status: started.status ?? 'running' });
  const already = started.status === 'done' && !force;
  let downSince = null, resumes = 0, stage = null;
  for (;;) {
    if (signal?.aborted) return { status: 'stopped', run, enrichment: null };
    let r;
    try { r = (await client.call('story_atom_run', { run })) ?? {}; }
    catch (error) {
      if (signal?.aborted) continue;
      if (!enrichTransient(error)) throw error;
      if (downSince === null) { downSince = now(); report({ type: 'enrich_unreachable', run, reason: String(error?.message ?? error).slice(0, 200) }); }
      if (now() - downSince >= outageMs) throw new Error('story_atom_unreachable: ' + String(error?.message ?? error).slice(0, 200));
      await sleep(Math.min(pollMs, 5000), signal);
      continue;
    }
    if (downSince !== null) { report({ type: 'enrich_back', run, down_ms: now() - downSince }); downSince = null; }
    if (r.stage && r.stage !== stage) { stage = r.stage; report({ type: 'enrich_progress', stage }); }
    if (r.status === 'failed' && r.error === 'RUN_INTERRUPTED' && resumes < maxResumes) {
      resumes++;
      report({ type: 'enrich_interrupted', run, resume: resumes });
      await sleep(graceMs, signal);
      if (signal?.aborted) continue;
      const again = await client.call('story_atom_enrich_start', startArgs);
      if (!again?.run) throw new Error('story_atom_enrich_start: no run');
      run = again.run;
      report({ type: 'enrich_resumed', run, resume: resumes });
      continue;
    }
    if (r.status === 'failed') throw new Error(String(r.error?.message ?? r.error ?? 'enrichment_failed'));
    if (r.done && r.result?.blocked) return { status: 'blocked', run, enrichment: r.result?.enrichment ?? null, reason: r.result?.abort ?? r.result?.reason ?? null };
    if (r.done || r.status === 'done') return { status: 'done', run, enrichment: r.result?.enrichment ?? null, ...(already ? { already_done: true } : {}) };
    await sleep(pollMs, signal);
  }
}

export async function enrichmentStatus({ client, run } = {}) {
  if (!client || typeof client.call !== 'function' || typeof run !== 'string' || !run) throw enrichInvalid();
  const r = (await client.call('story_atom_run', { run })) ?? {};
  const status = r.status === 'failed' ? 'failed' : r.done || r.status === 'done' ? 'done' : 'running';
  return { status, run, enrichment: r.result?.enrichment ?? null, ...(status === 'failed' ? { error: String(r.error?.message ?? r.error ?? 'enrichment_failed') } : {}) };
}

export async function graphEnrichment({ ctx, action, force, project_id } = {}) {
  const project = project_id ?? ctx?.project;
  if (!ctx?.enrichment || typeof project !== 'string' || !project) throw enrichInvalid();
  if (action === 'start') return ctx.enrichment.start(project, { force: force === true });
  if (action === 'status') return ctx.enrichment.status(project);
  throw enrichInvalid();
}

// ---------------------------------------------------------------- Graph Edit (MCP-backed via story_atom_change)
// Mirrors Story Atom GRAPH_OPS (service/sa/graph-ops.mjs) exactly; graph-edit-ops.test.mjs is the copy-test tripwire.
export const OPS = ['rename', 'fold', 'nest', 'link', 'unlink', 'retire', 'move', 'place', 'alias', 'unalias', 'persona', 'unpersona'];
const LIVE = new Set(['awaiting_approval', 'running']);
const PLAN_MS = 30 * 60 * 1000;
const FILLER = new Set(['the', 'one', 'in', 'of', 'a', 'an']);
const norm = s => String(s ?? '').trim().toLowerCase();
const choose = names => (names.length <= 1 ? names.join('') : `${names.slice(0, -1).join(', ')} or ${names[names.length - 1]}`);
const keepInput = ({ op, node, target, name, relation, time_point, time_points, reason, pins, forms, physical, revealed_at, project_id }) => ({
  ...(op ? { op } : {}),
  ...(project_id !== undefined ? { project_id } : {}),
  ...(node !== undefined ? { node } : {}),
  ...(target !== undefined ? { target } : {}),
  ...(name !== undefined ? { name } : {}),
  ...(relation !== undefined ? { relation } : {}),
  ...(physical !== undefined ? { physical } : {}),
  ...(revealed_at !== undefined ? { revealed_at } : {}),
  ...(time_point !== undefined ? { time_point } : {}),
  ...(time_points !== undefined ? { time_points } : {}),
  ...(reason !== undefined ? { reason } : {}),
  ...(pins !== undefined ? { pins } : {}),
  ...(forms && typeof forms === 'object' && !Array.isArray(forms) ? { forms } : {}),
});

export const personTurns = async (ctx, project) => (await ctx.store.readChat(ctx.person.id, project)).filter(e => e?.role === 'user' && !e.notice).length;

async function building(ctx, project) {
  const b = (await ctx.activeBuild?.()) ?? null;
  return Boolean(b && b.project === project && LIVE.has(b.status));
}

function matchOption(options, choice) {
  if (typeof choice === 'number') return Number.isInteger(choice) ? options[choice] ?? null : null;
  const text = norm(choice);
  if (!text) return null;
  const exact = options.find(o => norm(o.label) === text);
  if (exact) return exact;
  const said = new Set(text.split(/[^a-z0-9]+/).filter(Boolean));
  const hits = options.filter(o => {
    const keys = norm(o.label).split(/[^a-z0-9]+/).filter(w => w && !FILLER.has(w));
    return keys.length > 0 && keys.every(w => said.has(w));
  });
  return hits.length === 1 ? hits[0] : null;
}

async function answerChoice(ctx, project, input) {
  const pending = await ctx.store.readGraphPlan(ctx.person.id, project);
  const live = pending?.kind === 'choice' && pending.op === input.op && Date.now() - pending.at <= PLAN_MS && (ctx?.external === true || (await personTurns(ctx, project)) > pending.turns);
  if (!live) throw new Error('no_pending_choice');
  const hit = matchOption(pending.options, input.choice);
  if (!hit) {
    const labels = pending.options.map(o => o.label);
    await ctx.store.writeGraphPlan(ctx.person.id, project, { ...pending, turns: await personTurns(ctx, project), at: Date.now() });
    return { again: { ask: `Which one do you mean: ${choose(labels)}?`, choices: labels } };
  }
  await ctx.store.writeGraphPlan(ctx.person.id, project, null);
  return { input: { ...pending.input, op: pending.op, pins: { ...(pending.input.pins ?? {}), [pending.role]: hit.node } } };
}

async function askChoice(ctx, project, a, out) {
  await ctx.store.writeGraphPlan(ctx.person.id, project, { kind: 'choice', op: a.op, role: out.role, options: out.options, input: keepInput(a), turns: await personTurns(ctx, project), at: Date.now() });
  return { ask: out.ask, choices: out.choices };
}

export async function graphEdit(input = {}) {
  const { ctx } = input;
  const resolvedOp = ctx?.external === true && input.op === 'merge' ? 'fold' : input.op;
  const hasForms = Boolean(input.forms && typeof input.forms === 'object' && !Array.isArray(input.forms));
  if (!resolvedOp && !hasForms) throw new Error('unknown_op');
  if (resolvedOp && !OPS.includes(resolvedOp)) throw new Error('unknown_op');
  // A staged draft is corrected under its own project id (audit #5): an explicit project_id names the graph to
  // edit (Story Atom still checks ownership); without one the open canonical project is edited as before.
  const project = typeof input.project_id === 'string' && /^project_[a-z0-9_]{1,160}$/.test(input.project_id) ? input.project_id : ctx?.project;
  if (!project) throw new Error('no_project');
  if (await building(ctx, project)) return { held: true, done: [], not_done: [], tell: "I'll make that change once the story is built." };
  let a = resolvedOp !== input.op ? { ...input, op: resolvedOp } : input;
  if (input.choice !== undefined && input.choice !== null) {
    const answer = await answerChoice(ctx, project, input).catch(e => (e?.message === 'no_pending_choice' ? null : Promise.reject(e)));
    if (answer?.again) return answer.again;
    a = answer ? { ...answer.input, ctx } : { ...a, choice: undefined };
  }
  let out;
  try {
    out = await sa(ctx, 'story_atom_change', { project_id: project, ...keepInput(a), confirm: a.confirm });
  } catch (e) {
    if (a.confirm === true && String(e?.message).startsWith('confirm_first')) {
      out = await sa(ctx, 'story_atom_change', { project_id: project, ...keepInput(a), confirm: false });
    } else throw e;
  }
  if (out?.options) return askChoice(ctx, project, a, out);
  return out?.plan ? { ...out, tell: 'Nothing has changed yet. Tell the person this plan in your words and ask "Shall I do that?"; it is applied only after their yes in their next message.' } : out;
}

// ---------------------------------------------------------------- Media & Reference Skill Dispatchers (over runTool)
const PROJECT = { type: 'string', pattern: '^project_[a-z0-9_]{1,160}$' };
const NODE = { type: 'string', pattern: '^[a-z][a-z0-9]*(_[a-z0-9]+)*$', maxLength: 160 };
const TIME_POINT = { type: 'string', pattern: '^time_point_[0-9a-z_]{1,60}$', maxLength: 80 };
const WAVE_ID = { type: 'string', pattern: '^wave_[0-9a-f]{32}$' };
const MEDIA = { type: 'string', pattern: '^media_[0-9a-f]{32}$' };
const DECISION = {
  type: 'object',
  properties: {
    item: { type: 'string', minLength: 1, maxLength: 200 },
    decision: { type: 'string', enum: ['keep', 'redo'] },
    note: { type: 'string', maxLength: 500 },
  },
  required: ['item', 'decision'],
  additionalProperties: false,
};

const invalid = details => Object.assign(new Error('invalid_request'), { code: 'invalid_request', ...(details ? { details } : {}) });
function checkInput(schema, input) {
  if (!input || typeof input !== 'object' || Array.isArray(input)) throw invalid();
  const v = validateArgs(schema, input);
  if (!v.ok) throw invalid({ errors: v.errors });
  return input;
}
function checkList(name, list, { min = 1, max = 50 } = {}) {
  if (!Array.isArray(list) || list.length < min || list.length > max) throw invalid({ errors: [`${name}: needs ${min} to ${max} items`] });
  if (new Set(list.map(String)).size !== list.length) throw invalid({ errors: [`${name}: items must be unique`] });
}
function checkDecisions(decisions) {
  if (!Array.isArray(decisions) || decisions.length < 1 || decisions.length > 500) throw invalid({ errors: ['decisions: needs 1 to 500 items'] });
  if (new Set(decisions.map(d => d.item)).size !== decisions.length) throw invalid({ errors: ['decisions: each item once'] });
}
async function callTool(ctx, name, args, run = runTool) {
  const r = await run(ctx, name, JSON.stringify(args));
  if (!r?.ok) {
    const code = r?.data?.error ?? 'tool_error';
    throw Object.assign(new Error(code), { code, details: r?.data });
  }
  return r.data;
}
function waveArgs({ project_id, workspace_id, wave, nodes, exclude }) {
  return {
    action: 'request_approval',
    project_id,
    ...(workspace_id ? { workspace_id } : {}),
    wave,
    ...(nodes ? { include: nodes.map(n => `${n}:`) } : {}),
    ...(exclude?.length ? { exclude } : {}),
  };
}
function reviewArgs({ project_id, action, wave_id, decisions }) {
  return Object.fromEntries(Object.entries({ action, project_id, wave_id, decisions }).filter(([, v]) => v !== undefined));
}
async function linkGrounding(ctx, project_id, items, run = runTool) {
  for (const it of items) await callTool(ctx, 'media', { action: 'ground', project_id, node: it.node, slot: it.slot, media_id: it.media_id }, run);
}

const CAST_SCHEMA = { type: 'object', properties: { project_id: PROJECT, cast: { type: 'array', items: NODE } }, required: ['project_id', 'cast'], additionalProperties: false };
export async function generateCastReferences({ ctx, run = runTool, ...input } = {}) {
  const a = checkInput(CAST_SCHEMA, input);
  checkList('cast', a.cast, { max: 50 });
  return callTool(ctx, 'wave', waveArgs({ project_id: a.project_id, wave: 'references', nodes: a.cast }), run);
}

const LOC_SCHEMA = {
  type: 'object',
  properties: {
    project_id: PROJECT,
    locations: { type: 'array', items: NODE },
    grounding: { type: 'array', items: { type: 'object', properties: { node: NODE, top_down: MEDIA, left: MEDIA, right: MEDIA }, required: ['node'], additionalProperties: false } },
  },
  required: ['project_id', 'locations'],
  additionalProperties: false,
};
export async function generateLocationReferences({ ctx, run = runTool, ...input } = {}) {
  const a = checkInput(LOC_SCHEMA, input);
  checkList('locations', a.locations, { max: 50 });
  const slots = { top_down: 'grounding_top_down', left: 'grounding_left', right: 'grounding_right' };
  const items = [];
  for (const g of a.grounding ?? []) {
    if (!a.locations.includes(g.node)) throw invalid({ errors: [`grounding: ${g.node} is not in locations`] });
    for (const [k, slot] of Object.entries(slots)) if (g[k]) items.push({ node: g.node, slot, media_id: g[k] });
  }
  await linkGrounding(ctx, a.project_id, items, run);
  return callTool(ctx, 'wave', waveArgs({ project_id: a.project_id, wave: 'references', nodes: a.locations }), run);
}

const PROP_SCHEMA = { type: 'object', properties: { project_id: PROJECT, props: { type: 'array', items: NODE } }, required: ['project_id', 'props'], additionalProperties: false };
export async function generatePropReferences({ ctx, run = runTool, ...input } = {}) {
  const a = checkInput(PROP_SCHEMA, input);
  checkList('props', a.props, { max: 50 });
  return callTool(ctx, 'wave', waveArgs({ project_id: a.project_id, wave: 'references', nodes: a.props }), run);
}

const STATE_ACTIONS = ['list', 'suggest', 'accept', 'decline', 'confirm', 'drop', 'add', 'swap'];
const STATE_NEEDS = { accept: ['suggestions'], decline: ['suggestions'], confirm: ['states'], drop: ['states'], add: ['of_node', 'differences', 'time_points'], swap: ['state', 'differences'] };
const STATE_SCHEMA = {
  type: 'object',
  properties: {
    project_id: PROJECT,
    action: { type: 'string', enum: STATE_ACTIONS },
    suggestions: { type: 'array', items: { type: ['integer', 'string'] } },
    decide: { type: 'boolean' },
    states: { type: 'array', items: { type: 'string', maxLength: 100 } },
    state: { type: 'string', maxLength: 100 },
    of_node: NODE,
    differences: { type: 'string', minLength: 1, maxLength: 500 },
    time_points: { type: 'array', items: { type: 'string', maxLength: 60 } },
  },
  required: ['project_id', 'action'],
  additionalProperties: false,
};
export async function suggestStates({ ctx, run = runTool, ...input } = {}) {
  const a = checkInput(STATE_SCHEMA, input);
  for (const key of STATE_NEEDS[a.action] ?? []) {
    const v = a[key];
    if (v === undefined || (Array.isArray(v) && !v.length)) throw invalid({ missing: key });
  }
  if (a.states) checkList('states', a.states, { min: 1, max: 50 });
  if (a.suggestions) checkList('suggestions', a.suggestions.map(String), { min: 1, max: 50 });
  if (a.time_points) checkList('time_points', a.time_points, { min: 1, max: 200 });
  return callTool(ctx, 'states', a, run);
}

const MAKE_REF_SCHEMA = {
  type: 'object',
  properties: {
    project_id: PROJECT,
    workspace_id: { type: 'string', maxLength: 120 },
    nodes: { type: 'array', items: NODE },
    exclude: { type: 'array', items: { type: 'string', maxLength: 200 } },
    grounding: { type: 'array', items: { type: 'object', properties: { node: NODE, top_down: MEDIA, left: MEDIA, right: MEDIA }, required: ['node'], additionalProperties: false } },
  },
  required: ['project_id'],
  additionalProperties: false,
};
export async function makeReferences({ ctx, run = runTool, ...input } = {}) {
  const a = checkInput(MAKE_REF_SCHEMA, input);
  if (a.nodes !== undefined) checkList('nodes', a.nodes, { min: 1, max: 500 });
  if (a.exclude !== undefined) checkList('exclude', a.exclude, { min: 1, max: 500 });
  const slots = { top_down: 'grounding_top_down', left: 'grounding_left', right: 'grounding_right' };
  const items = [];
  for (const g of a.grounding ?? []) {
    if (a.nodes && !a.nodes.includes(g.node)) throw invalid({ errors: [`grounding: ${g.node} is not in nodes`] });
    for (const [k, slot] of Object.entries(slots)) if (g[k]) items.push({ node: g.node, slot, media_id: g[k] });
  }
  await linkGrounding(ctx, a.project_id, items, run);
  return callTool(ctx, 'wave', waveArgs({ project_id: a.project_id, workspace_id: a.workspace_id, wave: 'references', nodes: a.nodes, exclude: a.exclude }), run);
}

const REVIEW_SCHEMA = {
  type: 'object',
  properties: {
    project_id: PROJECT,
    action: { type: 'string', enum: ['list', 'submit', 'redo_wave'] },
    wave_id: WAVE_ID,
    decisions: { type: 'array', items: DECISION },
  },
  required: ['project_id', 'action'],
  additionalProperties: false,
};
export async function reviewReferences({ ctx, run = runTool, ...input } = {}) {
  const a = checkInput(REVIEW_SCHEMA, input);
  if (a.action === 'submit') {
    if (!a.decisions) throw invalid({ missing: 'decisions' });
    checkDecisions(a.decisions);
  }
  return callTool(ctx, 'review', reviewArgs(a), run);
}

const STORYBOARD_SCHEMA = {
  type: 'object',
  properties: {
    project_id: PROJECT,
    workspace_id: { type: 'string', maxLength: 120 },
    time_points: { type: 'array', items: TIME_POINT },
    exclude: { type: 'array', items: { type: 'string', maxLength: 200 } },
    grounding: { type: 'array', items: { type: 'object', properties: { time_point: TIME_POINT, media_id: MEDIA }, required: ['time_point', 'media_id'], additionalProperties: false } },
  },
  required: ['project_id'],
  additionalProperties: false,
};
export async function buildStoryboard({ ctx, run = runTool, ...input } = {}) {
  const a = checkInput(STORYBOARD_SCHEMA, input);
  if (a.time_points !== undefined) checkList('time_points', a.time_points, { min: 1, max: 500 });
  if (a.exclude !== undefined) checkList('exclude', a.exclude, { min: 1, max: 500 });
  const items = [];
  for (const g of a.grounding ?? []) {
    if (a.time_points && !a.time_points.includes(g.time_point)) throw invalid({ errors: [`grounding: ${g.time_point} is not in time_points`] });
    items.push({ node: g.time_point, slot: `grounding_${g.time_point}`, media_id: g.media_id });
  }
  await linkGrounding(ctx, a.project_id, items, run);
  return callTool(ctx, 'wave', waveArgs({ project_id: a.project_id, workspace_id: a.workspace_id, wave: 'boards', nodes: a.time_points, exclude: a.exclude }), run);
}

export async function reviewStoryboard({ ctx, run = runTool, ...input } = {}) {
  const a = checkInput(REVIEW_SCHEMA, input);
  if (a.action === 'submit') {
    if (!a.decisions) throw invalid({ missing: 'decisions' });
    checkDecisions(a.decisions);
  }
  return callTool(ctx, 'review', reviewArgs(a), run);
}
