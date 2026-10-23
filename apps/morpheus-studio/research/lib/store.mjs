// Run stores. Every run starts from a fresh copy of a script's Stage 1 baseline (snapshot only, empty journal), so runs
// never share state and the baseline is never written. readStore() replays snapshot + journal without taking the
// store lock, for metrics on finished (or still running) runs.
import fs from 'node:fs';
import path from 'node:path';
import { STUDIO } from '../../engine/deps.mjs';

export const WORKSPACE = path.resolve(STUDIO, '..', '..', '..', '..');
export const RUNS_DIR = process.env.RESEARCH_RUNS || path.join(WORKSPACE, '_research_runs');

// Named scripts: a Stage 1 baseline (Story Atom store after extract, before any Stage 2 pass) and an optional gold file.
export const SCRIPTS = {
  'power-rangers': { baseline: path.join(WORKSPACE, '_local_state', 'p4d', 'baseline_pr'), gold: 'power-rangers.json' },
  julie: { baseline: path.join(WORKSPACE, '_local_state', 'p4d', 'baseline_julie'), gold: 'julie.json' },
  // Stage 1 research: the same scripts before extract (time points only). Built per run from the baseline copy.
  'power-rangers-s1': { baseline: path.join(WORKSPACE, '_local_state', 'p4d', 'baseline_pr'), gold: 'power-rangers.json', preExtract: true },
  'julie-s1': { baseline: path.join(WORKSPACE, '_local_state', 'p4d', 'baseline_julie'), gold: 'julie.json', preExtract: true },
};

export function prepareRun(script, runId) {
  const s = SCRIPTS[script];
  if (!s) throw new Error(`unknown script ${script}; known: ${Object.keys(SCRIPTS).join(', ')}`);
  const runDir = path.join(RUNS_DIR, runId);
  const storeDir = path.join(runDir, 'store');
  fs.mkdirSync(storeDir, { recursive: true });
  if (s.preExtract) {   // the run's own copy: time points and source kept, every node removed, cursor at 0
    const snap = JSON.parse(fs.readFileSync(path.join(s.baseline, 'snapshot.json'), 'utf8'));
    for (const k of ['sa_nodes', 'sa_edges', 'sa_node_versions', 'sa_flags']) snap.tables[k] = [];
    for (const p of snap.tables.sa_projects) p.graph_pass = { extract_through: 0, cleanup_through: 0, l5_through: 0, rehydrate: false };
    fs.writeFileSync(path.join(storeDir, 'snapshot.json'), JSON.stringify(snap));
  } else {
    fs.copyFileSync(path.join(s.baseline, 'snapshot.json'), path.join(storeDir, 'snapshot.json'));
    const j = path.join(s.baseline, 'journal.jsonl');
    if (fs.existsSync(j) && fs.statSync(j).size) fs.copyFileSync(j, path.join(storeDir, 'journal.jsonl'));
  }
  return { runDir, storeDir };
}

const KEYS = { sa_sources: ['project_id', 'id'], sa_time_points: ['project_id', 'id'], sa_nodes: ['project_id', 'id'], sa_edges: ['project_id', 'child_id', 'parent_id'],
  sa_node_versions: ['project_id', 'node_id', 'version'], sa_workspaces: ['project_id', 'id'], sa_flags: ['project_id', 'id'], sa_graph_revisions: ['project_id'] };
const pk = (t, r) => JSON.stringify((KEYS[t] || ['id']).map(c => r[c]));
const matches = (r, w) => Object.entries(w || {}).every(([k, v]) => r[k] === v);

/** Every table of a Story Atom local store dir, read-only (snapshot + journal replay, no lock). */
export function readStore(dir) {
  const snap = JSON.parse(fs.readFileSync(path.join(dir, 'snapshot.json'), 'utf8')).tables;
  const maps = {};
  for (const [t, rows] of Object.entries(snap)) { maps[t] = new Map(); for (const r of rows) maps[t].set(pk(t, r), r); }
  const jf = path.join(dir, 'journal.jsonl');
  if (fs.existsSync(jf)) for (const line of fs.readFileSync(jf, 'utf8').split(/\r?\n/)) {
    if (!line) continue;
    let e; try { e = JSON.parse(line); } catch { continue; }
    const m = (maps[e.table] ??= new Map());
    if (e.op === 'put') m.set(pk(e.table, e.row), { ...(m.get(pk(e.table, e.row)) || {}), ...e.row });
    else if (e.op === 'remove') for (const [k, r] of m) if (matches(r, e.where)) m.delete(k);
  }
  return Object.fromEntries(Object.entries(maps).map(([t, m]) => [t, [...m.values()]]));
}
