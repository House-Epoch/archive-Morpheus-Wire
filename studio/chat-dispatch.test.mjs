import { test } from 'node:test';
import assert from 'node:assert/strict';
import { FACETS, closingQuestion, dispatchQuestion, dispatchSystem, dispatchTopic, parseDispatch, renderDispatch } from './chat-dispatch.mjs';
import { LOOK_QUESTION, PLACE_QUESTION, dropOffTopicLists, isAnsweredQuestion, oneQuestion, questionTopics } from './chat.mjs';

// An investigation for Evan: what the story states, then one prompt per open detail (TASK-215, Nik 2026-10-25: investigate, never invent).
const evanJson = {
  known: ['Works at Second Chance Records with Ben (the shop scenes)', 'Meticulous, straightens crooked things (the bar opening)'],
  open: [
    { field: 'age', ask: 'How old Evan is next to Ben and Julie' },
    { field: 'build', ask: 'His build and height when he stands behind the counter' },
    { field: 'hair', ask: 'His hair, and whether he keeps it as neat as the shelves' },
    { field: 'wardrobe', ask: 'What he wears to work at the record shop' },
    { field: 'marks', ask: 'Glasses, scars, tattoos or a watch he checks?' },
    { field: 'nonsense', ask: 'not a facet' },
  ],
};

test('dispatch: the stock questions map to their kind, others to none', () => {
  assert.deepEqual(dispatchTopic(LOOK_QUESTION), { kind: 'look' });
  assert.deepEqual(dispatchTopic(PLACE_QUESTION), { kind: 'place' });
  assert.deepEqual(dispatchTopic('How does Evan look?'), { kind: 'cast', name: 'Evan' });
  assert.equal(dispatchTopic('What are we making: a comic, a storyboard or a video?'), null);
});

test('dispatch: an investigation states the known facts, lists one prompt per open detail, and ends with one question asking for references', () => {
  const text = renderDispatch('cast', 'Evan', evanJson);
  assert.ok(text, 'rendered');
  assert.ok(oneQuestion(text), text);
  assert.ok(text.startsWith('Here is what the story already tells us about **Evan**: Works at Second Chance Records'), text);
  assert.match(text, /\n1\. \*\*Age:\*\* How old Evan is next to Ben and Julie\.\n/);
  assert.match(text, /5\. \*\*Marks and accessories:\*\* Glasses, scars, tattoos or a watch he checks\./);
  assert.ok(!/nonsense|not a facet/.test(text), 'unknown fields are dropped');
  assert.ok(text.endsWith(closingQuestion('cast', 'Evan')));
  assert.match(closingQuestion('cast', 'Evan'), /photo, an actor or a drawing/);
  // The numbered prompts are never dropped by the list-topic guard, and the closing question reads as Evan's look.
  assert.equal(dropOffTopicLists(text, [{ name: 'Evan', fields: {} }]), text);
  assert.deepEqual(questionTopics(closingQuestion('cast', 'Evan'), [{ name: 'Evan', fields: {} }]), ['look:Evan']);
  assert.deepEqual(questionTopics(closingQuestion('look')), ['look']);
  assert.deepEqual(questionTopics(closingQuestion('place')), ['place']);
});

test('dispatch: with nothing known, the lead says so; fewer than 4 open details is not an investigation', () => {
  const text = renderDispatch('look', '', { known: [], open: FACETS.look.slice(0, 5).map(([field]) => ({ field, ask: 'Tell me the ' + field })) });
  assert.ok(text.startsWith('The story does not describe the look yet.'), text);
  assert.equal(renderDispatch('look', '', { known: [], open: [{ field: 'palette', ask: 'x' }] }), null);
});

test('dispatch: the prompt forbids inventing and asks for facts only', () => {
  const s = dispatchSystem('cast', 'Evan');
  assert.match(s, /You never invent/);
  assert.match(s, /Never suggest an answer/);
  assert.match(s, /age \(Age\)/);
});

test('dispatch: an answer to the investigation answers the look topic', () => {
  const text = renderDispatch('look', '', { known: [], open: FACETS.look.slice(0, 5).map(([field]) => ({ field, ask: 'Tell me the ' + field })) });
  const entries = [{ role: 'assistant', content: text }, { role: 'user', content: 'Grainy 16mm, warm amber bar light, like The Bear.' }];
  assert.ok(isAnsweredQuestion(LOOK_QUESTION, entries, []));
});

test('dispatch: unusable JSON and failed calls keep the stock question', async () => {
  assert.equal(parseDispatch('no json here'), null);
  assert.equal(await dispatchQuestion({ question: LOOK_QUESTION, callModel: async () => { throw new Error('x'); } }), LOOK_QUESTION);
  assert.equal(await dispatchQuestion({ question: LOOK_QUESTION, callModel: async () => ({ text: 'sorry' }) }), LOOK_QUESTION);
  assert.equal(await dispatchQuestion({ question: 'Anything else?', callModel: async () => ({ text: JSON.stringify(evanJson) }) }), 'Anything else?');
});

test('dispatch: a usable call gives the investigation; question marks in the model text are removed', async () => {
  const out = await dispatchQuestion({ question: 'How does Evan look?', callModel: async () => ({ text: 'Here:\n' + JSON.stringify(evanJson) }) });
  assert.match(out, /To picture \*\*Evan\*\*, I still need:/);
  assert.ok(oneQuestion(out), out);
});

test('dispatch: a slow call times out to the stock question', async () => {
  const slow = ({ signal }) => new Promise((_, reject) => signal.addEventListener('abort', () => reject(new Error('aborted'))));
  assert.equal(await dispatchQuestion({ question: LOOK_QUESTION, callModel: slow, ms: 20 }), LOOK_QUESTION);
});

test('dispatch: prompts that are copies of each other are swapped for the plain per-detail prompts', async () => {
  const { renderDispatch, DEFAULT_ASK } = await import('./chat-dispatch.mjs');
  const same = f => `What ${f.replace('_', ' ')} are the main places in the short film about Mei and Min Zhu`;
  const open = ['what', 'era', 'time_of_day', 'weather', 'lighting', 'palette'].map(field => ({ field, ask: same(field) }));
  const text = renderDispatch('place', '', { known: [], open });
  assert.ok(text);
  assert.doesNotMatch(text, /main places in the short film/);
  assert.match(text, new RegExp(DEFAULT_ASK.place.weather));
  // Specific, varied prompts are kept as written.
  const good = renderDispatch('place', '', { known: [], open: [
    { field: 'what', ask: 'Name the pavilion and the river bank' }, { field: 'era', ask: 'Which dynasty the pavilion belongs to' },
    { field: 'time_of_day', ask: 'Dawn or dusk for the wager scene' }, { field: 'weather', ask: 'Rain on the river, or a dry summer night' } ] });
  assert.match(good, /Which dynasty the pavilion belongs to/);
});
