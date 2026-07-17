import test from 'node:test';
import assert from 'node:assert/strict';
import { compileSpatialLang } from '../src/mtl/compiler.mjs';
import { loadRegistry } from '../src/registry.mjs';
import {
  CITY_CONTEXT_EXTENT_M,
  CITY_MAX_DISTRICT_FILL,
  planCity,
  planCityFromStatement,
} from '../src/pcg/city.mjs';

const HEADER = 'W seed=42 u=m tod=day';
const registry = await loadRegistry();

test('city plan places all modules and builds a spanning road graph', () => {
  const plan = planCity({
    ruleId: 'city1',
    args: { hs: 6, sy: 1, pz: 1, dn: 6 },
    seed: 42,
    basePosition: [0, 0, 0],
  });
  assert.equal(plan.modules.filter((id) => id.startsWith('city.hs')).length, 6);
  assert.equal(plan.modules.filter((id) => id.startsWith('city.sy')).length, 1);
  assert.equal(plan.modules.filter((id) => id.startsWith('city.pz')).length, 1);
  assert.equal(plan.mstRoadCount, plan.modules.length - 1);
  assert.ok(plan.roads.length >= plan.mstRoadCount);
  assert.ok(plan.arterialCount >= 2, 'centroid arterials on large settlements');
  assert.equal(plan.reachable, true);
  // Every module appears in at least one MST road connection (arterials may add extras)
  const connected = new Set();
  for (const r of plan.roads) {
    for (const id of r.connects) {
      if (plan.modules.includes(id)) connected.add(id);
    }
  }
  assert.equal(connected.size, plan.modules.length);
});

test('higher density produces tighter average spacing', () => {
  const loose = planCity({ ruleId: 'c1', args: { hs: 8, dn: 2 }, seed: 7 });
  const tight = planCity({ ruleId: 'c1', args: { hs: 8, dn: 12 }, seed: 7 });
  assert.ok(tight.spacing < loose.spacing);
});

test('compiled city emits module + road entities with stable ids', () => {
  const result = compileSpatialLang([HEADER, 'R city(hs=5,sy=1,pz=1,dn=5)'].join('\n'), registry);
  const ids = Object.keys(result.scene.anchorPositions);
  assert.ok(ids.includes('city.hs1'));
  assert.ok(ids.includes('city.sy1'));
  assert.ok(ids.includes('city.pz1'));
  assert.ok(ids.some((id) => id.startsWith('city.rd')), 'roads present');
  const cityRule = result.resolutionManifest.rules.find((r) => r.code === 'city');
  assert.ok(cityRule);
  assert.equal(cityRule.reachable, true);
  assert.ok(cityRule.roads.length >= cityRule.modules.length - 1);
});

test('city plans are deterministic for the same seed', () => {
  const source = [HEADER, 'R city(hs=4,sy=1,pz=1,dn=6,seed=99)'].join('\n');
  const a = compileSpatialLang(source, registry);
  const b = compileSpatialLang(source, registry);
  assert.equal(a.worldHash, b.worldHash);
  assert.deepEqual(Object.keys(a.scene.anchorPositions).sort(), Object.keys(b.scene.anchorPositions).sort());
});

test('modules do not grossly overlap (min gap)', () => {
  const plan = planCity({ ruleId: 'city1', args: { hs: 10, sy: 2, pz: 2, dn: 8 }, seed: 3 });
  const mods = plan.entities.filter((e) => e.role === 'module');
  for (let i = 0; i < mods.length; i += 1) {
    for (let j = i + 1; j < mods.length; j += 1) {
      const a = mods[i];
      const b = mods[j];
      const minDist = (a.size[0] + b.size[0]) * 0.5 + 1.5;
      const d = Math.hypot(a.position[0] - b.position[0], a.position[2] - b.position[2]);
      assert.ok(d + 1e-6 >= minDist * 0.85, `${a.id} overlaps ${b.id}: ${d} < ${minDist}`);
    }
  }
});

