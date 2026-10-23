// Stage 2 passes the variants are built from. Every write goes through Story Atom's own forms and writers
// (submitJob / applyForms): code builds ids, write-time integrity is Story Atom's, and nothing here checks, repairs,
// retires or deletes model output (doctrine 13d/13f/13j). The only things a variant changes are the ORDER of passes,
// what each call is shown (evidence framing, batching) and the prompt text.
//
//   sweep          Story Atom's own loop as built: 30-time-point CLEANUP window, then L5 on the same window, repeat.
//   living         Story Atom's own living-stage job (whole story). Before the sweep it is applied without moving the
//                  cursor; when the cursor reaches it later it is marked complete without a second call.
//   slice(kind)    HORIZONTAL SLICE: every node of one kind in the whole story at once, each with source excerpts
//                  from the time points where it appears; one call (or a few name-sorted batches).
//   relationships  each character looks at its wider branch (all its time points + the nodes in them) and writes
//                  relationships and semantic facts (spoken_by, done_by, held_by, positioned_at, involves).
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { sa } from '../../engine/deps.mjs';
import { callForms, approxTokens } from './llm.mjs';

const pass = await sa('service/sa/pass.mjs');
const { loadGraph } = await sa('service/sa/validator.mjs');
const { buildForm } = await sa('service/sa/forms.mjs');
const { buildSemanticForm } = await sa('service/sa/semantics.mjs');
const { compactJobOptions } = await sa('service/sa/job-options.mjs');
const { markLivingStageComplete, getProject } = await sa('service/sa/projects.mjs');

export const PROMPTS_DIR = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', 'prompts');
const SA_PROMPTS = path.join((await import('../../engine/deps.mjs')).ROOTS.storyAtom, 'skill', 'prompts');

