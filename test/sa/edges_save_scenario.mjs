// Scenario for edges_save.test.mjs (not a test file itself). A fixed save with parent links: characters, then actions born
// from them (structured edges), one parent not written yet (a pending edge) and one disallowed parent (kept as text).
// Returns a canonical dump of the saved nodes, edges and flags: rows sorted, wall-clock and run columns dropped.
import { submitForm } from '../../service/sa/forms.mjs';
import { createMemoryStore } from '../../service/sa/store/memory.mjs';
import { createCommitStore } from '../../service/sa/store/commit.mjs';
import { projectWithTimePoints } from '../helpers/project.mjs';

export const EDGE_SCENARIO_ROWS = 12;
const tp = i => `time_point_${String(i).padStart(4, '0')}`;
const DROP = new Set(['created_at', 'updated_at', 'resolved_at', 'job_id', 'run_id', 'written_by', 'project_id']);
const clean = v => {
  if (Array.isArray(v)) return v.map(clean);
  if (v && typeof v === 'object') return Object.fromEntries(Object.keys(v).filter(k => !DROP.has(k)).sort().map(k => [k, clean(v[k])]));
  return v;
};

export async function edgesScenario({ commit }) {
  const n = EDGE_SCENARIO_ROWS;
  const base = createMemoryStore();
  const store = commit ? createCommitStore({ base, log: () => {} }) : base;
  const { project_id } = await projectWithTimePoints(n, store);
  const chars = await submitForm(store, { project_id, kind: 'characters', written_by: 'test', entries:
    Array.from({ length: n }, (_, i) => ({ name: `Person ${i + 1}`, appearance: `look ${i + 1}`, time_points: [tp(i + 1)] })) });
  const parents = chars.written.map(w => w.node);
  const entries = Array.from({ length: n }, (_, i) => ({ name: `beat ${i + 1}`, born_from: [parents[i]], time_points: [tp(i + 1)] }));
  entries[0].born_from = ['character_nobody'];   // not written: a pending edge
  entries[1].born_from = [tp(1)];                // a time point is never a parent: kept as text
  await submitForm(store, { project_id, kind: 'action', written_by: 'test', entries });
  if (commit) await store.flush();
  const out = {};
  for (const t of ['sa_nodes', 'sa_edges', 'sa_flags']) {
    out[t] = (await store.list(t, { project_id }, { includeRetired: true })).map(clean)
      .sort((a, b) => (JSON.stringify(a) < JSON.stringify(b) ? -1 : 1));
  }
  return out;
}
