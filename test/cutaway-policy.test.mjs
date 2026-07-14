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

test('target-room cutaway keeps coplanar walls owned only by a neighboring room', () => {
  const shot = {
    ...SHOT,
    target: 'ops.rm',
    visibility: {
      ...SHOT.visibility,
      targetId: 'ops.rm',
      targetRoomId: 'ops.rm',
      roomEnvelopeM: [5, 4],
      cutawayCenterM: [0, 0],
    },
  };
  const cutaway = buildEnvelopeWallCutaway(shot, { 'ops.rm': [0, 0, 0] });
  const targetEast = {
    primitive: {
      id: 'ops.rm.wle',
      entityId: 'ops.rm.wle',
      role: 'wall',
      floor: 0,
      roomId: 'ops.rm',
      roomIds: ['ops.rm'],
      wallOwners: [{ roomId: 'ops.rm', side: 'e' }],
    },
    bounds: { min: [2.4, 0, -2], max: [2.6, 2.8, 2] },
  };
  const neighborAligned = {
    primitive: {
      id: 'hall.rm.wlw',
      entityId: 'hall.rm.wlw',
      role: 'wall',
      floor: 0,
      roomId: 'hall.rm',
      roomIds: ['hall.rm'],
      wallOwners: [{ roomId: 'hall.rm', side: 'w' }],
    },
    // Coplanar with the target-room east wall, but owned by the neighbor.
    bounds: { min: [2.4, 0, 2], max: [2.6, 2.8, 6] },
  };
  const sharedPartition = {
    primitive: {
      id: 'ops.rm.wln',
      entityId: 'ops.rm.wln',
      role: 'wall',
      floor: 0,
      roomIds: ['ops.rm', 'hall.rm'],
      wallOwners: [
        { roomId: 'ops.rm', side: 'n' },
        { roomId: 'hall.rm', side: 's' },
      ],
    },
    bounds: { min: [-2.5, 0, 1.9], max: [2.5, 2.8, 2.1] },
  };

  assert.equal(cutaway.side, 'e');
  assert.equal(cutaway.roomId, 'ops.rm');
  assert.equal(
    primitiveHiddenForShotPolicy(targetEast.primitive, shot, { cutaway, bounds: targetEast.bounds }),
    true,
    'target-room east wall remains cutaway-eligible',
  );
  assert.equal(
    primitiveHiddenForShotPolicy(neighborAligned.primitive, shot, { cutaway, bounds: neighborAligned.bounds }),
    false,
    'neighbor-owned coplanar wall must stay visible',
  );
  assert.equal(
    primitiveHiddenForShotPolicy(sharedPartition.primitive, shot, { cutaway, bounds: sharedPartition.bounds }),
    false,
    'shared north wall is not on the camera-facing plane',
  );
});
