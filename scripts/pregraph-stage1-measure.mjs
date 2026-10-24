// Measures stage 1 on a sample file with the real provider: node --env-file=.env scripts/pregraph-stage1-measure.mjs <file>
// Refuses any file whose name contains "full". Appends the cost log lines to .data/studio-costs.jsonl and writes
// logs/<stamp>_stage1-measure.json.
import { readFile, writeFile, appendFile, mkdir } from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { CONFIG, providerReady, stage1Windows } from '../studio/pregraph.mjs';

const root = path.resolve(fileURLToPath(new URL('..', import.meta.url)));
const file = process.argv[2];
if (!file) { console.error('usage: node --env-file=.env scripts/pregraph-stage1-measure.mjs <sample.txt>'); process.exit(2); }
if (/full/i.test(path.basename(file))) { console.error('refused: the file name contains "full"'); process.exit(2); }
const ready = providerReady();
if (!ready.ok) { console.error('missing ' + ready.missing_key_name); process.exit(2); }

const stamp = new Date().toISOString().replace(/[:.]/g, '-');
const run = 'measure-' + stamp;
const costs = path.join(root, process.env.FILE_DIR || '.data-loop', 'studio-costs.jsonl');
await mkdir(path.dirname(costs), { recursive: true });
await mkdir(path.join(root, 'logs'), { recursive: true });
const text = (await readFile(path.resolve(file), 'utf8')).replace(/\r\n?/g, '\n').trim();
const record = entry => appendFile(costs, JSON.stringify({ at: new Date().toISOString(), run, ...entry }) + '\n');

const { windows, summary } = await stage1Windows({ text, record, config: CONFIG });
await writeFile(path.join(root, 'logs', stamp + '_stage1-measure.json'), JSON.stringify({ run, file: path.basename(file), summary, windows }, null, 2));

console.log(`file: ${path.basename(file)}  provider: ${summary.provider}  model: ${summary.model}  effort: ${summary.effort}`);
console.log(`windows: ${summary.calls}  failed: ${summary.failed}  wall: ${(summary.wall_ms / 1000).toFixed(1)}s`);
console.log(`per-call total tokens: median ${summary.tokens.median}  p95 ${summary.tokens.p95}  max ${summary.tokens.max}  sum ${summary.tokens.total}`);
console.log(`input: median ${summary.input.median} max ${summary.input.max}   output: median ${summary.output.median} max ${summary.output.max}`);
const withDialogue = windows.filter(w => w.items?.dialogue.length || w.rejected_dialogue?.length);
const examples = [windows[2], withDialogue[0], withDialogue[Math.floor(withDialogue.length / 2)]].filter(Boolean);
for (const w of [...new Set(examples)].slice(0, 3)) {
  console.log(`\n--- window ${w.index} [${w.start}..${w.end}] ${w.error ? 'ERROR ' + w.error : ''}`);
  console.log(JSON.stringify(w.text));
  console.log('C: ' + (w.items?.characters.join('; ') || '-') + '   P: ' + (w.items?.props.join('; ') || '-') + '   L: ' + (w.items?.locations.join('; ') || '-'));
  for (const d of w.items?.dialogue ?? []) console.log('D kept: ' + JSON.stringify(d));
  for (const d of w.rejected_dialogue ?? []) console.log('D REJECTED: ' + JSON.stringify(d));
}