test('settlement houses retain credible occupied-building envelopes', () => {
  for (const density of [2, 8, 18]) {
    const plan = planCity({ ruleId: 'scale' + density, args: { hs: 12, dn: density }, seed: 73 });
    const houses = plan.entities.filter((entity) => entity.role === 'module' && entity.code === 'hs');
    assert.ok(houses.length > 0);
    for (const house of houses) {
      assert.ok(house.size[0] >= 9, `${house.id} frontage ${house.size[0]}m`);
      assert.ok(house.size[1] >= 4.25, `${house.id} height ${house.size[1]}m`);
      assert.ok(house.size[2] >= 8, `${house.id} depth ${house.size[2]}m`);
    }
  }
});

function distanceToSegmentXZ(position, pathPoints) {
  const [start, end] = pathPoints;
  const dx = end[0] - start[0];
  const dz = end[2] - start[2];
  const denominator = dx * dx + dz * dz;
  const t = denominator <= 1e-9
    ? 0
    : Math.max(0, Math.min(1, ((position[0] - start[0]) * dx + (position[2] - start[2]) * dz) / denominator));
  return Math.hypot(position[0] - (start[0] + dx * t), position[2] - (start[2] + dz * t));
}

function footprintSupportForRoad(entity, road) {
  const yaw = (entity.rotation?.[0] ?? 0) * Math.PI / 180;
  const localX = [Math.cos(yaw), -Math.sin(yaw)];
  const localZ = [Math.sin(yaw), Math.cos(yaw)];
  const [start, end] = road.pathPoints;
  const dx = end[0] - start[0];
  const dz = end[2] - start[2];
  const length = Math.hypot(dx, dz) || 1;
  const normal = [-dz / length, dx / length];
  return (
    Math.abs(localX[0] * normal[0] + localX[1] * normal[1]) * entity.size[0] / 2 +
    Math.abs(localZ[0] * normal[0] + localZ[1] * normal[1]) * entity.size[2] / 2
  );
}

function roadSpan(plan) {
  const points = plan.roads.flatMap((road) => road.pathPoints);
  const xs = points.map((point) => point[0]);
  const zs = points.map((point) => point[2]);
  return {
    widthM: Math.max(...xs) - Math.min(...xs),
    depthM: Math.max(...zs) - Math.min(...zs),
  };
}

function urbanLineCounts(plan) {
  const horizontal = new Set();
  const vertical = new Set();
  for (const road of plan.roads) {
    const [start, end] = road.pathPoints;
    if (start[2] === end[2]) horizontal.add(start[2]);
    if (start[0] === end[0]) vertical.add(start[0]);
  }
  return { horizontal: horizontal.size, vertical: vertical.size };
}

function footprintAxes(entity) {
  const yaw = (entity.rotation?.[0] ?? 0) * Math.PI / 180;
  return [
    [Math.cos(yaw), -Math.sin(yaw)],
    [Math.sin(yaw), Math.cos(yaw)],
  ];
}

function projectedFootprintHalfExtent(entity, axes, axis) {
  return (
    Math.abs(axes[0][0] * axis[0] + axes[0][1] * axis[1]) * entity.size[0] / 2 +
    Math.abs(axes[1][0] * axis[0] + axes[1][1] * axis[1]) * entity.size[2] / 2
  );
}

function footprintsOverlap(left, right, gapM = 0) {
  const leftAxes = footprintAxes(left);
  const rightAxes = footprintAxes(right);
  const delta = [right.position[0] - left.position[0], right.position[2] - left.position[2]];
  for (const axis of [...leftAxes, ...rightAxes]) {
    const centerDistance = Math.abs(delta[0] * axis[0] + delta[1] * axis[1]);
    const required =
      projectedFootprintHalfExtent(left, leftAxes, axis) +
      projectedFootprintHalfExtent(right, rightAxes, axis) +
      gapM;
    if (centerDistance + 1e-6 >= required) return false;
  }
  return true;
}

