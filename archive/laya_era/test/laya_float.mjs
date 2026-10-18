// "Float everything": per slice, per category -> flag (score kept) -> multi-pick every word near the top -> "are these all?" -> re-pick once.
// No name assembly; the horizontal pass stitches fragments later. Flag bar swept post hoc (0.5..0.2); picks run for any flag >= 0.2.
import { readFileSync, writeFileSync, mkdirSync } from 'node:fs';
import { chunkIntoTemporalPoints } from '../src/pregraph/beat_chunker.js';
import { boundlessKey } from '../src/pipeline/real_graph.js';
import { writeRunRecord } from '../src/telemetry/records.js';

const EP = process.env.BOUNDLESS_SYSTEMONE_URL || 'https://api.inference.boundless.network/v1/systemone';
const key = boundlessKey(), CONC = 16, FLOOR = 0.2, BARS = [0.5, 0.4, 0.3, 0.2];
const KEY = JSON.parse(readFileSync('data/answer_keys/tierA_draft.json', 'utf8'));
const tps = chunkIntoTemporalPoints(readFileSync(KEY.source, 'utf8'));
const CATS = { cast: 'character', prop: 'object or prop', location: 'place or location', dialogue: 'spoken line of dialogue', action: 'physical action' };
let calls = 0, errors = 0;
async function ask(state, q) {
  calls++;
  try {
    const r = await fetch(EP, { method: 'POST', headers: { Authorization: `Bearer ${key}`, 'Content-Type': 'application/json' },
      body: JSON.stringify({ model: 'convaiinnovations/laya', state, questions: { q } }) });
    if (!r.ok) throw new Error(`HTTP ${r.status}`); return (await r.json())?.answers?.q ?? null;
  } catch { errors++; return null; }
}
const pA = async (text, instr, a, b) => (await ask(text, { type: 'choice', instructions: instr, criteria: { A: a, B: b } }))?.probabilities?.A ?? null;
async function multiPick(text, instr, toks) { // keep every word scoring >= 1/3 of the top score, max 6
  if (!toks.length) return [];
  const opts = toks.slice(0, 100), pr = (await ask(text, { type: 'choice', instructions: instr, criteria: Object.fromEntries(opts.map(t => [`t${t.i}`, t.w])) }))?.probabilities;
  if (!pr) return [];
  const sorted = Object.entries(pr).sort((x, y) => y[1] - x[1]), top = sorted[0][1];
  return sorted.filter(([, p]) => p >= top / 3).slice(0, 6).map(([k]) => opts.find(t => `t${t.i}` === k)).filter(Boolean);
}
let repicks = 0;
async function floatCat(text, toks, noun) {
  const flag = await pA(text, `Is there a ${noun} in this passage?`, `yes, a ${noun}`, `no ${noun}`);
  if (flag === null || flag < FLOOR) return { flag, words: [] };
  const used = new Set(), words = [];
  for (let round = 0; round < 2; round++) {
    const got = await multiPick(text, `Which words name the ${noun}?`, toks.filter(t => !used.has(t.i)));
    got.forEach(t => { used.add(t.i); words.push(t); });
    if (!words.length || round === 1) break;
    const list = words.map(t => `"${t.w}"`).join(', ');
    const all = await pA(text, `Are ${list} all the ${noun} words in this passage?`, 'yes, that is all of them', 'no, some are missing');
    if (all === null || all >= 0.5) break; repicks++;
  }
  return { flag: +flag.toFixed(3), words: words.sort((a, b) => a.i - b.i).map(t => t.w) };
}
const t0 = Date.now(), rows = new Array(tps.length); let next = 0;
await Promise.all(Array.from({ length: CONC }, async () => { while (next < tps.length) {
  const k = next++, tp = tps[k], text = tp.source_slice.text;
  const toks = text.split(/\s+/).map((w, i) => ({ i, w: w.replace(/^[^\p{L}\p{N}]+|[^\p{L}\p{N}]+$/gu, '') })).filter(t => t.w);
  const row = { tp: tp.tp_id }; for (const [c, n] of Object.entries(CATS)) row[c] = await floatCat(text, toks, n); rows[k] = row; } }));
const wall_ms = Date.now() - t0, byTp = Object.fromEntries(rows.map(r => [r.tp, r]));
const sweep = {}; for (const c of Object.keys(CATS)) { sweep[c] = {};
  const keyed = Object.entries(KEY.labels).filter(([tp, l]) => typeof l[c] === 'boolean' && byTp[tp]);
  for (const b of BARS) { const o = { hit: 0, miss: 0, false_alarm: 0, correct_empty: 0 };
    for (const [tp, l] of keyed) { const h = (byTp[tp][c].flag ?? 0) >= b; o[l[c] ? (h ? 'hit' : 'miss') : (h ? 'false_alarm' : 'correct_empty')]++; }
    sweep[c][b] = o; } }
const index = {}; for (const c of Object.keys(CATS)) { index[c] = {}; rows.forEach(r => [...new Set(r[c].words)].forEach(w => (index[c][w] ??= []).push(r.tp))); }
mkdirSync('records/.build', { recursive: true });
writeFileSync('records/.build/laya_float_rows.json', JSON.stringify(rows, null, 1));
writeFileSync('records/.build/laya_float_index.json', JSON.stringify(index, null, 1));
const metrics = { calls: { value: calls }, errors: { value: errors, better: 'lower' }, wall_s: { value: wall_ms / 1000, better: 'lower' }, repicks: { value: repicks } };
for (const c of Object.keys(CATS)) { metrics[`${c}_misses_at_0.2`] = { value: sweep[c][0.2].miss, better: 'lower' }; metrics[`${c}_index_terms`] = { value: Object.keys(index[c]).length }; }
const top = c => Object.entries(index[c]).sort((a, b) => b[1].length - a[1].length).slice(0, 12).map(([w, t]) => `${w} (${t.length})`).join(', ');
const castKeyed = sweep.cast[0.2];
const rec = writeRunRecord({ label: 'LAYA float-everything — multi-pick, all five categories, flag bar sweep', question: 'With no name assembly, how many keyed slices does each category catch as the flag bar drops from 0.5 to 0.2?',
  change: 'New test/laya_float.mjs: flag score kept; multi-pick (>= 1/3 of top, max 6); "are these all?" with one re-pick; index word -> time points. Full-name review removed.',
  stages: { pregraph: { status: 'ran', duration_ms: wall_ms, metrics, accuracy: { key: 'tierA_draft (unverified), cast @0.2', checked: Object.values(castKeyed).reduce((a, b) => a + b, 0), correct: castKeyed.hit + castKeyed.correct_empty },
    observations: Object.keys(CATS).map(c => `${c}: ${JSON.stringify(sweep[c])} | top: ${top(c)}`), artifacts: ['records/.build/laya_float_rows.json', 'records/.build/laya_float_index.json'] } } });
console.log(JSON.stringify({ calls, errors, wall_s: wall_ms / 1000, repicks, record: rec }));
for (const c of Object.keys(CATS)) { console.log(c, JSON.stringify(sweep[c])); console.log('   top:', top(c)); }
