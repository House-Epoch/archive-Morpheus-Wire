// N91 (loop 45, lead rulings): ruling 1 keeps the options of a "which of those" question visible and inlines them when the list is gone;
// ruling 2 reads a deferral's options from the last reply that listed options for the same question type.
import test from 'node:test';
import assert from 'node:assert/strict';
import { inlinePickOptions, lastPickReply, pickList } from './chat.mjs';

const A = content => ({ role: 'assistant', content });
const Uq = content => ({ role: 'user', content });

const FEEL_LIST = 'The feel of the piece is still open.\n\n- quiet dread, fog and silence\n- a family mystery, tense but warm\n- cold and spare, almost documentary\n\nWhich of those fits?';

test('N91 ruling 1: a list left out of a "which of those" reply is named inline from the last list', () => {
  const out = inlinePickOptions('Good, the feel is still open. Which of those fits?', FEEL_LIST);
  assert.equal(out, 'Good, the feel is still open. Which fits: quiet dread, fog and silence, a family mystery, tense but warm or cold and spare, almost documentary?');
});

test('N91 ruling 1: a reply that keeps its own list is not changed', () => {
  assert.equal(inlinePickOptions(FEEL_LIST, FEEL_LIST), FEEL_LIST);
});

test('N91 ruling 1: a question that is not a pick is not changed', () => {
  const text = 'We are making a storyboard. What is the first scene?';
  assert.equal(inlinePickOptions(text, FEEL_LIST), text);
});

test('N91 ruling 1: with no list anywhere, the question is kept as it is', () => {
  const text = 'Which of those fits?';
  assert.equal(inlinePickOptions(text, ''), text);
});

test('N91 ruling 2: lastPickReply with a type skips a list for another topic', () => {
  const place = A('Which place should we picture?\n\n- the lighthouse\n- the cliff road\n- the harbour\n\nWhich place fits?');
  const entries = [A(FEEL_LIST), place, Uq('your call')];
  assert.equal(lastPickReply(entries, 'tone'), FEEL_LIST);
  assert.equal(lastPickReply(entries, null), place.content);
  assert.ok(pickList(FEEL_LIST).options.length >= 2);
});
