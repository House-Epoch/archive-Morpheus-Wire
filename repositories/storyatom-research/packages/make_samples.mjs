// Regenerates the standalone demos' sample graph from the REAL pipeline (live LAYA calls to Boundless).
// No mock data: requires BOUNDLESS_API_KEY.   node packages/make_samples.mjs [stage=pregraph|adjust]
import { readFileSync, writeFileSync } from 'node:fs';
import { resolve, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { runRealPipeline } from '../src/pipeline/real_graph.js';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const stage = (process.argv.find(a => a.startsWith('stage=')) ?? 'stage=pregraph').slice(6);
const r = await runRealPipeline(readFileSync(resolve(root, 'data/theres_something_about_julie.txt'), 'utf-8'),
  { id: 'julie_demo', name: "There's Something About Julie", sourceName: 'data/theres_something_about_julie.txt' });
const g = stage === 'adjust' ? r.adjGraph : r.preGraph;
const json = JSON.stringify(g);
for (const p of ['graph-navigator', 'source-view']) writeFileSync(resolve(root, 'packages', p, 'demo', 'sample.json'), json);
console.log(`sample (${stage}, live): ${g.timepoints.length} time points, ${g.nodes.length} nodes, ${g.edges.length} edges; ${r.pre.telemetry.boundless_calls} Boundless calls`);
