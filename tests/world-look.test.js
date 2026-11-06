// A location with a world takes one look-only picture after its render: the exploration picture the person picked, else the style
// picture. Its words carry the place's era, architecture and scene looks (Nik 2026-11-05, "Yes, bring them back"; benched in
// web-verify/evidence/quick-wins/2-location-look). Blind: every word beyond the fixed text comes from the fields.
import test from 'node:test';
import assert from 'node:assert/strict';
import { locationContentsTags, worldPerspectivePrompt, worldTopDownPrompt } from '../src/core/prompts/presets.js';
import { presetPrompt } from '../src/core/prompts/route-prompts.js';
import { worldRouteInputs } from '../src/core/execution/jobs.js';
import { PROCESS_VERSIONS } from '../src/core/execution/process-versions.js';

const CONTENTS = ['interior', 'A field room with field floors and a field counter.', 'Architecture: Field build', 'Era: Field era', 'Weather: Field weather', 'Scene look: Field look, lit Field light'];
const LEGEND = 'A001 = Table';
const render = { slot: 'grounding_perspective', media_id: 'media_inside', is_stale: false, association_meta: { legend: LEGEND } };
const above = { slot: 'grounding_top_down', media_id: 'media_above', is_stale: false, association_meta: { legend: LEGEND } };
const picked = { role: 'reference', slot: 'exploration_base', rebase: true, media_id: 'media_picked', is_stale: false };
const perspective = { role: 'icon', slot: 'location_icon', media_id: 'media_persp', is_stale: false, is_current: true };
const ctxWith = links => ({ owner: 'o', repo: { media: async (_o, action) => (action === 'node_links' ? { links } : { links }) } });
const STYLE = { style_ref: 'media_style', media_style: 'media_style_node' };

test('a world perspective takes the picked exploration picture after its render, for the look only', async () => {
  const got = await worldRouteInputs(ctxWith([render, picked]), { project_id: 'p', node: 'location_a', route: 'location_icon' }, STYLE);
  assert.deepEqual(got.map(i => [i.media_id, i.step]), [['media_inside', 'grounding'], ['media_picked', 'exploration']]);
});

test('with no picked picture, the style picture is the look', async () => {
  const got = await worldRouteInputs(ctxWith([render]), { project_id: 'p', node: 'location_a', route: 'location_icon' }, STYLE);
  assert.deepEqual(got.map(i => [i.media_id, i.step, i.node]), [['media_inside', 'grounding', undefined], ['media_style', 'style', 'media_style_node']]);
});

test('the world top-down still takes its overhead render, then the perspective', async () => {
  const ctx = ctxWith([above, render, picked, perspective]);
  const got = await worldRouteInputs(ctx, { project_id: 'p', node: 'location_a', route: 'location_final' }, STYLE);
  assert.deepEqual(got.map(i => i.media_id), ['media_above', 'media_persp']);
});

test('the world prompts carry era, architecture and scene look, and say what image 2 is', () => {
  const p = presetPrompt('location_icon', { name: 'Field Place', lighting: 'Field lamps', style_line: 'The look of the field picture.', contents: CONTENTS, groundingLegend: LEGEND, grounding: 1, exploration: true });
  assert.match(p, /Architecture: Field build\. Era: Field era\. Scene look: Field look, lit Field light\./);
  assert.doesNotMatch(p, /Weather:/);
  assert.match(p, /The look of the field picture\. Image 2 is the person's chosen picture of this place and carries that look: take only its materials, colours, mood and light\. It changes no position, size or framing in image 1\./);
  const styled = presetPrompt('location_icon', { name: 'Field Place', lighting: 'Field lamps', style_line: 'The look of the field picture.', contents: CONTENTS, groundingLegend: LEGEND, grounding: 1, style_image: true });
  assert.match(styled, /Image 2 is the style reference picture and carries that look: take only its materials, colours, mood and light\./);
  const top = presetPrompt('location_final', { name: 'Field Place', style_line: 'The look of the field picture.', contents: CONTENTS, groundingLegend: LEGEND });
  assert.match(top, /Era: Field era\./);
  assert.match(top, /The look of the field picture\. .*Image 2 is the same place seen from inside and carries that look: take only its materials, colours and plants from it\./s);
});

test('with no look picture the perspective names no image 2', () => {
  const p = worldPerspectivePrompt({ name: 'Field Place', items: 'Table', lighting: 'L', style_line: 'A look.' });
  assert.doesNotMatch(p, /Image 2/);
  assert.doesNotMatch(worldTopDownPrompt({ name: 'Field Place', items: 'Table' }), /Image 2|Era:/);
});

test("a caller's location slice gives its architecture, era, weather and scene looks as tags", () => {
  const tags = locationContentsTags({ description: 'Field room.', architecture: 'Field build', era: 'Field era', weather: 'Field weather', scene_looks: [{ look: 'Field look', lighting: 'Field light', weather: 'dry', time_points: ['t1'] }], cast: ['Name One'] });
  assert.ok(tags.includes('Architecture: Field build'));
  assert.ok(tags.includes('Era: Field era'));
  assert.ok(tags.includes('Weather: Field weather'));
  assert.ok(tags.includes('Scene look: Field look, lit Field light, dry'));
});

test('a scene look that names a person leaves that sentence out', () => {
  const tags = locationContentsTags({ scene_looks: [{ look: 'Name One wipes the counter. Field look.' }], cast: ['Name One'] });
  assert.ok(tags.includes('Scene look: Field look.'));
});

test('location pictures made before the look picture are offered for a rebuild', () => {
  assert.equal(PROCESS_VERSIONS.location_icon, 4);
  assert.equal(PROCESS_VERSIONS.location_final, 4);
});
