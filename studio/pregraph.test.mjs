import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { cutWindows, countTokens, timePointRanges, assign, locate, checkDialogue, parseReply, mergeWindows, normName, wordSpans } from './windows.mjs';
import { CONFIG, providerReady, usageFromMetrics, idsIn } from './pregraph.mjs';

const sample = readFileSync(new URL('../../../samples/julie-opening.txt', import.meta.url), 'utf8');

test('cutWindows covers the sample exactly in windows of at most 25 tokens', () => {
  const windows = cutWindows(sample, 25);
  assert.ok(windows.length > 20);
  assert.equal(windows.map(w => w.text).join(''), sample);
  windows.forEach((w, i) => {
    assert.ok(countTokens(w.text) <= 25, `window ${i} has ${countTokens(w.text)} tokens`);
    assert.equal(sample.slice(w.start, w.end), w.text);
  });
});

test('cutWindows keeps multi-byte characters whole', () => {
  const text = 'Café \u{1F600}\u{1F600}\u{1F600} naïve 日本語のテキスト '.repeat(8);
  const windows = cutWindows(text, 3);
  assert.equal(windows.map(w => w.text).join(''), text);
  assert.ok(windows.every(w => !w.text.includes('�')));
});

const words = Array.from({ length: 75 }, (_, i) => 'w' + (i + 1));
words[3] = 'EVAN'; words[5] = 'Bar'; words[24] = 'hello'; words[25] = 'there'; words[60] = 'MAYA'; words[30] = 'lamp';
const text = words.join(' ');
const tps = [0, 1, 2].map(i => ({ time_point: 'time_point_000' + (i + 1), source_span: { word_start: i * 25, word_end: i * 25 + 24 } }));

test('timePointRanges follows the 25-word rule and rejects a word-count mismatch', () => {
  const r = timePointRanges(text, tps);
  assert.equal(r.length, 3);
  assert.equal(text.slice(r[0].start, r[0].end).split(' ').length, 25);
  assert.equal(r[1].start, wordSpans(text)[25].start);
  assert.throws(() => timePointRanges(text + ' extra', tps), /75 words|76 words/);
});

test('window straddling a tp boundary: dialogue owned by its start tp, location continuity', () => {
  const ranges = timePointRanges(text, tps);
  const a = text.indexOf('w20'), b = text.indexOf('w40');
  const win = { index: 0, start: a, end: b, text: text.slice(a, b) };
  assert.deepEqual(assign(a, b, ranges), ['time_point_0001', 'time_point_0002']);
  assert.deepEqual(locate('hello there', win), { start: text.indexOf('hello there'), end: text.indexOf('hello there') + 11 });
  assert.equal(locate('nowhere', win), null);
  const first = { index: 1, start: 0, end: text.indexOf('w10'), text: text.slice(0, text.indexOf('w10')), items: { characters: ['EVAN'], dialogue: [], props: [], locations: ['Bar'] } };
  const w2 = { ...win, items: { characters: [], dialogue: ['hello there'], props: ['lamp'], locations: [] } };
  const c = text.indexOf('w58'), d = text.length;
  const w3 = { index: 2, start: c, end: d, text: text.slice(c), items: { characters: ['MAYA', 'Ghost'], dialogue: [], props: [], locations: [] } };
  const out = mergeWindows([first, w2, w3], ranges);
  assert.deepEqual(out[0].dialogue, ['hello there']);
  assert.deepEqual(out[1].dialogue, []);
  assert.deepEqual(out[1].props, ['lamp']);
  assert.equal(out[0].location, 'Bar');
  assert.equal(out[1].location, 'Bar');
  assert.equal(out[2].location, 'Bar');
  assert.deepEqual(out[0].cast, ['EVAN']);
  assert.deepEqual(out[2].cast.sort(), ['Ghost', 'MAYA']);
  // `only` and `previous` give the same answer for a single point resumed with its carried location.
  assert.equal(mergeWindows([w3], ranges, { only: new Set(['time_point_0003']), previous: 'Bar' })[0].location, 'Bar');
});

test('checkDialogue keeps exact substrings and rejects rewrites', () => {
  const w = 'EVAN\nEverybody wants to know how we met. Which is funny.';
  const { kept, rejected } = checkDialogue(['Everybody wants to know how we met.', 'everybody wants to know how we met.', 'Everybody wants to know how we met!', 'Everybody wants to know, how we met.', 'Which is funny.', ''], w);
  assert.deepEqual(kept, ['Everybody wants to know how we met.', 'Which is funny.']);
  assert.equal(rejected.length, 4);
});

test('parseReply reads the C|D|P|L line format', () => {
  const r = parseReply('C|EVAN\nD|Everybody wants to know how we met.\nP | three drinks\nL|THE LAST LIGHT BAR\nC|the bartender\nnoise line');
  assert.deepEqual(r, { characters: ['EVAN', 'the bartender'], dialogue: ['Everybody wants to know how we met.'], props: ['three drinks'], locations: ['THE LAST LIGHT BAR'] });
  assert.deepEqual(parseReply('-'), { characters: [], dialogue: [], props: [], locations: [] });
  assert.deepEqual(parseReply('```\nC|Ann\n-\n```').characters, ['Ann']);
});

