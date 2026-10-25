// N73: a script fact ("Julie, seventeen") answers the age; a deferral to an age question proposes the script's age, never a place.
import test from 'node:test';
import assert from 'node:assert/strict';
import { ageSettled, deferralOption, isAnsweredQuestion } from './chat.mjs';

const SCRIPT = "The Lighthouse Keeper's Niece. EXT. CLIFF ROAD - DAWN. Julie, seventeen, cycles up the cliff road with a bag of bread for her Aunt Mary.";

test('N73 ruling 1: an age question for a character the script gives an age is answered', () => {
  assert.equal(ageSettled('How old is Julie?', '', [], SCRIPT), true);
  assert.equal(isAnsweredQuestion('How old is Julie?', [], [], SCRIPT), true);
});

test('N73 ruling 1: an age the script does not give is still asked', () => {
  assert.equal(ageSettled('How old is Mary?', '', [], SCRIPT), false);
  assert.equal(isAnsweredQuestion('How old is Mary?', [], [], SCRIPT), false);
});

test('N73 ruling 1: an age question that names no one takes the name of its reply', () => {
  assert.equal(ageSettled('How old is she?', '**Julie** still needs a face. How old is she?', [], SCRIPT), true);
  assert.equal(ageSettled('How old is she?', 'Which look fits her?', [], SCRIPT), false);
});

test('N73 ruling 2: a deferral to an age question proposes the script age of the character the reply names', () => {
  assert.equal(deferralOption('How old is she?', { reply: 'I will put an age on the table for Julie.', script: SCRIPT }), 'seventeen');
});
