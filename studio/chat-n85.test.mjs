// N85 (loop 43, lead rulings): the exact nd-43 texts. B9: an accepted look proposal answers the overall look, even when a notice reply
// repeated the deferred question. B13: a repeated sentence is kept once, and "still waiting to be noted" is dropped when an earlier save holds it.
import test from 'node:test';
import assert from 'node:assert/strict';
import { answeredTopics, dedupeSentences, heldBySave, isAnsweredQuestion, LOOK_QUESTION } from './chat.mjs';

const A = content => ({ role: 'assistant', content });
const Uq = content => ({ role: 'user', content });
const N = () => ({ role: 'user', notice: true, content: 'The step is done.' });

// nd-43 Part B, turns 5 to 9: the look is proposed by a notice reply and accepted with "Yes, go ahead."
const B9 = [
  A('A quiet mystery with a ghost-story chill is noted.\nFor the pictures, three directions fit the fog and the cliff:\n- **Muted coastal realism**, like a grey morning photograph\n- **Soft painterly fog**, colours washed thin\n- **Cold film look**, grain and long shadows\nWhich of those should the pictures follow?'),
  N(),
  A('The second step is done. Which of those should the pictures follow?'),
  Uq('Your call - suggest one and I\'ll confirm.'),
  A('I\'d go with **muted coastal realism**: grey morning light, wet stone, and fog that looks like a photograph, not a painting.\nShall we go with **muted coastal realism**?'),
  N(),
  A('The third step is done. Shall we go with **muted coastal realism**?'),
  Uq('Yes, go ahead.'),
];

test('B9: an accepted look proposal answers the overall look, so the look question is not asked again', () => {
  assert.equal(answeredTopics(B9).overall, true);
  assert.equal(isAnsweredQuestion(LOOK_QUESTION, B9), true);
});

test('B9: a deferral answered by a notice reply still reads the look topic of the question it repeated', () => {
  const sayingNoLook = B9.map(e => (e.role === 'assistant' && e.content.startsWith('A quiet') ? A('A quiet mystery is noted. Which of those should the pictures follow?') : e));
  assert.equal(answeredTopics(sayingNoLook).overall, false);
});

// nd-43 Part B, turn 13 (08:20:39.854): the same sentence in three paragraphs, and two "still" sentences.
const B13 = 'A storyboard it is. The storyboard path is set. I\'ll line up the cover next and see what it still needs.\n\n'
  + 'A storyboard it is. The cover still needs a look, the feel of the story, and how the people and the dog appear. I\'ll sort the notes I kept first.\n\n'
  + 'A storyboard it is. The look and the quiet mystery are still waiting to be noted.';

test('B13: a sentence that repeats in one reply is kept once (normalised)', () => {
  const out = dedupeSentences(B13);
  assert.equal(out.split(/(?<=[.!?])\s+/).filter(s => /^a storyboard it is\.$/i.test(s.trim())).length, 1);
  assert.equal(dedupeSentences('Got it. Got it.').split('Got it.').length - 1, 1);
  assert.equal(dedupeSentences('**Yes** to it. yes to it.'), '**Yes** to it.');
});

test('B13: "still waiting to be noted" is dropped when an earlier save holds its subject', () => {
  const saved = ['{"name":"cover","look":"noir","detail":"quiet mystery with dread"}'];
  assert.equal(heldBySave('The look and the quiet mystery are still waiting to be noted.', saved), true);
  assert.equal(heldBySave('The look and the quiet mystery are still waiting to be noted.', []), false);
  assert.equal(heldBySave('The lighthouse still needs a look.', saved), false);
});

test('B13: the words of a subject may be held by different earlier saves', () => {
  const saved = ['{"name":"cover","detail":"quiet mystery"}', '{"note":"look: noir"}'];
  assert.equal(heldBySave('The look and the quiet mystery are still waiting to be noted.', saved), true);
});
