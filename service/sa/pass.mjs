// GRAPH PASS - the code-orchestrated ingest loop (03 §2), now over the store and the node forms:
//   segment (background run) → STAGE 1 EXTRACT per time point [2] → STAGE 2 CLEANUP per 30-time-point window [3]
//   → STAGE 2B L5 PASS on the same window [3B] → LIVING STAGE [4] (validator findings are information only).
//   New source later → its time points go through extract / cleanup / L5, then REHYDRATE [5] instead of the living stage.
// Each job hands the agent the frozen prompt, the verbatim source and the forms (with option lists from the graph).
// The agent fills forms only; code builds every id. The forms guide and never gate: whatever does not fit a field is
// kept as text in the node's notes (organic graph), so every write is stored and readable.
// Progress lives on the project (sa_projects.graph_pass): the highest time point order each stage has covered.
import { readFileSync } from 'node:fs';
import { withContinuation } from './continuation.mjs';
import { compactJobOptions } from './job-options.mjs';
import { KINDS, levelOf } from './level_dag.mjs';
import { buildForm, submitForm, submitLoose, asList, GENERIC_KIND } from './forms.mjs';
import {buildSemanticForm} from './semantics.mjs';
import {buildRetireForm,submitSemanticForm,submitRetireForm} from './node-repair.mjs';
import { loadGraph, validateProject } from './validator.mjs';
import { buildTimePointForm, submitTimePointForm, precreateTimePoints } from './time_points.mjs';
import { buildStateForm, submitStateForm } from './states.mjs';
import { FLAG_FORM, submitFlagForm, isCountedNotice } from './flags.mjs';
import { getProject, markLivingStageComplete } from './projects.mjs';
import { invalidateStoryMapCache } from './reads.mjs';
import { runEvents } from './runs.mjs';

// leading <!-- ... --> lines are audit notes for people (e.g. NOT USED by the Studio pipeline); never part of the prompt text
const stripNotes = t => t.replace(/^(?:<!--.*?-->[ \t]*\r?\n)+/, '');
// the vault index adds a leading '---' permalink/title block to every Markdown file; it is metadata, never prompt text
const stripFrontMatter = t => t.replace(/^---[ \t]*\r?\n[\s\S]*?\r?\n---[ \t]*(?:\r?\n|$)\s*/, '');
const readText = rel => stripFrontMatter(readFileSync(new URL(rel, import.meta.url), 'utf8').replace(/^﻿/, '')).trim();
const prompt = name => stripNotes(readText(`../../skill/prompts/${name}.md`));
const loop = readText('../../skill/LOOP.md');
const withLoop = text => { const i=text.indexOf('\n'); return i<0?text+'\n\n'+loop:text.slice(0,i)+'\n\n'+loop+'\n\n'+text.slice(i+1); };
export const PROMPTS = Object.freeze(Object.fromEntries(['extract', 'cleanup', 'l5_pass', 'living_stage', 'rehydrate'].map(n => [n, withLoop(prompt(n))])));
export const EXTRACT_WINDOW = Math.max(1, Number(process.env.SA_EXTRACT_WINDOW) || 4);   // 4 time points per window (D-parallel)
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
  if (p.extract_through < last) {
    // Every extract window is open at once; the job offered is the first one not staged yet (all staged: the last one,
    // whose submit runs the merge). `windows` lists them all so a caller can send them in parallel.
    const ws = extractWindows(tps, p.extract_through, new Set(p.extract_done || [])), staged = await stagedWindows(store, project_id, ws);
    window = (ws.find(w => !staged.has(jobOf(w))) ?? ws.at(-1));
    return { done: false, stage: 'extract', job: jobOf(window), time_points: window.map(t => t.id), window, last,
      windows: { size: EXTRACT_WINDOW, total: ws.length, staged: staged.size, open: ws.filter(w => !staged.has(jobOf(w))).map(jobOf) },
      extract_windows: ws, staged };
  }
  else if (p.l5_through < p.cleanup_through) { stage = 'l5_pass'; window = tps.filter(t => t.order > p.l5_through && t.order <= p.cleanup_through); }
  else if (p.cleanup_through < last) { stage = 'cleanup'; window = span(tps, p.cleanup_through, CLEANUP_WINDOW); }
  else if (!project.living_stage_completed_at) { stage = p.rehydrate ? 'rehydrate' : 'living_stage'; window = []; }
  else {
    // The pass is done when the living stage finishes. Validator findings are information only (no gate, no repair loop);
    // read without mutating flags.
    const validation = await validateProject(store, project_id, { raiseFlags: false });
    // Pending born_from and empty optional fields are readiness counts (the same split story_atom_flags makes), never findings.
    const problems = validation.problems.filter(p => !isCountedNotice(p.kind, p.message));
    const pending = validation.problems.length - problems.length;
    return { done: true, stage: 'satisfied', job: null, validation: { checked: validation.checked, rejects: problems.length, problems,
      ...(pending ? { readiness: { born_from_pending: pending, note: 'Parents not yet linked: a readiness count, not a failure.' } } : {}) } };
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
    ...(pending ? { pending_repairs: pending } : {}),
    ...(includeLast && last ? { last_submit: last } : {}) };
}
function receiptOf(job, stage, { written, rejected, rejected_kinds }) {
  return { job, stage, at: new Date().toISOString(), written, rejected_total: rejected.length + rejected_kinds.length,
    rejected: rejected.slice(0, MAX_RECEIPT_REJECTS).map(r => ({ kind: r.kind, index: r.index,
      ...(r.time_point ? { time_point: r.time_point } : {}), ...(r.node ? { node: r.node } : {}),
      problems: (r.problems || []).slice(0, 3).map(p => typeof p === 'string' ? p : p?.message) })),
    ...(rejected_kinds.length ? { rejected_kinds } : {}) };
}

