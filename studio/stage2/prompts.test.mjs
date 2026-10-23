import test from 'node:test';
import assert from 'node:assert/strict';
import { loadPrompt, resolve } from './prompts.mjs';

const NAMES = [
  'slice_characters_v6.md',
  'slice_props_v2.md',
  'slice_locations_v2.md',
  'relationships_v2.md',
  'speakers_v1.md',
  'whole_story_v1.md',
];

for (const name of NAMES) {
  test(`${name} resolves with no leftover placeholder`, () => {
    const out = loadPrompt(name, { KINDS: 'goals, conflicts' });
    assert.equal(out.includes('{{'), false);
  });
}

test('slice_locations_v2.md contains the INSIDE rule', () => {
  assert.ok(loadPrompt('slice_locations_v2.md', { KINDS: 'goals' }).includes('2) INSIDE'));
});

test('slice_props_v2.md contains NEVER RETIRE', () => {
  assert.ok(loadPrompt('slice_props_v2.md', { KINDS: 'goals' }).includes('NEVER RETIRE OR REMOVE SOURCE NODES'));
});

test('slice_characters_v6.md contains FILL THE FORM', () => {
  assert.ok(loadPrompt('slice_characters_v6.md', { KINDS: 'goals' }).includes('FILL THE FORM'));
});

test('whole_story_v1.md contains the living stage text', () => {
  assert.ok(loadPrompt('whole_story_v1.md', { KINDS: 'goals' }).includes('This Story Atom graph is your core memory'));
});

test('cleanup line 3 is not a valid placeholder', () => {
  assert.throws(() => resolve('{{sa:cleanup.md#3}}'));
});

test('unknown var placeholder throws', () => {
  assert.throws(() => resolve('{{NOPE}}'));
});

test('vars substitute', () => {
  assert.equal(resolve('a {{X}} b', { X: 1 }), 'a 1 b');
});
