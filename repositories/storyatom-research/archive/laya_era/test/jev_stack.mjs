// Jev cast — two arms on the same 245 slices, clean: no word filters, no capitalisation, nothing carried from other runs.
// Arm A (one call): one yes/no per word in the slice, "does this word name a character here?" -> names = words >= 0.5.
// Arm B (stack): "is a person present?" -> if yes, "which word refers to a person?" (choice over ALL words) -> "is anyone else present?" -> repeat (max 5).
import { readFileSync, writeFileSync, mkdirSync, existsSync } from 'node:fs';
import { chunkIntoTemporalPoints } from '../src/pregraph/beat_chunker.js';
import { writeRunRecord } from '../src/telemetry/records.js';

const env = Object.fromEntries(readFileSync('.env', 'utf8').split(/\r?\n/).filter(l => l.includes('=')).map(l => [l.slice(0, l.indexOf('=')), l.slice(l.indexOf('=') + 1).trim()]));
const EP = env.TYPESAFE_SYSTEMONE_URL, MODEL = env.TYPESAFE_MODEL, KEYV = env.TYPE_SAFE_API;
if (!EP || !MODEL || !KEYV) throw new Error('Jev not configured in .env. No calls made.');
const KEY = JSON.parse(readFileSync('data/answer_keys/tierA_draft.json', 'utf8'));
const tps = chunkIntoTemporalPoints(readFileSync(KEY.source, 'utf8'));
const CONC = 16, BAR = 0.5, MAXLOOP = 5;
const stat = { A: { calls: 0, errors: 0, ms: 0, tin: 0, tout: 0 }, B: { calls: 0, errors: 0, ms: 0, tin: 0, tout: 0 } };

async function ask(arm, state, questions) {
  const s = stat[arm]; s.calls++; const t = Date.now();
  try {
    const r = await fetch(EP, { method: 'POST', headers: { Authorization: `Bearer ${KEYV}`, 'Content-Type': 'application/json' }, body: JSON.stringify({ model: MODEL, state, questions }) });
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    const j = await r.json(); s.tin += j.usage?.input_tokens ?? 0; s.tout += j.usage?.output_tokens ?? 0; return j.answers ?? null;
  } catch { s.errors++; return null; } finally { s.ms += Date.now() - t; }
}
async function pool(items, fn) { const out = new Array(items.length); let i = 0;
  await Promise.all(Array.from({ length: CONC }, async () => { while (i < items.length) { const k = i++; out[k] = await fn(items[k], k); } })); return out; }
const wordsOf = text => text.split(/\s+/).filter(Boolean);

async function armA(tp) {
  const text = tp.source_slice.text, w = wordsOf(text), q = {};
  w.forEach((x, i) => { q['w' + i] = { type: 'noul', instructions: `Does the word "${x}" (word ${i + 1}) name a character in this passage?` }; });
  const a = await ask('A', text, q); if (!a) return { tp: tp.tp_id, ok: false, names: [] };
  const names = w.map((x, i) => ({ w: x, p: a['w' + i]?.noul ?? 0 })).filter(o => o.p >= BAR);
  return { tp: tp.tp_id, ok: true, names };
}
async function armB(tp) {
  const text = tp.source_slice.text, w = wordsOf(text);
  const pres = (await ask('B', text, { q: { type: 'noul', instructions: 'Is a person present, acting, speaking or mentioned in this passage?' } }))?.q?.noul;
  const row = { tp: tp.tp_id, ok: pres != null, present: pres ?? null, names: [], loops: 0 };
  if (pres == null || pres < BAR) return row;
  const taken = new Set();
  for (let loop = 0; loop < MAXLOOP; loop++) {
    row.loops++;
    const opts = w.map((x, i) => [i, x]).filter(([i]) => !taken.has(i));
    if (!opts.length) break;
    const pick = (await ask('B', text, { q: { type: 'choice', instructions: taken.size ? 'Which word refers to another person, not already found?' : 'Which word refers to a person?', criteria: Object.fromEntries(opts.map(([i, x]) => ['w' + i, x])) } }))?.q?.probabilities;
    if (!pick) break;
    const [k, p] = Object.entries(pick).sort((x, y) => y[1] - x[1])[0], i = Number(k.slice(1));
    taken.add(i); row.names.push({ w: w[i], p });
    const found = row.names.map(n => n.w).join(', ');
    const more = (await ask('B', text, { q: { type: 'noul', instructions: `Besides ${found}, is anyone else present, acting, speaking or mentioned in this passage?` } }))?.q?.noul;
    if (more == null || more < BAR) break;
  }
  return row;
}

const t0 = Date.now();
const A = await pool(tps, armA); const msA = Date.now() - t0;
const t1 = Date.now();
const B = await pool(tps, armB); const msB = Date.now() - t1;
const byA = Object.fromEntries(A.map(r => [r.tp, r])), byB = Object.fromEntries(B.map(r => [r.tp, r]));
const score = has => { const o = { hit: 0, miss: 0, false_alarm: 0, correct_empty: 0 };
  for (const [tp, l] of Object.entries(KEY.labels)) { if (typeof l.cast !== 'boolean') continue; const h = has(tp); o[l.cast ? (h ? 'hit' : 'miss') : (h ? 'false_alarm' : 'correct_empty')]++; } return o; };
