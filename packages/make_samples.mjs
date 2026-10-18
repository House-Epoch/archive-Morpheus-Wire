// Regenerates the standalone demos' sample graph from the benchmark screenplay.
//   node packages/make_samples.mjs
import { readFileSync, writeFileSync } from 'node:fs';
import { resolve, dirname } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const { buildGraph } = await import(pathToFileURL(resolve(root, 'scripts/demo_graph.js')).href);
const g = buildGraph(readFileSync(resolve(root, 'data/theres_something_about_julie.txt'), 'utf-8'),
  { id: 'julie_demo', name: "There's Something About Julie", sourceName: 'data/theres_something_about_julie.txt' });
const json = JSON.stringify(g);
for (const p of ['graph-navigator', 'source-view']) writeFileSync(resolve(root, 'packages', p, 'demo', 'sample.json'), json);
console.log(`sample: ${g.timepoints.length} time points, ${g.nodes.length} nodes, ${g.edges.length} edges`);
