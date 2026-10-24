import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { countTokens, timePointsOf } from './windows.mjs';
import { STAGE1_PROMPT, stage1Prompt, timeGraphTier1, timeGraphFormat, keyedAnswer, stage1Forms, stage1Call, stage1Windows, stage1TimePoints, answerFor, callModel, resetMs, retryWaitMs, CONFIG } from './pregraph.mjs';

const here = path.dirname(fileURLToPath(import.meta.url));
if (!process.env.STAGE2_SA_ROOT) {
  const guess = path.resolve(here, '../../../storyatom/storyatom-cloud-mcp-commit');
  if (fs.existsSync(guess)) process.env.STAGE2_SA_ROOT = guess;
}
const { loadDefs } = await import('./skill/schema.mjs');
const defs = await loadDefs();
const TITLE = 'STORY ATOM SCHEMA - TIME GRAPH';

const TP = 'time_point_0001';

test('STAGE1_PROMPT is lean, names all seven aspects and the snake_case naming rule', () => {
  assert.ok(countTokens(STAGE1_PROMPT) < 330, 'prompt has ' + countTokens(STAGE1_PROMPT) + ' tokens');
  for (const k of ['characters', 'wardrobe', 'locations', 'props', 'dialogue', 'action', 'time_of_day']) assert.ok(STAGE1_PROMPT.includes(k + ':'), k);
  assert.match(STAGE1_PROMPT, /snake_case/);
  assert.match(STAGE1_PROMPT, /character_evan_mercer/);
  assert.ok(STAGE1_PROMPT.includes('owners: who speaks each line, who does the action, who holds a prop, who wears an outfit, only when the text shows who.'));
  assert.ok(STAGE1_PROMPT.includes('"owners":[{"of":"the exact dialogue line, action, prop or outfit","rel":"spoken_by|done_by|held_by|worn_by","who":"character name as written"}]'));
});

test('stage1Forms: a known node is referenced by name, not created again; duplicates collapse', () => {
  const known = { characters: [{ node: 'character_evan_mercer', name: 'Evan Mercer' }], locations: [], props: [], time_point: [] };
  const f = stage1Forms({ characters: [{ name: ' evan   MERCER ' }, { name: 'Maya Cole', appearance: 'tall' }, 'Maya  Cole'], props: ['lamp', 'Lamp'] }, TP, known);
  assert.deepEqual(f.characters, [{ name: 'Maya Cole', appearance: 'tall', time_points: [TP] }]);
  assert.deepEqual(f.props, [{ name: 'lamp', time_points: [TP] }]);
  assert.deepEqual(f.time_point, [{ time_point: TP, cast: ['evan   MERCER', 'Maya Cole'], props: ['lamp'] }]);
});

test('stage1Forms passes values through verbatim: no checks (dialogue not in source, odd time_of_day)', () => {
  const f = stage1Forms({ dialogue: ['Not anywhere in the source.'], action: 'He leaves.', time_of_day: 'late night', locations: [{ name: 'Bar', interior_exterior: 'interior' }] }, TP, {});
  assert.deepEqual(f.dialogue, [{ name: 'Not anywhere in the source.', time_points: [TP] }]);
  assert.deepEqual(f.action, [{ name: 'He leaves.', time_points: [TP] }]);
  assert.deepEqual(f.time_of_day, [{ name: 'late night', time_points: [TP] }]);
  assert.deepEqual(f.locations, [{ name: 'Bar', interior_exterior: 'interior', time_points: [TP] }]);
  // time_of_day rides in its own time_point entry
  assert.deepEqual(f.time_point, [
    { time_point: TP, location: 'Bar', action: 'He leaves.', dialogue: ['Not anywhere in the source.'] },
    { time_point: TP, time_of_day: 'late night' },
  ]);
});

test('stage1Forms: no location key when none; known action/time_of_day are not recreated; dialogue always is; empty kinds dropped', () => {
  const known = { action: [{ name: 'He leaves.' }], dialogue: [{ name: 'Hi.' }], time_of_day: [{ name: 'night' }] };
  const f = stage1Forms({ action: 'He leaves.', dialogue: ['Hi.', 'Bye.'], time_of_day: 'night', characters: [] }, TP, known);
  assert.deepEqual(Object.keys(f).sort(), ['dialogue', 'time_point']);
  assert.deepEqual(f.dialogue, [{ name: 'Hi.', time_points: [TP] }, { name: 'Bye.', time_points: [TP] }]);
  assert.ok(!('location' in f.time_point[0]));
  assert.deepEqual(stage1Forms({}, TP, {}), {});
});

