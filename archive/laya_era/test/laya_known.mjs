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
// ---- laya_known.mjs: two-pass known-cast run (header above shared with laya_float.mjs) ----
// Pass 1: cast float (flag >= 0.2, multi-pick). Known cast = words floated in >= 2 slices, persisted to records/known_cast.json (merged across runs).
// Pass 2: "Which of these known characters is here?" in batches of <= 15 + "someone new" + "nobody from this list"; winner = beats "nobody" in its batch.
// "someone new" -> open multi-pick excluding known names. Other categories pick with known-cast words removed from the list.
import { existsSync } from 'node:fs';
const tokOf = text => text.split(/\s+/).map((w, i) => ({ i, w: w.replace(/^[^\p{L}\p{N}]+|[^\p{L}\p{N}]+$/gu, '') })).filter(t => t.w);
async function pool(fn) { const out = new Array(tps.length); let n = 0;
  await Promise.all(Array.from({ length: CONC }, async () => { while (n < tps.length) { const k = n++; out[k] = await fn(tps[k], tokOf(tps[k].source_slice.text)); } })); return out; }
const t0 = Date.now();
const p1 = await pool(async (tp, toks) => { const text = tp.source_slice.text;
  const f = await pA(text, 'Is there a character in this passage?', 'yes, a character', 'no character');
  return { tp: tp.tp_id, flag: f, words: f !== null && f >= FLOOR ? (await multiPick(text, 'Which words name the character?', toks)).map(t => t.w) : [] }; });
const counts = {}; p1.forEach(r => new Set(r.words).forEach(w => counts[w] = (counts[w] || 0) + 1));
const prior = existsSync('records/known_cast.json') ? JSON.parse(readFileSync('records/known_cast.json', 'utf8')).names : [];
const known = [...new Set([...prior, ...Object.entries(counts).filter(([, c]) => c >= 2).map(([w]) => w)])];
writeFileSync('records/known_cast.json', JSON.stringify({ updated: new Date().toISOString(), rule: 'floated as cast in >= 2 slices of one run', names: known }, null, 1));
const knownSet = new Set(known.map(w => w.toLowerCase())), BATCH = 15;
const batches = []; for (let i = 0; i < known.length; i += BATCH) batches.push(known.slice(i, i + BATCH));
const CATS2 = { prop: 'object or prop', location: 'place or location', dialogue: 'spoken line of dialogue', action: 'physical action' };
let newCalls = 0;
const p2 = await pool(async (tp, toks) => { const text = tp.source_slice.text, row = { tp: tp.tp_id, cast: [], new: [] };
  let wantNew = false;
  await Promise.all(batches.map(async b => {
    const crit = Object.fromEntries(b.map((n, j) => [`k${j}`, n])); crit.NEW = 'someone new, not on this list'; crit.NONE = 'nobody from this list';
    const pr = (await ask(text, { type: 'choice', instructions: 'Which of these known characters is in this passage?', criteria: crit }))?.probabilities; if (!pr) return;
    b.forEach((n, j) => { if ((pr[`k${j}`] ?? 0) > (pr.NONE ?? 1)) row.cast.push(n); });
    if ((pr.NEW ?? 0) > (pr.NONE ?? 1)) wantNew = true;
  }));
  if (wantNew) { newCalls++; row.new = (await multiPick(text, 'Which words name the new character?', toks.filter(t => !knownSet.has(t.w.toLowerCase())))).map(t => t.w); }
  const free = toks.filter(t => !knownSet.has(t.w.toLowerCase()));
  for (const [c, noun] of Object.entries(CATS2)) { const f = await pA(text, `Is there a ${noun} in this passage?`, `yes, a ${noun}`, `no ${noun}`);
    row[c] = { flag: f, words: f !== null && f >= FLOOR ? (await multiPick(text, `Which words name the ${noun}?`, free)).map(t => t.w) : [] }; }
  return row; });
const wall_ms = Date.now() - t0, by1 = Object.fromEntries(p1.map(r => [r.tp, r])), by2 = Object.fromEntries(p2.map(r => [r.tp, r]));
const score = (c, has) => { const o = { hit: 0, miss: 0, false_alarm: 0, correct_empty: 0 };
  for (const [tp, l] of Object.entries(KEY.labels)) { if (typeof l[c] !== 'boolean' || !by2[tp]) continue; const h = has(tp); o[l[c] ? (h ? 'hit' : 'miss') : (h ? 'false_alarm' : 'correct_empty')]++; } return o; };
const res = { cast_pass1: score('cast', tp => by1[tp].words.length > 0), cast_pass2: score('cast', tp => by2[tp].cast.length + by2[tp].new.length > 0) };
for (const c of Object.keys(CATS2)) res[c] = score(c, tp => (by2[tp][c].flag ?? 0) >= FLOOR);
const index = { cast: {}, new: {} }; for (const c of Object.keys(CATS2)) index[c] = {};
p2.forEach(r => { r.cast.forEach(n => (index.cast[n] ??= []).push(r.tp)); r.new.forEach(n => (index.new[n] ??= []).push(r.tp)); for (const c of Object.keys(CATS2)) new Set(r[c].words).forEach(w => (index[c][w] ??= []).push(r.tp)); });
const top = c => Object.entries(index[c]).sort((a, b) => b[1].length - a[1].length).slice(0, 12).map(([w, t]) => `${w} (${t.length})`).join(', ');
writeFileSync('records/.build/laya_known_rows.json', JSON.stringify({ p1, p2 }, null, 1));
writeFileSync('records/.build/laya_known_index.json', JSON.stringify(index, null, 1));
const metrics = { calls: { value: calls }, errors: { value: errors, better: 'lower' }, wall_s: { value: wall_ms / 1000, better: 'lower' }, known_cast: { value: known.length }, batches: { value: batches.length }, new_character_calls: { value: newCalls } };
for (const [c, o] of Object.entries(res)) { metrics[`${c}_misses`] = { value: o.miss, better: 'lower' }; metrics[`${c}_false_alarms`] = { value: o.false_alarm, better: 'lower' }; }
const c2 = res.cast_pass2;
const rec = writeRunRecord({ label: 'LAYA known-cast two-pass — enum choice + someone new', question: 'Does choosing from a run-built known-cast list (batched, "nobody" as the bar) float cast as well as the open pick, and does removing cast words clean the other categories?',
  change: 'New test/laya_known.mjs: pass 1 cast float -> records/known_cast.json (>= 2 slices); pass 2 batched known-cast choice with NEW/NONE options; other categories pick from non-cast words. Flag bar 0.2.',
  stages: { pregraph: { status: 'ran', duration_ms: wall_ms, metrics, accuracy: { key: 'tierA_draft (unverified), cast pass 2', checked: c2.hit + c2.miss + c2.false_alarm + c2.correct_empty, correct: c2.hit + c2.correct_empty },
    observations: [`known cast (${known.length}): ${known.join(', ')}`, ...Object.entries(res).map(([c, o]) => `${c}: ${JSON.stringify(o)}`), ...Object.keys(index).map(c => `${c} top: ${top(c)}`)],
    artifacts: ['records/known_cast.json', 'records/.build/laya_known_rows.json', 'records/.build/laya_known_index.json'] } } });
console.log(JSON.stringify({ calls, errors, wall_s: wall_ms / 1000, known: known.length, batches: batches.length, newCalls, record: rec }));
console.log('known:', known.join(', '));
for (const [c, o] of Object.entries(res)) console.log(c, JSON.stringify(o));
for (const c of Object.keys(index)) console.log(c, 'top:', top(c));
