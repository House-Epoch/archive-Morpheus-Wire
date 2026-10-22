// PARALLEL STAGE 1 (local mode). The cloud loop hands out one EXTRACT job at a time. Locally, many single-shot
// workers fill extract forms at once; this module keeps Story Atom the only writer:
//   extractJobsFor  - the real extract job (prompt + verbatim source + forms) for any time points, cursor untouched
//   applyInOrder    - submits filled forms strictly in time-point order through the normal submitJob path
//   reconcile       - mechanical: an entry naming a node that already exists (same kind, same name) becomes an
//                     update of that node with merged time points, because parallel workers could not see it.
import { readFileSync } from 'node:fs';
import { STAGE_FORMS, currentJob, submitJob, changeGraph } from './pass.mjs';
import { buildForm } from './forms.mjs';
import { buildTimePointForm } from './time_points.mjs';
import { compactJobOptions } from './job-options.mjs';
import { loadGraph } from './validator.mjs';
import { KINDS, allowedParents } from './level_dag.mjs';
import { isTimePoint } from './ids.mjs';

const EXTRACT_PROMPT = readFileSync(new URL('../../skill/prompts/extract.md', import.meta.url), 'utf8').trim();
const norm = s => String(s || '').toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim();
const empty = v => v === undefined || v === null || v === '' || (Array.isArray(v) && !v.length);

/** Extract jobs for the given (or all not-yet-extracted) time points. Reads only. */
export async function extractJobsFor(store, project_id, timePointIds = null) {
  const graph = await loadGraph(store, project_id);
  const project = await store.get('sa_projects', { id: project_id });
  const through = project?.graph_pass?.extract_through ?? 0;
  let tps = await store.list('sa_time_points', { project_id }, { order: 'order.asc' });
  tps = timePointIds ? tps.filter(t => timePointIds.includes(t.id)) : tps.filter(t => t.order > through);
  const forms = {};
  for (const k of STAGE_FORMS.extract) forms[k] = k === 'time_point' ? buildTimePointForm(graph) : buildForm(k, graph);
  // Single-shot worker: the bare extract prompt, never the tool loop (a worker has no tools and must not look for any).
  const instructions = EXTRACT_PROMPT + '\n\nYOU ARE A SINGLE-SHOT FORM FILLER. You have no tools and need none: do not run commands, read files or look anything up. '
    + 'Read only the one time point given in "source" and fill the "forms" given with it. Code saves your answer and builds every id.'
    + '\n\nPARENTS: in born_from, give the NAMES (exactly as you named them in this answer) of each entry\'s parents present in this moment, '
    + 'from the kinds listed in its parent_kinds (for example an action\'s character and location). Code links names to the real nodes.'
    + '\n\nFORM EXECUTION ORDER: EXTRACT creates the entity nodes first. Do not invent ids or write semantic_relation here.'
    + '\n\nRETURN: only a JSON object {<form kind>: [entries]} using the form kinds listed in forms. Leave out any kind with nothing to add. No prose.';
  // each worker sees only its own time point wherever a form offers time points
  const only = (v, id) => {
    if (Array.isArray(v)) return v.map(x => only(x, id));
    if (!v || typeof v !== 'object') return v;
    const o = {};
    for (const [k, c] of Object.entries(v)) o[k] = k === 'time_points' && Array.isArray(c) ? [id] : k === 'options' && Array.isArray(c) && c.length && c.every(isTimePoint) ? [id] : only(c, id);
    return o;
  };
  return tps.map(t => compactJobOptions({ project_id, stage: 'extract', job: `extract_${t.id}`, time_point: t.id, instructions, source: `[${t.id}] ${t.text}`, forms: only(forms, t.id) }));
}