test('stage1Forms emits only the kinds the job offers', () => {
  const f = stage1Forms({ characters: ['Ann'], props: ['cup'], dialogue: ['Hi.'], action: 'Waves.' }, TP, {}, ['characters', 'time_point']);
  assert.deepEqual(Object.keys(f).sort(), ['characters', 'time_point']);
  assert.deepEqual(f.time_point[0].cast, ['Ann']);
});

test('timePointsOf matches Story Atom segmentation', () => {
  const crlf = timePointsOf('  one two\r\nthree\rfour  ');
  assert.deepEqual(crlf, [{ time_point: 'time_point_0001', order: 1, text: 'one two three four' }]);
  const words = Array.from({ length: 26 }, (_, i) => 'w' + (i + 1));
  const two = timePointsOf(words.join('\n'));
  assert.equal(two.length, 2);
  assert.equal(two[0].text.split(' ').length, 25);
  assert.equal(two[1].text, 'w26');
  assert.equal(two[1].time_point, 'time_point_0002');
  assert.deepEqual(timePointsOf('   '), []);
});

test('stage1Call and stage1Windows (fake model): one call per point, tokens recorded, unparsed -> empty answer', async () => {
  const seen = [], rows = [];
  const config = { ...CONFIG, parallel: 4, stage1Batch: 1, callModel: async a => {
    seen.push(a);
    if (a.prompt.startsWith('[time_point_0002]')) return { text: 'no json here', input: 50, output: 3 };
    return { text: '{"characters":["Ann"],"action":"x"}', input: 60, output: 10, reasoning: 0 };
  } };
  const text = Array.from({ length: 60 }, (_, i) => 'w' + i).join(' ');
  const r = await stage1Windows({ text, record: e => rows.push(e), config });
  assert.equal(r.windows.length, 3);
  assert.equal(r.summary.calls, 3);
  assert.deepEqual(r.windows[1].answer, {});
  assert.deepEqual(r.windows[0].answer.characters, ['Ann']);
  assert.ok(seen.every(a => a.effort === 'low' && a.verbosity === 'low' && a.maxTokens === 700 && a.system === timeGraphTier1(defs) && a.responseFormat.type === 'json_schema'));
  assert.equal(rows.filter(x => x.kind === 'model').length, 3);
  assert.equal(rows.find(x => x.time_point === 'time_point_0002').outcome, 'unparsed');
  assert.equal(rows.find(x => x.time_point === 'time_point_0001').items.characters, 1);
  assert.equal(stage1TimePoints, stage1Windows);
  const one = await stage1Call({ tp: { time_point: TP, text: 'a b' }, config: { ...config, callModel: async () => { throw new Error('boom'); } } });
  assert.equal(one.error, 'boom');
});

test('CONFIG default stage1 effort is low', () => { assert.equal(CONFIG.stage1Effort, process.env.PREGRAPH_STAGE1_EFFORT || 'low'); });

test('stage1Forms: repeated dialogue lines each become a node entry and stay in time_point dialogue', () => {
  const f = stage1Forms({ dialogue: ['Go.', 'Go.', 'Stay.'] }, TP, { dialogue: [{ name: 'Go.' }] });
  assert.deepEqual(f.dialogue, [{ name: 'Go.', time_points: [TP] }, { name: 'Go.', time_points: [TP] }, { name: 'Stay.', time_points: [TP] }]);
  assert.deepEqual(f.time_point[0].dialogue, ['Go.', 'Go.', 'Stay.']);
});

test('stage1Call records the parsed answer and raw text', async () => {
  const rows = [];
  const config = { ...CONFIG, callModel: async () => ({ text: '{"action":"x"}' + 'z'.repeat(3000), input: 1, output: 1 }) };
  await stage1Call({ tp: { time_point: TP, text: 'a' }, config, record: e => rows.push(e) });
  assert.deepEqual(rows[0].answer, { action: 'x' });
  assert.equal(rows[0].raw.length, 2000);
});