const sA = score(tp => byA[tp]?.names.length > 0), sB = score(tp => byB[tp]?.names.length > 0);
const idx = rows => { const m = {}; rows.forEach(r => new Set(r.names.map(n => n.w)).forEach(w => (m[w] ??= []).push(r.tp))); return m; };
const iA = idx(A), iB = idx(B);
const top = m => Object.entries(m).sort((a, b) => b[1].length - a[1].length).slice(0, 15).map(([w, t]) => `${w} (${t.length})`).join(', ');
mkdirSync('records/.build', { recursive: true });
writeFileSync('records/.build/jev_stack_rows.json', JSON.stringify({ A, B }, null, 1));

// graph state for the session's project, so the graph builder shows every name at every time point (one node per name per arm)
const proj = process.env.TESTBED_PROJECT, pdir = proj && `records/projects/${proj}`;
if (pdir && existsSync(pdir)) {
  const pj = JSON.parse(readFileSync(`${pdir}/project.json`, 'utf8')), src = readFileSync(`${pdir}/source.txt`, 'utf8');
  const timepoints = tps.map((t, i) => ({ id: t.tp_id, index: i, label: t.scene_slugline || `time point ${i + 1}`, start: i * 100, end: i * 100 + 100 }));
  const nodes = [], edges = [];
  for (const [arm, m, tag] of [['A', iA, 'one-call'], ['B', iB, 'stack']]) for (const [w, list] of Object.entries(m)) {
    nodes.push({ id: `${arm}:${w}`, type: 'L4.characters', label: `${w} · ${tag}`, props: { arm: tag, time_points: list.length } });
    const rows = arm === 'A' ? byA : byB;
    list.forEach(tp => edges.push({ source: `${arm}:${w}`, target: tp, kind: tag, p: rows[tp].names.find(n => n.w === w)?.p }));
  }
  const sid = new Date().toISOString().replace(/[-:]/g, '').replace(/\..+/, '').replace('T', '_') + '_jev_stack';
  mkdirSync(`${pdir}/states`, { recursive: true });
  writeFileSync(`${pdir}/states/${sid}.json`, JSON.stringify({ id: sid, label: 'Jev cast · one-call vs stack', stage: 'pregraph', created: new Date().toISOString(), ms: msA + msB,
    counts: { timepoints: timepoints.length, nodes: nodes.length, edges: edges.length },
    graph: { project: { id: pj.id, name: pj.name, sourceName: pj.source }, source: { name: pj.source, text: src }, timepoints, nodes, edges } }));
  console.log('graph state written:', `${pdir}/states/${sid}.json`);
} else console.log('no TESTBED_PROJECT — graph state skipped');

const metrics = {};
for (const [arm, s, sc, ms] of [['one_call', stat.A, sA, msA], ['stack', stat.B, sB, msB]]) {
  Object.assign(metrics, {
    [`${arm}_calls`]: { value: s.calls }, [`${arm}_errors`]: { value: s.errors, better: 'lower' }, [`${arm}_wall_s`]: { value: ms / 1000, better: 'lower' },
    [`${arm}_mean_call_ms`]: { value: Math.round(s.ms / Math.max(1, s.calls)), better: 'lower' },
    [`${arm}_tokens_in`]: { value: s.tin, better: 'lower' }, [`${arm}_tokens_out`]: { value: s.tout, better: 'lower' },
    [`${arm}_cast_hits`]: { value: sc.hit }, [`${arm}_cast_misses`]: { value: sc.miss, better: 'lower' }, [`${arm}_cast_false_alarms`]: { value: sc.false_alarm, better: 'lower' },
    [`${arm}_tokens_per_hit`]: { value: sc.hit ? Math.round((s.tin + s.tout) / sc.hit) : null, better: 'lower' } });
}
const rec = writeRunRecord({ label: 'Jev cast — one-call word check vs three-step stack',
  question: 'On the same 245 slices, does Jev name characters better with one call (yes/no per word) or with the stack (present? -> which word? -> anyone else?), and at what token cost?',
  change: 'New test/jev_stack.mjs, run through the testbed. Jev (TypeSafe jev-latest). Every word asked, no filters, nothing carried across runs. Bar 0.5.',
  stages: { pregraph: { status: 'ran', duration_ms: msA + msB, metrics,
    accuracy: { key: 'tierA_draft (unverified), cast, one-call arm', checked: sA.hit + sA.miss + sA.false_alarm + sA.correct_empty, correct: sA.hit + sA.correct_empty },
    observations: [`one-call cast: ${JSON.stringify(sA)}`, `stack cast: ${JSON.stringify(sB)}`, `one-call names: ${top(iA)}`, `stack names: ${top(iB)}`,
      `stack mean loops when present: ${(B.filter(r => r.loops).reduce((a, r) => a + r.loops, 0) / Math.max(1, B.filter(r => r.loops).length)).toFixed(2)}`],
    artifacts: ['records/.build/jev_stack_rows.json'] } } });
console.log(JSON.stringify({ A: { ...stat.A, wall_s: msA / 1000, cast: sA }, B: { ...stat.B, wall_s: msB / 1000, cast: sB }, record: rec }));
console.log('one-call top:', top(iA)); console.log('stack top:', top(iB));