/** Prompt file text. `{{sa:cleanup.md#N}}` includes line N (0-based) of Story Atom's own prompt verbatim; {{KIND}} is the slice kind. */
export function loadPrompt(name, vars = {}) {
  let t = fs.readFileSync(path.join(PROMPTS_DIR, name), 'utf8');
  t = t.replace(/\{\{sa:([\w.]+)#(\d+)\}\}/g, (_, f, n) => fs.readFileSync(path.join(SA_PROMPTS, f), 'utf8').split(/\r?\n/)[Number(n)] ?? '');
  for (const [k, v] of Object.entries(vars)) t = t.replaceAll(`{{${k}}}`, v);
  return t.trim();
}

const SAME_SUBMIT_NOTE = '\n\nREFERENCES IN THIS SUBMIT: a node written in this submit can be referenced by its exact name in other entries\' ref fields; it does not need an id yet.' +
  '\n\nTIME POINT OPTIONS: any existing time point id is accepted, so an existing node keeps the ids it already has.';

function logApply(ctx, stage, job, applied) {
  const results = applied.results || {};
  const written = Object.values(results).reduce((n, r) => n + (r.written?.length || 0), 0);
  const rejected = Object.entries(results).flatMap(([kind, r]) => (r.rejected || []).map(x => ({ kind, node: x.node ?? null, problems: (x.problems || []).slice(0, 2).map(p => (typeof p === 'string' ? p : p?.message)) })));
  const rec = { at: new Date().toISOString(), stage, job, written, rejected: rejected.length, rejected_kinds: (applied.rejected_kinds || []).map(r => r.kind), sample_rejects: rejected.slice(0, 8) };
  fs.appendFileSync(ctx.appliesFile, JSON.stringify(rec) + '\n');
  return rec;
}

const stripInstructions = body => { const { instructions, loop_status, continuation, completion_scope, next_action, resume, blocked, graph_done, ...rest } = body; return rest; };

/** Story Atom's own loop (cleanup + L5 windows) until the cursor reaches the living stage. */
export async function sweep(ctx) {
  const { store, pid } = ctx;
  for (;;) {
    const cur = await pass.currentJob(store, pid);
    if (cur.done || !['cleanup', 'l5_pass'].includes(cur.stage)) return;
    const body = await pass.jobBody(store, pid, cur);
    const r = await callForms(ctx, { stage: cur.stage, job: cur.job, system: body.instructions, user: stripInstructions(body) });
    const sub = await pass.submitJob(store, { project_id: pid, job: cur.job, forms: r.forms || {}, written_by: `research-${cur.stage}` });
    if (!sub.accepted) throw Object.assign(new Error('SWEEP_SUBMIT_REFUSED'), { detail: sub.problem });
    fs.appendFileSync(ctx.appliesFile, JSON.stringify({ at: new Date().toISOString(), stage: cur.stage, job: cur.job, written: sub.written, rejected: sub.rejected?.length || 0, empty: !r.forms,
      sample_rejects: (sub.rejected || []).slice(0, 8).map(x => ({ kind: x.kind, node: x.node ?? null, problems: (x.problems || []).slice(0, 2).map(p => (typeof p === 'string' ? p : p?.message)) })) }) + '\n');
  }
}

/** Story Atom's living-stage job. At the cursor: submitted as built. Before the sweep: applied without moving the cursor. */
export async function living(ctx) {
  const { store, pid } = ctx;
  const cur = await pass.currentJob(store, pid);
  if (cur.stage === 'living_stage' && ctx.livingDone) { await markLivingStageComplete(store, pid); return; }   // already ran earlier in this variant
  const j = cur.stage === 'living_stage' ? cur : { done: false, stage: 'living_stage', job: 'living_stage', time_points: [], window: [] };
  const body = await pass.jobBody(store, pid, j);
  const r = await callForms(ctx, { stage: 'living_stage', job: 'living_stage', system: body.instructions, user: stripInstructions(body) });
  if (cur.stage === 'living_stage') {
    const sub = await pass.submitJob(store, { project_id: pid, job: cur.job, forms: r.forms || {}, written_by: 'research-living' });
    fs.appendFileSync(ctx.appliesFile, JSON.stringify({ at: new Date().toISOString(), stage: 'living_stage', job: cur.job, written: sub.written, rejected: sub.rejected?.length || 0, empty: !r.forms }) + '\n');
  } else {
    logApply(ctx, 'living_stage', 'living_stage(early)', await pass.applyForms(store, { project_id: pid, stage: 'living_stage', forms: r.forms || {}, written_by: 'research-living' }));
  }
  ctx.livingDone = true;
}

/** Finish: if the cursor sits at the living stage and living already ran, mark it complete (no second call). */
export async function finish(ctx) {
  const cur = await pass.currentJob(ctx.store, ctx.pid);
  if (cur.stage === 'living_stage' && ctx.livingDone) await markLivingStageComplete(ctx.store, ctx.pid);
}

// ---------- evidence ----------
/** Time points of the project, loaded once per run (Stage 2 never changes them). */
export async function timePoints(ctx) {
  if (!ctx.tp) {
    const tps = await ctx.store.list('sa_time_points', { project_id: ctx.pid }, { order: 'order.asc' });
    ctx.tp = { byId: new Map(tps.map(t => [t.id, t])), byOrder: new Map(tps.map(t => [t.order, t])) };
  }
  return ctx.tp;
}
/** Source excerpts for a node: up to `max` of its time points (evenly spread, first and last kept), each with `radius` neighbours, merged when adjacent. */
export function excerpts(ctx, node, { max = 4, radius = 1 } = {}) {
  const { byId, byOrder } = ctx.tp;
  const own = (node.time_points || []).map(id => byId.get(id)).filter(Boolean).sort((a, b) => a.order - b.order);
  let pick = own;
  if (own.length > max) { pick = []; for (let i = 0; i < max; i++) pick.push(own[Math.round(i * (own.length - 1) / (max - 1 || 1))]); pick = [...new Set(pick)]; }
  const ranges = [];
  for (const t of pick) {
    const a = t.order - radius, b = t.order + radius, last = ranges.at(-1);
    if (last && a <= last[1] + 1) last[1] = Math.max(last[1], b); else ranges.push([a, b]);
  }
  return ranges.map(([a, b]) => {
    const parts = []; for (let o = a; o <= b; o++) { const t = byOrder.get(o); if (t) parts.push(t); }
    return { time_points: parts.map(t => t.id), text: parts.map(t => t.text).join(' ').replace(/\s+/g, ' ').trim() };
  });
}

const scopeTp = (form, ids) => {
  if (!form || typeof form !== 'object') return form;
  if (form.fields?.time_points && Array.isArray(form.fields.time_points.options)) form.fields.time_points.options = ids;
  return form;
};

/**
 * HORIZONTAL SLICE of one kind. opts: {prompt, max, radius, batch, roster}
 * batch: nodes per call (0 = all in one call). With batches, each call also gets the full name roster of the kind.
 */
export async function slice(ctx, kind, opts = {}) {
  const { store, pid } = ctx;
  await timePoints(ctx);
  const graph = await loadGraph(store, pid);
  const nodes = [...graph.nodes.values()].filter(n => n.kind === kind).sort((a, b) => String(a.name).localeCompare(String(b.name)));
  const instructions = loadPrompt(opts.prompt || `slice_${kind}.md`, { KIND: kind }) + SAME_SUBMIT_NOTE;
  const size = opts.batch > 0 ? opts.batch : nodes.length;
  const roster = nodes.map(n => ({ node: n.id, name: n.name, appears_in: (n.time_points || []).length }));
  for (let i = 0; i < nodes.length; i += size) {
    const g = i === 0 ? graph : await loadGraph(store, pid);
    const part = nodes.slice(i, i + size).map(n => g.nodes.get(n.id)).filter(Boolean);
    const evidence = part.map(n => ({ node: n.id, name: n.name, version: n.version, description: n.description || '', ...(n.fields?.appearance ? { appearance: n.fields.appearance } : {}),
      appears_in: (n.time_points || []).length, first: n.time_points?.[0] ?? null, last: n.time_points?.at(-1) ?? null,
      ...((g.parents.get(n.id) || []).length ? { born_from: g.parents.get(n.id) } : {}),
      excerpts: excerpts(ctx, n, { max: opts.max ?? 4, radius: opts.radius ?? 1 }) }));
    const tpIds = [...new Set(evidence.flatMap(e => e.excerpts.flatMap(x => x.time_points)))].sort();
    const forms = { [kind]: scopeTp(buildForm(kind, g), tpIds) };
    if (opts.extraForms) for (const k of opts.extraForms) forms[k] = scopeTp(buildForm(k, g), tpIds);
    const body = compactJobOptions({ project_id: pid, stage: 'cleanup', job: `slice_${kind}_${i / size + 1}`,
      ...(size < nodes.length && opts.roster !== false ? { roster } : {}), evidence, forms });
    const job = `slice_${kind}_${i / size + 1}`;
    const r = await callForms(ctx, { stage: `slice_${kind}`, job, system: instructions, user: body });
    logApply(ctx, `slice_${kind}`, job, await pass.applyForms(store, { project_id: pid, stage: 'cleanup', forms: r.forms || {}, written_by: `research-slice-${kind}` }));
  }
}

/** RELATIONSHIPS: characters in batches; each sees its wider branch (its time points + the nodes appearing in them). */
export async function relationships(ctx, opts = {}) {
  const { store, pid } = ctx;
  await timePoints(ctx);
  const graph0 = await loadGraph(store, pid);
  const chars = [...graph0.nodes.values()].filter(n => n.kind === 'characters' && (n.time_points || []).length >= (opts.minAppearances ?? 1))
    .sort((a, b) => (b.time_points?.length || 0) - (a.time_points?.length || 0));
  const size = opts.batch || 12;
  const instructions = loadPrompt(opts.prompt || 'relationships.md') + SAME_SUBMIT_NOTE;
  for (let i = 0; i < chars.length; i += size) {
    const graph = await loadGraph(store, pid);
    const part = chars.slice(i, i + size).map(n => graph.nodes.get(n.id)).filter(Boolean);
    // in_view (opts.inView): the nodes present at each excerpt's time points, with the time points each one has there,
    // so a semantic fact can cite the source node's own time points
    const atTp = new Map();
    if (opts.inView) for (const x of graph.nodes.values()) if (['dialogue', 'action', 'props', 'locations', 'characters'].includes(x.kind)) for (const t of x.time_points || []) { if (!atTp.has(t)) atTp.set(t, []); atTp.get(t).push(x); }
    const view = ex => { const m = new Map(); for (const t of ex.time_points) for (const x of atTp.get(t) || []) { if (!m.has(x.id)) m.set(x.id, { node: x.id, version: x.version, name: String(x.name).slice(0, 80), at: [] }); m.get(x.id).at.push(t); } return [...m.values()]; };
    const evidence = part.map(n => ({ node: n.id, name: n.name, description: n.description || '', appears_in: (n.time_points || []).length,
      excerpts: excerpts(ctx, n, { max: opts.max ?? 12, radius: opts.radius ?? 1 }).map(ex => (opts.inView ? { ...ex, in_view: view(ex) } : ex)) }));
    const tpSet = new Set(evidence.flatMap(e => e.excerpts.flatMap(x => x.time_points)));
    const branch = new Map([...graph.nodes].filter(([, n]) => n.kind === 'characters' || n.kind === 'factions' || n.kind === 'relationships' || (n.time_points || []).some(t => tpSet.has(t))));
    const sub = { ...graph, nodes: branch };
    const forms = { relationships: scopeTp(buildForm('relationships', sub), [...tpSet].sort()), semantic_relation: scopeTp(buildSemanticForm(sub), [...tpSet].sort()) };
    const job = `relationships_${i / size + 1}`;
    const body = compactJobOptions({ project_id: pid, stage: 'relationships', job, evidence, forms });
    const r = await callForms(ctx, { stage: 'relationships', job, system: instructions, user: body });
    logApply(ctx, 'relationships', job, await pass.applyForms(store, { project_id: pid, stage: 'living_stage', forms: r.forms || {}, written_by: 'research-relationships' }));
  }
}

export { approxTokens, getProject };
