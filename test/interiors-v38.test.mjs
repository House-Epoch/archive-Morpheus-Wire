import test from 'node:test';
import assert from 'node:assert/strict';
import { planBuilding } from '../src/pcg/building.mjs';
import {
  INTERIOR_CLEAR_HEIGHT_M,
  INTERIOR_GRID_STEP_M,
  INTERIOR_ROOM_ENVELOPE_M,
  INTERIOR_SOLVER_ID,
  INTERIOR_WALL_THICKNESS_M,
  buildFloorplanGraph,
  planBedSet,
  planDiningSet,
  planFloorAssignments,
  planRoomInterior,
  planSofaTv,
  roomInteriorMetrics,
  validateRoomInteriorPlan,
  validateKitchenWorkTriangle,
} from '../src/pcg/interiors.mjs';

test('room metrics publish wall-center, clear, solver, area, and volume contracts', () => {
  const metrics = roomInteriorMetrics();
  assert.equal(INTERIOR_ROOM_ENVELOPE_M, 4.5);
  assert.equal(INTERIOR_WALL_THICKNESS_M, 0.15);
  assert.equal(INTERIOR_CLEAR_HEIGHT_M, 2.8);
  assert.equal(INTERIOR_SOLVER_ID, 'spatiallang.interior.anchor-first.0.2.0');
  assert.deepEqual(metrics.wallCenterEnvelopeM, [4.5, 4.5]);
  assert.deepEqual(metrics.clearEnvelopeM, [4.35, 4.35]);
  assert.equal(metrics.usableAreaM2, 18.9225);
  assert.equal(metrics.clearVolumeM3, 52.983);
  assert.deepEqual(metrics.solverCells, [17, 17]);
  assert.deepEqual(metrics.solverEnvelopeM, [4.25, 4.25]);
  assert.equal(metrics.solverAreaM2, 18.0625);
});

test('v3.8 room fill is anchor-first, deterministic, and integer-grid safe', () => {
  const input = {
    roomId: 'bld1.kit',
    roomType: 'kit',
    center: [5.25, 0, -2.5],
    size: [4.1, 0.12, 4.1],
    entry: { side: 'w' },
    seed: 4471,
  };
  const first = planRoomInterior(input);
  const second = planRoomInterior(input);
  assert.deepEqual(first, second);
  assert.equal(first.gridStepM, 0.25);
  assert.equal(INTERIOR_GRID_STEP_M, 0.25);
  assert.equal(first.items[0].child, 'cn1', 'kitchen counter is the anchor');
  assert.equal(first.items[0].placement.anchorFirst, true);
  assert.ok(first.items.every((item) => item.grid.every(Number.isInteger)));
  assert.ok(first.items.every((item) => item.position[0] % 0.25 === 0 && item.position[2] % 0.25 === 0));
  assert.deepEqual(
    Object.keys(first.items[0].placement.scoreComponents).sort(),
    ['cornerBias', 'doorDistance', 'frontClearance', 'satellite', 'wallSnap'].sort(),
  );
  assert.deepEqual(validateRoomInteriorPlan(first), first.assertions);
  assert.equal(first.assertions.zeroOverlap, true);
  assert.equal(first.assertions.zeroClearanceViolations, true);
  assert.equal(first.assertions.passed, true);
});

test('autofill recipes provide dense functional room sets without weakening occupancy gates', () => {
  const expected = {
    kit: ['cn', 'ks', 'sv', 'fr', 'sc', 'ch'],
    liv: ['sf', 'tv', 'ct', 'et', 'fl'],
    bth: ['tl', 'sk', 'mr', 'cb'],
    off: ['dk', 'mn', 'ch', 'sh', 'fl'],
    rm: ['bd', 'wr', 'et', 'et', 'fl'],
  };
  for (const [roomType, codes] of Object.entries(expected)) {
    for (const side of ['n', 's', 'e', 'w']) {
      const input = {
        roomId: 'density.' + roomType + '.' + side,
        roomType,
        center: [0, 0, 0],
        size: [4.1, 0.12, 4.1],
        entry: { side },
        seed: 73,
        halfBath: roomType === 'bth',
      };
      const first = planRoomInterior(input);
      const second = planRoomInterior(input);
      assert.deepEqual(first, second, roomType + '/' + side + ' must be deterministic');
      assert.deepEqual(first.items.map((item) => item.code), codes, roomType + '/' + side + ' inventory');
      for (const item of first.items) {
        assert.equal(item.position[1], item.placement.elevationM, roomType + '/' + item.child + ' elevation');
        assert.equal(Number.isInteger(item.position[1] / INTERIOR_GRID_STEP_M), true, roomType + '/' + item.child + ' Y grid');
      }
      assert.equal(first.assertions.integerGrid, true, roomType + '/' + side + ' grid');
      assert.equal(first.assertions.zeroOverlap, true, roomType + '/' + side + ' overlap');
      assert.equal(first.assertions.zeroClearanceViolations, true, roomType + '/' + side + ' clearance');
      assert.equal(first.assertions.passed, true, roomType + '/' + side + ' assertions');
    }
  }
});