test('settlement context covers a square mile with a connected seeded road-first network', () => {
  const first = planCity({ ruleId: 'mile1', args: { pop: 5_000 }, seed: 8441 });
  const again = planCity({ ruleId: 'mile1', args: { pop: 5_000 }, seed: 8441 });
  const otherSeed = planCity({ ruleId: 'mile1', args: { pop: 5_000 }, seed: 8442 });

  assert.deepEqual(first, again, 'all independently seeded layers remain byte-deterministic');
  assert.equal(first.context.bounds.widthM, CITY_CONTEXT_EXTENT_M);
  assert.equal(first.context.bounds.depthM, CITY_CONTEXT_EXTENT_M);
  assert.equal(first.context.bounds.areaMi2, 1);
  assert.equal(first.network.connected, true);
  assert.equal(first.reachable, true);
  assert.ok(first.roads.length > 0);
  assert.notDeepEqual(first.roads.map((road) => road.pathPoints), otherSeed.roads.map((road) => road.pathPoints));

  const streamValues = Object.values(first.seedStreams);
  assert.equal(new Set(streamValues).size, streamValues.length, 'road/building/nature layers have independent child streams');
});

test('suburban seeds select connected branching and loop topologies that span the mile context', () => {
  const args = { hs: 0, sy: 0, pz: 0, dn: 6 };
  const branching = planCity({ ruleId: 'topology-suburban', args, seed: 1 });
  const loop = planCity({ ruleId: 'topology-suburban', args, seed: 2 });
  const branchingAgain = planCity({ ruleId: 'topology-suburban', args, seed: 1 });

  assert.deepEqual(branching, branchingAgain, 'the topology choice and geometry are deterministic');
  assert.equal(branching.streetPattern, 'suburban-organic');
  assert.equal(loop.streetPattern, 'suburban-organic');
  assert.ok(branching.roads.some((road) => road.kind === 'neighborhood-branch'));
  assert.ok(branching.roads.some((road) => road.kind === 'cul-de-sac'));
  assert.ok(loop.roads.some((road) => road.kind === 'neighborhood-loop'));
  assert.equal(branching.network.roadCount - branching.network.nodeCount + 1, 0, 'branching variant is a tree');
  assert.ok(loop.network.roadCount - loop.network.nodeCount + 1 > 0, 'loop variant contains cycles');
  for (const plan of [branching, loop]) {
    const span = roadSpan(plan);
    assert.equal(plan.network.connected, true);
    assert.ok(span.widthM >= CITY_CONTEXT_EXTENT_M - 0.5);
    assert.ok(span.depthM >= CITY_CONTEXT_EXTENT_M - 0.5);
  }
});

test('urban seeds vary junction and street-line counts while preserving connectivity and context reach', () => {
  const args = { hs: 0, sy: 0, pz: 0, dn: 18 };
  const first = planCity({ ruleId: 'topology-urban', args, seed: 1 });
  const second = planCity({ ruleId: 'topology-urban', args, seed: 4 });
  const firstAgain = planCity({ ruleId: 'topology-urban', args, seed: 1 });

  assert.deepEqual(first, firstAgain, 'urban topology dimensions and geometry are deterministic');
  assert.notEqual(first.network.nodeCount, second.network.nodeCount);
  assert.notEqual(first.network.roadCount, second.network.roadCount);
  assert.notDeepEqual(urbanLineCounts(first), urbanLineCounts(second));
  for (const plan of [first, second]) {
    const span = roadSpan(plan);
    assert.equal(plan.streetPattern, 'urban-warped-grid');
    assert.equal(plan.network.connected, true);
    assert.ok(span.widthM >= CITY_CONTEXT_EXTENT_M - 0.5);
    assert.ok(span.depthM >= CITY_CONTEXT_EXTENT_M - 0.5);
  }
});

