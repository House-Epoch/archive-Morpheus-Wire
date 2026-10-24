import test from 'node:test';
import assert from 'node:assert/strict';
import { mentionClass } from './mentions.mjs';

test('an ALL-CAPS descriptor after a determiner is a vague mention, not a name (An older MAN)', () => {
  assert.equal(mentionClass('An older MAN'), 'vague');
  assert.equal(mentionClass('A MAN'), 'vague');
  assert.equal(mentionClass('the man in the jacket'), 'vague');
});
test('a real name is still a name, and pronouns stay pronouns', () => {
  assert.equal(mentionClass('EVAN'), null);
  assert.equal(mentionClass('Dr. Shah'), null);
  assert.equal(mentionClass('DOCKMASTER'), null);
  assert.equal(mentionClass('he'), 'pronoun');
});
