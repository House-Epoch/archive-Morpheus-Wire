import test from 'node:test';
import assert from 'node:assert/strict';
import { stages } from '../src/core/tools/doctrine.js';
import { SKILL_NAMES } from '../src/core/orchestration-skills.js';

// The media style stage points to its own skill, not desktop doctrine files.
test('the media style stage names its skill', () => {
  const style = stages.find(s => s.id === 'media_style');
  assert.deepEqual(style.prefixes, []);
  assert.match(style.limitation, /morpheus_media_style/);
  assert.ok(SKILL_NAMES.includes('morpheus_media_style'));
});