// Directive 20: two time points per call, every call in one wave, 429s waited out and the same call retried.
test('stage1Prompt: one point = STAGE1_PROMPT unchanged; two points change only the batching phrases', () => {
  assert.equal(stage1Prompt(1), STAGE1_PROMPT);
  const two = stage1Prompt(2);
  assert.notEqual(two, STAGE1_PROMPT);
  assert.match(two, /2 Story Atom time points, each marked \[time_point_id\]/);
  assert.match(two, /keyed by its time point id/);
  // the form line and the rules are word for word
  for (const line of STAGE1_PROMPT.split('\n').slice(1)) assert.ok(two.includes(line), line.slice(0, 40));
});

test('stage1Windows batch 2: half the calls, all at once, each point gets its own keyed answer', async () => {
  let running = 0, peak = 0;
  const seen = [];
  const config = { ...CONFIG, parallel: 0, stage1Batch: 2, callModel: async a => {
    seen.push(a); running++; peak = Math.max(peak, running);
    await new Promise(r => setTimeout(r, 20)); running--;
    const ids = [...a.prompt.matchAll(/\[(time_point_\d+)\]/g)].map(m => m[1]);
    return { text: JSON.stringify(Object.fromEntries(ids.map(id => [id, { dialogue: ['line ' + id] }]))), input: 300, output: 100 };
  } };
  const text = Array.from({ length: 125 }, (_, i) => 'w' + i).join(' ');   // 5 time points -> 3 calls
  const r = await stage1Windows({ text, config });
  assert.equal(seen.length, 3);
  assert.equal(peak, 3, 'one wave: every call in flight together');
  assert.ok(seen.every(a => a.system === timeGraphTier1(defs) && a.maxTokens === CONFIG.stage1MaxTokens * a.prompt.split('\n').length));
  assert.equal(seen[0].prompt.split('\n')[1].startsWith('[time_point_0002] '), true);
  assert.deepEqual(r.windows.map(w => w.answer.dialogue[0]), [1, 2, 3, 4, 5].map(n => 'line time_point_000' + n));
  assert.equal(r.summary.calls, 3);
  assert.equal(r.summary.time_points, 5);
  assert.equal(r.summary.cost_usd, Number(((900 * 0.10 + 300 * 0.50) / 1e6).toFixed(6)));
});

test('answerFor: keyed by id or bare number; a missing key is an empty answer', () => {
  const a = { time_point_0007: { action: 'a' }, '8': { action: 'b' } };
  assert.deepEqual(answerFor(a, 'time_point_0007', 2), { action: 'a' });
  assert.deepEqual(answerFor(a, 'time_point_0008', 2), { action: 'b' });
  assert.deepEqual(answerFor(a, 'time_point_0009', 2), {});
  assert.deepEqual(answerFor(a, 'time_point_0007', 1), { action: 'a' }, 'a one-point call keyed anyway is unwrapped');
  const plain = { action: 'c', dialogue: ['x'] };
  assert.equal(answerFor(plain, 'time_point_0007', 1), plain);
});

test('callModel openai: a 429 is waited out and the same call retried until it answers; headers logged', async () => {
  const h = o => new Headers(o);
  const replies = [
    { status: 429, headers: h({ 'retry-after-ms': '5' }), body: { error: { code: 'rate_limit_exceeded' } } },
    { status: 429, headers: h({ 'x-ratelimit-reset-requests': '10ms' }), body: { error: { code: 'slow_down' } } },
    { status: 200, headers: h({ 'x-ratelimit-limit-requests': '10000', 'x-ratelimit-remaining-tokens': '999000' }),
      body: { id: 'c1', choices: [{ message: { content: '{}' } }], usage: { prompt_tokens: 3, completion_tokens: 2 } } },
  ];
  const bodies = [], hits = [];
  const config = { ...CONFIG, provider: 'openai', openaiKey: 'k', retryJitterMs: 0, onRateLimit: e => hits.push(e),
    fetch: async (url, init) => { bodies.push(init.body); const r = replies.shift(); return { status: r.status, ok: r.status < 400, headers: r.headers, json: async () => r.body }; } };
  const out = await callModel({ model: 'gpt-6-luna', system: 's', prompt: 'p', maxTokens: 10, config });
  assert.equal(out.rate_limited, 2);
  assert.equal(new Set(bodies).size, 1, 'the same request each time');
  assert.deepEqual(hits.map(x => x.code), ['rate_limit_exceeded', 'slow_down']);
  assert.deepEqual(out.limits, { 'limit-requests': '10000', 'remaining-tokens': '999000' });
  // an empty quota is final, not retried forever
  const quota = { ...config, fetch: async () => ({ status: 429, ok: false, headers: h({}), json: async () => ({ error: { code: 'insufficient_quota', message: 'quota' } }) }) };
  await assert.rejects(callModel({ model: 'm', system: 's', prompt: 'p', maxTokens: 1, config: quota }), /http 429/);
});

