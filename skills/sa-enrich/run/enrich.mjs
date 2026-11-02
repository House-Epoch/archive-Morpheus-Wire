// sa-enrich execution: graph enrichment behind Story Atom's own tool story_atom_enrich_start (skills/sa-enrich/SKILL.md).
// After the pre-graph is built, one background run reads the source in windows, asks the model what each window shows about the
// parent cast and the top-level places, consolidates per target, and writes looks, wardrobe, condition states, place looks and
// motion through changeGraph (written_by 'enrichment').
// Nothing here checks, filters or corrects a model answer (Rule-No-Code-Checks): what the model returns is written as it returns it;
// code only moves the answer into Story Atom's forms and adds the structural links (node, born_from, worn_by, of_node).
import { readFileSync } from 'node:fs';
import { CONFIG, callModel, answerOf, pool } from '../../../pregraph/pregraph.mjs';
import { tieredCall } from '../../../pregraph/skill/schema.mjs';
import { changeGraph } from '../../../service/sa/pass.mjs';
import { readGraph } from '../../../service/sa/reads.mjs';
import { compileStoryMap } from '../../../service/sa/story-map.mjs';
import { startBackgroundRun, isLive } from '../../../service/sa/runs.mjs';
import { setChoice } from '../../../service/sa/states.mjs';

export const ENRICH_KIND = 'enrichment';
export const ENRICH_WRITER = 'enrichment';
export const ENRICH_KINDS = Object.freeze(['characters', 'locations', 'wardrobe', 'state', 'action']);

const prompt = name => readFileSync(new URL(`./prompts/${name}.md`, import.meta.url), 'utf8').replace(/\r\n/g, '\n').trim();
const arr = v => (Array.isArray(v) ? v : []);
const nameKey = s => String(s ?? '').normalize('NFKC').trim().replace(/\s+/g, ' ').toLowerCase();
const num = (v, d) => { const n = Number(v); return v !== undefined && v !== '' && v !== null && Number.isFinite(n) && n > 0 ? n : d; };

/** The run's settings: the config object first (tests, hosts), then the environment, then the defaults. Read at call time. */
export function enrichSettings(config = CONFIG, env = process.env) {
  return {
    model: config.enrichModel ?? (env.ENRICH_MODEL || config.repairModel),
    effort: config.enrichEffort ?? (env.ENRICH_EFFORT || 'medium'),
    parallel: Math.floor(num(config.enrichParallel ?? env.ENRICH_PARALLEL, 6)),
    windowTokens: num(config.enrichWindowTokens ?? env.ENRICH_WINDOW_TOKENS, 2000),
    maxTokens: config.repairMaxTokens,
  };
}

// ---------------------------------------------------------------- windows
/** Approximate tokens of a source slice: 4/3 per word (a 25-word time point is ~33 tokens, so ~60 time points fill 2,000). */
export const tokensOf = text => Math.ceil(String(text ?? '').trim().split(/\s+/).filter(Boolean).length * 4 / 3);

/** The time points cut into consecutive windows of about `tokens` tokens (at least one time point each), in story order. */
export function windowsOf(timePoints, tokens = 2000) {
  const out = [];
  let cur = [], used = 0;
  for (const tp of timePoints) {
    const t = tokensOf(tp.text);
    if (cur.length && used + t > tokens) { out.push(cur); cur = []; used = 0; }
    cur.push(tp); used += t;
  }
  if (cur.length) out.push(cur);
  return out;
}

// ---------------------------------------------------------------- targets
/**
 * PARENT targets only: the base cast (no identity_of, not the child of a characters -> characters born_from) and the top-level
 * locations (no parent). Age variants, aliases and nested or embedded places are never targets.
 */
export function targetsOf(graph) {
  const kindOf = new Map(graph.nodes.map(n => [n.id, n.kind]));
  const live = graph.nodes.filter(n => !n.retired);
  const characters = live.filter(n => n.kind === 'characters' && !n.fields?.identity_of
    && !arr(graph.parents?.[n.id]).some(p => kindOf.get(p) === 'characters'));
  const locations = live.filter(n => n.kind === 'locations' && !n.fields?.parent);
  return [...characters, ...locations];
}

const KNOWN = {
  characters: ['species', 'skin', 'hair_color', 'eyes', 'age', 'appearance'],
  locations: ['appearance', 'architecture', 'era', 'interior_exterior', 'lighting', 'weather'],
};
/**
 * Names of every live characters node nested under each character (fields.identity_of, or born_from it in graph.parents),
 * through nested levels, de-duplicated, never the character's own name. Locations get none: nested places are separate.
 */
