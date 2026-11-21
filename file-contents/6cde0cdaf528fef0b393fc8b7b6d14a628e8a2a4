import test from 'node:test';
import assert from 'node:assert/strict';
import { contextBlock } from './context-block.mjs';
import { answerLogged } from '../pregraph.mjs';

// correction.wadd.5 C2: an absent context adds nothing to a prompt (byte-identical), and the answer log never changes an answer.

test('contextBlock: absent context is the empty string, so the prompts stay byte-identical', () => {
  assert.equal(contextBlock(null), '');
  assert.equal(contextBlock(undefined), '');
  assert.equal(contextBlock(''), '');
});

test('contextBlock: a context is one labelled block followed by a blank line', () => {
  const block = contextBlock('Placement: after time_point_0002.');
  assert.match(block, /^Context from the graph \(the person confirmed where this source sits/);
  assert.ok(block.endsWith('Placement: after time_point_0002.\n\n'));
});

test('answerLogged: the sink gets the answer, the answer is returned unchanged', () => {
  const seen = [];
  const out = { api: 'responses', text: '{"a":1}', calls: [{ id: 'c1' }], id: 'resp_1' };
  const back = answerLogged({ onAnswer: e => seen.push(e) }, 'binding_1_characters', 'gpt-6-luna', out);
  assert.equal(back, out);
  assert.equal(seen.length, 1);
  assert.equal(seen[0].stage, 'binding_1_characters');
  assert.equal(seen[0].api, 'responses');
  assert.equal(seen[0].text, '{"a":1}');
  assert.deepEqual(seen[0].calls, [{ id: 'c1' }]);
});

test('answerLogged: a failing sink never changes or fails the answer', () => {
  const out = { text: 'kept' };
  const back = answerLogged({ onAnswer: () => { throw new Error('disk full'); } }, 'time_graph', 'gpt-6-luna', out);
  assert.equal(back, out);
  assert.equal(back.text, 'kept');
});
