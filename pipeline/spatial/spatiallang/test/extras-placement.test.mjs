import test from 'node:test';
import assert from 'node:assert/strict';
import { compileSpatialLang } from '../src/mtl/compiler.mjs';
import { loadRegistry } from '../src/registry.mjs';

const HEADER = 'W seed=8842 u=m tod=day';
const registry = await loadRegistry();

function extraPositions(result) {
  return Object.entries(result.scene.anchorPositions)
    .filter(([id]) => /^Xt[1-9][0-9]*$/u.test(id))
    .sort(([left], [right]) => Number(left.slice(2)) - Number(right.slice(2)))
    .map(([, position]) => position);
}

function localOffsets(result, parentId) {
  const parent = result.scene.anchorPositions[parentId];
  return extraPositions(result).map((position) => [
    position[0] - parent[0],
    position[1] - parent[1],
    position[2] - parent[2],
  ]);
}

function assertOffsetsNear(actual, expected, epsilon = 1e-12) {
  assert.equal(actual.length, expected.length);
  actual.forEach((offset, index) => {
    offset.forEach((value, axis) => {
      assert.ok(
        Math.abs(value - expected[index][axis]) <= epsilon,
        `offset ${index} axis ${axis}: ${value} != ${expected[index][axis]}`,
      );
    });
  });
}

test('building-root extras deterministically span the shell footprint', () => {
  const source = [HEADER, 'R hs(rm=6) lodge *', 'X 6 @lodge'].join('\n');
  const first = compileSpatialLang(source, registry);
  const second = compileSpatialLang(source, registry);
  const offsets = localOffsets(first, 'lodge');
  const shell = first.scene.primitives.find((primitive) => primitive.entityId === 'lodge');

  assert.deepEqual(extraPositions(first), extraPositions(second));
  assert.equal(offsets.length, 6);
  assert.ok(Math.max(...offsets.map(([x]) => x)) - Math.min(...offsets.map(([x]) => x)) > shell.size[0] * 0.6);
  assert.ok(Math.max(...offsets.map(([, , z]) => z)) - Math.min(...offsets.map(([, , z]) => z)) > shell.size[2] * 0.6);
  for (const [x, , z] of offsets) {
    assert.ok(Math.abs(x) < shell.size[0] / 2, 'extra remains inside shell width');
    assert.ok(Math.abs(z) < shell.size[2] / 2, 'extra remains inside shell depth');
  }
});

test('D add X uses the same building-footprint spread as an X statement', () => {
  const direct = compileSpatialLang([HEADER, 'R hs(rm=6) lodge *', 'X 6 @lodge'].join('\n'), registry);
  const delta = compileSpatialLang([HEADER, 'R hs(rm=6) lodge *', 'D add X 6 @lodge'].join('\n'), registry);
  assert.deepEqual(extraPositions(delta), extraPositions(direct));
});

test('point- and room-attached extras retain the compact anchor spiral', () => {
  const point = compileSpatialLang([HEADER, 'P ch seat @3,0,-2', 'X 3 @seat'].join('\n'), registry);
  const room = compileSpatialLang([HEADER, 'R hs(rm=1) lodge *', 'X 3 @lodge.rm'].join('\n'), registry);
  const expected = [
    [1.15, 0, 0],
    [-1.199216628027722, 0, 1.0985806657054458],
    [0.1741396666630504, 0, -1.984231684177652],
  ];

  assertOffsetsNear(localOffsets(point, 'seat'), expected);
  assertOffsetsNear(localOffsets(room, 'lodge.rm'), expected);
});
