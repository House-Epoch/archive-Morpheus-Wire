// Cast-only prompt sweep, full script, cloud base LAYA, zero-shot, ONE question per call.
// Each variant asks "is a character here?" a different way. No answer key needed to run:
// we report positive rate, score spread, separation on the draft key, and how variants agree.
import { readFileSync, writeFileSync, mkdirSync } from 'node:fs';
import { chunkIntoTemporalPoints } from '../src/pregraph/beat_chunker.js';
import { boundlessKey } from '../src/pipeline/real_graph.js';

const EP = process.env.BOUNDLESS_SYSTEMONE_URL || 'https://api.inference.boundless.network/v1/systemone';
const key = boundlessKey();
const CONC = Number(process.env.CAST_CONCURRENCY || 16);
const KEY = JSON.parse(readFileSync('data/answer_keys/tierA_draft.json', 'utf8'));
const tps = chunkIntoTemporalPoints(readFileSync(KEY.source, 'utf8'));

const ab = (yes, no) => ({ type: 'choice', criteria: { A: yes, B: no } });
const VARIANTS = {
  n_person:   { state: t => t, q: { type: 'noul', instructions: 'Is a person present in this passage?' } },
  n_character:{ state: t => t, q: { type: 'noul', instructions: 'Does a character appear in this screenplay passage?' } },
  n_speaks:   { state: t => t, q: { type: 'noul', instructions: 'Does a character speak or act in this passage?' } },
  n_named:    { state: t => t, q: { type: 'noul', instructions: 'Is a character mentioned by name in this passage?' } },
  n_fields:   { state: t => ({ document: 'screenplay excerpt', passage: t }), q: { type: 'noul', instructions: 'Does a character appear in the passage?' } },
  c_ab:       { state: t => t, q: { instructions: 'Is there a character in this passage?', ...ab('a character is present: speaking, acting, named or described', 'no character: only a place, object, heading or title') } },
  c_ab_short: { state: t => t, q: { instructions: 'Who is in this passage?', ...ab('characters, people', 'nobody, empty setting') } },
};

let calls = 0, errors = 0; const lat = [];
async function ask(state, q) {
  const t0 = Date.now(); calls++;
  try {
    const r = await fetch(EP, { method: 'POST', headers: { Authorization: `Bearer ${key}`, 'Content-Type': 'application/json' },
      body: JSON.stringify({ model: 'convaiinnovations/laya', state, questions: { q } }) });
    lat.push(Date.now() - t0);
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    const a = (await r.json())?.answers?.q;
    return typeof a?.noul === 'number' ? a.noul : (a?.probabilities?.A ?? null);
  } catch { errors++; return null; }
}

const jobs = tps.flatMap(tp => Object.entries(VARIANTS).map(([v, d]) => async () => ({ tp: tp.tp_id, v, p: await ask(d.state(tp.source_slice.text), d.q) })));
const out = new Array(jobs.length); let next = 0; const t0 = Date.now();
await Promise.all(Array.from({ length: CONC }, async () => { while (next < jobs.length) { const k = next++; out[k] = await jobs[k](); } }));
const wall = (Date.now() - t0) / 1000;

const byTp = {};
for (const r of out) (byTp[r.tp] ??= {})[r.v] = r.p;
const truth = Object.fromEntries(Object.entries(KEY.labels).map(([tp, l]) => [tp, l.cast]));
const summary = {};
for (const v of Object.keys(VARIANTS)) {
  const ps = Object.values(byTp).map(x => x[v]).filter(p => p !== null);
  const keyed = Object.entries(truth).filter(([tp, t]) => t !== null && byTp[tp]?.[v] != null);
  const mt = keyed.filter(([, t]) => t).map(([tp]) => byTp[tp][v]), mf = keyed.filter(([, t]) => !t).map(([tp]) => byTp[tp][v]);
  const avg = a => a.length ? a.reduce((s, x) => s + x, 0) / a.length : null;
  summary[v] = {
    answered: ps.length, positive_rate: +(ps.filter(p => p >= 0.5).length / ps.length).toFixed(3),
    mean_p: +avg(ps).toFixed(3), min: +Math.min(...ps).toFixed(3), max: +Math.max(...ps).toFixed(3),
    keyed_acc: +(keyed.filter(([tp, t]) => (byTp[tp][v] >= 0.5) === t).length / keyed.length).toFixed(3),
    mean_p_true: +avg(mt).toFixed(3), mean_p_false: +avg(mf).toFixed(3), separation: +(avg(mt) - avg(mf)).toFixed(3),
  };
}
mkdirSync('records/.build', { recursive: true });
writeFileSync('records/.build/laya_cast_rows.json', JSON.stringify(byTp, null, 1));
writeFileSync('records/.build/laya_cast_summary.json', JSON.stringify({ calls, errors, wall_s: wall, p50_ms: lat.sort((a, b) => a - b)[lat.length >> 1], summary }, null, 2));
console.log(JSON.stringify({ calls, errors, wall_s: wall }));
console.table(summary);
