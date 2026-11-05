// A staged place works like the real thing (Nik 2026-11-05: food stood on the bar floor in a painted frame and Luna let it pass.
// "It needs to be functional, it needs to be rational"). Both Luna loops judge every look as a production designer would and fix
// what no one would ever see; no list of things, and where a thing goes stays Luna's call.
import test from 'node:test';
import assert from 'node:assert/strict';
import { openWorld } from '../src/core/execution/spatial-world.js';
import { openScene, SCENE_PROCESS } from '../src/core/execution/spatial-scene.js';
import { PROCESS_VERSIONS } from '../src/core/execution/process-versions.js';

const client = { tool: async () => ({ text: '' }) };

test('the place builder builds a real, working place and judges each look as a production designer', async () => {
  const { instructions } = await openWorld(client, 'job', { location: { name: 'Central Perk' }, scope: 'central_perk' });
  assert.match(instructions, /Build it as a real, working place that people use every day/);
  assert.match(instructions, /so the place works the way people use it/);
  assert.match(instructions, /as a production designer would: is there anything here a person would never see in a real place like this\? Fix it\./);
  assert.doesNotMatch(instructions, /plates, food, cups/);
});

test('the scene writer judges each snapshot as a production designer and fixes it for the scene', async () => {
  const { instructions } = await openScene(client, 'job', { scope: 'central_perk', cast: [], moments: [{ what: 'Rachel serves coffee.' }] });
  assert.match(instructions, /look at each snapshot as a production designer would/);
  assert.match(instructions, /something that never happens in real life/);
  assert.match(instructions, /Fix it for the scene with <Move> or <Set field="on">/);
  assert.doesNotMatch(instructions, /food, plates and glasses/);
});

test('scenes staged before this judgement stage again, and frames painted from them are offered for rebuild', () => {
  assert.equal(SCENE_PROCESS, 3);
  assert.equal(PROCESS_VERSIONS.board_frame, 4);
});
