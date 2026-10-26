// N93 (loop 47 fixes): (1) a generic pick ("Which is closest?") takes its type and first option from the list it follows, and a pending
// proposal of another value is corrected (T7, T8); (2) a dropped list takes its lead-in line with it (A4); (3) the opening-scene step is done
// once the person says yes to it, and is never asked again (A8, A10).
import test from 'node:test';
import assert from 'node:assert/strict';
import { correctedPending, dropOffTopicLists, nextOpenQuestion, optionRepair, productionSteps } from './chat.mjs';

const A = content => ({ role: 'assistant', content, at: '2026-10-26T17:00:00.000Z' });
const U = content => ({ role: 'user', content, at: '2026-10-26T17:00:01.000Z' });
const julie = { name: 'Julie', fields: { role: 'lead', age: 'seventeen' }, kind: 'cast' };
const LOOK_LIST = [
  '**Julie** is seventeen, cycling up at dawn with the bread. For her look:',
  '',
  '- Dark hair in a braid, a worn navy coat, practical',
  '- Pale, short hair, a too-big fisherman\'s jumper',
  '- Long red hair, a school coat, still half a child',
  '',
  'Which is closest?',
].join('\n');

test('N93 T7: a "Which is closest?" deferral proposes the first listed option, not the name', () => {
  const reply = "I'd give **Julie** dark hair in a braid and a worn navy coat.\n\nI'd go with Julie. Shall we go with Julie?";
  const fixed = optionRepair(reply, 'Which is closest?', { held: [julie], reply, prior: LOOK_LIST, script: '', said: [], accepted: [] });
  assert.match(fixed, /Shall we go with Dark hair in a braid, a worn navy coat, practical\?/);
  assert.doesNotMatch(fixed, /Shall we go with Julie\?/);
});

test('N93 T8: a notice keeps no "Shall we go with Julie?" that the look list does not offer', () => {
  const history = [A(LOOK_LIST), U("Your call - suggest one and I'll confirm."), A("I'd go with Julie. Shall we go with Julie?")];
  const pending = correctedPending('The second step is done. Shall we go with Julie?', history, { held: [julie], script: '' });
  assert.equal(pending, 'Shall we go with Dark hair in a braid, a worn navy coat, practical?');
});

test('N93 A4: a dropped list takes its lead-in line with it; a lead-in is never kept alone', () => {
  const text = [
    'Genre and tone are still open. A few that could fit:',
    '- Quiet dread, fog and silence',
    '- Warm and bright, a summer picnic',
    '',
    'Shall we picture the main places next?',
  ].join('\n');
  const out = dropOffTopicLists(text, []);
  assert.doesNotMatch(out, /A few that could fit/);
  assert.doesNotMatch(out, /Quiet dread|Warm and bright/);
  assert.match(out, /Shall we picture the main places next\?/);
});

test('N93 A8/A10: a yes to "Shall we start the storyboard with the opening scene?" is never asked again', () => {
  const history = [A('Shall we start the storyboard with the opening scene?'), U('Yes, go ahead.'), A('Who should we picture first?'), U('Your call.')];
  const next = nextOpenQuestion(history, [julie], { making: 'storyboard', script: '' });
  assert.notEqual(next, 'Shall we start the storyboard with the opening scene?');
});

test('N93 ruling 5: a yes to the opening-scene step leaves no production step on that scene', () => {
  const steps = productionSteps({ making: 'storyboard', held: [julie], entries: [A('Shall we start the storyboard with the opening scene?'), U('Yes, go ahead.')], script: '' });
  assert.notEqual(steps[0]?.question, 'Shall we start the storyboard with the opening scene?');
});
