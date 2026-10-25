// EXP-001: snapshot a finished project and roll it back to its Time Graph output (the graph binding first saw).
// READ-ONLY on Story Atom: reads sa_time_points, sa_nodes, sa_node_versions and sa_edges; writes two JSON files, never the store.
//   gold.json     - the finished graph today (Story Atom's own readGraph)
//   timegraph.json - the same project as it stood at CUTOFF: each node at its last version written at or before CUTOFF, nodes born
//                    later left out, parent edges made later left out, time point time_of_day cleared (Binding Round 1 writes it)
// Both are readGraph-shaped ({time_points, nodes, parents, semantic, ...}) because they go through Story Atom's own readGraph.
// Usage: node --env-file=<storyatom .env> studio/skill/snapshot-rollback.mjs
//   P (project id), CUTOFF (ISO time: the run log's 'before Binding' mark), OUT_DIR, SA_STORE_ROOT (a Story Atom checkout with node_modules)
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import { pathToFileURL } from 'node:url';

const P = process.env.P || 'project_test_5_run';
const CUTOFF = process.env.CUTOFF || '2026-10-24T22:25:42.855Z';
const OUT = process.env.OUT_DIR || '.';
const ROOT = process.env.SA_STORE_ROOT || 'C:/Users/Nikoles/Downloads/morpheuswire cloud app/storyatom/storyatom-cloud-mcp-commit';
const imp = rel => import(pathToFileURL(path.join(ROOT, rel)).href);
const { createSupabaseStore } = await imp('service/sa/store/index.mjs');
const { readGraph } = await imp('service/sa/reads.mjs');

const store = createSupabaseStore();
const cut = Date.parse(CUTOFF);
if (!Number.isFinite(cut)) throw new Error('CUTOFF is not a time');
const at = r => Date.parse(r.created_at);

const [tps, nodes, versions, edges] = await Promise.all(['sa_time_points', 'sa_nodes', 'sa_node_versions', 'sa_edges'].map(t => store.list(t, { project_id: P })));
const latest = new Map();
for (const v of versions) {
  if (at(v) > cut) continue;
  const had = latest.get(v.node_id);
  if (!had || v.version > had.version) latest.set(v.node_id, v);
}
const rolled = {
  sa_time_points: tps.filter(t => at(t) <= cut).map(t => ({ ...t, time_of_day: null })),
  sa_nodes: nodes.filter(n => latest.has(n.id)).map(n => {
    const d = latest.get(n.id).data ?? {};
    return { ...n, ...d, project_id: n.project_id, id: n.id, version: latest.get(n.id).version, fields: d.fields ?? {}, time_points: d.time_points ?? [], updated_at: latest.get(n.id).created_at };
  }),
  sa_edges: edges.filter(e => at(e) <= cut),
};
// Story Atom's own read over the rolled-back rows: every other table reads through to the real store (read-only)
const view = { ...store, list: (table, where) => (rolled[table] ? Promise.resolve(rolled[table].filter(r => Object.entries(where ?? {}).every(([k, v]) => r[k] === v))) : store.list(table, where)) };
const [gold, timegraph] = [await readGraph(store, P), await readGraph(view, P)];

fs.mkdirSync(OUT, { recursive: true });
const save = (name, obj) => {
  const text = JSON.stringify(obj);
  fs.writeFileSync(path.join(OUT, name), text);
  return { file: name, bytes: Buffer.byteLength(text), sha256: crypto.createHash('sha256').update(text).digest('hex') };
};
const files = [save('gold.json', gold), save('timegraph.json', timegraph)];
const manifest = {
  project: P, cutoff: CUTOFF, made_at: new Date().toISOString(),
  rows: { time_points: tps.length, nodes: nodes.length, node_versions: versions.length, edges: edges.length },
  kept: { time_points: rolled.sa_time_points.length, nodes: rolled.sa_nodes.length, edges: rolled.sa_edges.length, nodes_born_after_cutoff: nodes.length - rolled.sa_nodes.length },
  files,
};
fs.writeFileSync(path.join(OUT, 'manifest.json'), JSON.stringify(manifest, null, 2));
console.log(JSON.stringify(manifest, null, 2));
