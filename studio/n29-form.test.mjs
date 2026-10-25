import test from 'node:test';
import assert from 'node:assert/strict';
import { dropMakingAsk, oneQuestion } from './chat.mjs';

const ASK = 'What are we making: a comic, a storyboard or a video?';

test('same turn: making stored, a model form question is removed and one question is left', () => {
  const reply = 'Your comic is set up. What are we making: a comic, a storyboard or a video? Who is the lead hero?';
  const out = dropMakingAsk(reply, 'comic');
  assert.equal(out, 'Your comic is set up. Who is the lead hero?');
  assert.equal(oneQuestion(out), true);
});

test('later turn: making stored, a model form question alone is removed (no question left, so the caller appends the gap question)', () => {
  const out = dropMakingAsk(`Good. ${ASK}`, 'video');
  assert.equal(out, 'Good.');
  assert.equal(out.includes('?'), false);
});

test('a "what are we making" question in any wording is removed when the making is stored', () => {
  assert.equal(dropMakingAsk('Nice work. So, what are we making?', 'storyboard'), 'Nice work.');
});

test('a form sentence without a question mark is kept', () => {
  const text = 'We can go as a comic, a storyboard or a video later.';
  assert.equal(dropMakingAsk(text, 'comic'), text);
});

test('making NOT stored: the model question is kept', () => {
  assert.equal(dropMakingAsk(`Good. ${ASK}`, null), `Good. ${ASK}`);
  assert.equal(dropMakingAsk(`Good. ${ASK}`, ''), `Good. ${ASK}`);
});

test('text with no making question is unchanged', () => {
  const text = 'Who is the lead? Keep it short.';
  assert.equal(dropMakingAsk(text, 'comic'), text);
});
