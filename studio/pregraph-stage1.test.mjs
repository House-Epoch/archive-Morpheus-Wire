import test from 'node:test';
import assert from 'node:assert/strict';
import { countTokens, timePointsOf } from './windows.mjs';
import { STAGE1_PROMPT, stage1Forms, stage1Call, stage1Windows, stage1TimePoints, CONFIG } from './pregraph.mjs';

const TP = 'time_point_0001';

test('STAGE1_PROMPT is lean, names all seven aspects and the snake_case naming rule', () => {
  assert.ok(countTokens(STAGE1_PROMPT) < 250, 'prompt has ' + countTokens(STAGE1_PROMPT) + ' tokens');
  for (const k of ['characters', 'wardrobe', 'locations', 'props', 'dialogue', 'action', 'time_of_day']) assert.ok(STAGE1_PROMPT.includes(k + ':'), k);
  assert.match(STAGE1_PROMPT, /snake_case/);
  assert.match(STAGE1_PROMPT, /character_evan_mercer/);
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
  const config = { ...CONFIG, parallel: 4, callModel: async a => {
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
  assert.ok(seen.every(a => a.effort === 'low' && a.verbosity === 'low' && a.maxTokens === 400 && a.system === STAGE1_PROMPT));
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
