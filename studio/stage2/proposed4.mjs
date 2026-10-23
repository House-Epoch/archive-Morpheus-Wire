// Stage 2 proposed4 passes: Local research's body builders (excerpts, slice, relationships, speakers, whole) ported to
// PURE job builders. This module does not import Story Atom (no sa()). Story Atom is reached only through the injected
// lib (validator, forms, semantics, jobOptions) and the read-only store; answers are written by the injected runRound.
// Every job is { job, system, user, offered }: system already ends with TRANSPORT, as Local's callForms appends it.
import { loadPrompt } from './prompts.mjs';

// Copied verbatim from Local (local-passes.mjs.txt).
export const SAME_SUBMIT_NOTE = '\n\nREFERENCES IN THIS SUBMIT: a node written in this submit can be referenced by its exact name in other entries\' ref fields; it does not need an id yet.' +
  '\n\nTIME POINT OPTIONS: any existing time point id is accepted, so an existing node keeps the ids it already has.';

// Copied verbatim from Local (local-llm.mjs.txt).
export const TRANSPORT = 'You have no tools in this call. Reply with only the JSON arguments you would pass to story_atom_submit: {"forms": {<form kind>: [entries]}}.';

const job = (name, system, body) => ({ job: name, system, user: body, offered: Object.keys(body.forms) });

/** timePoints(store, project) -> {byId, byOrder}. Loaded once per run (Local's timePoints). */
export async function timePoints(store, project) {
  const tps = await store.list('sa_time_points', { project_id: project }, { order: 'order.asc' });
  return { byId: new Map(tps.map(t => [t.id, t])), byOrder: new Map(tps.map(t => [t.order, t])) };
}

