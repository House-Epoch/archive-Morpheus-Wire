// N71: no review step before a frame exists; a deferral option is never a pronoun; "I am saving X" with no landed write is dropped; the
// earliest open gap is the question a review step is replaced by.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { dropSoftSaves, deferralOption, earliestGap, productionSteps, PLACE_QUESTION } from './chat.mjs';

const note = (id, name, fields) => ({ id, name, fields, text: '', at: '2026-10-25T00:00:00.000Z' });

test('N71 A9: "I am saving X" and "I will save X now" with no landed write are dropped; the other sentences stay', () => {
  const text = 'The house look is already in. I will not ask for it again, and I am saving the film look you chose.\n\nShall I sketch the main place of the story first?';
  const out = dropSoftSaves(text, { wrote: false });
  assert.doesNotMatch(out, /saving the film look/);
  assert.match(out, /The house look is already in\./);
  assert.match(out, /Shall I sketch the main place of the story first\?/);
  assert.match(dropSoftSaves('I will save the cover now.', { wrote: false }), /^\s*$/);
  assert.equal(dropSoftSaves('I am saving the film look you chose.', { wrote: true }), 'I am saving the film look you chose.');
});

test('N71 B13: a pronoun from the script is never a deferral option ("I\'d go with You." came from "You\'re late.")', () => {
  const script = 'EXT. CLIFF ROAD - DAWN\n\nJULIE\nI\'m late.\n\nAUNT MARY\nYou\'re late.';
  const option = deferralOption('Which frame should we change first, or is it ready?', { held: [], reply: 'I\'d go with calling it ready.', script, said: [] });
  assert.notEqual(option, 'You');
  assert.doesNotMatch(String(option ?? ''), /^(you|it|that|this|them|me|we|us)$/i);
});

test('N71 review steps: the production plan never asks a look-over, ready or make question', () => {
  const held = [note('h1', 'Lighthouse', { lighting: 'fog' })];
  for (const s of [productionSteps({ making: 'storyboard', held, entries: [], script: '' }), productionSteps({ making: 'comic', held, entries: [], script: '' })]) {
    assert.ok(s.every(step => !/look over|ready|make the|now\?$/i.test(step.question)), s.map(step => step.question).join(' | '));
  }
});

test('N71: the earliest open gap is the cast looks while a look is open, then the places, then the last scene step', () => {
  const open = [note('h2', 'Julie', { role: 'lead' })];
  assert.equal(earliestGap({ making: 'storyboard', held: open, entries: [], script: '' }), 'Shall I sketch the lead character first?');
  const placeOpen = [note('h3', 'Julie', { role: 'lead', look: 'red scarf' })];
  assert.equal(earliestGap({ making: 'storyboard', held: placeOpen, entries: [], script: '' }), PLACE_QUESTION);
  const done = [note('h4', 'Julie', { role: 'lead', look: 'red scarf' }), note('h5', 'Lighthouse', { lighting: 'fog', look: 'white paint' })];
  assert.equal(earliestGap({ making: 'storyboard', held: done, entries: [], script: '' }), 'Shall we start the first frame with Lighthouse?');
});