test('resetMs and retryWaitMs read OpenAI spellings', () => {
  assert.equal(resetMs('6m0s'), 360000);
  assert.equal(resetMs('1.5s'), 1500);
  assert.equal(resetMs('20ms'), 20);
  assert.equal(resetMs(null), undefined);
  assert.equal(retryWaitMs(new Headers({ 'retry-after': '2' }), 0, { retryJitterMs: 0 }), 2000);
  assert.equal(retryWaitMs(new Headers({}), 3, { retryJitterMs: 0 }), 8000);
});

// ---------------------------------------------------------------- Time Graph tiered call
const tgConfig = (callModel, extra = {}) => ({ ...CONFIG, stage1Batch: 2, callModel, ...extra });

test('Time Graph Tier 1 is byte-identical whatever the time points (n=2 and n=1), schema first, strict json_schema', async () => {
  const seen = [];
  const config = tgConfig(async a => { seen.push(a); return { text: '{"time_points":[]}', input: 10, output: 2 }; });
  await stage1Call({ tps: [{ time_point: 'time_point_0001', text: 'one' }, { time_point: 'time_point_0002', text: 'two' }], config });
  await stage1Call({ tps: [{ time_point: 'time_point_0009', text: 'nine' }], config });
  assert.equal(seen.length, 2);
  assert.equal(seen[0].messages[0].content, seen[1].messages[0].content);
  assert.ok(seen[0].messages[0].content.startsWith(TITLE));
  assert.equal(seen[0].messages[0].role, 'system');
  assert.equal(seen[0].messages.length, 2, 'tier 2 is empty: system + tagged source');
  assert.equal(seen[0].messages[1].content, '[time_point_0001] one\n[time_point_0002] two');
  for (const a of seen) { assert.equal(a.responseFormat.type, 'json_schema'); assert.equal(a.responseFormat.json_schema.strict, true); }
  assert.equal(seen[0].cacheKey, seen[1].cacheKey);
  assert.deepEqual(seen[0].responseFormat, seen[1].responseFormat);
  assert.deepEqual(timeGraphFormat(defs).properties.time_points.items.properties.time_of_day.enum.slice(0, -1), defs.timeOfDay);
});

test('array answer {time_points:[...]} maps to one row per time point; the old keyed answer still maps; nulls are harmless', async () => {
  const tps = [{ time_point: 'time_point_0001', text: 'a' }, { time_point: 'time_point_0002', text: 'b' }];
  const arrayShape = { time_points: [
    { time_point: 'time_point_0002', characters: [{ name: 'Bob', appearance: null }], wardrobe: [], locations: [{ name: 'Bar', interior_exterior: null }], props: [], dialogue: [], action: null, time_of_day: null, owners: [] },
    { time_point: 'time_point_0001', characters: [{ name: 'Ann', appearance: 'tall' }], wardrobe: [], locations: [], props: [], dialogue: ['Hi.'], action: 'Waves.', time_of_day: 'night', owners: [{ of: 'Hi.', rel: 'spoken_by', who: 'Ann' }] },
  ] };
  const a = await stage1Call({ tps, config: tgConfig(async () => ({ text: JSON.stringify(arrayShape), input: 1, output: 1 })) });
  assert.equal(a.rows[0].answer.action, 'Waves.');
  assert.equal(a.rows[0].answer.characters[0].name, 'Ann');
  assert.equal(a.rows[1].answer.characters[0].name, 'Bob');
  assert.equal(a.rows[1].answer.action, null);
  const f = stage1Forms(a.rows[1].answer, 'time_point_0002', {});
  assert.deepEqual(f.characters, [{ name: 'Bob', time_points: ['time_point_0002'] }], 'null appearance left out');
  assert.deepEqual(f.locations, [{ name: 'Bar', time_points: ['time_point_0002'] }]);
  assert.deepEqual(f.time_point, [{ time_point: 'time_point_0002', location: 'Bar', cast: ['Bob'] }]);
  const keyed = await stage1Call({ tps, config: tgConfig(async () => ({ text: '{"time_point_0001":{"action":"x"},"time_point_0002":{"action":"y"}}', input: 1, output: 1 })) });
  assert.deepEqual(keyed.rows.map(r => r.answer.action), ['x', 'y']);
  // an unknown time_point value falls back to the entry's position
  assert.deepEqual(Object.keys(keyedAnswer({ time_points: [{ time_point: 'zzz', action: 'q' }] }, tps)), ['time_point_0001']);
});

