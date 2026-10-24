import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { COVER_NEEDS, COVER_STEPS, CREATE_COVER } from './index.mjs';

test('the interview steps are text under 5000 characters, opening with the cover line', () => {
  assert.equal(typeof COVER_STEPS, 'string');
  assert.ok(COVER_STEPS.length < 5000, String(COVER_STEPS.length));
  assert.ok(COVER_STEPS.includes("Let's put a cover on it."));
  for (const n of [1, 2, 3, 4, 5, 6, 7, 8]) assert.ok(COVER_STEPS.includes(`${n}. `), 'step ' + n);
  assert.ok(COVER_STEPS.includes('cover hold'));
  assert.ok(COVER_STEPS.includes('cover match'));
});

test('the needs are plain labels, no ids or field names', () => {
  assert.deepEqual(COVER_NEEDS, [
    'style (look, palette, rendering)',
    'genre and tone',
    'the main characters\' looks',
    'notable props and places',
  ]);
  for (const n of COVER_NEEDS) assert.doesNotMatch(n, /_|field|node/i);
});

test('the descriptor names the skill and carries the steps', () => {
  assert.equal(CREATE_COVER.name, 'create-cover');
  assert.equal(CREATE_COVER.steps, COVER_STEPS);
  assert.ok(CREATE_COVER.description.length > 0);
});

test('the module has no I/O and no imports', () => {
  const src = readFileSync(fileURLToPath(new URL('./index.mjs', import.meta.url)), 'utf8');
  assert.doesNotMatch(src, /^\s*import\s/m);
  assert.doesNotMatch(src, /node:fs|node:http|fetch\(/);
});
