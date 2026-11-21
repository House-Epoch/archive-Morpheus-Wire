// Build a ticket folder from pipeline runs: calls.jsonl (the ticket's waves, tagged with run) and metrics.json (per run and wave).
// node src/tickets.mjs <ticket folder> <waves comma list> <run> [run ...]
import fs from 'node:fs';
import path from 'node:path';
import { ROOT } from './lib.mjs';

const [ticket, waves, ...runs] = process.argv.slice(2);
const W = new Set(waves.split(','));
const dir = path.join(ROOT, 'runs', ticket); fs.mkdirSync(dir, { recursive: true });
const lines = [], metrics = { ticket, waves: [...W], runs: {} };
for (const run of runs) {
  const rd = path.join(ROOT, 'runs', 'pipeline', run);
  const calls = fs.readFileSync(path.join(rd, 'calls.jsonl'), 'utf8').trim().split('\n').map(JSON.parse).filter(c => W.has(c.wave));
  for (const c of calls) lines.push(JSON.stringify({ run, ...c }));
  const score = JSON.parse(fs.readFileSync(path.join(rd, 'score.json'), 'utf8'));
  metrics.runs[run] = { waves: Object.fromEntries(Object.entries(score.waves).filter(([k]) => W.has(k))), cost_usd: +calls.reduce((a, c) => a + 0, 0) };
  metrics.runs[run].cost_usd = +Object.values(metrics.runs[run].waves).reduce((a, w) => a + w.cost_usd, 0).toFixed(4);
}
fs.writeFileSync(path.join(dir, 'calls.jsonl'), lines.join('\n') + '\n');
fs.writeFileSync(path.join(dir, 'metrics.json'), JSON.stringify(metrics, null, 1));
console.log(`${ticket}: ${lines.length} calls from ${runs.join(', ')}`);
