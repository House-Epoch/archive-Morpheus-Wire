// Cast name-loop review sweep: 3 review wordings, same flag + pick. Full script, zero-shot cloud LAYA.
// control: "Is X the full name?"  adversarial: "Is anything wrong with X?"  neighbour: "Does <next word> belong to the name X?"
// Also: misses vs false alarms on the draft key, and a searchable index name -> time points.
import { readFileSync, writeFileSync, mkdirSync } from 'node:fs';
import { chunkIntoTemporalPoints } from '../src/pregraph/beat_chunker.js';
import { boundlessKey } from '../src/pipeline/real_graph.js';
import { writeRunRecord } from '../src/telemetry/records.js';

const EP = process.env.BOUNDLESS_SYSTEMONE_URL || 'https://api.inference.boundless.network/v1/systemone';
const key = boundlessKey(), CONC = 16;
const KEY = JSON.parse(readFileSync('data/answer_keys/tierA_draft.json', 'utf8'));
const tps = chunkIntoTemporalPoints(readFileSync(KEY.source, 'utf8'));
let calls = 0, errors = 0; const lat = [];
async function ask(state, q) {
  const t0 = Date.now(); calls++;
  try {
    const r = await fetch(EP, { method: 'POST', headers: { Authorization: `Bearer ${key}`, 'Content-Type': 'application/json' },
      body: JSON.stringify({ model: 'convaiinnovations/laya', state, questions: { q } }) });
    lat.push(Date.now() - t0); if (!r.ok) throw new Error(`HTTP ${r.status}`);
    return (await r.json())?.answers?.q ?? null;
  } catch { errors++; return null; }
}
const pA = async (text, instr, a, b) => (await ask(text, { type: 'choice', instructions: instr, criteria: { A: a, B: b } }))?.probabilities?.A ?? null;
async function pick(text, instr, toks) {
  if (!toks.length) return null;
  const opts = toks.slice(0, 100), r = await ask(text, { type: 'choice', instructions: instr, criteria: Object.fromEntries(opts.map(t => [`t${t.i}`, t.w])) });
  const pr = r?.probabilities; if (!pr) return null;
  const best = Object.entries(pr).sort((x, y) => y[1] - x[1])[0]; return opts.find(t => `t${t.i}` === best[0]) ?? null;
}
const fail = {}; const bump = (m, k) => { (fail[m] ??= {})[k] = (fail[m][k] || 0) + 1; };
const nm = ws => ws.map(x => x.w).join(' ');
async function oneName(text, toks, used, mode) {
  const first = await pick(text, 'Which word is part of the name of the character?', toks.filter(t => !used.has(t.i)));
  if (!first) { bump(mode, 'pick_failed'); return null; }
  let ws = [first]; used.add(first.i);
  if (mode === 'neighbour') {
    for (const dir of [1, -1]) while (ws.length < 3) {
      const edge = dir > 0 ? ws.at(-1).i : ws[0].i, nb = toks.find(t => t.i === edge + dir);
      if (!nb) break;
      const p = await pA(text, `Does "${nb.w}" belong to the name "${nm(ws)}"?`, `yes, "${nb.w}" is part of the name`, `no, "${nb.w}" is a different word`);
      if (p === null || p < 0.5) break;
      used.add(nb.i); dir > 0 ? ws.push(nb) : ws.unshift(nb);
    }
    if (ws.length === 3) bump(mode, 'cap_words'); return nm(ws);
  }
  for (let w = 0; w < 3; w++) {
    const name = nm(ws);
    const p = mode === 'control'
      ? await pA(text, `Is "${name}" the full name of the character, as written in the passage?`, 'yes, that is the full name', 'no, part of the name is missing')
      : 1 - (await pA(text, `Is anything wrong with "${name}" as the character's full name?`, 'yes, a word is missing or wrong', 'no, it is exactly the full name') ?? 1);
    if (p >= 0.5) return name;
    if (w === 2) { bump(mode, 'cap_words'); return name; }
    const nx = await pick(text, 'Which word is part of the name of the character?', toks.filter(t => !used.has(t.i)));
    if (!nx) { bump(mode, 'pick_failed'); return name; }
    used.add(nx.i); ws.push(nx); ws.sort((a, b) => a.i - b.i);
  }
}
async function castLoop(text, toks, mode) {
  const names = [], used = new Set();
  for (let n = 0; n < 4; n++) {
    const other = names.length ? ` other than ${names.join(', ')}` : '';
    const p = await pA(text, `Is there a character${other} in this passage?`, `yes, a character${other}`, `no character${other}`);
    if (p === null) { bump(mode, 'error'); break; } if (p < 0.5) break;
    const name = await oneName(text, toks, used, mode); if (name) names.push(name);
    if (n === 3) bump(mode, 'cap_names');
  }
  return names;
}
async function dialogueLoop(text, toks) { // flag -> pick start -> grow right while "same sentence?" says yes (cap 30 words)
  const p = await pA(text, 'Is there a spoken line of dialogue in this passage?', 'yes, someone speaks a line', 'no spoken line');
  if (p === null || p < 0.5) return null;
  const s = await pick(text, 'Which word does the spoken line start with?', toks);
  if (!s) { bump('dialogue', 'pick_failed'); return null; }
  const ws = [s];
  while (ws.length < 30) {
    const nb = toks.find(t => t.i === ws.at(-1).i + 1); if (!nb) { bump('dialogue', 'slice_edge'); break; }
    const q = await pA(text, `Is "${nb.w}" part of the same sentence as "${nm(ws)}"?`, `yes, "${nb.w}" continues the same sentence`, `no, the sentence ended before "${nb.w}"`);
    if (q === null || q < 0.5) break; ws.push(nb);
  }
  if (ws.length === 30) bump('dialogue', 'cap_words'); return nm(ws);
}
const MODES = ['control', 'adversarial', 'neighbour'];
const t0 = Date.now(), rows = new Array(tps.length); let next = 0;
await Promise.all(Array.from({ length: CONC }, async () => { while (next < tps.length) {
  const k = next++, tp = tps[k], text = tp.source_slice.text;
  const toks = text.split(/\s+/).map((w, i) => ({ i, w: w.replace(/^[^\p{L}\p{N}]+|[^\p{L}\p{N}]+$/gu, '') })).filter(t => t.w);
  const row = { tp: tp.tp_id }; for (const m of MODES) row[m] = await castLoop(text, toks, m);
  row.dialogue = await dialogueLoop(text, toks); rows[k] = row; } }));