test('buildings occupy frontage parcels, face their roads, and never sit in a road corridor', () => {
  const plan = planCity({ ruleId: 'frontage1', args: { hs: 20, sy: 4, pz: 2, dn: 11 }, seed: 991 });
  const modules = plan.entities.filter((entity) => entity.role === 'module' && !entity.disclosed);
  const roadsById = new Map(plan.roads.map((road) => [road.id, road]));
  const lotsByBuilding = new Map(plan.lots.map((lot) => [lot.buildingId, lot]));

  assert.equal(modules.length, 26);
  for (const module of modules) {
    const lot = lotsByBuilding.get(module.id);
    const frontageRoad = roadsById.get(module.frontageRoadId);
    assert.ok(lot, module.id + ' must expose a parcel record');
    assert.ok(frontageRoad, module.id + ' must expose its frontage road');
    assert.ok(frontageRoad.connects.includes(module.id), module.id + ' must join the semantic road graph');
    assert.ok(lot.frontageDistanceM >= frontageRoad.width / 2 + module.size[2] / 2 + lot.setbackM - 1e-6);

    const yaw = module.rotation[0] * Math.PI / 180;
    const forward = [Math.sin(yaw), Math.cos(yaw)];
    const toFrontage = [lot.frontagePoint[0] - module.position[0], lot.frontagePoint[2] - module.position[2]];
    const magnitude = Math.hypot(...toFrontage);
    assert.ok((forward[0] * toFrontage[0] + forward[1] * toFrontage[1]) / magnitude > 0.999, module.id + ' must face its frontage');

    for (const road of plan.roads) {
      const clearance = road.width / 2 + Math.min(module.size[0], module.size[2]) / 2;
      assert.ok(distanceToSegmentXZ(module.position, road.pathPoints) + 1e-6 >= clearance, `${road.id} crosses ${module.id}`);
    }
  }
});

test('density changes street form, road capacity, building massing, and infrastructure', () => {
  const low = planCity({ ruleId: 'density1', args: { hs: 12, sy: 0, pz: 1, dn: 2 }, seed: 73 });
  const high = planCity({ ruleId: 'density1', args: { hs: 12, sy: 0, pz: 1, dn: 18 }, seed: 73 });
  const lowHouses = low.entities.filter((entity) => entity.code === 'hs' && entity.role === 'module');
  const highHouses = high.entities.filter((entity) => entity.code === 'hs' && entity.role === 'module');
  const average = (items, project) => items.reduce((sum, item) => sum + project(item), 0) / items.length;

  assert.equal(low.streetPattern, 'rural-branching');
  assert.equal(high.streetPattern, 'urban-warped-grid');
  assert.ok(Math.max(...high.roads.map((road) => road.width)) > Math.max(...low.roads.map((road) => road.width)));
  assert.ok(average(highHouses, (house) => house.size[0] * house.size[2]) < average(lowHouses, (house) => house.size[0] * house.size[2]));
  assert.ok(average(highHouses, (house) => house.size[1]) > average(lowHouses, (house) => house.size[1]));
  assert.ok(high.infrastructure.counts.sidewalks > low.infrastructure.counts.sidewalks);
  assert.ok(high.infrastructure.counts.crosswalks > low.infrastructure.counts.crosswalks);
  assert.ok(high.infrastructure.counts.trafficLights > low.infrastructure.counts.trafficLights);
  assert.ok(high.context.occupancy.occupiedLandFraction < 0.01, 'bounded preview stock must preserve open regional context');
});

test('explicit settlement density jointly changes population stock, lot size, and road capacity', () => {
  const low = planCity({ ruleId: 'joint1', args: { pop: 5_000, dn: 0 }, seed: 73 });
  const high = planCity({ ruleId: 'joint1', args: { pop: 5_000, dn: 18 }, seed: 73 });

  assert.ok(high.modules.length > low.modules.length, 'density must affect bounded population stock');
  assert.ok(high.modules.filter((id) => id.includes('.sy')).length > low.modules.filter((id) => id.includes('.sy')).length);
  assert.ok(high.lotM < low.lotM, 'density must tighten population-derived lots');
  assert.ok(Math.max(...high.roads.map((road) => road.width)) > Math.max(...low.roads.map((road) => road.width)));
  assert.notEqual(high.roadTier, low.roadTier);

  const explicit = planCity({
    ruleId: 'joint-explicit',
    args: { pop: 5_000, dn: 18, hs: 3, sy: 1, pz: 0 },
    seed: 73,
  });
  assert.equal(explicit.modules.filter((id) => id.includes('.hs')).length, 3);
  assert.equal(explicit.modules.filter((id) => id.includes('.sy')).length, 1);
  assert.equal(explicit.modules.filter((id) => id.includes('.pz')).length, 0);
});