// Screenplay cues carry delivery marks that are not part of the name: EVAN (V.O.), MILO (CONT'D).
const cueName = s => String(s || '').replace(/\s*\((?:v\.?\s*o\.?|o\.?\s*s\.?|o\.?\s*c\.?|cont'?d|continued|pre-?lap|filtered|on phone|off)\)\s*/gi, ' ').trim();
const PRONOUNS = new Set(['he', 'she', 'him', 'her', 'they', 'them', 'it', 'i', 'you', 'we', 'us', 'me', 'his', 'hers', 'their']);

/**
 * Parallel workers cannot see each other's nodes, so the ordered writer matches mechanically before each write:
 *   same kind + same name (cue marks stripped)            -> update of that node
 *   characters: a single first name naming exactly one   -> update of that character (EVAN -> EVAN MERCER)
 *   characters: a bare pronoun ("he", "She")             -> dropped (not a person's name; the time point keeps its text)
 * Updates merge time points and never send empty fields, so nothing stored is blanked.
 */
export async function reconcile(store, project_id, forms) {
  const graph = await loadGraph(store, project_id);
  const byName = new Map(), firstNames = new Map();
  for (const n of graph.nodes.values()) {
    const key = norm(n.kind === 'characters' ? cueName(n.name) : n.name);
    byName.set(n.kind + '|' + key, n);
    if (n.kind === 'characters' && key.includes(' ')) { const f = key.split(' ')[0]; firstNames.set(f, firstNames.has(f) ? null : n); }
  }
  const out = {};
  for (const [kind, entries] of Object.entries(forms || {})) {
    if (!Array.isArray(entries) || !KINDS.includes(kind)) { out[kind] = entries; continue; }
    out[kind] = entries.filter(e => !(kind === 'characters' && e && typeof e === 'object' && e.node === undefined && PRONOUNS.has(norm(e.name)))).map(e => {
      if (!e || typeof e !== 'object' || e.node !== undefined) return e;
      const key = norm(kind === 'characters' ? cueName(e.name) : e.name);
      let hit = byName.get(kind + '|' + key);
      if (!hit && kind === 'characters' && key && !key.includes(' ')) hit = firstNames.get(key) || null;   // null = ambiguous: two people share it
      if (!hit) return kind === 'characters' && cueName(e.name) !== String(e.name).trim() ? { ...e, name: cueName(e.name) } : e;
      const upd = { node: hit.id, expected_version: hit.version };
      for (const [k, v] of Object.entries(e)) if (k !== 'name' && !empty(v)) upd[k] = v;
      upd.time_points = [...new Set([...(hit.time_points || []), ...(e.time_points || [])])];
      return upd;
    });
  }
  return out;
}

/** Find a node of one of `kinds` by name the way workers write names (cue marks stripped; a lone first name -> the one full name). */
function nameResolver(graph) {
  const nodes = [...graph.nodes.values()];
  return (kinds, v) => {
    if (typeof v !== 'string' || !v.trim()) return null;
    if (graph.nodes.has(v) && kinds.includes(graph.nodes.get(v).kind)) return v;
    const pool = nodes.filter(n => kinds.includes(n.kind));
    const key = norm(cueName(v));
    const exact = pool.find(n => norm(n.kind === 'characters' ? cueName(n.name) : n.name) === key);
    if (exact) return exact.id;
    if (key && !key.includes(' ')) { const f = pool.filter(n => n.kind === 'characters' && norm(cueName(n.name)).split(' ')[0] === key && norm(cueName(n.name)).includes(' ')); if (f.length === 1) return f[0].id; }
    return null;
  };
}

/**
 * Workers name parents in born_from (they cannot know ids). Ids pass through to the write; names are held back and
 * linked after the moment's entities exist (parents are written first), through the normal change form.
 */
async function holdParentNames(store, project_id, forms) {
  const graph = await loadGraph(store, project_id);
  const pending = [], out = {};
  for (const [kind, entries] of Object.entries(forms || {})) {
    if (!Array.isArray(entries) || !KINDS.includes(kind)) { out[kind] = entries; continue; }
    out[kind] = entries.map(e => {
      if (!e || typeof e !== 'object' || !Array.isArray(e.born_from)) return e;
      const ids = e.born_from.filter(x => graph.nodes.has(x)), names = e.born_from.filter(x => typeof x === 'string' && !graph.nodes.has(x));
      if (names.length) pending.push({ kind, node: e.node ?? null, name: e.name, names });
      const { born_from, ...rest } = e;
      return ids.length ? { ...rest, born_from: ids } : rest;
    });
  }
  return { forms: out, pending };
}

async function linkParents(store, project_id, pending, written_by) {
  const graph = await loadGraph(store, project_id);
  const find = nameResolver(graph);
  const byKind = {};
  for (const p of pending) {
    const id = p.node && graph.nodes.has(p.node) ? p.node : find([p.kind], p.name);
    if (!id) continue;
    const node = graph.nodes.get(id), parents = allowedParents(p.kind);
    const resolved = p.names.map(n => find(parents, n)).filter(Boolean).filter(x => x !== id);
    if (!resolved.length) continue;
    const born_from = [...new Set([...(graph.parents.get(id) || []), ...resolved])];
    (byKind[p.kind] ||= []).push({ node: id, expected_version: node.version, born_from });
  }
  if (!Object.keys(byKind).length) return { written: 0, rejected: 0 };
  const c = await changeGraph(store, { project_id, forms: byKind, written_by });
  return { written: c.written, rejected: c.rejected.length };
}

/**
 * Time point entries name their location / cast / props (a parallel worker cannot know ids). Map each name to the
 * node of that kind now in the graph; an existing id passes through; a name with no node is dropped (it was rejected
 * as an entity already, and stays visible as that flag). The entry is pinned to its own time point.
 */
export async function resolveTimePoint(store, project_id, tp, entries) {
  const graph = await loadGraph(store, project_id);
  const idOf = kind => v => {
    if (typeof v !== 'string') return null;
    if (graph.nodes.has(v) && graph.nodes.get(v).kind === kind) return v;
    const cast = kind === 'characters', key = norm(cast ? cueName(v) : v);
    const same = [...graph.nodes.values()].filter(n => n.kind === kind);
    const exact = same.find(n => norm(cast ? cueName(n.name) : n.name) === key);
    if (exact) return exact.id;
    if (cast && key && !key.includes(' ')) { const firsts = same.filter(n => norm(cueName(n.name)).split(' ')[0] === key && norm(cueName(n.name)).includes(' ')); if (firsts.length === 1) return firsts[0].id; }
    return null;
  };
  return entries.slice(0, 1).map(e => {
    const out = { ...e, time_point: tp };
    if ('location' in e) { const id = idOf('locations')(e.location); if (id) out.location = id; else delete out.location; }
    if (Array.isArray(e.cast)) out.cast = e.cast.map(idOf('characters')).filter(Boolean);
    if (Array.isArray(e.props)) out.props = e.props.map(idOf('props')).filter(Boolean);
    return out;
  });
}

/**
 * Submit filled forms in time-point order. filled: Map<tpId, forms|null> (null = flagged/abandoned: submitted empty
 * so the cursor moves and the gap is visible). Stops at the first time point not yet filled.
 * Returns {applied: [{time_point, written, rejected}], waiting_for, done}.
 */
export async function applyInOrder(store, project_id, filled, { written_by = 'stage1' } = {}) {
  const applied = [];
  for (;;) {
    const cur = await currentJob(store, project_id);
    if (cur.stage !== 'extract') return { applied, waiting_for: null, done: true, stage: cur.stage };
    const tp = cur.time_points[0];
    if (!filled.has(tp)) return { applied, waiting_for: tp, done: false };
    const all = filled.get(tp) ? await reconcile(store, project_id, filled.get(tp)) : {};
    // entities first (this advances the cursor), then parent links and the time point summary, names resolved to real ids
    const { time_point: tpEntries, ...rawEntities } = all;
    const { forms: entities, pending } = await holdParentNames(store, project_id, rawEntities);
    const r = await submitJob(store, { project_id, job: cur.job, forms: entities, written_by });
    if (!r.accepted) throw Object.assign(new Error('EXTRACT_SUBMIT_REFUSED'), { detail: r.problem });
    const links = pending.length ? await linkParents(store, project_id, pending, written_by) : { written: 0, rejected: 0 };
    let tpWritten = links.written, tpRejected = links.rejected;
    if (Array.isArray(tpEntries) && tpEntries.length) {
      const resolved = await resolveTimePoint(store, project_id, tp, tpEntries);
      const c = await changeGraph(store, { project_id, forms: { time_point: resolved }, written_by });
      tpWritten += c.written; tpRejected += c.rejected.length;
    }
    applied.push({ time_point: tp, written: r.written + tpWritten, rejected: (r.rejected?.length || 0) + tpRejected, empty: !filled.get(tp) });
    filled.delete(tp);
  }
}
