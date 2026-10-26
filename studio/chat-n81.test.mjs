// N81 (loop 40, nc-40 failing items and nd-40 texts): (1) a deferral option is never a status-line phrase, never starts with Nothing, No, Not or
// Still, never runs past six words (A5); (2) a yes to "Is that <name>?" identifies the person, so "Which one is <description>?" about that
// description is answered (A7); (3) a reply that states the answer to its own "Who ... first?" question breaks I7 (B9); (4) a no-news status
// sentence with no named detail is dropped (B17, ruling 4).
import test from 'node:test';
import assert from 'node:assert/strict';
import { brokenInvariant, deferralOption, dropNoNews, isAnsweredQuestion } from './chat.mjs';

const at = () => new Date().toISOString();
const A = content => ({ role: 'assistant', content, at: at() });
const Uq = content => ({ role: 'user', content, at: at() });

test('A5: a deferral option is never a "Nothing ..." status phrase (nd-40 turn 5)', () => {
  const reply = 'Nothing from just now is saved yet. The look and the feel are both still open.';
  const option = deferralOption('What look and feel should we use?', { reply, script: '', said: ['Your call - suggest one and I\'ll confirm.'] });
  assert.ok(!/^(nothing|no|not|still)\b/i.test(String(option ?? '')), `option was ${JSON.stringify(option)}`);
  assert.notEqual(option, 'Nothing from just now');
});

test('A5: a deferral option never runs past six words', () => {
  const reply = 'The opening scene where the keeper climbs the old iron stairs at dusk is still open.';
  const option = deferralOption('Which opening should we use?', { reply, script: '', said: [] });
  assert.ok(option == null || option.split(/\s+/).length <= 6, `option was ${JSON.stringify(option)}`);
});

test('A7: a yes to "Is that <name>?" identifies the person, so the description question is answered (nd-40 turn 7)', () => {
  const history = [
    A("Next is how Evan looks. I'll go with mid-thirties, lean, dark hair, a worn coat, no marks.\n\nIs that Evan?"),
    Uq('Yes, go ahead.'),
  ];
  assert.equal(isAnsweredQuestion('Which one is mid-thirties, lean, dark hair, a worn coat, and no marks?', history, [], ''), true);
});

test('A7: the description question stays open when the person did not identify anyone', () => {
  const history = [A("Next is how Evan looks. I'll go with mid-thirties, lean, dark hair, a worn coat, no marks.\n\nIs that Evan?")];
  assert.equal(isAnsweredQuestion('Which one is mid-thirties, lean, dark hair, a worn coat, and no marks?', history, [], ''), false);
});

test('B9: a reply that states "Julie is first." and then asks who comes first breaks I7 (nd-40 turn 9)', () => {
  const text = 'The lighthouse look is noted, and the grainy 90s style is noted. Cast looks are not saved yet.\n\n**Julie** is first.\n\nWho should we picture first?';
  assert.equal(brokenInvariant(text, { history: [], held: [] }), 7);
});

test('B9: a plain "who first" question with no stated answer is not an I7 break', () => {
  assert.equal(brokenInvariant('Who should we picture first?', { history: [], held: [] }), 0);
});

test('B17: a no-news status sentence with no named detail is dropped (nd-40 turn 17)', () => {
  const text = 'Nothing new was noted for your story, not saved yet just now.\n\nShall we picture the next frame with lighthouse?';
  assert.equal(dropNoNews(text), 'Shall we picture the next frame with lighthouse?');
});

test('B17: "Nothing ... not saved yet just now" with a named character keeps the sentence', () => {
  const text = 'Nothing new was noted for Julie, not saved yet just now.\n\nShall we picture her look next?';
  assert.equal(dropNoNews(text), text);
});

test('A7 status: the no-news sentence from nd-40 turn 7 is dropped and the question kept', () => {
  const text = 'Nothing was noted for your story, not saved yet just now.\n\nWhich one is mid-thirties, lean, dark hair, a worn coat, and no marks?';
  assert.equal(dropNoNews(text), 'Which one is mid-thirties, lean, dark hair, a worn coat, and no marks?');
});
