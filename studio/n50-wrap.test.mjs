// N50: a question wrapped across a line break is one question. A line break ends a line only after a list line, a bold-only label or
// sentence punctuation; a wrapped line joins the next with a space. The N49 bullet case still returns only the question under the list.
import test from 'node:test';
import assert from 'node:assert/strict';
import { isYesNoAsk, passiveQuestion } from './chat.mjs';

const DEFER = "Your call - suggest one and I'll confirm.";
const askedAfter = content => passiveQuestion(DEFER, [{ role: 'assistant', content }]);

test('N50: a question wrapped across a line break is the whole question', () => {
  assert.equal(askedAfter('Julie is seventeen.\n\nShall I sketch the main place\nof the story first?'), 'Shall I sketch the main place of the story first?');
});

test('N50: a yes/no proposal wrapped across a line break is still a yes/no ask', () => {
  const q = askedAfter('The cold look fits.\n\nShall we\ngo with the cold coastal look?');
  assert.equal(q, 'Shall we go with the cold coastal look?');
  assert.equal(isYesNoAsk(q), true);
  assert.equal(askedAfter('Save\nThe Last Light now?'), 'Save The Last Light now?');
});

test('N50: a line ending a sentence breaks, so the question on the next line is the question', () => {
  assert.equal(askedAfter('Got it.\nShall we pin down how each main character looks next?'), 'Shall we pin down how each main character looks next?');
  assert.equal(askedAfter('Which one?\nAnd why?'), 'And why?');
  assert.equal(askedAfter('He said "fine."\nShall I sketch the main place of the story first?'), 'Shall I sketch the main place of the story first?');
  assert.equal(askedAfter('The pick is (see below.)\nShall I sketch the main place of the story first?'), 'Shall I sketch the main place of the story first?');
});

test('N50: a line that ends with a colon breaks before the question', () => {
  assert.equal(askedAfter('Three looks to pick from:\nWhich of those is closer to him?'), 'Which of those is closer to him?');
});

test('N50: a bold-only label breaks before the question', () => {
  assert.equal(askedAfter('**Evan**\nWhich of those is closer to him?'), 'Which of those is closer to him?');
});

test('N50: the N49 bullet case still returns only the question under the list', () => {
  const text = 'Two looks fit.\n\n- lean, dark hair, tired eyes\n- broader, sandy hair, clean-shaven\nWhich of those is closer to him?';
  assert.equal(askedAfter(text), 'Which of those is closer to him?');
  assert.equal(askedAfter('- Yes, save it now\n- No, leave it\n\nSave **The Last Light** now?'), 'Save **The Last Light** now?');
});

test('N50: a blank line always ends the question before it', () => {
  assert.equal(askedAfter('Shall I sketch the main place\n\nof the story first?'), 'of the story first?');
});
