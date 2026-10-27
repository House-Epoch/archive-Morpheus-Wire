// N96 (loop 49, lead rulings 1-5): future-save promises, false "not saved" negations, the script body, and place choices (L49-A3, A7, B6, B17, B18).
import test from 'node:test';
import assert from 'node:assert/strict';
import { narrowUnsaved, scriptBody, isPlaceChoice, isNoteWrite, dropNotePromises, dropInstructionSentences, hasInstructionText } from './chat.mjs';

// Ruling 1: a note promise with no landed note is dropped; with one landed it stays.
test('N96 ruling 1 (L49-A3): "I\'ll note it and keep going" with no landed note is a future-save promise and is dropped', () => {
  const text = "That's the look. I'll note it and keep going.";
  const dropped = dropNotePromises(text, { noted: false });
  assert.doesNotMatch(dropped, /I'll note/);
  assert.match(dropped, /That's the look/);
  assert.equal(dropNotePromises(text, { noted: true }), text);
});

test('N96 ruling 1: a fill write or a cover hold backs "I\'ll note it"; a fill read does not', () => {
  assert.equal(isNoteWrite('graph_note', '{}'), true);
  assert.equal(isNoteWrite('cover', JSON.stringify({ action: 'hold' })), true);
  assert.equal(isNoteWrite('fill_fields', JSON.stringify({ action: 'write' })), true);
  assert.equal(isNoteWrite('fill_fields', JSON.stringify({ action: 'read' })), false);
  assert.equal(isNoteWrite('skill', '{}'), false);
});

// Ruling 2: a "not saved yet" sentence about something a landed save holds is dropped or narrowed (L49-A7).
test('N96 ruling 2 (L49-A7): a not-saved sentence whose items are all saved is dropped', () => {
  const saves = ['{"action":"making","making":"storyboard"}'];
  const out = narrowUnsaved('The storyboard choice is not saved yet either. What is Julie wearing?', saves);
  assert.doesNotMatch(out, /storyboard choice/);
  assert.match(out, /What is Julie wearing\?/);
});

test('N96 ruling 2 (L49-A7): a list is narrowed to the unsaved items only', () => {
  const saves = ['{"action":"making","making":"storyboard"}'];
  const out = narrowUnsaved('The style, the storyboard choice, and Evan\'s look aren\'t saved yet either.', saves);
  assert.match(out, /The style, Evan's look are not saved yet\./);
  assert.doesNotMatch(out, /storyboard/);
});

test('N96 ruling 2: with no landed save the sentence is kept as it is', () => {
  const text = 'The style and Evan\'s look aren\'t saved yet.';
  assert.equal(narrowUnsaved(text, []), text);
});

// Ruling 4: the script body only (L49-B17).
test('N96 ruling 4 (L49-B17): the instruction prefix and title line are not read as the script body', () => {
  const pasted = "Here's my script, build it: The Lighthouse Keeper's Niece\nEXT. LIGHTHOUSE - NIGHT\nJulie, seventeen, climbs the stairs.";
  const body = scriptBody(pasted);
  assert.doesNotMatch(body, /build it|Niece/);
  assert.match(body, /^EXT\. LIGHTHOUSE/);
  assert.match(body, /Julie, seventeen, climbs the stairs\./);
});

test('N96 ruling 4 (L49-B17): a proposal that carries the instruction text is dropped; a question is not', () => {
  const bad = "I'd go with Here's my script, build it: The Lighthouse Keeper's Niece. Shall we go with Here's my script, build it: The Lighthouse Keeper's Niece?";
  assert.equal(hasInstructionText(bad), true);
  assert.equal(dropInstructionSentences("I'd go with Here's my script, build it: The Lighthouse Keeper's Niece.\n\nWhat tone fits it?"), 'What tone fits it?');
  assert.equal(hasInstructionText('We will build it in the morning.'), false);
});

test('N96 ruling 4: a script with no heading keeps its lines', () => {
  assert.equal(scriptBody('Julie climbs the stairs.'), 'Julie climbs the stairs.');
});

// Ruling 5: no place disambiguation for a place already described (L49-B18).
test('N96 ruling 5 (L49-B18): a "Which of these is the lighthouse" question is a place choice; a cast question is not', () => {
  assert.equal(isPlaceChoice('Which of these is the lighthouse with the peeling paint and the warm lamp?'), true);
  assert.equal(isPlaceChoice('Which of these is Julie?'), false);
  assert.equal(isPlaceChoice('What should the light be like?'), false);
});
