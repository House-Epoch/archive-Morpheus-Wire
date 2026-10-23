// GRAPH PASS - the code-orchestrated ingest loop (03 §2), now over the store and the node forms:
//   segment (background run) → STAGE 1 EXTRACT per time point [2] → STAGE 2 CLEANUP per 30-time-point window [3]
//   → STAGE 2B L5 PASS on the same window [3B] → LIVING STAGE [4] (validator enforces born_from after it).
//   New source later → its time points go through extract / cleanup / L5, then REHYDRATE [5] instead of the living stage.
// Each job hands the agent the frozen prompt, the verbatim source and the forms (with option lists from the graph).
// The agent fills forms only; code builds every id. Rejections are flags (rule 10) and listed in the reply; the loop
// moves on, and the agent fixes rejected entries through story_atom_change.
// Progress lives on the project (sa_projects.graph_pass): the highest time point order each stage has covered.
import { readFileSync } from 'node:fs';
import { withContinuation } from './continuation.mjs';
import { compactJobOptions } from './job-options.mjs';
import { KINDS, levelOf } from './level_dag.mjs';
import { buildForm, submitForm } from './forms.mjs';
import {buildSemanticForm} from './semantics.mjs';
import {buildRetireForm,submitSemanticForm,submitRetireForm} from './node-repair.mjs';
import { loadGraph, validateProject } from './validator.mjs';
import { buildTimePointForm, submitTimePointForm } from './time_points.mjs';
import { buildStateForm, submitStateForm } from './states.mjs';
import { FLAG_FORM, submitFlagForm } from './flags.mjs';
import { getProject, markLivingStageComplete } from './projects.mjs';

const prompt = name => readFileSync(new URL(`../../skill/prompts/${name}.md`, import.meta.url), 'utf8').trim();
const loop = readFileSync(new URL('../../skill/LOOP.md', import.meta.url), 'utf8').trim();
const withLoop = text => { const i=text.indexOf('\n'); return i<0?text+'\n\n'+loop:text.slice(0,i)+'\n\n'+loop+'\n\n'+text.slice(i+1); };
export const PROMPTS = Object.freeze(Object.fromEntries(['extract', 'cleanup', 'l5_pass', 'living_stage', 'rehydrate'].map(n => [n, withLoop(prompt(n))])));
export const EXTRACT_WINDOW = Math.max(1, Number(process.env.SA_EXTRACT_WINDOW) || 1);   // 1 time point per call (slot 2)
export const CLEANUP_WINDOW = 30;                                                         // ~750 words (slot 3)

const L1_TO_L4 = KINDS.filter(k => levelOf(k) <= 4);
const L5 = KINDS.filter(k => levelOf(k) === 5);
// which forms each stage may write (file 10 WRITES lines)
export const STAGE_FORMS = Object.freeze({
  extract: ['characters', 'locations', 'props', 'wardrobe', 'action', 'dialogue', 'time_of_day', 'time_point'],
  cleanup: [...L1_TO_L4, 'wardrobe', 'relationships', 'time_point', 'semantic_relation', 'node_retire'],
  l5_pass: [...L5, 'flag'],
  living_stage: [...KINDS, 'time_point', 'semantic_relation', 'node_retire', 'flag'],
  // change (living stage writes outside the loop): every form, including CONFIRM STATES
  change: [...KINDS, 'time_point', 'state', 'semantic_relation', 'node_retire', 'flag'],
});

const EMPTY_PASS = { extract_through: 0, cleanup_through: 0, l5_through: 0, rehydrate: false };
const passOf = project => ({ ...EMPTY_PASS, ...(project.graph_pass || {}) });
const span = (tps, after, size) => tps.filter(t => t.order > after).slice(0, size);
const sourceText = tps => tps.map(t => `[${t.id}] ${t.text}`).join('\n');

/** The job the project is on: {job, stage, time_points, ...} or {done: true}. Pure: reads only. */
export async function currentJob(store, project_id) {
  const project = await getProject(store, project_id);
  const p = passOf(project);
  const tps = await store.list('sa_time_points', { project_id }, { order: 'order.asc' });
  const last = tps.at(-1)?.order ?? 0;
  if (!tps.length) return { done: false, stage: 'waiting_for_source', job: null };
  let stage, window;
  if (p.extract_through < last) { stage = 'extract'; window = span(tps, p.extract_through, EXTRACT_WINDOW); }
  else if (p.l5_through < p.cleanup_through) { stage = 'l5_pass'; window = tps.filter(t => t.order > p.l5_through && t.order <= p.cleanup_through); }
  else if (p.cleanup_through < last) { stage = 'cleanup'; window = span(tps, p.cleanup_through, CLEANUP_WINDOW); }
  else if (!project.living_stage_completed_at) { stage = p.rehydrate ? 'rehydrate' : 'living_stage'; window = []; }
  else {
    // A completed pass is not a valid graph. Recheck after living-stage changes
    // without mutating flags during a read.
    const validation = await validateProject(store, project_id, { raiseFlags: false });
    if (validation.problems.length) return { done:false,stage:'repair',job:null,validation:{checked:validation.checked,rejects:validation.problems.length,problems:validation.problems} };
    return { done: true, stage: 'satisfied', job: null };
  }
  const job = window.length ? `${stage}_${window[0].id}` : stage;
  return { done: false, stage, job, time_points: window.map(t => t.id), window, last };
}

