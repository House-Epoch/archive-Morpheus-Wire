import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dialogueRegions, cueNames, filterStage1, STAGE1_RULES, countTokens } from './windows.mjs';

const text = readFileSync(new URL('../../../samples/julie-opening.txt', import.meta.url), 'utf8');
const regions = dialogueRegions(text), cues = cueNames(text);
const inside = s => {
  const start = text.indexOf(s);
  assert.ok(start >= 0, s);
  return regions.some(r => start >= r.start && start + s.length <= r.end);
};
const wholeWindow = { start: 0, end: text.length, text };

test('regions include real dialogue and exclude description and cues', () => {
  assert.ok(inside('Everybody wants to know how we met.'));
  assert.ok(!inside('A small, almost embarrassed laugh.'));
  assert.ok(!inside('EVAN (V.O.)'));
  assert.ok(!inside('FADE IN:'));
});

test('cueNames', () => {
  for (const n of ['evan', 'milo', 'ben', 'rosa', 'customer']) assert.ok(cues.has(n), n);
  assert.ok(!cues.has('black') && !cues.has("there's something about julie"));
});

test('filterStage1 on the Julie opening', () => {
  const items = {
    dialogue: ['A small, almost embarrassed laugh.', 'Everybody wants to know how we met.', 'EVAN (V.O.)', '(V.O.)'],
    characters: ['a guy', '36', 'customer', 'everyman', 'Boyishly handsome', 'school-fundraiser T', 'A MAN', 'he',
      'EVAN MERCER', 'MILO', 'the tourists', 'Julie', 'CUSTOMER'],
    props: ['a jukebox', '36'],
    locations: ['a table', 'THE LAST LIGHT BAR', 'BLACK', '12'],
  };
  const { items: kept, dropped } = filterStage1(items, wholeWindow, { regions, cues });
  assert.deepEqual(kept.dialogue, ['Everybody wants to know how we met.']);
  assert.equal(dropped.dialogue.length, 3);
  assert.deepEqual(kept.characters, ['EVAN MERCER', 'MILO', 'the tourists', 'Julie', 'CUSTOMER']);
  assert.deepEqual(kept.props, ['a jukebox']);
  assert.deepEqual(kept.locations, ['THE LAST LIGHT BAR', 'BLACK']);
  assert.deepEqual(dropped.locations, ['a table', '12']);
});

test('windowed dialogue uses absolute offsets', () => {
  const line = 'Which is funny.';
  const start = text.indexOf(line) - 20;
  const w = { start, end: start + 80, text: text.slice(start, start + 80) };
  assert.deepEqual(filterStage1({ dialogue: [line, 'At the time'] }, w, { regions, cues }).items.dialogue, [line, 'At the time']);
  assert.deepEqual(filterStage1({ dialogue: ['EVAN (V.O.)'] }, w, { regions, cues }).items.dialogue, []);
});

test('no cues, no quotes: no restriction, substring only', () => {
  const prose = 'The rain kept falling over the harbour all night.';
  assert.deepEqual(dialogueRegions(prose), []);
  assert.equal(cueNames(prose).size, 0);
  const w = { start: 0, end: prose.length, text: prose };
  const { items } = filterStage1({ dialogue: ['kept falling', 'not in text'] }, w, { regions: [], cues: new Set() });
  assert.deepEqual(items.dialogue, ['kept falling']);
});

test('quoted prose dialogue is kept, narration around it is not', () => {
  const prose = 'He turned away slowly. "We should go now," she said, “before it rains.” The street was empty.';
  const r = dialogueRegions(prose);
  assert.equal(r.length, 2);
  const w = { start: 0, end: prose.length, text: prose };
  const { items } = filterStage1({ dialogue: ['We should go now,', 'before it rains.', 'The street was empty.'] }, w, { regions: r, cues: new Set() });
  assert.deepEqual(items.dialogue, ['We should go now,', 'before it rains.']);
});

test('STAGE1_RULES is compact', () => {
  assert.ok(countTokens(STAGE1_RULES) < 200, String(countTokens(STAGE1_RULES)));
});

test('bodyStart: a screenplay title page is never story evidence; prose starts at 0', async () => {
  const { bodyStart } = await import('./windows.mjs');
  const t = 'MY TITLE\nStory by Nik\n\nFADE IN:\nBLACK.\nEVAN\nHi.';
  assert.equal(bodyStart(t), t.indexOf('FADE IN:'));
  assert.equal(bodyStart('INT. BAR - NIGHT\nEVAN\nHi.'), 0);
  assert.equal(bodyStart('She said "hi" and left.'), 0);
});

test('parseReply: "None" written inside a category line means nothing', async () => {
  const { parseReply } = await import('./windows.mjs');
  assert.deepEqual(parseReply('C|None: -\nP|None\nL|-\nD|Nonetheless, yes.\nP|cup').props, ['cup']);
  assert.deepEqual(parseReply('C|None: -').characters, []);
  assert.deepEqual(parseReply('D|Nonetheless, yes.').dialogue, ['Nonetheless, yes.']);
});
