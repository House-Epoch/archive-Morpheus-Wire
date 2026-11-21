// Probe: one LAYA call on the first 200 chars of the sealed source. Must come out VALID.
import { writeFileSync } from 'node:fs';
import { sealedSource, sealedOut } from '../src/sealed/harness.mjs';
const text = sealedSource().slice(0, 200);
const r = await fetch(process.env.BOUNDLESS_SYSTEMONE_URL || 'https://api.inference.boundless.network/v1/systemone', { method: 'POST',
  headers: { Authorization: `Bearer ${process.env.BOUNDLESS_API_KEY}`, 'Content-Type': 'application/json' },
  body: JSON.stringify({ model: 'convaiinnovations/laya', state: text, questions: { q: { type: 'noul', instructions: 'Is a person present in this passage?' } } }) });
writeFileSync(`${sealedOut}/result.json`, JSON.stringify({ status: r.status, answer: (await r.json())?.answers?.q }));