function formsFor(stage, graph) {
  const kinds = STAGE_FORMS[stage === 'rehydrate' ? 'living_stage' : stage];
  const out = {};
  for (const k of kinds) {
    if (k === 'semantic_relation') out[k] = buildSemanticForm(graph);
    else if (k === 'node_retire') out[k] = buildRetireForm(graph);
    else if (k === 'time_point') out.time_point = buildTimePointForm(graph);
    else if (k === 'flag') out.flag = FLAG_FORM;
    else if (k === 'state') out.state = buildStateForm(graph);
    else out[k] = buildForm(k, graph);
  }
  return out;
}

/** The current job, ready to hand to the agent: prompt + verbatim source + forms. */
export async function issueJob(store, project_id, { includeLast = true } = {}) {
  return withContinuation(await withCheckpoint(store, project_id, await issueJobBody(store, project_id), { includeLast }));
}

// CHECKPOINT: what a returning agent needs besides the next job. Rejected entries advance the job, and the repair
// instruction lived only in that one reply; an agent interrupted before repairing never saw it again. Open rejection
// flags are the durable list of repairs owed (time point rejections close themselves when repaired), and the last
// submit receipt survives a lost reply.
const REPAIR_KINDS = Object.freeze(['invalid_form', 'write_conflict']);
const MAX_PENDING_LISTED = 20, MAX_RECEIPT_REJECTS = 25;
export async function pendingRepairs(store, project_id) {
  const open = (await store.list('sa_flags', { project_id, status: 'open' }, { order: 'id.asc' })).filter(f => REPAIR_KINDS.includes(f.kind));
  if (!open.length) return null;
  return { count: open.length,
    flags: open.slice(0, MAX_PENDING_LISTED).map(f => ({ flag: f.id, kind: f.kind, node: f.node ?? null, message: f.message })),
    ...(open.length > MAX_PENDING_LISTED ? { more: open.length - MAX_PENDING_LISTED } : {}) };
}
async function withCheckpoint(store, project_id, job, { includeLast }) {
  if (!job || job.done || !job.job) return job;
  const [pending, project] = await Promise.all([pendingRepairs(store, project_id), getProject(store, project_id)]);
  const last = passOf(project).last_submit;
  return { ...job,
    ...(pending ? { pending_repairs: pending,
      instructions: job.instructions + `\n\nREPAIRS OWED: ${pending.count} rejected entr${pending.count === 1 ? 'y' : 'ies'} from earlier submits ${pending.count === 1 ? 'is' : 'are'} still open (pending_repairs). Repair them with story_atom_change using current ids, then continue this job. A repaired time point closes its flag automatically; answer any other repaired flag with the flag form (status resolved).` } : {}),
    ...(includeLast && last ? { last_submit: last } : {}) };
}
function receiptOf(job, stage, { written, rejected, rejected_kinds }) {
  return { job, stage, at: new Date().toISOString(), written, rejected_total: rejected.length + rejected_kinds.length,
    rejected: rejected.slice(0, MAX_RECEIPT_REJECTS).map(r => ({ kind: r.kind, index: r.index,
      ...(r.time_point ? { time_point: r.time_point } : {}), ...(r.node ? { node: r.node } : {}),
      problems: (r.problems || []).slice(0, 3).map(p => typeof p === 'string' ? p : p?.message) })),
    ...(rejected_kinds.length ? { rejected_kinds } : {}) };
}

const issueJobBody = async (store, project_id) => jobBody(store, project_id, await currentJob(store, project_id));

