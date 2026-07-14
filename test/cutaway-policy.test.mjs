import assert from 'node:assert/strict';
import test from 'node:test';

import {
  buildEnvelopeWallCutaway,
  primitiveHiddenForShotPolicy,
} from '../public/cutaway-policy.js';

const SHOT = {
  operation: 'cut',
  target: 'home',
  eye: [12, 7, 2],
  look: [0, 1.35, 0],
  visibility: {
    story: 1,
    targetFloor: 0,
    targetId: 'home',
    targetEnvelopeM: [10, 8],
    cutawayCenterM: [0, 0],
    hideCeiling: true,
    hideRoof: true,
    hideOccludingNearWalls: true,
  },
};

function wall(id, min, max) {
  return {
    primitive: { id, entityId: id, role: 'wall', floor: 0 },
    bounds: { min, max },
  };
}

test('dollhouse policy removes one camera-facing wall plane and retains the other walls', () => {
  const cutaway = buildEnvelopeWallCutaway(SHOT, { home: [0, 0, 0] });
  const walls = [
    wall('east', [4.9, 0, -4], [5.1, 2.8, 4]),
    wall('west', [-5.1, 0, -4], [-4.9, 2.8, 4]),
    wall('north', [-5, 0, -4.1], [5, 2.8, -3.9]),
    wall('partition', [-0.1, 0, -3], [0.1, 2.8, 3]),
  ];
  const hidden = walls.filter(({ primitive, bounds }) =>
    primitiveHiddenForShotPolicy(primitive, SHOT, { cutaway, bounds }));

  assert.equal(cutaway.side, 'e');
  assert.deepEqual(hidden.map(({ primitive }) => primitive.id), ['east']);
  assert.equal(primitiveHiddenForShotPolicy({ role: 'roof', floor: 0 }, SHOT), true);
  assert.equal(primitiveHiddenForShotPolicy({ role: 'ceiling', floor: 0 }, SHOT), true);
  assert.equal(
    primitiveHiddenForShotPolicy(
      { role: 'wall', floor: 1 },
      SHOT,
      { cutaway, bounds: walls[0].bounds },
    ),
    false,
  );
});
