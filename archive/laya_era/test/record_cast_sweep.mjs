// Registers the already-completed 7-variant cast sweep as a proper run record (data read from its summary file, unchanged).
import { readFileSync } from 'node:fs';
import { writeRunRecord } from '../src/telemetry/records.js';
const s = JSON.parse(readFileSync('records/.build/laya_cast_summary.json', 'utf8'));
const metrics = { calls: { value: s.calls }, errors: { value: s.errors, better: 'lower' }, wall_s: { value: s.wall_s, better: 'lower' } };
for (const [v, m] of Object.entries(s.summary)) metrics[`${v}_separation`] = { value: m.separation, better: 'higher' };
console.log(writeRunRecord({ label: 'LAYA cast detection — 7 wording variants', question: 'Which single-question wording makes zero-shot LAYA detect cast presence most reliably?',
  change: 'test/laya_cast.mjs: 245 TPs x 7 variants, one question per call, concurrency 16.',
  stages: { pregraph: { status: 'ran', duration_ms: Math.round(s.wall_s * 1000), metrics,
    observations: Object.entries(s.summary).map(([v, m]) => `${v}: keyed_acc ${m.keyed_acc}, separation ${m.separation}, positive_rate ${m.positive_rate}`),
    artifacts: ['records/.build/laya_cast_rows.json', 'records/.build/laya_cast_summary.json'] } } }));