export function alsoCalledOf(graph) {
  const live = graph.nodes.filter(n => !n.retired && n.kind === 'characters');
  const kids = new Map();
  const add = (parent, child) => { if (!kids.has(parent)) kids.set(parent, new Set()); kids.get(parent).add(child); };
  for (const c of live) {
    if (c.fields?.identity_of) add(c.fields.identity_of, c);
    for (const p of arr(graph.parents?.[c.id])) add(p, c);
  }
  const out = new Map();
  for (const n of live) {
    const names = [], seen = new Set([n.id]);
    const walk = id => { for (const c of kids.get(id) ?? []) {
      if (seen.has(c.id)) continue;
      seen.add(c.id);
      if (c.name && c.name !== n.name && !names.includes(c.name)) names.push(c.name);
      walk(c.id);
    } };
    walk(n.id);
    out.set(n.id, names);
  }
  return out;
}

const targetView = (n, alsoCalled = new Map()) => ({ id: n.id, kind: n.kind, name: n.name, also_called: alsoCalled.get(n.id) ?? [],
  description: n.description ?? '', known: Object.fromEntries(KNOWN[n.kind].filter(k => n.fields?.[k]).map(k => [k, n.fields[k]])) });

export const countsOf = graph => {
  const counts = Object.fromEntries(ENRICH_KINDS.map(k => [k, 0]));
  for (const n of graph.nodes) if (!n.retired && n.kind in counts) counts[n.kind]++;
  return counts;
};

// ---------------------------------------------------------------- model calls
async function ask(config, settings, { callType, cacheType = callType, tier1, tier2 = '', body }) {
  const { out } = await tieredCall(config.callModel ?? callModel, { callType, cacheType, tier1, tier2, tier3: JSON.stringify(body), format: null,
    model: settings.model, effort: settings.effort, maxTokens: settings.maxTokens, config });
  return answerOf(out.text);
}

const OBSERVATION_LISTS = ['looks', 'wardrobe', 'conditions', 'places', 'motion'];

/** One window: its time points and the parent targets in, the window's observations out (as the model gave them). */
export async function observeWindow({ config, settings, targets, window, index, alsoCalled }) {
  const tier2 = JSON.stringify({ targets: targets.map(t => targetView(t, alsoCalled)) });
  const body = { time_points: window.map(t => ({ id: t.id, text: t.text })) };
  const answer = await ask(config, settings, { callType: `enrich_window_${index + 1}`, cacheType: 'enrich_window', tier1: prompt('enrich_window'), tier2, body });
  return Object.fromEntries(OBSERVATION_LISTS.map(l => [l, arr(answer[l])]));
}

/** The observations that name one target, across windows, in story order. */
export function observationsFor(target, perWindow) {
  const out = [];
  for (const [window, obs] of perWindow.entries()) {
    for (const list of OBSERVATION_LISTS) for (const item of obs ? obs[list] : []) if (item?.target === target.id) out.push({ window: window + 1, list, ...item });
  }
  return out;
}

/** One target across windows: its observations in, its final enrichment out (as the model gave it). */
export async function consolidateTarget({ config, settings, target, observations, alsoCalled }) {
  const body = { target: targetView(target, alsoCalled), observations };
  const answer = await ask(config, settings, { callType: `enrich_consolidate_${target.id}`.slice(0, 64), cacheType: 'enrich_consolidate', tier1: prompt('enrich_consolidate'), body });
  return { fields: answer.fields && typeof answer.fields === 'object' && !Array.isArray(answer.fields) ? answer.fields : {},
    wardrobe: arr(answer.wardrobe), conditions: arr(answer.conditions), motion: arr(answer.motion) };
}

// ---------------------------------------------------------------- writes
const withoutTarget = ({ target: _t, window: _w, list: _l, ...rest }) => rest;
const isEvidence = item => item?.provenance === 'evidence';

/** One target's consolidated answer as Story Atom forms. Code adds only the links; every other key is the model's. */
export function formsFor(target, answer, existing = []) {
  const forms = {};
  const same = (kind, test) => existing.find(n => n.kind === kind && test(n))?.id;
  forms[target.kind] = [{ node: target.id, ...withoutTarget(answer.fields) }];
  if (target.kind !== 'characters') return forms;
  forms.wardrobe = arr(answer.wardrobe).map(w => {
    const node = same('wardrobe', n => arr(n.fields?.worn_by).includes(target.id) && nameKey(n.name) === nameKey(w.name));
    return { ...(node ? { node } : {}), ...withoutTarget(w), born_from: [target.id], worn_by: [target.id] };
  });
  forms.state = arr(answer.conditions).map(c => {
    const node = same('state', n => n.fields?.of_node === target.id && nameKey(n.fields?.differences) === nameKey(c.differences));
    return { ...(node ? { node } : {}), ...withoutTarget(c), of_node: target.id };
  });
  forms.action = arr(answer.motion).map(m => {
    const node = same('action', n => nameKey(n.name) === nameKey(m.name) && n.fields?.intensity !== undefined);
    return { ...(node ? { node } : {}), ...withoutTarget(m), born_from: [target.id] };
  });
  for (const k of Object.keys(forms)) if (!forms[k].length) delete forms[k];
  return forms;
}

