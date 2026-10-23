// FAN-OUT for Stage 1 (local mode). Story Atom's own EXTRACT job is unchanged; the only addition is dispatch:
//   extractJobsFor  - Story Atom's own extract job (built by its own jobBody) for each time point, cursor untouched,
//                     plus the time point id and one transport sentence (dispatch only)
//   applyInOrder    - applies the filled forms into Story Atom strictly in job order through its own submitJob
//   reconcile       - an entry naming a node that already exists (same kind, same name) becomes an update of that
//                     node with merged time points, because parallel workers could not see it.
import { EXTRACT_WINDOW, currentJob, jobBody, submitJob } from './pass.mjs';
import { loadGraph } from './validator.mjs';
import { KINDS } from './level_dag.mjs';

export const TRANSPORT_NOTE = 'You have no tools in this call. Reply with only the JSON arguments you would pass to story_atom_submit: {"forms": {<form kind>: [entries]}}.';
const norm = s => String(s || '').toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim();
const empty = v => v === undefined || v === null || v === '' || (Array.isArray(v) && !v.length);

/** Story Atom's own extract jobs for the given (or all not-yet-extracted) time points. Reads only. */
export async function extractJobsFor(store, project_id, timePointIds = null) {
  const project = await store.get('sa_projects', { id: project_id });
  const through = project?.graph_pass?.extract_through ?? 0;
  const tps = await store.list('sa_time_points', { project_id }, { order: 'order.asc' });
  const jobs = [];
  for (let i = 0; i < tps.length; i++) {
    const t = tps[i];
    if (timePointIds ? !timePointIds.includes(t.id) : t.order <= through) continue;
    // exactly the descriptor currentJob builds with the extract cursor just before this time point
    const window = tps.slice(i, i + EXTRACT_WINDOW);
    const j = { done: false, stage: 'extract', job: `extract_${t.id}`, time_points: window.map(w => w.id), window, last: tps.at(-1).order };
    jobs.push({ ...(await jobBody(store, project_id, j)), time_point: t.id, transport: TRANSPORT_NOTE });
  }
  return jobs;
}

/** Turn name matches into updates of the existing node; drop empty fields so an update never blanks stored values. */
export async function reconcile(store, project_id, forms) {
  const graph = await loadGraph(store, project_id);
  const byName = new Map();
  for (const n of graph.nodes.values()) byName.set(n.kind + '|' + norm(n.name), n);
  const out = {};
  for (const [kind, entries] of Object.entries(forms || {})) {
    if (!Array.isArray(entries) || !KINDS.includes(kind)) { out[kind] = entries; continue; }
    out[kind] = entries.map(e => {
      if (!e || typeof e !== 'object' || e.node !== undefined) return e;
      const hit = byName.get(kind + '|' + norm(e.name));
      if (!hit) return e;
      const upd = { node: hit.id, expected_version: hit.version };
      for (const [k, v] of Object.entries(e)) if (k !== 'name' && !empty(v)) upd[k] = v;
      upd.time_points = [...new Set([...(hit.time_points || []), ...(e.time_points || [])])];
      return upd;
    });
  }
  return out;
}

/**
 * Submit filled forms in job order. filled: Map<tpId, forms|null> (null = submitted empty so the cursor moves and the
 * gap is visible). Stops at the first time point not yet filled. One Story Atom submit per time point.
 * Returns {applied: [{time_point, written, rejected, empty}], waiting_for, done, stage}.
 */
export async function applyInOrder(store, project_id, filled, { written_by = 'stage1' } = {}) {
  const applied = [];
  for (;;) {
    const cur = await currentJob(store, project_id);
    if (cur.stage !== 'extract') return { applied, waiting_for: null, done: true, stage: cur.stage };
    const tp = cur.time_points[0];
    if (!filled.has(tp)) return { applied, waiting_for: tp, done: false, stage: cur.stage };
    const forms = filled.get(tp) ? await reconcile(store, project_id, filled.get(tp)) : {};
    const r = await submitJob(store, { project_id, job: cur.job, forms, written_by });
    if (!r.accepted) throw Object.assign(new Error('EXTRACT_SUBMIT_REFUSED'), { detail: r.problem });
    applied.push({ time_point: tp, written: r.written, rejected: r.rejected?.length || 0, empty: !filled.get(tp) });
    filled.delete(tp);
  }
}
