import test from 'node:test';
import assert from 'node:assert/strict';
import { outputFraming } from '../src/core/prompts/presets.js';

// Output-agnostic media (audit #10): the clip prompt is framed for the workspace's named output, so a product
// showcase or music video is not silently prompted like a film scene.
test('outputFraming: product and music outputs get their own framing; story forms get none', () => {
  assert.match(outputFraming('product_showcase'), /Product showcase/);
  assert.match(outputFraming('product_showcase'), /hero/);
  assert.match(outputFraming('music_video'), /Music video/);
  assert.match(outputFraming('music_video'), /beat/);
  assert.match(outputFraming('social'), /Social/);
  assert.match(outputFraming('trailer'), /Trailer/);
  for (const story of ['film', 'video', 'comic', 'storyboard', 'custom', '', null, undefined]) assert.equal(outputFraming(story), '', String(story));
});
