// Stacked LAYA loops, full script, zero-shot cloud base. Every decision is a LAYA call.
// Names (cast/prop/location): flag -> pick one slice word -> review "full name?" -> if no, remove picked words, pick again.
// Spans (dialogue/action): flag -> pick start word -> pick end word -> review "complete?" -> if no, pick a new end.
// Caps: 3 words per name, 4 names per slice, 3 end-tries per span. Cap hits are logged as failures.
import { readFileSync, writeFileSync, mkdirSync } from 'node:fs';
import { chunkIntoTemporalPoints } from '../src/pregraph/beat_chunker.js';
import { boundlessKey } from '../src/pipeline/real_graph.js';
import { writeRunRecord } from '../src/telemetry/records.js';

const EP = process.env.BOUNDLESS_SYSTEMONE_URL || 'https://api.inference.boundless.network/v1/systemone';
const key = boundlessKey();
const CONC = Number(process.env.LOOP_CONCURRENCY || 16);
const KEY = JSON.parse(readFileSync('data/answer_keys/tierA_draft.json', 'utf8'));
const tps = chunkIntoTemporalPoints(readFileSync(KEY.source, 'utf8'));
const NAME_CATS = { cast: 'character', prop: 'object or prop', location: 'place or location' };
const SPAN_CATS = { dialogue: 'spoken line of dialogue', action: 'physical action someone does' };

let calls = 0, errors = 0; const lat = [];
async function ask(state, q) {
  const t0 = Date.now(); calls++;
  try {
    const r = await fetch(EP, { method: 'POST', headers: { Authorization: `Bearer ${key}`, 'Content-Type': 'application/json' },
      body: JSON.stringify({ model: 'convaiinnovations/laya', state, questions: { q } }) });
    lat.push(Date.now() - t0);
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    return (await r.json())?.answers?.q ?? null;
  } catch { errors++; return null; }
}
const yes = async (text, instr, a, b) => { const r = await ask(text, { type: 'choice', instructions: instr, criteria: { A: a, B: b } }); const p = r?.probabilities?.A; return p == null ? null : p >= 0.5; };
async function pick(text, instr, toks) { // toks: [{i, w}]
  if (!toks.length) return null;
  const opts = toks.slice(0, 100), criteria = Object.fromEntries(opts.map(t => [`t${t.i}`, t.w]));
  const r = await ask(text, { type: 'choice', instructions: instr, criteria });
  const pr = r?.probabilities; if (!pr) return null;
  const best = Object.entries(pr).sort((x, y) => y[1] - x[1])[0]; return opts.find(t => `t${t.i}` === best[0]) ?? null;
}
const fail = {}; const bump = (c, k) => { (fail[c] ??= {})[k] = (fail[c][k] || 0) + 1; };
async function nameLoop(text, toks, cat) {
  const noun = NAME_CATS[cat], names = []; const used = new Set();
  for (let n = 0; n < 4; n++) {
    const other = names.length ? ` other than ${names.join(', ')}` : '';
    const f = await yes(text, `Is there a ${noun}${other} in this passage?`, `yes, a ${noun}${other}`, `no ${noun}${other}`);
    if (f === null) { bump(cat, 'error'); break; } if (!f) break;
    let words = [];
    for (let w = 0; w < 3; w++) {
      const rest = toks.filter(t => !used.has(t.i));
      const p = await pick(text, `Which word is part of the name of the ${noun}?`, rest);
      if (!p) { bump(cat, 'pick_failed'); break; }
      used.add(p.i); words.push(p); words.sort((a, b) => a.i - b.i);
      const name = words.map(x => x.w).join(' ');
      const full = await yes(text, `Is "${name}" the full name of the ${noun}, as written in the passage?`, 'yes, that is the full name', 'no, part of the name is missing');
      if (full) { words.done = true; break; }
      if (w === 2) bump(cat, 'cap_words');
    }
    if (words.length) names.push(words.map(x => x.w).join(' '));
    if (n === 3) bump(cat, 'cap_names');
  }
  return names;
}
async function spanLoop(text, toks, cat) {
  const noun = SPAN_CATS[cat];
  const f = await yes(text, `Is there a ${noun} in this passage?`, `yes, a ${noun}`, `no ${noun}`);
  if (f === null) { bump(cat, 'error'); return null; } if (!f) return null;
  const s = await pick(text, `Which word does the ${noun} start with?`, toks);
  if (!s) { bump(cat, 'pick_failed'); return null; }
  let from = s.i;
  for (let k = 0; k < 3; k++) {
    const e = await pick(text, `Which word does the ${noun} end with?`, toks.filter(t => t.i >= from));
    if (!e) { bump(cat, 'pick_failed'); return null; }
    const span = toks.filter(t => t.i >= s.i && t.i <= e.i).map(t => t.w).join(' ');
    const ok = await yes(text, `Is "${span}" the complete ${noun}?`, 'yes, complete', 'no, it continues or is cut off');
    if (ok) return span;
    from = e.i + 1; if (k === 2) { bump(cat, 'cap_tries'); return span; }
  }
}
const t0 = Date.now(); const rows = new Array(tps.length); let next = 0;
await Promise.all(Array.from({ length: CONC }, async () => {
  while (next < tps.length) {
    const k = next++, tp = tps[k], text = tp.source_slice.text;
    const toks = text.split(/\s+/).map((w, i) => ({ i, w: w.replace(/^[^\p{L}\p{N}]+|[^\p{L}\p{N}]+$/gu, '') })).filter(t => t.w);
    const row = { tp: tp.tp_id };
    for (const c of Object.keys(NAME_CATS)) row[c] = await nameLoop(text, toks, c);
    for (const c of Object.keys(SPAN_CATS)) row[c] = await spanLoop(text, toks, c);
    rows[k] = row;
  }
}));
const wall_ms = Date.now() - t0;
const cats = [...Object.keys(NAME_CATS), ...Object.keys(SPAN_CATS)];
const hits = Object.fromEntries(cats.map(c => [c, rows.filter(r => Array.isArray(r[c]) ? r[c].length : r[c]).length]));
const top = {}; for (const c of Object.keys(NAME_CATS)) { const m = {}; rows.forEach(r => r[c].forEach(n => m[n] = (m[n] || 0) + 1)); top[c] = Object.entries(m).sort((a, b) => b[1] - a[1]).slice(0, 12); }
const acc = {}; for (const c of cats) { const keyed = Object.entries(KEY.labels).filter(([, l]) => typeof l[c] === 'boolean'); const byTp = Object.fromEntries(rows.map(r => [r.tp, r]));
  const chk = keyed.filter(([tp]) => byTp[tp]); acc[c] = { checked: chk.length, correct: chk.filter(([tp, l]) => !!(Array.isArray(byTp[tp][c]) ? byTp[tp][c].length : byTp[tp][c]) === l[c]).length }; }
