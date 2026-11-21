// Q: Which way of asking LAYA (cloud base model, zero-shot) best detects the 5 Tier A anchors?
// Live calls only. One question per call (AGENT.md "LAYA: how the model works").
// Variants:
//   noul      - briefing + passage as state, one positive yes/no question
//   choiceAB  - briefing + passage as state, two-option choice with neutral keys A/B and boundary descriptions
//   choiceAB_bare - passage only as state; the boundary descriptions carry the definition
// Scored against data/answer_keys/tierA_draft.json (DRAFT until Nik verifies). Prints JSON on the last line.
import { readFileSync, writeFileSync, mkdirSync } from 'node:fs';
import { chunkIntoTemporalPoints } from '../src/pregraph/beat_chunker.js';
import { SPECIALISTS } from '../src/pregraph/socratic_classifier.js';
import { boundlessKey } from '../src/pipeline/real_graph.js';

const EP = process.env.BOUNDLESS_SYSTEMONE_URL || 'https://api.inference.boundless.network/v1/systemone';
const key = boundlessKey();
const KEY = JSON.parse(readFileSync('data/answer_keys/tierA_draft.json', 'utf8'));
const full = readFileSync(KEY.source, 'utf8');
const tps = Object.fromEntries(chunkIntoTemporalPoints(full).map(t => [t.tp_id, t]));
const B = Object.fromEntries(SPECIALISTS.map(s => [s.key, s.briefing]));

const AB = {
  cast:     ['yes: at least one person or being is present, acting, speaking or being addressed in the passage', 'no: no person or being is present; only places, objects, titles or headings'],
  prop:     ['yes: a tangible movable object is present or handled in the passage', 'no: no movable object; only people, places, speech or abstract things'],
  location: ['yes: the passage establishes or describes the physical place where the moment happens', 'no: the passage does not establish a place; it is speech, action or description of people or objects'],
  action:   ['yes: someone or something physically moves or acts visibly in the passage', 'no: nothing physically moves; it is speech, thought or static description'],
  dialogue: ['yes: words are spoken aloud by someone in the passage', 'no: no words are spoken; it is narration, description or a heading'],
};
const NOUL_Q = {
  cast: 'Is a person or being present in this passage?', prop: 'Is a movable physical object present in this passage?',
  location: 'Does this passage establish the place where the moment happens?', action: 'Does someone or something physically move in this passage?',
  dialogue: 'Are words spoken aloud in this passage?',
};

let calls = 0, errors = 0; const lat = [];
async function call(state, q) {
  const t0 = Date.now(); calls++;
  try {
    const r = await fetch(EP, { method: 'POST', headers: { Authorization: `Bearer ${key}`, 'Content-Type': 'application/json' },
      body: JSON.stringify({ model: 'convaiinnovations/laya', state, questions: { q } }) });
    lat.push(Date.now() - t0);
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    return (await r.json())?.answers?.q ?? null;
  } catch (e) { errors++; return null; }
}
const VARIANTS = {
  noul: async (k, text) => { const a = await call(`${B[k]}\n\nPASSAGE:\n${text}`, { type: 'noul', instructions: NOUL_Q[k] }); return typeof a?.noul === 'number' ? a.noul : null; },
  choiceAB: async (k, text) => { const a = await call(`${B[k]}\n\nPASSAGE:\n${text}`, { type: 'choice', instructions: NOUL_Q[k], criteria: { A: AB[k][0], B: AB[k][1] } }); return a?.probabilities?.A ?? null; },
  choiceAB_bare: async (k, text) => { const a = await call(text, { type: 'choice', instructions: NOUL_Q[k], criteria: { A: AB[k][0], B: AB[k][1] } }); return a?.probabilities?.A ?? null; },
};

const t0 = Date.now(), rows = [];
for (const [tp, labels] of Object.entries(KEY.labels)) {
  const text = tps[tp].source_slice.text;
  for (const [k, truth] of Object.entries(labels)) {
    const ps = await Promise.all(Object.values(VARIANTS).map(f => f(k, text)));
    rows.push({ tp, k, truth, ...Object.fromEntries(Object.keys(VARIANTS).map((v, i) => [v, ps[i]])) });
  }
  process.stdout.write(`${tp} `);
}
const summary = {};
for (const v of Object.keys(VARIANTS)) {
  const scored = rows.filter(r => r.truth !== null && r[v] !== null);
  const acc = scored.filter(r => (r[v] >= 0.5) === r.truth).length / scored.length;
  const mean = arr => arr.length ? arr.reduce((a, b) => a + b, 0) / arr.length : null;
  const pos = mean(scored.filter(r => r.truth).map(r => r[v])), neg = mean(scored.filter(r => !r.truth).map(r => r[v]));
  const per = Object.fromEntries(Object.keys(AB).map(k => { const s = scored.filter(r => r.k === k); return [k, s.length ? +(s.filter(r => (r[v] >= 0.5) === r.truth).length / s.length).toFixed(3) : null]; }));
  summary[v] = { accuracy: +acc.toFixed(3), mean_p_when_true: +pos.toFixed(3), mean_p_when_false: +neg.toFixed(3), separation: +(pos - neg).toFixed(3), per_anchor: per, scored: scored.length, missing: rows.filter(r => r[v] === null).length };
}
const base = rows.filter(r => r.truth !== null); const majority = Math.max(base.filter(r => r.truth).length, base.filter(r => !r.truth).length) / base.length;
const out = { answer_key_status: KEY.status, slices: Object.keys(KEY.labels).length, majority_baseline: +majority.toFixed(3), calls, errors,
  avg_latency_ms: Math.round(lat.reduce((a, b) => a + b, 0) / (lat.length || 1)), duration_ms: Date.now() - t0, summary };
mkdirSync('records/.build', { recursive: true });
writeFileSync('records/.build/laya_prompting_rows.json', JSON.stringify(rows, null, 1));
console.log('\n' + JSON.stringify(out));
