import assert from 'node:assert/strict';
import test from 'node:test';

import {
  FENCE_MAX_POST_SPACING_M,
  fencePartBounds,
  planFenceAssembly,
} from '../src/pcg/fence.mjs';

test('open fence preserves authored order and never exceeds two-meter post spacing', () => {
  const plan = planFenceAssembly({
    assemblyId: 'yard.fence',
    controls: [[0, 0, 0], [5, 0, 0], [5, 0, 3]],
  });
  assert.equal(plan.closed, false);
  assert.equal(plan.totalLengthM, 8);
  assert.equal(plan.posts.length, 6); // 5 m -> 3 spans, 3 m -> 2 spans, plus initial post
  assert.equal(plan.rails.length, 10);
  assert.ok(plan.maximumActualSpacingM <= FENCE_MAX_POST_SPACING_M);
  assert.deepEqual(plan.posts[0].position, [0, 0.6, 0]);
  assert.deepEqual(plan.posts.at(-1).position, [5, 0.6, 3]);
  assert.equal(plan.spans[0].yaw, 90);
  assert.equal(plan.spans.at(-1).yaw, 0);
  assert.equal(plan.assertions.passed, true);
});

test('closed fence deduplicates the terminal join and closes with one shared post', () => {
  const controls = [[-2, 0, -2], [2, 0, -2], [2, 0, 2], [-2, 0, 2], [-2, 0, -2]];
  const plan = planFenceAssembly({ assemblyId: 'court.fence', controls });
  assert.equal(plan.closed, true);
  assert.equal(plan.totalLengthM, 16);
  assert.equal(plan.posts.length, 8);
  assert.equal(plan.spans.length, 8);
  assert.equal(plan.spans.at(-1).toPostId, plan.posts[0].id);
  assert.equal(new Set(plan.posts.map(({ id }) => id)).size, plan.posts.length);
  assert.equal(plan.assertions.dedupedJoins, true);
  assert.equal(plan.assertions.continuousRails, true);
});

test('sloped rails align to the full three-dimensional tangent', () => {
  const plan = planFenceAssembly({
    assemblyId: 'slope.fence',
    controls: [[0, 0, 0], [0, 1, 2]],
    maxPostSpacingM: 2,
  });
  assert.equal(plan.spans.length, 2);
  assert.equal(plan.spans[0].yaw, 0);
  assert.ok(plan.spans[0].pitch < 0);
  assert.ok(Math.abs(plan.spans[0].lengthM - Math.sqrt(5) / 2) < 1e-9);
  assert.deepEqual(plan.rails[0].rotation.slice(0, 2), [plan.spans[0].yaw, plan.spans[0].pitch]);
  const rail = plan.rails[0];
  const yaw = rail.rotation[0] * Math.PI / 180;
  const pitch = rail.rotation[1] * Math.PI / 180;
  const tangent = [Math.sin(yaw) * Math.cos(pitch), -Math.sin(pitch), Math.cos(yaw) * Math.cos(pitch)];
  const half = rail.size[2] / 2;
  const endpoints = [-1, 1].map((direction) =>
    rail.position.map((value, axis) => value + tangent[axis] * half * direction),
  );
  const level = plan.heightM * 0.35;
  [plan.spans[0].from, plan.spans[0].to].forEach((point, index) => {
    const expected = [point[0], point[1] + level, point[2]];
    expected.forEach((value, axis) => assert.ok(Math.abs(endpoints[index][axis] - value) < 1e-9));
  });
});

test('all fence parts share one semantic root and publish accurate finite bounds', () => {
  const plan = planFenceAssembly({
    assemblyId: 'service.fence',
    controls: [[0, 0, 0], [4, 0, 0]],
    heightM: 1.8,
  });
  assert.ok(plan.parts.every((part) => part.entityId === 'service.fence'));
  assert.deepEqual(plan.bounds.min, [-0.05, 0, -0.05]);
  assert.deepEqual(plan.bounds.max, [4.05, 1.8, 0.05]);
  for (const part of plan.parts) {
    const bounds = fencePartBounds(part);
    assert.ok(bounds.min.every(Number.isFinite));
    assert.ok(bounds.max.every(Number.isFinite));
  }
});

test('fence assembly is byte-deterministic and validates malformed paths', () => {
  const options = { assemblyId: 'det.fence', controls: [[0, 0, 0], [2, 0, 1], [4, 0, 0]] };
  assert.equal(JSON.stringify(planFenceAssembly(options)), JSON.stringify(planFenceAssembly(options)));
  assert.throws(() => planFenceAssembly({ assemblyId: 'bad', controls: [[0, 0, 0]] }), /at least 2/u);
  assert.throws(
    () => planFenceAssembly({ assemblyId: 'bad', controls: [[0, 0, 0], [1, Number.NaN, 0]] }),
    /finite meter coordinates/u,
  );
});

test('fence assemblyId accepts SpatialLang entity IDs with underscores', () => {
  const plan = planFenceAssembly({
    assemblyId: 'west_retreat.wall',
    controls: [[0, 0, 0], [2, 0, 0]],
  });
  assert.equal(plan.assemblyId, 'west_retreat.wall');
  assert.ok(plan.parts.every((part) => part.entityId === 'west_retreat.wall'));
  assert.throws(
    () => planFenceAssembly({ assemblyId: '9bad', controls: [[0, 0, 0], [1, 0, 0]] }),
    /stable lowercase identifier/u,
  );
  assert.throws(
    () => planFenceAssembly({ assemblyId: 'bad..segment', controls: [[0, 0, 0], [1, 0, 0]] }),
    /stable lowercase identifier/u,
  );
});

test('fence assembly rejects unbounded subdivision budgets', () => {
  assert.throws(
    () => planFenceAssembly({
      assemblyId: 'huge.fence',
      controls: [[0, 0, 0], [1e9, 0, 0]],
    }),
    /maximum post budget|too many posts/u,
  );
});
