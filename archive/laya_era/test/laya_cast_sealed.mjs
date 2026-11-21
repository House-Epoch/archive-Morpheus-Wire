// Clean LAYA cast test (sealed). One call per slice: a yes/no per word, "does this word name a character here?".
// No word filters, no capitalisation rules, no answer key, nothing from earlier runs. Scoring happens later, outside the seal.
import { writeFileSync } from 'node:fs';
import { sealedSource, sealedOut } from '../src/sealed/harness.mjs';
import { chunkIntoTemporalPoints } from '../src/pregraph/beat_chunker.js';
const EP = process.env.BOUNDLESS_SYSTEMONE_URL || 'https://api.inference.boundless.network/v1/systemone';
const tps = chunkIntoTemporalPoints(sealedSource());
const CONC = 16, BAR = 0.5; const s = { calls: 0, errors: 0, ms: 0, tin: 0, tout: 0 };
async function ask(state, questions) {
  s.calls++; const t = Date.now();
  try {
    const r = await fetch(EP, { method: 'POST', headers: { Authorization: `Bearer ${process.env.BOUNDLESS_API_KEY}`, 'Content-Type': 'application/json' },
      body: JSON.stringify({ model: 'convaiinnovations/laya', state, questions }) });
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    const j = await r.json(); s.tin += j.usage?.input_tokens ?? 0; s.tout += j.usage?.output_tokens ?? 0; return j.answers ?? null;
  } catch { s.errors++; return null; } finally { s.ms += Date.now() - t; }
}
const rows = new Array(tps.length); let i = 0; const t0 = Date.now();
await Promise.all(Array.from({ length: CONC }, async () => { while (i < tps.length) { const k = i++; const tp = tps[k];
  const text = tp.source_slice.text, w = text.split(/\s+/).filter(Boolean), q = {};
  w.forEach((x, j) => { q['w' + j] = { type: 'noul', instructions: `Does the word "${x}" (word ${j + 1}) name a character in this passage?` }; });
  const a = await ask(text, q);
  rows[k] = { tp: tp.tp_id, ok: !!a, names: a ? w.map((x, j) => ({ w: x, p: a['w' + j]?.noul ?? 0 })).filter(o => o.p >= BAR) : [] };
} }));
writeFileSync(`${sealedSource && sealedOut}/result.json`, JSON.stringify({ stats: { ...s, wall_s: (Date.now() - t0) / 1000, slices: tps.length, bar: BAR }, rows }, null, 1));
console.log(JSON.stringify({ ...s, wall_s: (Date.now() - t0) / 1000 }));