test('normName matches Story Atom normalisation; config and helpers', () => {
  assert.equal(normName('  Evan   MERCER '), 'evan mercer');
  assert.equal(normName('Ｅvan'), 'evan');
  assert.equal(CONFIG.windowTokens, 25);
  assert.equal(CONFIG.stage1Effort, 'none');
  assert.equal(providerReady({ provider: 'openai', openaiKey: '' }).missing_key_name, 'OPENAI_API_KEY');
  assert.equal(providerReady({ provider: 'replicate', replicateToken: 'x' }).ok, true);
  assert.deepEqual(usageFromMetrics({ input_token_count: 5, output_token_count: 2 }), { input: 5, output: 2 });
  assert.deepEqual(usageFromMetrics({ token_input_count: 7, token_output_count: 1 }), { input: 7, output: 1 });
  assert.deepEqual(idsIn({ time_points: 'time_point_0002..time_point_0003' }), ['time_point_0002', 'time_point_0003']);
});

test('runPregraph (fake Story Atom, fake Replicate): extract jobs in order, nodes created once, stage1Only', async () => {
  const { runPregraph } = await import('./pregraph.mjs');
  const src = 'EVAN\nHello there friend. ' + 'The room is quiet and Evan waits by the old lamp near the door. '.repeat(8) + 'MAYA enters.';
  const n = src.split(/\s+/).filter(Boolean).length;
  const tp = [];
  for (let i = 0; i * 25 < n; i++) tp.push({ time_point: 'time_point_' + String(i + 1).padStart(4, '0'), order: i + 1, text: '', source_span: { word_start: i * 25, word_end: Math.min(i * 25 + 25, n) - 1 } });
  const submits = [];
  let at = 0;
  const client = { call: async (name, a) => {
    const sc = x => ({ structuredContent: x });
    if (name === 'story_atom_next') return at < tp.length ? sc({ stage: 'extract', job: 'extract_' + tp[at].time_point, time_points: `${tp[at].time_point}..${tp[at].time_point}`, forms: { characters: {}, locations: {}, props: {}, time_point: {} } }) : sc({ stage: 'l5_pass', job: 'l5', forms: {} });
    if (name === 'story_atom_projects') return sc({ time_points: tp.length });
    if (name === 'story_atom_source') return sc({ source: tp });
    if (name === 'story_atom_submit') { submits.push(a); at++; return sc({ accepted: true }); }
    throw new Error('unexpected ' + name);
  } };
  const realFetch = globalThis.fetch;
  globalThis.fetch = async () => new Response(JSON.stringify({ status: 'succeeded', id: 'p1', output: ['C|Evan\nL|the room\nP|old lamp'], metrics: { input_token_count: 90, output_token_count: 8 } }), { status: 201 });
  const costs = [];
  try {
    const r = await runPregraph({ client, project: 'p', source: src, stage1Only: true, record: e => costs.push(e), config: { ...CONFIG, replicateToken: 'k', provider: 'replicate' } });
    assert.equal(r.stage1_done, true);
    assert.equal(submits.length, tp.length);
    assert.deepEqual(submits.map(s => s.job), tp.map(t => 'extract_' + t.time_point));
    assert.equal(submits.filter(s => s.forms.characters).length, 1);
    assert.equal(submits[0].forms.characters[0].name, 'Evan');
    assert.ok(submits.every(s => s.forms.time_point[0].location === 'the room' || s.forms.time_point[0].location === undefined));
    assert.equal(r.stage1.failed, 0);
    assert.equal(costs.at(-1).kind, 'stage1_summary');
    assert.equal(costs[0].total_tokens, 98);
  } finally { globalThis.fetch = realFetch; }
});

test('runPregraph: an accepted repair batch does not crash the run (repair apply returns nothing)', async () => {
  const { runPregraph } = await import('./pregraph.mjs');
  let calls = 0;
  const changes = [];
  const client = { call: async (name, a) => {
    const sc = x => ({ structuredContent: x });
    if (name === 'story_atom_next') return calls++ === 0
      ? sc({ stage: 'repair', instructions: 'fix', forms: { node_change: {} }, validation: { problems: [{ node: 'character_36', problem: 'not a character' }] } })
      : sc({ done: true });
    if (name === 'story_atom_node') return sc({ node: { id: a.node }, born_from: [], source: [] });
    if (name === 'story_atom_change') { changes.push(a); return sc({ accepted: true }); }
    throw new Error('unexpected ' + name);
  } };
  const realFetch = globalThis.fetch;
  globalThis.fetch = async () => new Response(JSON.stringify({ status: 'succeeded', id: 'p2', output: ['{"node_change":[{"node":"character_36","action":"remove"}]}'], metrics: { input_token_count: 50, output_token_count: 10 } }), { status: 201 });
  const events = [];
  try {
    const r = await runPregraph({ client, project: 'p', report: e => events.push(e), config: { ...CONFIG, replicateToken: 'k', provider: 'replicate' } });
    assert.equal(r.done, true);
    assert.equal(changes.length, 1);
    assert.equal(r.repaired, 1);
    assert.ok(!events.some(e => e.type === 'repair_failed'));
  } finally { globalThis.fetch = realFetch; }
});
