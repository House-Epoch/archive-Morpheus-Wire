// N86 (loop 44, lead rulings): the exact nd-44 texts. Ruling 1: a generic pick ("Which of those fits?") takes its type and options from the
// list the reply gives, else the reply before, and a deferral proposes the first listed option. Ruling 2: the proposal is confirmed.
// Ruling 5: "noted while the story builds", "Your yes is in" and "I'm writing" with no landed write are dropped.
import test from 'node:test';
import assert from 'node:assert/strict';
import { dropSoftSaves, lastPickReply, optionRepair, pickList } from './chat.mjs';

const A = content => ({ role: 'assistant', content });
const Uq = content => ({ role: 'user', content });

// nd-44 Part B, turn 3 (the feel list) and turn 7 (the deferral reply that proposed Lighthouse).
const FEEL_LIST = 'The feel of the piece is still open.\n\n- quiet dread, fog and silence\n- a family mystery, tense but warm\n- cold and spare, almost documentary\n\nWhich of those fits?';
const B7 = 'Quiet dread, fog and silence fits the peeling paint and the one warm lamp.\n\nI\'d go with Lighthouse. Shall we go with Lighthouse?';

test('pickList reads the bullets and the lead sentence of the list', () => {
  const list = pickList(FEEL_LIST);
  assert.equal(list.lead, 'The feel of the piece is still open.');
  assert.deepEqual(list.options, ['quiet dread, fog and silence', 'a family mystery, tense but warm', 'cold and spare, almost documentary']);
});

test('B7: a deferral to "Which of those fits?" proposes the first listed option, not the place the reply named', () => {
  const entries = [A(FEEL_LIST), Uq('Your call - suggest one and I\'ll confirm.')];
  const prior = lastPickReply(entries);
  const fixed = optionRepair(B7, 'Which of those fits?', { reply: B7, prior, held: [], script: '', said: ['Your call - suggest one and I\'ll confirm.'] });
  assert.match(fixed, /I'd go with quiet dread, fog and silence\./);
  assert.match(fixed, /Shall we go with quiet dread, fog and silence\?/);
  assert.doesNotMatch(fixed, /Lighthouse/);
});

test('B7: the reply itself gives no list, so the list of the reply before is the one the pick reads', () => {
  const prior = lastPickReply([A('Got it.'), A(FEEL_LIST)]);
  assert.match(prior, /quiet dread/);
});

// nd-44 Part B, turn 14 (reply to "I already said: Your call ..."): the feel is proposed but the question moves on to the frame.
test('B14: the proposal "Quiet dread, fog and silence fits" is not a claim, and the look is the first listed option', () => {
  const B14 = 'Quiet dread, fog and silence fits the peeling paint and the one warm lamp. Cold grey light, a muted palette, and that single warm glow against the weather.\n\nShall we start the first frame with the lighthouse?';
  assert.equal(pickList(B14).options.length, 0);
  assert.equal(dropSoftSaves(B14), B14);
});

// nd-44 Part B, turn 4: "noted while the story builds" with no landed write (cover[skipped] x2).
test('B4: "noted while the story builds" is a save claim and is dropped when no write landed', () => {
  const B4 = 'Julie and the lighthouse are both noted while the story builds.\n\nThe lighthouse and Julie\'s look did not get saved yet. I still have them from you.\n\nWhich of these fits Aunt Mary?';
  const out = dropSoftSaves(B4, { wrote: false, coverHeld: false });
  assert.doesNotMatch(out, /noted while the story builds/);
  assert.match(out, /did not get saved yet/);
  assert.equal(dropSoftSaves(B4, { wrote: true }), B4);
});

// nd-44 Part B, turn 16: "Your yes is in." and "I'm writing ..." with no landed write (graph_note[skipped], cover[skipped] x2).
test('B16: "Your yes is in" and "I\'m writing" with no landed write are dropped', () => {
  const B16 = 'Your yes is in. The look of the piece still is not saved, so I’m writing the looks you already gave before we picture anything.\n\nWhat should the opening moment feel like?';
  const out = dropSoftSaves(B16, { wrote: false, coverHeld: false });
  assert.doesNotMatch(out, /Your yes is in/);
  assert.doesNotMatch(out, /I’m writing/);
  assert.match(out, /What should the opening moment feel like\?/);
  assert.equal(dropSoftSaves(B16, { wrote: true }), B16);
});