/** Evidence states are confirmed; inferred states stay suggested. A state the person dropped stays dropped. */
async function confirmEvidenceStates(store, project_id, target, conditions) {
  const evidence = new Set(conditions.filter(isEvidence).map(c => nameKey(c.differences)));
  if (!evidence.size) return 0;
  const states = (await store.list('sa_nodes', { project_id, kind: 'state' }))
    .filter(s => s.fields?.of_node === target.id && evidence.has(nameKey(s.fields?.differences)) && s.fields?.dropped !== true && s.fields?.confirmed !== true);
  await setChoice(store, project_id, states, { confirmed: true, dropped: false });
  return states.length;
}

// ---------------------------------------------------------------- the run
/** The whole enrichment of one project. Returns the run result: {enrichment: {windows, calls, counts_before, counts_after, written, ...}}. */
export async function enrichProject({ store, project_id, config = CONFIG, progress = async () => {} }) {
  const settings = enrichSettings(config);
  const graph = await readGraph(store, project_id);
  const counts_before = countsOf(graph);
  const targets = targetsOf(graph);
  const alsoCalled = alsoCalledOf(graph);
  const windows = windowsOf(graph.time_points, settings.windowTokens);
  const errors = [];
  let calls = 0;

  // 1. observe: every window in parallel (bounded)
  const perWindow = new Array(windows.length).fill(null);
  await progress(0, 'observe');
  await pool(windows.map((w, i) => [w, i]), settings.parallel, async ([window, i]) => {
    calls++;
    try { perWindow[i] = await observeWindow({ config, settings, targets, window, index: i, alsoCalled }); }
    catch (e) { errors.push({ stage: 'window', window: i + 1, error: String(e?.message ?? e) }); }
  });
  if (windows.length && perWindow.every(w => w === null)) throw new Error('ENRICH_ALL_WINDOWS_FAILED');

  // 2. consolidate: one call per parent target with observations, in parallel (bounded)
  await progress(1, 'consolidate');
  const consolidated = new Map();
  const withObservations = targets.map(t => ({ target: t, observations: observationsFor(t, perWindow) })).filter(x => x.observations.length);
  await pool(withObservations, settings.parallel, async ({ target, observations }) => {
    calls++;
    try { consolidated.set(target.id, await consolidateTarget({ config, settings, target, observations, alsoCalled })); }
    catch (e) { errors.push({ stage: 'consolidate', target: target.id, error: String(e?.message ?? e) }); }
  });

  // 3. write: one change per target, one writer, in graph order
  await progress(2, 'write');
  const written = Object.fromEntries(ENRICH_KINDS.map(k => [k, 0]));
  const rejected = [];
  for (const target of targets) {
    const answer = consolidated.get(target.id);
    if (!answer) continue;
    const existing = await store.list('sa_nodes', { project_id });
    const forms = formsFor(target, answer, existing);
    const result = await changeGraph(store, { project_id, forms, written_by: ENRICH_WRITER });
    for (const [kind, entries] of Object.entries(forms)) written[kind] += entries.length;
    rejected.push(...result.rejected);
    await confirmEvidenceStates(store, project_id, target, answer.conditions);
  }

  const story_map = await compileStoryMap(store, project_id);
  try {
    await store.update('sa_projects', { id: project_id }, {
      story_map: {
        spoiler_line: story_map.spoiler_line,
        scenes: story_map.scenes,
        board_candidates: story_map.board_candidates,
        output_guides: story_map.output_guides,
      },
    });
  } catch { /* live DB without story_map column still completes enrichment */ }

  const counts_after = countsOf(await readGraph(store, project_id));
  return { enrichment: { windows: windows.length, calls, targets: targets.length, counts_before, counts_after, written,
    story_map_scenes: story_map.scenes.length, story_map_boards: story_map.board_candidates.length,
    ...(rejected.length ? { rejected } : {}), ...(errors.length ? { errors } : {}) } };
}

/**
 * story_atom_enrich_start: one live enrichment run per project. A second call while one runs returns that run
 * (already_running); once done it returns the finished run (done) until `force` starts a new one.
 */
export async function startEnrichment(store, { project_id, force = false }, { config = CONFIG } = {}) {
  const runs = (await store.list('sa_runs', { project_id, kind: ENRICH_KIND }, { order: 'created_at.desc' }));
  const live = runs.find(r => r.status === 'running' && isLive(r.id));
  if (live) return { run: live.id, status: 'already_running', done: false };
  if (runs[0]?.status === 'done' && !force) return { run: runs[0].id, status: 'done', done: true };   // the latest run finished: nothing to redo
  const started = await startBackgroundRun(store, { project_id, kind: ENRICH_KIND, jobs: 3,
    work: async ({ progress }) => enrichProject({ store, project_id, config, progress }) });
  return { run: started.run, status: 'running', done: false };
}
