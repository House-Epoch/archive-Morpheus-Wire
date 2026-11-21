// Small local generative models naming what they see, per time point, full script.
// Two calls per slice: ENTITIES (PERSON/PROP/LOCATION) and EXPRESSION (DIALOGUE/ACTION).
// Output format: one item per line, "LABEL: exact words from the slice", or NONE.
// Nothing is repaired: unknown labels = format errors; text not found verbatim in the slice = not_in_slice.
import fs from 'node:fs';
import { chunkIntoTemporalPoints } from '../src/pregraph/beat_chunker.js';

const MODELS = (process.env.SLM_MODELS || 'llama3.2:1b,phi4-mini').split(',');
const CONCURRENCY = Number(process.env.SLM_CONCURRENCY || 4);
const HOST = process.env.OLLAMA_HOST || 'http://127.0.0.1:11434';
const LIMIT = Number(process.env.SLM_LIMIT || 0);

const RULES = `Rules:
- One item per line, in the form LABEL: words
- The words must be copied exactly from the passage, same spelling and case, no added punctuation, no quotes, no explanation
- If there is nothing, write exactly NONE`;

const PROMPTS = {
  entities: {
    labels: ['PERSON', 'PROP', 'LOCATION'],
    system: `You read a short passage from a screenplay and list what is in it.
List every PERSON (a character or named individual), PROP (a physical object), and LOCATION (a place).
LABEL is exactly PERSON, PROP or LOCATION.
${RULES}`,
  },
  expression: {
    labels: ['DIALOGUE', 'ACTION'],
    system: `You read a short passage from a screenplay and list what is said and done in it.
List every DIALOGUE (words a character speaks, whole or partial) and ACTION (something a character or thing physically does).
LABEL is exactly DIALOGUE or ACTION.
${RULES}`,
  },
};

function parse(raw, labels) {
  const items = [], format_errors = [];
  for (const line of raw.split(/\r?\n/).map(l => l.trim()).filter(Boolean)) {
    if (line === 'NONE') continue;
    const i = line.indexOf(':');
    const label = i > 0 ? line.slice(0, i).trim() : null;
    if (!label || !labels.includes(label)) { format_errors.push(line); continue; }
    items.push({ label, text: line.slice(i + 1).trim() });
  }
  return { items, format_errors };
}

async function ask(model, kind, passage) {
  const t0 = performance.now();
  const res = await fetch(`${HOST}/api/chat`, {
    method: 'POST', signal: AbortSignal.timeout(60000),
    body: JSON.stringify({
      model, stream: false, options: { temperature: 0, seed: 7, num_predict: 256 },
      messages: [{ role: 'system', content: PROMPTS[kind].system }, { role: 'user', content: passage }],
    }),
  });
  if (!res.ok) throw new Error(`${res.status} ${await res.text()}`);
  const j = await res.json();
  return { raw: j.message.content, ms: performance.now() - t0, tokens: j.eval_count, runaway: j.done_reason === 'length' };
}

async function pool(tasks, n) {
  const out = new Array(tasks.length); let next = 0;
  await Promise.all(Array.from({ length: n }, async () => {
    while (next < tasks.length) { const k = next++; out[k] = await tasks[k](); }
  }));
  return out;
}

const source = fs.readFileSync('data/theres_something_about_julie.txt', 'utf8');
let tps = chunkIntoTemporalPoints(source);
if (LIMIT) tps = tps.slice(0, LIMIT);
const summary = {}, rows = [];

for (const model of MODELS) {
  await ask(model, 'entities', 'INT. ROOM - DAY'); // warm-up so model load isn't counted
  const t0 = performance.now();
  const tasks = tps.flatMap(tp => Object.keys(PROMPTS).map(kind => async () => {
    const passage = tp.source_slice?.text ?? tp.text;
    try {
      const r = await ask(model, kind, passage);
      const { items, format_errors } = parse(r.raw, PROMPTS[kind].labels);
      const not_in_slice = items.filter(it => !passage.includes(it.text)).length;
      return { model, tp: tp.id, kind, items, format_errors, not_in_slice, ms: r.ms, tokens: r.tokens, runaway: r.runaway, raw: r.raw };
    } catch (e) { return { model, tp: tp.id, kind, error: String(e.message || e) }; }
  }));
  const res = await pool(tasks, CONCURRENCY);
  const wall = (performance.now() - t0) / 1000;
  rows.push(...res);
  const ok = res.filter(r => !r.error), lat = ok.map(r => r.ms).sort((a, b) => a - b);
  const items = ok.flatMap(r => r.items);
  summary[model] = {
    time_points: tps.length, calls: res.length, errors: res.length - ok.length,
    wall_s: +wall.toFixed(1), calls_per_s: +(res.length / wall).toFixed(2),
    latency_ms_p50: Math.round(lat[Math.floor(lat.length * 0.5)] ?? 0),
    latency_ms_p95: Math.round(lat[Math.floor(lat.length * 0.95)] ?? 0),
    runaways: ok.filter(r => r.runaway).length,
    items: items.length,
    by_label: items.reduce((a, it) => (a[it.label] = (a[it.label] || 0) + 1, a), {}),
    not_in_slice: ok.reduce((a, r) => a + r.not_in_slice, 0),
    format_error_lines: ok.reduce((a, r) => a + r.format_errors.length, 0),
  };
  console.log(model, JSON.stringify(summary[model]));
}

fs.mkdirSync('records/.build', { recursive: true });
fs.writeFileSync('records/.build/slm_naming_rows.json', JSON.stringify(rows, null, 1));
fs.writeFileSync('records/.build/slm_naming_summary.json', JSON.stringify({ concurrency: CONCURRENCY, summary }, null, 2));
console.log('DONE');