const wall_ms = Date.now() - t0, byTp = Object.fromEntries(rows.map(r => [r.tp, r]));
const keyed = c => Object.entries(KEY.labels).filter(([tp, l]) => typeof l[c] === 'boolean' && byTp[tp]);
const conf = (c, has) => { const o = { hit: 0, miss: 0, false_alarm: 0, correct_empty: 0 };
  for (const [tp, l] of keyed(c)) { const h = has(byTp[tp]); o[l[c] ? (h ? 'hit' : 'miss') : (h ? 'false_alarm' : 'correct_empty')]++; } return o; };
const res = {}; for (const m of MODES) { const ns = rows.flatMap(r => r[m]);
  res[m] = { ...conf('cast', r => r[m].length > 0), names: ns.length, multi_word: ns.filter(n => n.includes(' ')).length, cap_words: fail[m]?.cap_words || 0 }; }
res.dialogue = { ...conf('dialogue', r => !!r.dialogue), mean_words: +(rows.filter(r => r.dialogue).reduce((s, r) => s + r.dialogue.split(' ').length, 0) / Math.max(1, rows.filter(r => r.dialogue).length)).toFixed(1), fail: fail.dialogue };
const index = {}; for (const m of MODES) { index[m] = {}; rows.forEach(r => r[m].forEach(n => (index[m][n] ??= []).push(r.tp))); }
mkdirSync('records/.build', { recursive: true });
writeFileSync('records/.build/laya_review_rows.json', JSON.stringify(rows, null, 1));
writeFileSync('records/.build/laya_review_index.json', JSON.stringify(index, null, 1));
const metrics = { calls: { value: calls }, errors: { value: errors, better: 'lower' }, wall_s: { value: wall_ms / 1000, better: 'lower' } };
for (const m of MODES) { metrics[`${m}_misses`] = { value: res[m].miss, better: 'lower' }; metrics[`${m}_cap_words`] = { value: res[m].cap_words, better: 'lower' }; metrics[`${m}_multi_word`] = { value: res[m].multi_word }; }
metrics.dialogue_mean_words = { value: res.dialogue.mean_words };
const top = m => Object.entries(index[m]).sort((a, b) => b[1].length - a[1].length).slice(0, 10).map(([n, t]) => `${n} (${t.length})`).join(', ');
const rec = writeRunRecord({ label: 'LAYA review sweep — cast name closing + dialogue same-sentence', question: 'Which review wording lets the cast name loop close, and does a "same sentence?" neighbour challenge bound dialogue?',
  change: 'New test/laya_review.mjs: cast review control vs adversarial vs neighbour challenge; dialogue grows word by word while "same sentence?" says yes; searchable name->time point index.',
  stages: { pregraph: { status: 'ran', duration_ms: wall_ms, metrics, accuracy: { key: 'tierA_draft (unverified)', checked: keyed('cast').length, correct: res.neighbour.hit + res.neighbour.correct_empty },
    observations: [...MODES.map(m => `${m}: ${JSON.stringify(res[m])} | top: ${top(m)}`), `dialogue: ${JSON.stringify(res.dialogue)}`], artifacts: ['records/.build/laya_review_rows.json', 'records/.build/laya_review_index.json'] } } });
console.log(JSON.stringify({ calls, errors, wall_s: wall_ms / 1000, res, record: rec }, null, 1));
for (const m of MODES) console.log(m, '->', top(m));
for (const r of rows.filter(r => r.dialogue).slice(0, 6)) console.log(r.tp, '|', r.dialogue);
