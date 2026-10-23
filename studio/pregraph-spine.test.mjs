// Tests for the pregraph's write keys and the living stage's foundation (no repair step exists any more):
//   RC1 fit() dropped node + expected_version, so every change entry became a new or nameless node (merges need them).
//   RC2 story_atom_change rejections ({written, rejected}) were treated as success.
//   RC3 the living stage (every form of every kind, ~27k tokens) wrote nothing; it is one compact foundation call.
import test from 'node:test';
import assert from 'node:assert/strict';
import { fit, normaliseForms, runPregraph, CONFIG } from './pregraph.mjs';
import { spineForms, missingSpine, rejectsOf } from './pregraph-spine.mjs';
import { countTokens } from './windows.mjs';

const LEVEL = { name: { type: 'text', required: true }, description: { type: 'text' }, time_points: { type: 'ref[]' } };
const form = (kind, parentKinds, options, known = []) => ({ kind, fields: { ...LEVEL, born_from: { type: 'ref[]', parent_kinds: parentKinds, options } }, known_nodes: known });
const tps = n => Array.from({ length: n }, (_, i) => 'time_point_' + String(i + 1).padStart(4, '0'));

test('RC1: fit keeps node + expected_version so a repair changes the known node', () => {
  const fields = { name: {}, born_from: {} };
  assert.deepEqual(fit({ node: 'character_evan', expected_version: 3, born_from: ['culture_x'], bogus: 1 }, fields), { node: 'character_evan', expected_version: 3, born_from: ['culture_x'] });
  const { kept } = normaliseForms({ characters: [{ node: 'character_evan', expected_version: 3, born_from: ['c'] }] }, { characters: { fields } });
  assert.equal(kept.characters[0].node, 'character_evan');
  assert.equal(kept.characters[0].expected_version, 3);
});

test('RC2: rejectsOf reads a change reply\'s rejected entries and refused kinds', () => {
  const reply = { structuredContent: { written: 1, rejected: [{ kind: 'props', index: 0, node: null, problems: [{ kind: 'invalid_form', message: 'props entry 1: name is required' }] }], rejected_kinds: [{ kind: 'x', problem: 'no' }] } };
  assert.deepEqual(rejectsOf(reply), [{ kind: 'props', node: null, problems: ['props entry 1: name is required'] }, { kind: 'x', node: null, problems: ['no'] }]);
  assert.deepEqual(rejectsOf({ structuredContent: { written: 3, rejected: [] } }), []);
});

test('spineForms: missing foundation kinds, born_from wired from the DAG by name or existing id, unique names', () => {
  const forms = { time: form('time', [], []), space: form('space', [], []), genre: form('genre', [], []), theme: form('theme', [], []),
    setting: form('setting', ['space', 'time'], []), era: form('era', ['time'], []), principles: form('principles', ['genre', 'theme'], []), tone: form('tone', ['genre', 'theme'], []),
    story_time: form('story_time', ['time'], []), world: form('world', ['setting', 'era', 'principles'], [], [{ node: 'world_shore', name: 'Shore town', version: 1 }]),
    culture: form('culture', ['world'], []), advancements: form('advancements', ['era', 'world'], []) };
  const kinds = missingSpine(forms);
  assert.ok(!kinds.includes('world'));
  const out = spineForms({ time: { name: 'Present day', description: 'Now.' }, story_time: { name: 'Present day' }, genre: { name: 'Romantic comedy' } }, kinds, forms, tps(3));
  assert.equal(out.time[0].name, 'Present day');
  assert.equal(out.story_time[0].name, 'Present day (story time)');
  assert.deepEqual(out.story_time[0].born_from, ['Present day']);
  assert.deepEqual(out.culture[0].born_from, ['world_shore']);
  assert.deepEqual(out.setting[0].born_from, [out.space[0].name, 'Present day']);
  assert.equal(out.genre[0].time_points, undefined);
  assert.deepEqual(out.time[0].time_points, tps(3));
});

const fakeModel = reply => async () => new Response(JSON.stringify({ choices: [{ message: { content: reply } }], usage: { prompt_tokens: 700, completion_tokens: 300, completion_tokens_details: { reasoning_tokens: 250 } } }), { status: 200 });
const openai = { ...CONFIG, provider: 'openai', openaiKey: 'k' };

test('RC3: the living stage is one compact spine call; its submit writes the foundation with DAG parents', async () => {
  const submits = [];
  let living = true;
  const lsForms = { time: form('time', [], []), genre: form('genre', [], []), theme: form('theme', [], []), tone: form('tone', ['genre', 'theme'], []),
    characters: { ...form('characters', ['culture', 'events'], []), fields: { ...LEVEL, time_points: { type: 'ref[]', options_ref: 'list_1' } }, known_nodes: [{ node: 'character_evan', name: 'EVAN', version: 1 }] } };
  const client = { call: async (name, a) => {
    const sc = x => ({ structuredContent: x });
    if (name === 'story_atom_next') return living ? sc({ stage: 'living_stage', job: 'living_stage', forms: lsForms, option_lists: { list_1: tps(4) }, instructions: 'x'.repeat(40000) }) : sc({ done: true });
    if (name === 'story_atom_submit') { submits.push(a); living = false; return sc({ accepted: true, written: 4, rejected: [] }); }
    throw new Error('unexpected ' + name);
  } };
  const realFetch = globalThis.fetch;
  let sent = '';
  globalThis.fetch = async (url, init) => { sent = init.body; return fakeModel('{"time":{"name":"Present day"},"genre":{"name":"Romantic comedy"},"theme":{"name":"Letting go of control"},"tone":{"name":"Warm and wry"}}')(); };
  const costs = [];
  try {
    const r = await runPregraph({ client, project: 'p', source: 'EVAN\nHello. '.repeat(300), record: e => costs.push(e), config: openai });
    assert.equal(r.done, true);
    assert.equal(submits.length, 1);
    const f = submits[0].forms;
    assert.deepEqual(Object.keys(f).sort(), ['genre', 'theme', 'time', 'tone']);
    assert.deepEqual(f.tone[0].born_from, ['Romantic comedy', 'Letting go of control']);
    assert.deepEqual(f.time[0].time_points, tps(4));
    // the job's 40k-char instructions and forms are never sent; the source excerpt is bounded
    assert.ok(!sent.includes('xxxxxxxxxx'));
    assert.ok(countTokens(JSON.parse(sent).messages.map(m => m.content).join('\n')) < 1500);
    assert.equal(costs.find(c => c.stage === 'living_stage').kinds.length, 4);
  } finally { globalThis.fetch = realFetch; }
});