test('v3.8 half-bath keeps the toilet wall-mounted and maximizes privacy from its portal', () => {
  const plan = planRoomInterior({
    roomId: 'bld1.bth',
    roomType: 'bth',
    center: [0, 0, 0],
    size: [2, 0.12, 4.5],
    entry: { side: 'n', localGrid: [0, -8] },
    seed: 91,
    halfBath: true,
  });
  const toilet = plan.items.find((item) => item.child === 'tl1');
  assert.ok(toilet);
  assert.equal(toilet.placement.mount, 'wall');
  assert.equal(toilet.placement.wallDistanceCells, 0);
  assert.equal(plan.metadata.privacy.strategy, 'maximize-door-distance');
  assert.equal(plan.metadata.privacy.requiresMaxDoorDistance, true);
  assert.equal(plan.metadata.privacy.maximizedDoorDistance, true);
  assert.equal(
    plan.metadata.privacy.doorDistanceCells,
    plan.metadata.privacy.maximumLegalDoorDistanceCells,
  );
  assert.equal(plan.assertions.halfBathPrivacy, true);
  assert.equal(plan.assertions.passed, true);
  assert.equal(plan.items.length, 4);
});

test('v3.8 kitchen solve publishes a bounded sink-stove-fridge work triangle', () => {
  const plan = planRoomInterior({
    roomId: 'bld1.kit',
    roomType: 'kit',
    center: [0, 0, 0],
    size: [4.1, 0.12, 4.1],
    entry: { side: 'w' },
    seed: 4471,
  });
  const workflow = validateKitchenWorkTriangle(plan.items);
  assert.deepEqual(plan.metadata.workflow, workflow);
  assert.equal(workflow.passed, true);
  assert.deepEqual(plan.items.filter((item) => ['ks1', 'sv1', 'fr1'].includes(item.child)).map((item) => item.code), ['ks', 'sv', 'fr']);
  assert.equal(plan.assertions.kitchenWorkTriangle, true);
});

test('expanded 4.5m kitchens retain the work-triangle band across seeds and entry sides', () => {
  for (const side of ['n', 's', 'e', 'w']) {
    for (let seed = 1; seed <= 25; seed += 1) {
      const plan = planRoomInterior({
        roomId: 'kitchen-sweep.' + side + '.' + seed,
        roomType: 'kit',
        size: [4.5, 0.12, 4.5],
        entry: { side },
        seed,
      });
      assert.equal(plan.assertions.kitchenWorkTriangle, true, side + '/' + seed);
      assert.equal(plan.assertions.passed, true, side + '/' + seed);
    }
  }
});

test('v3.8 arrangement planners publish dining, bed, and sofa-TV sets without overlap', () => {
  const dining = planDiningSet({ arrangementId: 'arr.din' });
  const bed = planBedSet({ arrangementId: 'arr.bed' });
  const living = planSofaTv({ arrangementId: 'arr.liv' });
  assert.equal(dining.type, 'dining-set');
  assert.deepEqual(dining.items.map((item) => item.code), ['tb', 'ch', 'ch', 'ch', 'ch']);
  assert.equal(bed.type, 'bed-set');
  assert.deepEqual(bed.items.map((item) => item.code), ['bd', 'et', 'et']);
  assert.equal(living.type, 'sofa-tv');
  assert.deepEqual(living.items.map((item) => item.code), ['sf', 'tv']);
  for (const plan of [dining, bed, living]) {
    assert.equal(plan.gridStepM, 0.25);
    assert.equal(plan.assertions.integerGrid, true);
    assert.equal(plan.assertions.zeroOverlap, true);
    assert.equal(plan.assertions.passed, true);
  }
});

