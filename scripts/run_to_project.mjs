// node scripts/run_to_project.mjs -> turns the saved known-cast run rows into a project the graph builder can open.
// Deterministic: same rows in, same graph out. Timepoints + source reused from the Tier A baseline project.
import { readFileSync, writeFileSync, mkdirSync, copyFileSync } from 'node:fs';
const RUN = 'run_20261018053431';
const base = 'records/projects/20261018_042126_tier-a-baseline-julie-full-script';
const baseState = JSON.parse(readFileSync(base + '/states/20261018_042209_1_pregraph.json', 'utf8'));
const rows = JSON.parse(readFileSync('records/.build/laya_known_rows.json', 'utf8'));
const id = '20261018_053431_laya-known-cast-two-pass', name = 'LAYA known cast two-pass (ENTRY_018)';
const tps = new Set(baseState.graph.timepoints.map(t => t.id));
const nodes = new Map(), edges = [];
const add = (nid, label, type, tp, kind, props = {}) => {
  if (!tps.has(tp)) return;
  if (!nodes.has(nid)) nodes.set(nid, { id: nid, type, label, props: { run: RUN, ...props, time_points: 0 } });
  nodes.get(nid).props.time_points++;
  edges.push({ source: nid, target: tp, kind });
};
for (const r of rows.p2) {
  for (const w of r.cast || []) add('cast_' + w, w, 'L4.characters', r.tp, 'present', { pass: 'known-cast choice' });
  for (const w of r.new || []) add('new_' + w, w + ' (new)', 'L4.characters', r.tp, 'new', { pass: 'someone new' });
  for (const c of ['prop', 'location', 'dialogue', 'action']) for (const w of r[c]?.words || []) add(`${c}_${w}`, w, `L4.${c}`, r.tp, 'flagged', { flag: c });
}
const graph = { ...baseState.graph, project: { id, name, sourceName: baseState.graph.project.sourceName }, nodes: [...nodes.values()], edges };
mkdirSync(`records/projects/${id}/states`, { recursive: true });
copyFileSync(base + '/source.txt', `records/projects/${id}/source.txt`);
writeFileSync(`records/projects/${id}/project.json`, JSON.stringify({ id, name, source: 'data/theres_something_about_julie.txt', created: '2026-10-18T05:34:31.000Z', chars: 24486, run: RUN }, null, 2));
const sid = '20261018_053431_1_pregraph';
writeFileSync(`records/projects/${id}/states/${sid}.json`, JSON.stringify({ id: sid, label: 'Known cast two-pass · ' + RUN, stage: 'pregraph', created: '2026-10-18T05:34:31.000Z', ms: 24000, counts: { timepoints: graph.timepoints.length, nodes: graph.nodes.length, edges: edges.length }, graph }, null, 2));
const top = [...nodes.values()].filter(n => n.type === 'L4.characters').sort((a, b) => b.props.time_points - a.props.time_points).slice(0, 8).map(n => `${n.label} ${n.props.time_points}`);
console.log(`project ${id}: ${graph.timepoints.length} tp, ${graph.nodes.length} nodes, ${edges.length} edges\ntop cast: ${top.join(', ')}`);