async function issueJobBody(store, project_id) {
  const j = await currentJob(store, project_id);
  if (j.done) {
    const graph=await loadGraph(store,project_id);
    const discover=form=>({...form,fields:Object.fromEntries(Object.entries(form.fields).map(([name,{options,...field}])=>[name,field])),known_nodes:undefined,
      discovery:'This completed-project schema omits potentially large option lists. Use story_atom_find and story_atom_node for active same-project ids, current versions and source time-point ids before writing.'});
    return compactJobOptions({project_id,done:true,stage:j.stage,job:null,validation:j.validation,validation_scope:'Structural DAG, supplied references and recorded semantic evidence; not source completeness, review approval or media readiness.',
      instructions:'The pass is complete. Validator findings (validation) are information only. Read the flag bucket and source before production. The supplied semantic_relation and node_retire forms support explicit corrections through story_atom_change; do not submit a completed job. Correct references through their own forms before retiring an erroneous node. Generic merge/split/retype is unsupported.',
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
    ...(j.windows ? { windows: j.windows } : {}),
    instructions: PROMPTS[promptName] + (j.stage === 'extract' ? '\n\nFORM EXECUTION ORDER: EXTRACT creates the entity nodes first. Record source-supported ownership, causation and blocking through semantic_relation in CLEANUP, after the form supplies their real ids. Do not invent ids or submit semantic_relation during EXTRACT.' + EXTRACT_FIELD_MAP + PARALLEL_WINDOWS : '') +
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
  '\n- "at" -> time_points. Edges (done_by, spoken_by, held_by, involves, positioned_at, same_as) are semantic_relation facts in CLEANUP, not EXTRACT fields.';

const PARALLEL_WINDOWS = '\n\nPARALLEL WINDOWS: every extract window in windows.open may be answered and submitted at once, in any order, each as its own job with these forms. ' +
  'A submitted window is staged and a resubmit is a no-op; once every window is staged they merge in time point order (same-kind same-name entries become one node) and the pass moves on.';

// PARALLEL EXTRACT (D-parallel). The extract stage is cut into windows of EXTRACT_WINDOW time points from the cursor,
// and every window is open at once. A submit stages its window's forms as one sa_runs row (kind extract_window; job 0 =
// staged, 1 = merged; the row id is built from the job, so a resubmit never stages twice). When every window is staged,
// one merge applies them in time point order, each window's same-kind same-name entries reconciled onto the node an
// earlier window made, and only then does the cursor move past the stage. Each window's progress goes out on runEvents.
const STAGE_KIND = 'extract_window';
const RECONCILE = Object.freeze(['characters', 'locations', 'props', 'wardrobe', 'time_of_day']);
const jobOf = w => `extract_${w[0].id}`;
const stageId = (project_id, job) => `run_xw_${project_id}_${job}`;
const sameIds = (a, b) => a.length === b.length && a.every((x, i) => x === b[i]);
function extractWindows(tps, after, done = new Set()) {
  const rest = tps.filter(t => t.order > after && !done.has(t.id)), out = [];
  for (let i = 0; i < rest.length; i += EXTRACT_WINDOW) out.push(rest.slice(i, i + EXTRACT_WINDOW));
  return out;
}
const stageRows = (store, project_id) => store.list('sa_runs', { project_id, kind: STAGE_KIND });
/** job -> stage row, for the windows staged with exactly the time points they cover now. */
async function stagedWindows(store, project_id, ws) {
  const rows = new Map((await stageRows(store, project_id)).map(r => [r.id, r]));
  const out = new Map();
  for (const w of ws) {
    const row = rows.get(stageId(project_id, jobOf(w)));
    if (row && row.job === 0 && sameIds(row.result?.time_points || [], w.map(t => t.id))) out.set(jobOf(w), row);
  }
  return out;
}
const progress = (project_id, event) => runEvents.emit('update', { type: 'extract-window', project_id, ...event });

// Stage one window. A row left by a different cut of the same first time point (source inserted since) is replaced.
async function stageWindow(store, { project_id, cur, job, forms, written_by }) {
  const w = cur.extract_windows.find(x => jobOf(x) === job);
  if (cur.staged.has(job)) return { staged: false };
  const row = { id: stageId(project_id, job), project_id, kind: STAGE_KIND, status: 'done', job: 0, jobs: 1, error: null,
    result: { job, time_points: w.map(t => t.id), forms, written_by, staged_at: new Date().toISOString() }, finished_at: null };
  try { await store.insert('sa_runs', row); }
  catch (e) {
    if (e.message !== 'CONFLICT') throw e;
    // the id is built from project and job; never touch a row that belongs to another project
    if ((await store.get('sa_runs', { id: row.id }))?.project_id !== project_id) throw new Error('WRITE_CONFLICT');
    await store.update('sa_runs', { id: row.id }, { job: 0, result: row.result });
  }
  cur.staged.set(job, row);
  progress(project_id, { job, state: 'staged', staged: cur.staged.size, of: cur.extract_windows.length });
  return { staged: true };
}

// One window's entries of the reconciled kinds: same-name entries folded into the first, and a name an active node of
// that kind already holds pointed at that node with the time points unioned (the writer replaces time points).
const nameKey = s => String(s ?? '').normalize('NFKC').trim().replace(/\s+/g, ' ').toLowerCase();
function reconcileWindow(forms, graph) {
  if (!forms || typeof forms !== 'object' || Array.isArray(forms)) return forms;
  const out = { ...forms };
  for (const kind of RECONCILE) {
    if (!Array.isArray(out[kind])) continue;
    const byName = new Map(), list = [];
    for (const raw of out[kind]) {
      if (!raw || typeof raw !== 'object' || typeof raw.name !== 'string' || !nameKey(raw.name) || raw.node !== undefined) { list.push(raw); continue; }
      const key = nameKey(raw.name), first = byName.get(key);
      if (first) {
        first.time_points = [...new Set([...asList(first.time_points), ...asList(raw.time_points)])];
        for (const [f, v] of Object.entries(raw)) if (first[f] === undefined || first[f] === '' || first[f] === null) first[f] = v;
        continue;
      }
      const e = { ...raw };
      const hit = [...graph.nodes.values()].filter(n => n.kind === kind && nameKey(n.name) === key);
      if (hit.length === 1) { e.node = hit[0].id; e.time_points = [...new Set([...(hit[0].time_points || []), ...asList(raw.time_points)])]; }
      byName.set(key, e); list.push(e);
    }
    out[kind] = list;
  }
  return out;
}

// Apply every staged window in time point order. A window already merged (job 1) is skipped, so a merge cut off part
// way resumes where it stopped. Returns the summed receipt.
async function mergeWindows(store, { project_id, cur }) {
  const total = { written: 0, rejected: [], rejected_kinds: [] };
  for (const w of cur.extract_windows) {
    const job = jobOf(w), row = cur.staged.get(job);
    const graph = await loadGraph(store, project_id);
    const applied = await applyForms(store, { project_id, stage: 'extract', forms: reconcileWindow(row.result.forms, graph), written_by: row.result.written_by });
    const s = summarize(applied);
    total.written += s.written; total.rejected.push(...s.rejected); total.rejected_kinds.push(...s.rejected_kinds);
    await store.update('sa_runs', { id: row.id }, { job: 1, finished_at: new Date().toISOString(), result: { ...row.result, receipt: receiptOf(job, 'extract', s) } });
    progress(project_id, { job, state: 'merged', written: s.written, rejected: s.rejected.length });
  }
  return total;
}

// One writer per project inside this process: parallel window submits stage one at a time and only one merge runs.
const locks = new Map();
// Submits for one project run one at a time, and one submit is several store transactions. writeSeq counts the submits
// that started for a project; writeBusy is true while one is queued or running. A reader between two of its transactions
// would see a part-written save, so graph-stream waits for writeBusy and drops any read that spans a change of writeSeq.
const writeSeq = new Map();
export const writeBusy = key => locks.has(key);
export const writeSeqOf = key => writeSeq.get(key) ?? 0;

async function locked(key, fn) {
  writeSeq.set(key, writeSeqOf(key) + 1);
  const prev = locks.get(key) ?? Promise.resolve();
  let release; const mine = new Promise(r => { release = r; });
  const tail = prev.then(() => mine);
  locks.set(key, tail);
  await prev;
  try { return await fn(); }
  finally { release(); if (locks.get(key) === tail) locks.delete(key); }
}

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
 * Apply filled forms {kind: entries[]}. Nothing is refused: a kind the stage does not list, and any unknown kind, is
 * written as generic free-text nodes with every field as notes text; entries that are not a list are wrapped in a list.
 * Returns {results: {kind: {written, rejected, ...}}, rejected_kinds} where rejected_kinds stays empty.
 */
export async function applyForms(store, { project_id, stage, forms, written_by = 'system' }) {
  if (forms === undefined || forms === null) forms = {};
  if (typeof forms !== 'object' || Array.isArray(forms)) forms = { [GENERIC_KIND]: Array.isArray(forms) ? forms : [forms] };
  const allowed = STAGE_FORMS[stage === 'rehydrate' ? 'living_stage' : stage] || [];
  if (stage === 'change' && forms.time_point) await precreateTimePoints(store, { project_id, entries: forms.time_point });
  const results = {}, rejected_kinds = [];
  for (const kind of Object.keys(forms).sort((a, b) => (rank(a) ?? 99) - (rank(b) ?? 99))) {
    const entries = asList(forms[kind]);
    if (!allowed.includes(kind)) results[kind] = await submitLoose(store, { project_id, kind, entries, written_by });
    else if (kind === 'semantic_relation') results[kind] = await submitSemanticForm(store, { project_id, entries, written_by });
    else if (kind === 'node_retire') results[kind] = await submitRetireForm(store, { project_id, entries, written_by });
    else if (kind === 'time_point') results[kind] = await submitTimePointForm(store, { project_id, entries });
    else if (kind === 'state') results[kind] = await submitStateForm(store, { project_id, entries, written_by });
    else if (kind === 'flag') results[kind] = await submitFlagForm(store, { project_id, entries });
    else results[kind] = await submitForm(store, { project_id, kind, entries, written_by });
  }
  invalidateStoryMapCache(project_id);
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

const submitJobBody = (store, args) => locked(args?.project_id, () => submitLocked(store, args));

async function submitLocked(store, { project_id, job, forms = {}, written_by = 'system', all_windows = false, batch_time_points, name_merge }) {
  const cur = await currentJob(store, project_id);
  const batch = all_windows ? (cur.extract_windows?.flat().map(t => t.id) ?? []) : Array.isArray(batch_time_points) ? batch_time_points : null;
  if (batch && typeof job === 'string' && job.startsWith('extract_')) {
    if (cur.stage === 'extract') return submitBatch(store, { project_id, cur, job, forms, written_by, batch, name_merge });
    // the extract stage already closed: a replayed batch is answered, never written again
    return { accepted: true, already_applied: true, batch: true, saved: 0, written: 0, rejected: [], rejected_kinds: [], next: await issueJob(store, project_id, { includeLast: false }) };
  }
  if (cur.stage === 'extract' && cur.extract_windows?.some(w => jobOf(w) === job)) return submitWindow(store, { project_id, cur, job, forms, written_by });
  if (job !== cur.job) {
    // A resubmit after a lost reply: the job was applied once; hand back its receipt instead of a bare refusal.
    const last = passOf(await getProject(store, project_id)).last_submit;
    const merged = typeof job === 'string' && /^extract_time_point_\d+(_\d+)*$/.test(job) ? await store.get('sa_runs', { id: stageId(project_id, job) }) : null;
    const receipt = last && last.job === job ? last
      : merged?.project_id === project_id && merged.kind === STAGE_KIND && merged.job === 1 ? merged.result?.receipt : null;
    if (receipt) return { accepted: false, already_applied: true,
      problem: `${job} was already applied at ${receipt.at}; its receipt is in last_submit. Do not resubmit it. Repair any rejected entries with story_atom_change, then continue with ${cur.job || 'the current state'}.`,
      last_submit: receipt, next: await issueJob(store, project_id, { includeLast: false }) };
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
  const pendingCount = validation ? validation.problems.filter(x => isCountedNotice(x.kind, x.message)).length : 0;
  return { accepted: true, job, ...summarize(applied), ...(validation ? { validation: { checked: validation.checked, rejects: validation.problems.length - pendingCount, flags: validation.flags,
    ...(pendingCount ? { readiness: { born_from_pending: pendingCount } } : {}) } } : {}),
    next: await issueJob(store, project_id, { includeLast: false }) };
}

// An extract window submit: stage it; the submit that completes the set runs the merge and moves the cursor.
async function submitWindow(store, { project_id, cur, job, forms, written_by }) {
  const { staged } = await stageWindow(store, { project_id, cur, job, forms, written_by });
  const of = cur.extract_windows.length;
  if (cur.staged.size < of) return { accepted: true, job, staged: true, ...(staged ? {} : { already_staged: true }),
    windows: { staged: cur.staged.size, of }, written: 0, rejected: [], rejected_kinds: [], next: await issueJob(store, project_id, { includeLast: false }) };
  const merged = await mergeWindows(store, { project_id, cur });
  const p = passOf(await getProject(store, project_id));
  p.extract_through = cur.extract_windows.at(-1).at(-1).order;
  p.last_submit = receiptOf(job, 'extract', merged);
  await store.update('sa_projects', { id: project_id }, { graph_pass: p });
  progress(project_id, { state: 'extract_done', windows: of });
  return { accepted: true, job, staged: true, ...(staged ? {} : { already_staged: true }), windows: { staged: of, of, merged: of },
    ...merged, next: await issueJob(store, project_id, { includeLast: false }) };
}

// BATCH SAVE (Time Graph saving): a submit carries the forms for any set of extract time points (batch_time_points; all_windows
// = every pending one) and is written NOW.
// The time points get done marks (graph_pass.extract_done); when every pending time point is done the cursor moves past
// the stage. A replay of a batch whose time points are all done writes nothing, so a lost answer can be resubmitted at once.
async function submitBatch(store, { project_id, cur, job, forms, written_by, batch, name_merge }) {
  const p = passOf(await getProject(store, project_id));
  // pending = the stage's time points not done yet (currentJob leaves done ones out of the windows)
  const done = new Set(p.extract_done || []), pending = new Set(cur.extract_windows.flat().map(t => t.id)), of = done.size + pending.size;
  const fresh = [...new Set(batch)].filter(id => pending.has(id));
  if (!fresh.length) return { accepted: true, already_applied: true, batch: true, saved: 0, written: 0, rejected: [], rejected_kinds: [],
    progress: { done: done.size, of }, next: await issueJob(store, project_id, { includeLast: false }) };
  // HOLD (Luna, 2026-10-24): names are only a hint until Nik decides, so a batch is written as given: an entry that names
  // a node already in the graph creates its own node unless it references the id (the Studio does that from known_nodes,
  // as before). SA_EXTRACT_NAME_MERGE=1 (or name_merge) folds same-kind same-name entries onto the existing node instead.
  const merge = name_merge ?? process.env.SA_EXTRACT_NAME_MERGE === '1';
  // Speed: on the commit store the whole batch is ONE transaction, so it is one durable commit and one apply (the apply
  // sends each table in chunks of 500 rows). Without it every node, version and flag was its own commit and its own request.
  // A failure inside undoes the whole batch, and the batch is resubmitted as a whole (the done marks are not yet written).
  const write = async () => applyForms(store, { project_id, stage: 'extract', forms: merge ? reconcileWindow(forms, await loadGraph(store, project_id)) : forms, written_by });
  const s = summarize(typeof store.transaction === 'function' && store.commit ? await store.transaction(project_id, write) : await write());
  for (const id of fresh) done.add(id);
  const left = pending.size - fresh.length;
  if (left) p.extract_done = [...done];
  else { p.extract_through = cur.last; p.extract_done = []; }
  p.last_submit = receiptOf(job, 'extract', s);
  await store.update('sa_projects', { id: project_id }, { graph_pass: p });
  progress(project_id, { state: left ? 'batch_saved' : 'extract_done', job, saved: fresh.length, done: of - left, of });
  return { accepted: true, job, batch: true, saved: fresh.length, progress: { done: of - left, of }, ...s, next: await issueJob(store, project_id, { includeLast: false }) };
}

/** story_atom_change: living-stage writes through the same forms, outside the job loop. */
export async function changeGraph(store, { project_id, forms, written_by = 'system' }) {
  const applied = await applyForms(store, { project_id, stage: 'change', forms, written_by });
  const sum = summarize(applied);
  const [projSources, projTps, projNodes, curProj] = await Promise.all([store.list('sa_sources', { project_id }), store.list('sa_time_points', { project_id }), store.list('sa_nodes', { project_id }), store.get('sa_projects', { id: project_id }).catch(() => null)]);
  const hasPassProgress = Boolean(curProj?.graph_pass && (curProj.graph_pass.extract_through || curProj.graph_pass.cleanup_through || curProj.graph_pass.l5_through || curProj.graph_pass.last_submit));
  const hasDirectBeats = projTps.some(t => t.source_span?.direct === true);
  if (curProj && !curProj.living_stage_completed_at && !hasPassProgress && (projSources.length === 0 || hasDirectBeats) && projTps.length > 0 && projNodes.length > 0) {
    const lastOrder = projTps.reduce((m, t) => Math.max(m, t.order ?? 0), 0);
    await store.update('sa_projects', { id: project_id }, { living_stage_completed_at: new Date().toISOString(), graph_pass: { ...passOf(curProj), extract_through: lastOrder, cleanup_through: lastOrder, l5_through: lastOrder } }).catch(() => {});
  } else if (curProj && curProj.living_stage_completed_at && projTps.length > 0) {
    const lastOrder = projTps.reduce((m, t) => Math.max(m, t.order ?? 0), 0);
    const gp = passOf(curProj);
    if (lastOrder > (gp.extract_through || 0)) {
      await store.update('sa_projects', { id: project_id }, {
        graph_pass: { ...gp, extract_through: Math.max(gp.extract_through || 0, lastOrder), cleanup_through: Math.max(gp.cleanup_through || 0, lastOrder), l5_through: Math.max(gp.l5_through || 0, lastOrder) },
      }).catch(() => {});
    }
  }

  // Collect touched time points and written entries (including `notes_added` so any silent note fallback is visible)
  const touchedTpSet = new Set();
  const written_entries = [];
  if (forms && typeof forms === 'object' && !Array.isArray(forms)) {
    for (const [kind, entries] of Object.entries(forms)) {
      for (const e of asList(entries)) {
        if (e && typeof e === 'object') {
          if (typeof e.time_point === 'string') touchedTpSet.add(e.time_point);
          for (const tp of asList(e.time_points)) if (typeof tp === 'string') touchedTpSet.add(tp);
        }
      }
    }
  }
  for (const [kind, r] of Object.entries(applied.results || {})) {
    for (const w of r.written || []) {
      if (w.time_point) touchedTpSet.add(w.time_point);
      written_entries.push({ kind, ...w });
    }
  }

  let story_map_preview = null;
  try {
    const { compileStoryMap } = await import('./story-map.mjs');
    const map = await compileStoryMap(store, project_id);
    const proj = await store.get('sa_projects', { id: project_id }).catch(() => null);
    if (proj && proj.story_map !== undefined) {
      await store.update('sa_projects', { id: project_id }, { story_map: map }).catch(() => {});
    }
    const touchedIds = [...touchedTpSet];
    const previewTps = touchedIds.length
      ? map.time_points.filter(t => touchedTpSet.has(t.id))
      : map.time_points.slice(0, 4);
    const previewBoards = touchedIds.length
      ? map.board_candidates.filter(b => b.time_points.some(id => touchedTpSet.has(id)))
      : map.board_candidates.slice(0, 2);
    story_map_preview = {
      scenes_count: map.scenes.length,
      board_candidates_count: map.board_candidates.length,
      time_points: previewTps.map(t => ({
        id: t.id,
        place: t.place,
        cast: t.cast,
        action: t.resolved_action,
        dialogue: t.dialogue,
      })),
      boards: previewBoards.map(b => ({
        board_id: b.board_id,
        scene_id: b.scene_id,
        location_name: b.location_name,
        time_points: b.time_points,
        complete_beat: b.complete_beat,
        on_screen_dialogue: b.on_screen_dialogue,
        voiceover_dialogue: b.voiceover_dialogue,
      })),
    };
  } catch { /* preview never blocks changeGraph */ }

  return {
    ...sum,
    written_entries,
    ...(story_map_preview ? { story_map_preview } : {}),
  };
}