test('v3.8 floor graph prefers kit-liv adjacency and clusters plumbing without a bath-to-kit opening', () => {
  const modules = [
    { kind: 'kit', short: 'kit', index: 1 },
    { kind: 'liv', short: 'liv', index: 1 },
    { kind: 'bth', short: 'bth', index: 1 },
    { kind: 'rm', short: 'rm', index: 1 },
  ];
  // Compact 2x2 floors do not insert a hall, so every Manhattan edge is a real wall.
  const assignment = planFloorAssignments(modules, { columns: 2, rows: 2, seed: 73, floor: 0, useHall: false });
  const rooms = assignment.assignments.map((item) => ({
    id: 'bld1.' + item.module.short,
    kind: item.module.kind,
    col: item.col,
    row: item.row,
  }));
  const graph = buildFloorplanGraph(rooms, { floor: 0, hallId: null });
  assert.ok(graph.adjacency.some((edge) => edge.preferred && edge.kinds.includes('kit') && edge.kinds.includes('liv')));
  assert.ok(graph.wetWalls.some((edge) => edge.kinds.includes('kit') && edge.kinds.includes('bth')));
  assert.ok(graph.openings.some((edge) => edge.reason === 'kit-liv-preference'));
  assert.ok(graph.openings.some((edge) => edge.reason === 'bath-to-bedroom' || edge.reason === 'bath-to-exterior'));
  assert.ok(!graph.openings.some((edge) => {
    const endpoints = new Set([edge.from, edge.to]);
    return endpoints.has('bld1.kit') && endpoints.has('bld1.bth');
  }));
  assert.deepEqual(graph.assertions, {
    passed: true,
    kitLivPreferred: true,
    bathNeverOpensToKitchen: true,
    wetWallClustered: true,
    violations: [],
  });

  // Hall-aware graph must never invent shared walls across the corridor.
  const hallAssignment = planFloorAssignments(modules, { columns: 2, rows: 2, seed: 73, floor: 0, useHall: true });
  const hallRooms = hallAssignment.assignments.map((item) => ({
    id: 'bld1.' + item.module.short,
    kind: item.module.kind,
    col: item.col,
    row: item.row,
  }));
  const hallGraph = buildFloorplanGraph(hallRooms, { floor: 0, hallId: 'bld1.hw0' });
  assert.ok(hallGraph.adjacency.every((edge) => {
    const left = hallRooms.find((room) => room.id === edge.a);
    const right = hallRooms.find((room) => room.id === edge.b);
    return left.col === right.col;
  }), 'hall graph must not claim shared walls across the corridor');
});

test('floor assignment excludes a declared stair core cell deterministically', () => {
  const modules = Array.from({ length: 5 }, (_, index) => ({
    kind: 'rm',
    short: 'rm' + (index + 1),
    index: index + 1,
  }));
  const options = {
    columns: 2,
    rows: 3,
    seed: 91,
    floor: 0,
    reservedCells: [{ col: 1, row: 2 }],
  };
  const first = planFloorAssignments(modules, options);
  const second = planFloorAssignments(modules, options);
  assert.deepEqual(first, second);
  assert.deepEqual(first.reservedCells, [{ col: 1, row: 2 }]);
  assert.equal(first.metadata.reservedCellCount, 1);
  assert.ok(first.assignments.every(({ col, row }) => col !== 1 || row !== 2));
});

test('building integration preserves legacy furniture IDs and exposes Gate 1/2 evidence', () => {
  const plan = planBuilding({
    ruleId: 'bld1',
    args: { rm: 1, kit: 1, liv: 1, bth: 1 },
    autofill: true,
    basePosition: [0, 0, 0],
    seed: 7731,
  });
  const ids = new Set(plan.entities.map((entity) => entity.id));
  for (const id of [
    'bld1.kit.cn1',
    'bld1.kit.ch1',
    'bld1.liv.sf1',
    'bld1.liv.ct1',
    'bld1.bth.tl1',
    'bld1.bth.sk1',
    'bld1.rm.bd1',
    'bld1.rm.et1',
  ]) assert.ok(ids.has(id), 'missing legacy id ' + id);

  assert.equal(plan.interiors.gridStepM, 0.25);
  assert.deepEqual(plan.interiors.metrics.defaultRoom.wallCenterEnvelopeM, [4.5, 4.5]);
  assert.equal(plan.interiors.metrics.defaultRoom.usableAreaM2, 18.9225);
  assert.equal(plan.interiors.rooms.length, 4);
  assert.equal(plan.gateAssertions.gate1.passed, true);
  assert.equal(plan.gateAssertions.gate1.integerGrid, true);
  assert.equal(plan.gateAssertions.gate1.zeroOverlap, true);
  assert.equal(plan.gateAssertions.gate1.zeroClearanceViolations, true);
  assert.equal(plan.gateAssertions.gate2.passed, true);
  assert.equal(plan.gateAssertions.gate2.kitLivPreferred, true);
  assert.equal(plan.gateAssertions.gate2.bathNeverOpensToKitchen, true);
  assert.equal(plan.gateAssertions.gate2.wetWallClustered, true);
});

test('building interior and floorplan evidence is seed-stable', () => {
  const input = {
    ruleId: 'bld1',
    args: { rm: 5, kit: 1, liv: 1, bath: 'auto' },
    autofill: true,
    basePosition: [4, 0, -8],
    seed: 99,
  };
  const first = planBuilding(input);
  const second = planBuilding(input);
  assert.deepEqual(first.interiors, second.interiors);
  assert.deepEqual(first.gateAssertions, second.gateAssertions);
  assert.deepEqual(first.entities, second.entities);
});