test('district fill and morphology add bounded, independently degradable regional fabric', () => {
  const dense = planCity({ ruleId: 'fabric1', args: { pop: 5_000_000, dn: 18, fill: 3, morph: 'urban' }, seed: 7001 });
  const sparse = planCity({ ruleId: 'fabric1', args: { pop: 5_000_000, dn: 18, fill: 0, morph: 'rural' }, seed: 7001 });

  assert.equal(dense.morphology, 'urban');
  assert.equal(sparse.morphology, 'rural');
  assert.equal(dense.streetPattern, 'urban-warped-grid');
  assert.equal(sparse.streetPattern, 'rural-branching');
  assert.ok(dense.districtFill.length > 0);
  assert.ok(dense.districtFill.length <= CITY_MAX_DISTRICT_FILL);
  assert.ok(dense.districtFill.every((entity) => entity.role === 'district-fill' && entity.lod === 'far'));
  assert.equal(sparse.districtFill.length, 0);
});

test('natural solve reserves barren zones and emits seeded terrain and vegetation', () => {
  const plan = planCity({ ruleId: 'nature1', args: { pop: 200 }, seed: 3407 });
  const entityCodes = new Set(plan.entities.map((entity) => entity.code));

  assert.ok(plan.naturalZones.some((zone) => zone.type === 'barren' && zone.occupied === false));
  assert.ok(plan.naturalZones.some((zone) => zone.type === 'greenbelt' && zone.occupied === false));
  assert.ok(plan.terrain.barrenAreaM2 > 0);
  assert.ok(plan.terrain.barrenFraction > 0);
  assert.deepEqual(plan.terrain.sampleGrid, [9, 9]);
  assert.ok(plan.terrain.heightSamples.flat().some((height) => height !== 0));
  assert.ok(plan.vegetation.count >= 20);
  assert.ok(entityCodes.has('hl'));
  assert.ok(entityCodes.has('rk'));
  assert.ok(entityCodes.has('tr') || entityCodes.has('bu'));
});

test('high-tier infrastructure uses the existing urban catalog within resource bounds', () => {
  const plan = planCity({ ruleId: 'infra1', args: { pop: 5_000_000 }, seed: 9001 });
  const infrastructureCodes = new Set(
    plan.entities.filter((entity) => String(entity.role).startsWith('infrastructure-')).map((entity) => entity.code),
  );
  for (const code of ['sid', 'zeb', 'lp', 'tf', 'lot', 'hub', 'hy', 'sn']) assert.ok(infrastructureCodes.has(code), code);
  assert.ok(plan.entities.length < 500, 'one-mile semantic context stays bounded for the low-RAM profile');
});

test('settlement amenities span multiple keyed locations with bounded collision-free prop families', () => {
  const plan = planCity({ ruleId: 'amenities1', args: { pop: 50_000, dn: 10, pz: 3 }, seed: 4281 });
  const amenities = plan.entities.filter((entity) => String(entity.role).startsWith('location-prop-'));
  const locations = new Set(amenities.map((entity) => entity.locationId));
  const families = new Set(amenities.map((entity) => entity.propFamily));
  assert.equal(plan.amenities.counts.locations, locations.size);
  assert.ok(locations.size >= 6);
  assert.ok(families.size >= 4);
  assert.ok(amenities.every((entity) => entity.id.startsWith(entity.locationId + '.amenity_')));
  assert.ok(amenities.every((entity) => ['wd', 'mt', 'cc'].includes(entity.material)));
  for (const amenity of amenities) {
    for (const road of plan.roads) {
      const required = road.width / 2 + footprintSupportForRoad(amenity, road) + 0.7;
      const actual = distanceToSegmentXZ(amenity.position, road.pathPoints);
      assert.ok(actual + 1e-6 >= required, `${amenity.id} intrudes into ${road.id}`);
    }
  }
});