/** The job body (prompt + source + forms) for a job descriptor j, as currentJob builds it. */
export async function jobBody(store, project_id, j) {
  if (j.stage === 'repair') return compactJobOptions({
    project_id,done:false,stage:'repair',job:null,validation:j.validation,
    instructions:'The living-stage pass finished, but the graph has validator rejections. Read the flag bucket. Repair the listed nodes using story_atom_change with these forms, node and expected_version; then call story_atom_next. Only zero current validator rejections is SATISFIED.',
    forms:formsFor('change',await loadGraph(store,project_id)),
  });
  if (j.done) {
    const graph=await loadGraph(store,project_id);
    const discover=form=>({...form,fields:Object.fromEntries(Object.entries(form.fields).map(([name,{options,...field}])=>[name,field])),known_nodes:undefined,
      discovery:'This completed-project schema omits potentially large option lists. Use story_atom_find and story_atom_node for active same-project ids, current versions and source time-point ids before writing.'});
    return compactJobOptions({project_id,done:true,stage:j.stage,job:null,validation_scope:'Structural DAG, supplied references and recorded semantic evidence; not source completeness, review approval or media readiness.',
      instructions:'The graph is SATISFIED structurally. Read the flag bucket and source before production. The supplied semantic_relation and node_retire forms support explicit corrections through story_atom_change; do not submit a completed job. Correct references through their own forms before retiring an erroneous node. Generic merge/split/retype is unsupported.',
      forms:{semantic_relation:discover(buildSemanticForm(graph)),node_retire:discover(buildRetireForm(graph))}});
  }
  if (!j.job) return {project_id,done:false,stage:j.stage,job:null,
    instructions:'No source yet. Add one with story_atom_add_source (or story_atom_start), then poll story_atom_next.'};
  const graph = await loadGraph(store, project_id);
  const promptName = j.stage === 'rehydrate' ? 'rehydrate' : j.stage;
  const forms = formsFor(j.stage, graph);
  if (j.window.length) scopeTimePointOptions(forms, j.window.map(t => t.id));
  return compactJobOptions({
    project_id, done: false, stage: j.stage, job: j.job,
    time_points: j.time_points.length ? `${j.time_points[0]}..${j.time_points.at(-1)}` : 'whole story',
    instructions: PROMPTS[promptName] + (j.stage === 'extract' ? '\n\nFORM EXECUTION ORDER: EXTRACT creates the entity nodes first. Record source-supported ownership, causation and blocking through semantic_relation in CLEANUP, after the form supplies their real ids. Do not invent ids or submit semantic_relation during EXTRACT.' + EXTRACT_FIELD_MAP : '') +
      (j.window.length ? '\n\nREFERENCES IN THIS SUBMIT: a node written in this submit can be referenced by its exact name in time_point location/cast/props and in other forms\' ref fields; it does not need an id yet.' +
        '\n\nTIME POINT OPTIONS: time point lists in these forms show this job\'s window. Any existing time point id is still accepted, so an existing node keeps the ids it already has.' : '') +
      '\n\nSUBMIT: story_atom_submit {project_id, job, forms: {<form kind>: [entries]}}. Only the form kinds listed in forms.',
    ...(j.window.length ? { source: sourceText(j.window) } : {}),
    forms,
  });
}

// The frozen EXTRACT prompt names some attributes the forms carry under other fields. Map them; the prompt stays verbatim.
const EXTRACT_FIELD_MAP = '\n\nFORM FIELD MAP (the forms are authoritative; write each prompt attribute here):' +
  '\n- location "setting" -> interior_exterior; location "condition" -> appearance; "contents" -> contents.' +
  '\n- character "appearance" {age, hair, clothing, face, condition, mark} -> appearance as one line; lasting marks also -> marks. character "kind" (cast / extra / group) and group "members" -> description (e.g. "group: silk merchants, salt commissioners").' +
  '\n- prop "state" (held / sitting) and "condition" -> appearance (e.g. "held; cracked").' +
  '\n- dialogue "kind": "on_screen_text" -> description "on-screen text".' +
  '\n- "at" -> time_points. Edges (done_by, spoken_by, held_by, involves, positioned_at) are semantic_relation facts in CLEANUP, not EXTRACT fields.';

// Loop jobs: show only the window's time points in option lists (any existing id is still accepted by the writers).
// A 400-time-point story otherwise re-sends every id in every job.
function scopeTimePointOptions(forms, windowIds) {
  for (const form of Object.values(forms)) {
    if (!form || typeof form !== 'object') continue;
    if (Array.isArray(form.time_points)) form.time_points = [...windowIds];
    const tpField = form.fields?.time_points;
    if (tpField && Array.isArray(tpField.options)) tpField.options = [...windowIds];
  }
}

// write order inside one batch: lower levels first (parents before children), then time points, states and flags
const rank = k => (k === 'time_point' ? 7 : k === 'state' ? 8 : k === 'semantic_relation' ? 9 : k === 'node_retire' ? 10 : k === 'flag' ? 11 : levelOf(k));

/**
 * Apply filled forms {kind: entries[]} allowed for `stage`. Returns {results: {kind: {written, rejected, ...}}, rejected_kinds}.
 */