test('the cost row carries the usage fields and new_nodes / reused_nodes (no snapshot: every name is new)', async () => {
  const rows = [];
  const tps = [{ time_point: 'time_point_0001', text: 'a' }, { time_point: 'time_point_0002', text: 'b' }];
  const answer = { time_points: [
    { time_point: 'time_point_0001', characters: [{ name: 'Ann', appearance: null }], wardrobe: [{ name: 'Red coat', appearance: null }], locations: [{ name: 'Bar', interior_exterior: 'interior' }], props: [{ name: 'Key' }], dialogue: [], action: null, time_of_day: null, owners: [] },
    { time_point: 'time_point_0002', characters: [{ name: 'Bob', appearance: null }], wardrobe: [], locations: [], props: [], dialogue: [], action: null, time_of_day: null, owners: [] },
  ] };
  await stage1Call({ tps, record: e => rows.push(e), config: tgConfig(async () => ({ text: JSON.stringify(answer), input: 1000, cached: 400, output: 20, format: 'json_schema', cache_key: 'k1' })) });
  const row = rows[0];
  assert.equal(row.call_type, 'time_graph');
  assert.equal(row.cached_tokens, 400); assert.equal(row.uncached_tokens, 600);
  assert.equal(row.response_format, 'json_schema'); assert.equal(row.cache_key, 'k1');
  assert.match(row.tier1_hash, /^[0-9a-f]{12}$/); assert.match(row.tier2_hash, /^[0-9a-f]{12}$/);
  assert.equal(row.new_nodes, 5); assert.equal(row.reused_nodes, 0);
});

test('no Story Atom definitions: the legacy system prompt is used, response_format none, the run does not crash', async () => {
  const rows = [], seen = [];
  const config = tgConfig(async a => { seen.push(a); return { text: '{"action":"x"}', input: 1, output: 1 }; }, { defs: null });
  const r = await stage1Call({ tps: [{ time_point: TP, text: 'a' }], record: e => rows.push(e), config });
  assert.equal(seen[0].system, stage1Prompt(1));
  assert.equal(seen[0].responseFormat, undefined);
  assert.equal(rows[0].response_format, 'none'); assert.equal(rows[0].call_type, 'time_graph');
  assert.equal(r.rows[0].answer.action, 'x');
});

test('directive 72: a name given twice in one answer keeps the later entry\'s words as notes on the first; a name the graph holds sends its words as time-point text, no second node and no update', () => {
  const dup = stage1Forms({ props: [{ name: 'Lamp' }, { name: 'lamp', colour: 'red' }] }, TP, {});
  assert.deepEqual(dup.props, [{ name: 'Lamp', time_points: [TP], notes: 'colour: red' }]);
  const held = stage1Forms({ characters: [{ name: 'Maya Cole', appearance: 'tall' }, { name: 'maya  cole', age: '30' }] }, TP, { characters: [{ node: 'character_maya', name: 'Maya Cole', version: 4 }] });
  assert.equal(held.characters, undefined, 'no characters entry for a name the graph holds');
  assert.deepEqual(held.time_point, [{ time_point: TP, cast: ['Maya Cole'], notes: 'time graph (known Maya Cole): appearance: tall\ntime graph (known Maya Cole): age: 30' }]);
});
