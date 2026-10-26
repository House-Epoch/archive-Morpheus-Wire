// N94 (loop 48, lead rulings): ruling 1 returns the catch-all only when no open item is left, and a yes that starts a step asks its inner question
// first (A9, A11); ruling 2 counts a detail answer when the person's message holds words of that detail (A9: the light).
import test from 'node:test';
import assert from 'node:assert/strict';
import { fallbackQuestion, nextOpenQuestion, productionSteps } from './chat.mjs';

const A = content => ({ role: 'assistant', content, at: '2026-10-26T18:00:00.000Z' });
const U = content => ({ role: 'user', content, at: '2026-10-26T18:00:01.000Z' });
const SCRIPT = 'INT. LIGHTHOUSE - NIGHT\n';
const lighthouse = { name: 'Lighthouse', fields: { look: 'peeling white paint, salt-stained windows', lighting: 'warm lamp' }, kind: 'place' };
const evan = { name: 'Evan', fields: { role: 'lead', look: 'tall, dark coat' }, kind: 'cast' };
const julie = { name: 'Julie', fields: { role: 'lead', age: 'seventeen', look: 'braid' }, kind: 'cast' };
const held = [lighthouse, evan, julie];
const sc = { making: 'storyboard', script: SCRIPT, held };
const DESC = 'Peeling white paint, salt-stained windows, fog pressing in, one warm lamp inside.';
// The look, the place and the first frame are settled: the detail questions are next.
const SETTLED = [
  A('Which look should the pictures have?'), U('Quiet dread, fog and silence.'),
  A('Which place should we picture first?'), U('The lighthouse.'),
  A('Shall we start the first frame with Lighthouse?'), U('Yes, go ahead.'),
];

test('N94 A9: a light question answered with light words is done; the next open item comes, not the catch-all', () => {
  const entries = [...SETTLED, A('What should the light be like in Lighthouse?'), U(DESC)];
  const steps = productionSteps({ ...sc, entries });
  assert.equal(steps[0].question, 'What is Evan doing in Lighthouse?');
  assert.notEqual(steps[0].question, "Is there anything you'd like to add?");
});

test('N94 A9: a light question with no light words in the answer stays open', () => {
  const entries = [...SETTLED, A('What should the light be like in Lighthouse?'), U('The kitchen table is old and wooden.')];
  assert.equal(productionSteps({ ...sc, entries })[0].question, 'What should the light be like in Lighthouse?');
});

test('N94 A9: the catch-all is returned only when every detail is answered', () => {
  const entries = [...SETTLED,
    A('What should the light be like in Lighthouse?'), U(DESC),
    A('What is Evan doing in Lighthouse?'), U('Climbing the stairs with a torch.'),
    A('What is Julie doing in Lighthouse?'), U('Carrying the bread up the steps.')];
  assert.equal(productionSteps({ ...sc, entries })[0].question, "Is there anything you'd like to add?");
});

test('N94 A11: a yes that started cast looks asks its inner question, even when that question was asked before', () => {
  // Evan has no look yet, so the cast is open and its inner question is still to ask.
  const lookless = [{ name: 'Evan', fields: { role: 'lead' }, kind: 'cast' }, julie];
  const entries = [A('Who should we picture first, Evan or Julie?'), A('Shall we pin down how each main character looks next?'), U('Yes, go ahead.')];
  const q = fallbackQuestion({ making: 'storyboard', held: [lighthouse, ...lookless], entries, script: SCRIPT, started: 'cast_looks', finished: true, complete: true });
  assert.equal(q, 'Who should we picture first, Evan or Julie?');
});

test('N94 A9: the next open item after an answered light question is never the catch-all while a character is open', () => {
  const entries = [...SETTLED, A('What should the light be like in Lighthouse?'), U(DESC)];
  const next = nextOpenQuestion(entries, held, sc);
  assert.notEqual(next, "Is there anything you'd like to add?");
  assert.equal(next, 'What is Evan doing in Lighthouse?');
});
