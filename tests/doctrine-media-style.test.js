import test from 'node:test';
import assert from 'node:assert/strict';
import { stages } from '../src/core/tools/doctrine.js';
import { SKILL_NAMES } from '../src/core/orchestration-skills.js';

// There is no moodboard: the media style stage points to its own skill, not the desktop moodboard doctrine files.
test('the media style stage has no moodboard doctrine pointer and names its skill', () => {
  const style = stages.find(s => s.id === 'media_style');
  assert.deepEqual(style.prefixes, []);
  assert.ok(!stages.some(s => s.prefixes.some(p => /moodboard/.test(p))));
  assert.match(style.limitation, /morpheus_media_style/);
  assert.ok(SKILL_NAMES.includes('morpheus_media_style'));
});