mkdirSync('records/.build', { recursive: true });
writeFileSync('records/.build/laya_loops_rows.json', JSON.stringify(rows, null, 1));
const metrics = { calls: { value: calls }, errors: { value: errors, better: 'lower' }, wall_s: { value: wall_ms / 1000, better: 'lower' },
  p50_ms: { value: lat.sort((a, b) => a - b)[lat.length >> 1] || 0, better: 'lower' }, ...Object.fromEntries(cats.map(c => [`${c}_slices_found`, { value: hits[c] }])) };
const p = writeRunRecord({ label: 'LAYA stacked loops — all five specialists', question: 'Can zero-shot LAYA name cast/props/locations word-by-word and bound dialogue/action spans, with every step a LAYA decision?',
  change: 'New test/laya_loops.mjs: flag -> pick -> review -> subtract-and-repick loops; A/B choice flags; caps 3 words/4 names/3 tries.',
  stages: { pregraph: { status: 'ran', duration_ms: wall_ms, metrics, accuracy: { key: 'tierA_draft (unverified)', checked: acc.cast.checked, correct: acc.cast.correct },
    observations: [`accuracy by category (draft key): ${JSON.stringify(acc)}`, `failures: ${JSON.stringify(fail)}`, `top names: ${JSON.stringify(top)}`], artifacts: ['records/.build/laya_loops_rows.json'] } } });
console.log(JSON.stringify({ calls, errors, wall_s: wall_ms / 1000, hits, acc, fail, record: p }, null, 1));
for (const c of Object.keys(top)) console.log(c, JSON.stringify(top[c]));
for (const r of rows.filter(r => /EVAN|MILO|ROSA/.test(tps.find(t => t.tp_id === r.tp).source_slice.text)).slice(0, 4)) console.log(JSON.stringify(r));
