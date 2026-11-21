import test from 'node:test';
import assert from 'node:assert/strict';
import * as P from '../src/core/prompts/presets.js';
import { PRESET_FIELDS, PRESET_ROUTES, PRESET_STEPS, missingPresetFields, orderPresetInputs, presetPrompt, propSliceFill, wardrobeSliceFill } from '../src/core/prompts/route-prompts.js';
import { ROUTES, providerArguments, routeOf, NANO } from '../src/core/execution/routes.js';
import { selected } from '../src/core/execution/waves.js';
import { composePreStoryboardInputs } from '../src/core/tools/execution.js';

const media = id => ({ role: 'image_references', media_id: id });

test('identity_variant and location_state are code-built preset routes: no caller prompt, their own fields, one base input', () => {
  assert.ok(PRESET_ROUTES.has('identity_variant') && PRESET_ROUTES.has('location_state'));
  // Owner ruling 2026-11-11: only the subject and what the edit changes are required; descriptive fields and the style line warn.
  assert.deepEqual(PRESET_FIELDS.identity_variant.required, ['name', 'age']);
  assert.deepEqual(PRESET_FIELDS.identity_variant.optional, ['appearance', 'wardrobe', 'style_line']);
  assert.deepEqual(PRESET_FIELDS.location_state.required, ['name', 'state']);
  assert.deepEqual(PRESET_STEPS.location_state, ['base']);
  assert.deepEqual(missingPresetFields('identity_variant', { name: 'EVAN', appearance: 'x', age: '70', wardrobe: 'suit' }), []);
  assert.deepEqual(missingPresetFields('identity_variant', { name: 'EVAN' }), ['age']);
  assert.deepEqual(missingPresetFields('location_state', { name: 'BAR' }), ['state']);
});

test('presetPrompt builds the age variant and the location state from the graph fields', () => {
  const fields = { name: 'EVAN MERCER', appearance: 'mid-40s, short dark hair', age: '70', wardrobe: 'grey suit', style_line: 'Graphic noir, muted teal.' };
  assert.equal(presetPrompt('identity_variant', fields), P.identityVariantPrompt(fields));
  assert.equal(presetPrompt('location_state', { name: 'BAR', state: 'shutters nailed closed' }), P.locationStatePrompt({ name: 'BAR', state: 'shutters nailed closed' }));
});

test('orderPresetInputs for location_state takes exactly one base input, and refuses a missing or unstepped one', () => {
  const base = { ...media('b'), step: 'base' };
  assert.deepEqual(orderPresetInputs('location_state', [base]), [base]);
  assert.throws(() => orderPresetInputs('location_state', []), err => err.message === 'location_state_inputs');
  assert.throws(() => orderPresetInputs('location_state', [media('b')]), err => err.message === 'location_state_inputs');
});

test('prop slice: name and look are read from the Story Atom slice only where the caller left them unset', () => {
  const slice = { name: 'REVOLVER', description: 'six-shot revolver', material: 'blued steel, walnut grip', details: 'scratched barrel' };
  assert.deepEqual(propSliceFill({ prop_slice: slice }), { name: 'REVOLVER', look: 'six-shot revolver, blued steel, walnut grip, scratched barrel' });
  assert.deepEqual(propSliceFill({ prop_slice: slice, name: 'KEY', look: 'brass' }), {}, "the caller's fields win");
  assert.deepEqual(propSliceFill({ prop_slice: { name: 'K' } }), { name: 'K' });
  assert.deepEqual(propSliceFill({ prop_slice: { description: '  ' } }), {}, 'blank parts add nothing');
  assert.deepEqual(propSliceFill({ prop_slice: 'text' }), {});
  assert.deepEqual(propSliceFill({}), {});
});

test('a prop slice fills the prop base and the state grid fields, so they need no caller look or name', () => {
  const fields = { prop_slice: { name: 'REVOLVER', description: 'six-shot revolver', material: 'steel' }, style_line: 'Graphic noir.' };
  const filled = { ...fields, ...propSliceFill(fields) };
  assert.deepEqual(missingPresetFields('prop_base', filled), []);
  assert.deepEqual(missingPresetFields('prop_grid', { ...filled, states: ['chrome'] }), []);
  const photo = { ...media('prod'), step: 'photo' };
  assert.deepEqual(orderPresetInputs('prop_base', [photo]), [photo]);
  assert.match(presetPrompt('prop_base', { ...filled, photo: true }), /^Edit image 1\. Keep the exact product geometry, proportions, brand marks, label typography/);
});

test('the prop state grid is still the only route for prop states; the per-state route is refused', () => {
  assert.equal(ROUTES.prop_grid.model, 'nano_banana_2_1');
  assert.throws(() => routeOf('prop_mode'), err => err.message === 'prop_state_via_grid');
  assert.throws(() => providerArguments('prop_mode', {}, {}), err => err.message === 'prop_state_via_grid');
  assert.equal(routeOf('cast_state').model, NANO);
});

test('wardrobe preset route, bare node exclude in wave selection, and pre-storyboard prompt composition', async () => {
  assert.ok(PRESET_ROUTES.has('wardrobe'));
  const filled = wardrobeSliceFill({
    wardrobe_slice: { name: 'crimson coat', appearance: 'wool crimson coat with brass buttons' },
    identity: { character_name: 'Evan Mercer', appearance: 'mid-40s, short dark hair', age: 45, notable_mark: 'scar' },
  });
  assert.equal(filled.name, 'Evan Mercer');
  assert.equal(filled.wardrobe, 'crimson coat: wool crimson coat with brass buttons');
  assert.ok(presetPrompt('wardrobe', { ...filled, style_line: 'Graphic noir.' }).includes('wearing crimson coat: wool crimson coat with brass buttons in every cell'));

  const items = [
    { key: 'character_evan:cast_turnaround', node: 'character_evan' },
    { key: 'prop_key:prop_base', node: 'prop_key' },
  ];
  assert.deepEqual(selected(items, { exclude: ['prop_key'] }).map(i => i.node), ['character_evan']);

  const composed = await composePreStoryboardInputs({
    node: 'time_point_0001',
    cast: [{ node: 'character_evan', name: 'Evan', outfits: [{ node: 'wardrobe_coat', name: 'crimson coat', appearance: 'wool', time_points: ['time_point_0001'] }] }],
    time_points: [{ time_point: 'time_point_0001', source: 'and steps through the doorway.', staging: 'medium shot, eye level' }],
    context_before: [{ time_point: 'time_point_0000', source: 'Evan unlocks the heavy door.', cast: ['character_evan'] }],
  });
  assert.match(composed.time_points[0].source, /^Evan steps through the doorway/);
  assert.match(composed.time_points[0].staging, /medium shot, eye level/);
  assert.match(composed.time_points[0].staging, /Evan wearing crimson coat: wool/);
});
