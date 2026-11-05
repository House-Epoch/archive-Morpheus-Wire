// Things rest where they would in life (Nik 2026-11-05: plates and fries stood on the bar floor in a staged frame because the
// built place put them there). Both Luna loops are told so, and each look asks for it; where a thing sits stays Luna's call.
import test from 'node:test';
import assert from 'node:assert/strict';
import { openWorld } from '../src/core/execution/spatial-world.js';
import { openScene } from '../src/core/execution/spatial-scene.js';

const client = { tool: async () => ({ text: '' }) };

test('the place builder is told small things rest on what holds them, at its height, and checks it on every look', async () => {
  const { instructions } = await openWorld(client, 'job', { location: { name: 'Central Perk' }, scope: 'central_perk' });
  assert.match(instructions, /A small thing rests on what holds it in real life/);
  assert.match(instructions, /plates, food, cups, glasses and baskets sit on a table, counter or shelf/);
  assert.match(instructions, /its z is that surface's height/);
  assert.match(instructions, /Does every small thing rest on something that would hold it/);
});

test('the scene writer checks every snapshot for things left where nobody would put them', async () => {
  const { instructions } = await openScene(client, 'job', { scope: 'central_perk', cast: [], moments: [{ what: 'Rachel serves coffee.' }] });
  assert.match(instructions, /Does every thing sit where it would in life/);
  assert.match(instructions, /food, plates and glasses on a table, counter or tray in a hand, not on the floor/);
});

import { SCENE_PROCESS } from '../src/core/execution/spatial-scene.js';
import { PROCESS_VERSIONS } from '../src/core/execution/process-versions.js';

test('scenes staged before this direction stage again, and frames painted from them are offered for rebuild', () => {
  assert.equal(SCENE_PROCESS, 2);
  assert.equal(PROCESS_VERSIONS.board_frame, 3);
});