test('roadside infrastructure clears every road while crosswalks use connected-road dimensions', () => {
  const plan = planCity({ ruleId: 'clearinfra1', args: { pop: 5_000_000, dn: 18 }, seed: 9001 });
  const roadsideRoles = new Set([
    'infrastructure-light',
    'infrastructure-signal',
    'infrastructure-hydrant',
    'infrastructure-transit',
    'infrastructure-parking',
    'infrastructure-sign',
  ]);
  const roadside = plan.entities.filter((entity) => roadsideRoles.has(entity.role));
  assert.ok(roadside.length > 0);
  for (const entity of roadside) {
    for (const road of plan.roads) {
      const required = road.width / 2 + footprintSupportForRoad(entity, road) + 0.7;
      const actual = distanceToSegmentXZ(entity.position, road.pathPoints);
      assert.ok(actual + 1e-6 >= required, `${entity.id} intrudes into ${road.id}: ${actual} < ${required}`);
    }
  }

  const crosswalks = plan.entities.filter((entity) => entity.role === 'infrastructure-crosswalk');
  assert.ok(crosswalks.length > 0);
  for (const crosswalk of crosswalks) {
    const road = plan.roads.find((candidate) => candidate.id === crosswalk.frontageRoadId);
    assert.ok(road, crosswalk.id + ' must identify a connected road');
    const [start, end] = road.pathPoints;
    const expectedYaw = Math.atan2(end[0] - start[0], end[2] - start[2]) * 180 / Math.PI;
    assert.equal(crosswalk.size[0], road.width);
    assert.ok(Math.abs(crosswalk.rotation[0] - expectedYaw) < 1e-6);
  }
});

test('roadside infrastructure avoids modules and every other non-surface fixture across settlement tiers', () => {
  const populations = [200, 5_000, 100_000, 5_000_000];
  const densities = [0, 3, 6, 9, 13, 18, 20];
  const seeds = [1, 2, 3, 7, 73, 991, 3407, 9001];
  const footprintRoles = new Set([
    'infrastructure-light',
    'infrastructure-signal',
    'infrastructure-hydrant',
    'infrastructure-transit',
    'infrastructure-parking',
    'infrastructure-sign',
  ]);

  for (const pop of populations) {
    for (const dn of densities) {
      for (const seed of seeds) {
        const plan = planCity({ ruleId: 'collision-audit', args: { pop, dn }, seed });
        const modules = plan.entities.filter((entity) => entity.role === 'module');
        const infrastructure = plan.entities.filter((entity) => footprintRoles.has(entity.role));
        for (const fixture of infrastructure) {
          for (const module of modules) {
            assert.equal(
              footprintsOverlap(fixture, module, 0.7),
              false,
              `pop=${pop} dn=${dn} seed=${seed}: ${fixture.id} overlaps ${module.id}`,
            );
          }
        }
        for (let left = 0; left < infrastructure.length; left += 1) {
          for (let right = left + 1; right < infrastructure.length; right += 1) {
            assert.equal(
              footprintsOverlap(infrastructure[left], infrastructure[right], 0.7),
              false,
              `pop=${pop} dn=${dn} seed=${seed}: ${infrastructure[left].id} overlaps ${infrastructure[right].id}`,
            );
          }
        }
      }
    }
  }
});

test('outer rule density modifier is merged into settlement planning', () => {
  const plan = planCityFromStatement(
    { args: { hs: 3, sy: 0, pz: 0, dn: 15 }, density: 1, seed: null },
    { ruleId: 'outerdn', basePosition: [0, 0, 0], seed: 18 },
  );
  assert.equal(plan.density, 1);
  assert.equal(plan.streetPattern, 'rural-branching');
});
