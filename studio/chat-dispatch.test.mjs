import { test } from 'node:test';
import assert from 'node:assert/strict';
import { FACETS, closingQuestion, dispatchQuestion, dispatchSystem, dispatchTopic, namesIn, parseDispatch, renderDispatch } from './chat-dispatch.mjs';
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
  assert.deepEqual(dispatchTopic('Shall I sketch how Evan looks?'), { kind: 'cast', name: 'Evan' });
  assert.equal(dispatchTopic('What are we making: a comic, a storyboard or a video?'), null);
});

test('dispatch: a reply states the known facts, offers one picture, weaves two details in, and ends with one question asking for references', () => {
  const text = renderDispatch('cast', 'Evan', { ...evanJson, picture: 'I picture him behind the counter in a pressed shirt, sleeves rolled.' }, new Set(['Ben', 'Julie']));
  assert.ok(text, 'rendered');
  assert.ok(oneQuestion(text), text);
  assert.ok(text.startsWith('Here is what the story gives us about **Evan**. Works at Second Chance Records'), text);
  assert.match(text, /I picture him behind the counter in a pressed shirt, sleeves rolled\. To bring \*\*Evan\*\* into focus, tell me about how old Evan is next to Ben and Julie — and his build and height when he stands behind the counter\./);
  // EJ loop (anti-abrasion): never a numbered checklist; two details per reply, the rest wait for later turns.
  assert.doesNotMatch(text, /^\s*\d+\.\s/m);
  assert.doesNotMatch(text, /hair|Glasses/);
  assert.ok(!/nonsense|not a facet/.test(text), 'unknown fields are dropped');
  assert.ok(text.endsWith(closingQuestion('cast', 'Evan', { picture: true })));
  assert.match(closingQuestion('cast', 'Evan'), /photo, an actor or a drawing/);
  assert.equal(dropOffTopicLists(text, [{ name: 'Evan', fields: {} }]), text);
  for (const picture of [true, false]) {
    assert.deepEqual(questionTopics(closingQuestion('cast', 'Evan', { picture }), [{ name: 'Evan', fields: {} }]), ['look:Evan']);
    assert.deepEqual(questionTopics(closingQuestion('look', '', { picture })), ['look']);
    assert.deepEqual(questionTopics(closingQuestion('place', '', { picture })), ['place']);
  }
});

test('dispatch: with nothing known and no picture, the lead invites shaping it together and the question asks what they see', () => {
  const text = renderDispatch('look', '', { known: [], open: FACETS.look.slice(0, 5).map(([field]) => ({ field, ask: 'The ' + field })) });
  assert.ok(text.startsWith('The story leaves the look open, so we get to shape it together.'), text);
  assert.match(text, /tell me about the medium — and the touchstones\./);
  assert.ok(text.endsWith(closingQuestion('look', '', { picture: false })), text);
  assert.equal(renderDispatch('look', '', { known: [], open: [{ field: 'nonsense', ask: 'x' }] }), null);
});

test('dispatch: a picture that is not an "I picture" first guess is left out; names keep their capitals mid-sentence', () => {
  const text = renderDispatch('place', '', { known: [], picture: 'The house is red.', open: [{ field: 'lighting', ask: 'Lantern light in the Harbour House' }, { field: 'weather', ask: 'Harbour House mornings in the rain' }] }, namesIn('Ada watches from the Harbour House across the bay.'));
  assert.doesNotMatch(text, /The house is red/);
  assert.match(text, /tell me about lantern light in the Harbour House — and Harbour House mornings in the rain\./);
  assert.deepEqual([...namesIn('Ada watches Tom from the Harbour House. Tom sells lilies.')], ['Tom', 'Harbour', 'House']);
});

test('dispatch: the prompt never invents story facts and allows only a first-guess picture', () => {
  const s = dispatchSystem('cast', 'Evan');
  assert.match(s, /You never invent story facts/);
  assert.match(s, /picture: one sentence starting "I picture", a first guess built only from what the facts say/);
  assert.match(s, /No new people, events or names/);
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
  const out = await dispatchQuestion({ question: 'Shall I sketch how Evan looks?', callModel: async () => ({ text: 'Here:\n' + JSON.stringify(evanJson) }) });
  assert.match(out, /To bring \*\*Evan\*\* into focus, tell me about/);
  assert.ok(oneQuestion(out), out);
});

test('dispatch: a slow call times out to the stock question', async () => {
  const slow = ({ signal }) => new Promise((_, reject) => signal.addEventListener('abort', () => reject(new Error('aborted'))));
  assert.equal(await dispatchQuestion({ question: LOOK_QUESTION, callModel: slow, ms: 20 }), LOOK_QUESTION);
});

test('dispatch: prompts that are copies of each other are swapped for the plain per-detail prompts', async () => {
  const { renderDispatch, DEFAULT_ASK } = await import('./chat-dispatch.mjs');
  const same = f => `What ${f.replace('_', ' ')} are the main places in the short film about Ada and Min Zhu`;
  const open = ['what', 'era', 'time_of_day', 'weather', 'lighting', 'palette'].map(field => ({ field, ask: same(field) }));
  const text = renderDispatch('place', '', { known: [], open });
  assert.ok(text);
  assert.doesNotMatch(text, /main places in the short film/);
  assert.match(text, new RegExp(DEFAULT_ASK.place.what.toLowerCase()));
  // Specific, varied prompts are kept as written.
  const good = renderDispatch('place', '', { known: [], open: [
    { field: 'what', ask: 'Name the lighthouse and the harbour wall' }, { field: 'era', ask: 'Which dynasty the lighthouse belongs to' },
    { field: 'time_of_day', ask: 'Dawn or dusk for the wager scene' }, { field: 'weather', ask: 'Rain on the river, or a dry summer night' } ] });
  assert.match(good, /tell me about name the lighthouse and the harbour wall — and which dynasty the lighthouse belongs to\./);
});

test('loop 8: an ask that opens with "tell me about" is not doubled, and a long reply drops the dispatch recap first', async () => {
  const { renderDispatch } = await import('./chat-dispatch.mjs');
  const { capDispatch } = await import('./chat.mjs');
  const text = renderDispatch('place', '', { known: ['The road runs past the bakery (moment 1).'], picture: 'I picture a road in morning sun.', open: [{ field: 'look', ask: 'Tell me about the bakery front' }] });
  assert.doesNotMatch(text ?? '', /tell me about tell me about/i);
  const long = 'Your picture is now the film look. ' + 'word '.repeat(40) + '\n\nHere is what the story gives us about the places. ' + 'fact '.repeat(30) + '\n\nI picture a road. To bring the places into focus, tell me about the bakery.\n\nDoes that feel close?';
  const capped = capDispatch(long);
  assert.doesNotMatch(capped, /Here is what the story gives us/);
  assert.match(capped, /Does that feel close\?$/);
});