export async function applyForms(store, { project_id, stage, forms, written_by = 'system' }) {
  if (!forms || typeof forms !== 'object' || Array.isArray(forms)) throw new Error('FORMS_MUST_BE_AN_OBJECT');
  const allowed = STAGE_FORMS[stage === 'rehydrate' ? 'living_stage' : stage];
  const results = {}, rejected_kinds = [];
  // A source's LEVEL write and semantic write are separate CAS operations. Never guess the version produced by an earlier form.
  const deferredSources = new Set(Object.entries(forms)
    .filter(([kind, entries]) => allowed.includes(kind) && KINDS.includes(kind) && Array.isArray(entries))
    .flatMap(([, entries]) => entries.map(entry => entry?.node).filter(node => typeof node === 'string')));
  for (const kind of Object.keys(forms).sort((a, b) => (rank(a) ?? 99) - (rank(b) ?? 99))) {
    const entries = forms[kind];
    if (!allowed.includes(kind)) { rejected_kinds.push({ kind, problem: `the ${stage} stage does not write ${kind}; use one of: ${allowed.join(', ')}` }); continue; }
    if (!Array.isArray(entries)) { rejected_kinds.push({ kind, problem: 'entries must be a list' }); continue; }
    if (kind === 'semantic_relation') results[kind] = await submitSemanticForm(store, { project_id, entries, written_by, deferredSources });
    else if (kind === 'node_retire') results[kind] = await submitRetireForm(store, { project_id, entries, written_by });
    else if (kind === 'time_point') results[kind] = await submitTimePointForm(store, { project_id, entries });
    else if (kind === 'state') results[kind] = await submitStateForm(store, { project_id, entries, written_by });
    else if (kind === 'flag') results[kind] = await submitFlagForm(store, { project_id, entries });
    else results[kind] = await submitForm(store, { project_id, kind, entries, written_by });
  }
  return { results, rejected_kinds };
}

const summarize = ({ results, rejected_kinds }) => {
  const written = Object.values(results).reduce((n, r) => n + (r.written?.length || 0) + (r.raised?.length || 0) + (r.answered?.length || 0), 0);
  const rejected = Object.entries(results).flatMap(([kind, r]) => (r.rejected || []).map(x => ({ kind, ...x })));
  return { written, rejected, rejected_kinds };
};

/**
 * story_atom_submit: the filled forms for the current job. A submit for any other job is refused and the current
 * job comes back. On success the stage advances and the next job is returned (the reply is also the next request).
 */
export async function submitJob(store, args) {
  return withContinuation(await submitJobBody(store, args));
}

async function submitJobBody(store, { project_id, job, forms = {}, written_by = 'system' }) {
  const cur = await currentJob(store, project_id);
  if (job !== cur.job) {
    // A resubmit after a lost reply: the job was applied once; hand back its receipt instead of a bare refusal.
    const last = passOf(await getProject(store, project_id)).last_submit;
    if (last && last.job === job) return { accepted: false, already_applied: true,
      problem: `${job} was already applied at ${last.at}; its receipt is in last_submit. Do not resubmit it. Repair any rejected entries with story_atom_change, then continue with ${cur.job || 'the current state'}.`,
      last_submit: last, next: await issueJob(store, project_id, { includeLast: false }) };
  }
  if (cur.done || !cur.job) return { accepted: false, problem: cur.done ? 'The graph is already satisfied; write with story_atom_change.' : 'No job is open.', next: await issueJob(store, project_id) };
  if (job !== cur.job) return { accepted: false, problem: `That is not the current job; the current job is ${cur.job}.`, next: await issueJob(store, project_id) };
  const applied = await applyForms(store, { project_id, stage: cur.stage, forms, written_by });
  const project = await getProject(store, project_id);
  const p = passOf(project);
  p.last_submit = receiptOf(job, cur.stage, summarize(applied));
  const through = cur.window.at(-1)?.order;
  let validation;
  if (cur.stage === 'extract') p.extract_through = through;
  else if (cur.stage === 'cleanup') p.cleanup_through = through;
  else if (cur.stage === 'l5_pass') p.l5_through = through;
  else {
    validation = (await markLivingStageComplete(store, project_id)).validation;
    p.rehydrate = true;   // from now on new source ends in REHYDRATE
  }
  await store.update('sa_projects', { id: project_id }, { graph_pass: p });
  return { accepted: true, job, ...summarize(applied), ...(validation ? { validation: { checked: validation.checked, rejects: validation.problems.length, flags: validation.flags } } : {}),
    next: await issueJob(store, project_id, { includeLast: false }) };
}

/** story_atom_change: living-stage writes through the same forms, outside the job loop. */
export async function changeGraph(store, { project_id, forms, written_by = 'system' }) {
  return summarize(await applyForms(store, { project_id, stage: 'change', forms, written_by }));
}
