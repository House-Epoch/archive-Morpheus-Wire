// N74: an answer counts the moment it is given (from the chat alone); a replacement question is always unanswered; a bold span or title is never split.
import test from 'node:test';
import assert from 'node:assert/strict';
import { PLACE_QUESTION, dropFragments, fallbackQuestion, isAnsweredQuestion } from './chat.mjs';

const A = content => ({ role: 'assistant', content });
const U = content => ({ role: 'user', content });

test('N74 ruling 1: a description answers the place question with no held note and no script place', () => {
  const entries = [A('Shall we picture the main places next?'), U('The diner on the harbour front, all chrome and neon.')];
  assert.equal(isAnsweredQuestion(PLACE_QUESTION, entries, [], ''), true);
});

test('N74 ruling 1: a place question asked and answered in the chat is answered with no script', () => {
  const entries = [A('Which place should we picture first?'), U('A white cottage on the cliff road, with a red door.')];
  assert.equal(isAnsweredQuestion(PLACE_QUESTION, entries, [], ''), true);
});

test('N74 ruling 1: a deferral, a yes, or a reply of two words does not answer the place topic', () => {
  for (const answer of ['your call', 'Yes, go ahead.', 'The diner.']) {
    const entries = [A('Shall we picture the main places next?'), U(answer)];
    assert.equal(isAnsweredQuestion(PLACE_QUESTION, entries, [], ''), false, answer);
  }
});

test('N74 ruling 1: an age the person answered in the chat settles that character, with no held note or script age', () => {
  const entries = [A('How old is Julie?'), U('She is seventeen and bold.')];
  assert.equal(isAnsweredQuestion('How old is Julie?', entries, [], ''), true);
  assert.equal(isAnsweredQuestion('How old is Mary?', entries, [], ''), false);
});

test('N74 ruling 1 (A4): a yes to a look proposal that a deferral asked for answers the look question the reply asked', () => {
  const entries = [
    A('The look of the piece is not saved yet.\n\n- Painted, warm and a little worn\n- Clean and graphic\n\nWhich of those fits?'),
    U('Your call - suggest one and I\'ll confirm.'),
    A('I\'d go with **painted, warm, and a little worn**, like late afternoon on film.\n\nShall we go with **painted?'),
    U('Yes, go ahead.'),
  ];
  assert.equal(isAnsweredQuestion('Which look should the pictures have?', entries, [], ''), true);
});

test('N74 ruling 2: a replacement question is never answered against the same history', () => {
  const entries = [A('Shall we picture the main places next?'), U('The diner on the harbour front, all chrome and neon.')];
  const picked = fallbackQuestion({ making: 'comic', finished: true, complete: true, held: [], entries, script: '' });
  assert.notEqual(picked, PLACE_QUESTION);
  assert.equal(isAnsweredQuestion(picked, entries, [], ''), false, picked);
});

test('N74 B1: a line cut inside an open bold span is dropped whole and the rest of the reply is kept exactly', () => {
  assert.equal(dropFragments('I have your script for **The L\n\n\n\nWhich place should we picture first?'), 'Which place should we picture first?');
});

test('N74 B1: a closed bold title is kept as written', () => {
  const text = "I have your script for **The Lighthouse Keeper's Niece**. Which place should we picture first?";
  assert.equal(dropFragments(text), text);
});
