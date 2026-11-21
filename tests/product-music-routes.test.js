import test from 'node:test';
import assert from 'node:assert/strict';
import { NATIVE_VIDEO_ROUTES, providerArguments, routeNotReady, routeOf } from '../src/core/execution/routes.js';
import { PRESET_ROUTES, presetPrompt } from '../src/core/prompts/route-prompts.js';
import { productHeroPrompt, musicVideoPrompt } from '../src/core/prompts/presets.js';

// Dedicated product/music generation (audit #10 remainder): real routes with built-in prompts, not framing
// lines borrowed from story routes. Wave assignment stays Story Atom's (required_media names these routes).
test('product_hero is a first-class image route with its own preset prompt', () => {
  const route = routeOf('product_hero');
  assert.ok(route, 'route exists');
  assert.equal(route.tool, 'generate_image');
  assert.equal(route.wave, 'output');
  assert.ok(PRESET_ROUTES.has('product_hero'));
  const prompt = productHeroPrompt({ name: 'Trail Bottle', look: 'matte steel, orange cap', scene: 'a granite ledge at dawn', selling_points: ['one-hand open', 'keeps ice 24 hours'], style_line: 'clean commercial light' });
  assert.match(prompt, /Trail Bottle/);
  assert.match(prompt, /matte steel, orange cap/);
  assert.match(prompt, /one-hand open/);
  assert.match(prompt, /exactly the product shown|never redesign/);
  assert.equal(presetPrompt('product_hero', { name: 'Trail Bottle', look: 'matte steel', style_line: 'clean light' }), productHeroPrompt({ name: 'Trail Bottle', look: 'matte steel', style_line: 'clean light' }));
  assert.equal(providerArguments('product_hero').arguments.params.model, route.model);
});

test('music_video_clip is a first-class video route on the native video model, gated like clip without the key', () => {
  const route = routeOf('music_video_clip');
  assert.ok(route, 'route exists');
  assert.equal(route.tool, 'generate_video');
  assert.equal(route.wave, 'output');
  assert.equal(route.model, routeOf('clip').model);
  assert.ok(NATIVE_VIDEO_ROUTES.includes('music_video_clip'));
  assert.equal(routeNotReady('music_video_clip').details.missing, 'native_video_key');
  const prompt = musicVideoPrompt({ performance: 'the singer walks the pier', beat: 'cut on the downbeat', motif: 'neon reflections', style_line: 'grainy night' });
  assert.match(prompt, /Music video/);
  assert.match(prompt, /downbeat/);
  assert.match(prompt, /neon reflections/);
});