/** excerpts(tp, node, {max=4, radius=1}) -> [{time_points, text}]: up to max time points (evenly spread, first and last kept), each with radius neighbours, merged when adjacent. */
export function excerpts(tp, node, { max = 4, radius = 1 } = {}) {
  const { byId, byOrder } = tp;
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

// Narrows a form's time_points options to the given ids (Local's scopeTp).
const scopeTp = (form, ids) => {
  if (!form || typeof form !== 'object') return form;
  if (form.fields?.time_points && Array.isArray(form.fields.time_points.options)) form.fields.time_points.options = ids;
  return form;
};

/** sliceJobs(lib, graph, tp, {project, kind, prompt, max=4, radius=1, batch=0}) -> jobs for every node of one kind (batch 0 = one job). */
export function sliceJobs(lib, graph, tp, { project, kind, prompt, max = 4, radius = 1, batch = 0 }) {
  const nodes = [...graph.nodes.values()].filter(n => n.kind === kind).sort((a, b) => String(a.name).localeCompare(String(b.name)));
  const system = loadPrompt(prompt || `slice_${kind}.md`, { KIND: kind }) + SAME_SUBMIT_NOTE + '\n\n' + TRANSPORT;
  const size = batch > 0 ? batch : nodes.length;
  const roster = nodes.map(n => ({ node: n.id, name: n.name, appears_in: (n.time_points || []).length }));
  const jobs = [];
  for (let i = 0; i < nodes.length; i += size) {
    const part = nodes.slice(i, i + size).map(n => graph.nodes.get(n.id)).filter(Boolean);
    const evidence = part.map(n => ({ node: n.id, name: n.name, version: n.version, description: n.description || '', ...(n.fields?.appearance ? { appearance: n.fields.appearance } : {}),
      appears_in: (n.time_points || []).length, first: n.time_points?.[0] ?? null, last: n.time_points?.at(-1) ?? null,
      ...((graph.parents.get(n.id) || []).length ? { born_from: graph.parents.get(n.id) } : {}),
      excerpts: excerpts(tp, n, { max, radius }) }));
    const tpIds = [...new Set(evidence.flatMap(e => e.excerpts.flatMap(x => x.time_points)))].sort();
    const forms = { [kind]: scopeTp(lib.forms.buildForm(kind, graph), tpIds) };
    const n = i / size + 1;
    const body = lib.jobOptions.compactJobOptions({ project_id: project, stage: 'cleanup', job: `slice_${kind}_${n}`,
      ...(size < nodes.length ? { roster } : {}), evidence, forms });
    jobs.push(job(`slice_${kind}_${n}`, system, body));
  }
  return jobs;
}

/** relationshipJobs(lib, graph, tp, {project, batch=12, max=8, radius=1, prompt='relationships_v2.md'}) -> one job per batch of characters (most time points first). */
export function relationshipJobs(lib, graph, tp, { project, batch = 12, max = 8, radius = 1, prompt = 'relationships_v2.md' }) {
  const chars = [...graph.nodes.values()].filter(n => n.kind === 'characters' && (n.time_points || []).length >= 1)
    .sort((a, b) => (b.time_points?.length || 0) - (a.time_points?.length || 0));
  const size = batch || 12;
  const system = loadPrompt(prompt) + SAME_SUBMIT_NOTE + '\n\n' + TRANSPORT;
  // in_view: the nodes present at each excerpt's time points, with the time points each one has there
  const atTp = new Map();
  for (const x of graph.nodes.values()) if (['dialogue', 'action', 'props', 'locations', 'characters'].includes(x.kind)) for (const t of x.time_points || []) { if (!atTp.has(t)) atTp.set(t, []); atTp.get(t).push(x); }
  const view = ex => { const m = new Map(); for (const t of ex.time_points) for (const x of atTp.get(t) || []) { if (!m.has(x.id)) m.set(x.id, { node: x.id, version: x.version, name: String(x.name).slice(0, 80), at: [] }); m.get(x.id).at.push(t); } return [...m.values()]; };
  const jobs = [];
  for (let i = 0; i < chars.length; i += size) {
    const part = chars.slice(i, i + size).map(n => graph.nodes.get(n.id)).filter(Boolean);
    const evidence = part.map(n => ({ node: n.id, name: n.name, description: n.description || '', appears_in: (n.time_points || []).length,
      excerpts: excerpts(tp, n, { max, radius }).map(ex => ({ ...ex, in_view: view(ex) })) }));
    const tpSet = new Set(evidence.flatMap(e => e.excerpts.flatMap(x => x.time_points)));
    const branch = new Map([...graph.nodes].filter(([, n]) => n.kind === 'characters' || n.kind === 'factions' || n.kind === 'relationships' || (n.time_points || []).some(t => tpSet.has(t))));
    const sub = { ...graph, nodes: branch };
    const forms = { relationships: scopeTp(lib.forms.buildForm('relationships', sub), [...tpSet].sort()), semantic_relation: scopeTp(lib.semantics.buildSemanticForm(sub), [...tpSet].sort()) };
    const name = `relationships_${i / size + 1}`;
    const body = lib.jobOptions.compactJobOptions({ project_id: project, stage: 'relationships', job: name, evidence, forms });
    jobs.push(job(name, system, body));
  }
  return jobs;
}

/** speakerJobs(lib, graph, tp, {project, span=40, prompt='speakers_v1.md'}) -> one job per chunk of span time points that holds dialogue. spoken_by only. */
export function speakerJobs(lib, graph, tp, { project, span = 40, prompt = 'speakers_v1.md' }) {
  const orders = [...tp.byOrder.keys()].sort((a, b) => a - b);
  const system = loadPrompt(prompt) + '\n\n' + TRANSPORT;
  const jobs = [];
  for (let i = 0; i < orders.length; i += span) {
    const tps = orders.slice(i, i + span).map(o => tp.byOrder.get(o)), tpSet = new Set(tps.map(t => t.id));
    const inChunk = n => (n.time_points || []).some(t => tpSet.has(t));
    const dialogue = [...graph.nodes.values()].filter(n => n.kind === 'dialogue' && inChunk(n));
    if (!dialogue.length) continue;
    const isIdentity = n => [...graph.nodes.values()].some(c => c.kind === 'characters' && (graph.parents.get(c.id) || []).includes(n.id));
    const chars = [...graph.nodes.values()].filter(n => n.kind === 'characters' && (inChunk(n) || isIdentity(n)));
    const sub = { ...graph, nodes: new Map([...dialogue, ...chars].map(n => [n.id, n])), timePoints: tpSet };
    const form = lib.semantics.buildSemanticForm(sub);
    form.fields.relation = { ...form.fields.relation, enum: ['spoken_by'] };
    const name = `speakers_${i / span + 1}`;
    const body = { project_id: project, stage: 'speakers', job: name,
      source: tps.map(t => `[${t.id}] ${t.text}`).join('\n'),
      dialogue: dialogue.map(n => ({ node: n.id, version: n.version, text: n.name, at: (n.time_points || []).filter(t => tpSet.has(t)) })),
      characters: chars.map(n => ({ node: n.id, name: n.name, ...((graph.parents.get(n.id) || []).length ? { born_from: graph.parents.get(n.id) } : {}) })),
      forms: { semantic_relation: { ...form, known_nodes: undefined, relation_rules: { spoken_by: form.relation_rules?.spoken_by } } } };
    jobs.push(job(name, system, body));
  }
  return jobs;
}

/** wholeJob(lib, graph, tp, {project, kinds, prompt, label}) -> the single whole-story job for opts.kinds (time_points options left open). */
export function wholeJob(lib, graph, tp, { project, kinds, prompt, label }) {
  const source = [...tp.byOrder.keys()].sort((a, b) => a - b).map(o => tp.byOrder.get(o)).map(t => `[${t.id}] ${t.text.replace(/\s+/g, ' ').trim()}`).join('\n');
  const roster = [...graph.nodes.values()].filter(n => ['characters', 'locations', 'factions'].includes(n.kind) && !(graph.parents.get(n.id) || []).some(p => graph.nodes.get(p)?.kind === n.kind))
    .map(n => ({ node: n.id, kind: n.kind, name: n.name, appears_in: (n.time_points || []).length }));
  const forms = {};
  for (const k of kinds) { const f = lib.forms.buildForm(k, graph); if (f.fields?.time_points) f.fields.time_points.options = undefined; forms[k] = f; }
  const system = loadPrompt(prompt, { KINDS: kinds.join(', ') }) + SAME_SUBMIT_NOTE + '\n\n' + TRANSPORT;
  const name = 'whole_' + (label || kinds[0]);
  const body = lib.jobOptions.compactJobOptions({ project_id: project, stage: 'living_stage', job: name, roster, source, forms });
  return job(name, system, body);
}

/**
 * runProposed4(ctx, deps): ctx = {project (project id), config: {stage2Rounds=2}, signal}; deps = {lib, store, runRound}.
 * runRound(ctx, passName, round, jobs) runs the jobs in parallel, writes their answers and returns totals.
 * Order: characters x3 | props x2 and locations x2 in parallel | relationships xR | speakers xR | foundations xR and l5 xR in parallel.
 */
export async function runProposed4(ctx, deps) {
  const { lib, store, runRound } = deps;
  const project = ctx.project;
  const R = ctx.config?.stage2Rounds ?? 2;
  const tp = await timePoints(store, project);
  const rounds = [];

  // Sequential rounds of one pass; the graph is reloaded before each round's jobs are built.
  async function runSequence(passName, count, build) {
    for (let r = 1; r <= count; r++) {
      if (ctx.signal?.aborted) return;
      const graph = await lib.validator.loadGraph(store, project);
      const jobs = build(graph);
      const totals = jobs.length ? await runRound(ctx, passName, r, jobs) : null;
      rounds.push({ pass: passName, round: r, jobs: jobs.length, totals });
    }
  }

  await runSequence('characters', 3, g => sliceJobs(lib, g, tp, { project, kind: 'characters', prompt: 'slice_characters_v6.md', max: 4, radius: 1 }));
  await Promise.all([
    runSequence('props', 2, g => sliceJobs(lib, g, tp, { project, kind: 'props', prompt: 'slice_props_v2.md', max: 3, radius: 1 })),
    runSequence('locations', 2, g => sliceJobs(lib, g, tp, { project, kind: 'locations', prompt: 'slice_locations_v2.md', max: 3, radius: 1 })),
  ]);
  await runSequence('relationships', R, g => relationshipJobs(lib, g, tp, { project }));
  await runSequence('speakers', R, g => speakerJobs(lib, g, tp, { project }));
  await Promise.all([
    runSequence('foundations', R, g => [wholeJob(lib, g, tp, { project, label: 'foundations', prompt: 'whole_story_v1.md',
      kinds: ['time', 'space', 'genre', 'theme', 'setting', 'era', 'principles', 'tone', 'story_time', 'world', 'culture', 'existence', 'advancements', 'events'] })]),
    runSequence('l5', R, g => [wholeJob(lib, g, tp, { project, label: 'l5', prompt: 'whole_story_v1.md',
      kinds: ['goals', 'conflicts', 'arcs', 'plot', 'perspective', 'narrator', 'motifs', 'character_interior'] })]),
  ]);
  return { rounds };
}
