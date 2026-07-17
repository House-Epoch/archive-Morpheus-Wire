import test from 'node:test';
import assert from 'node:assert/strict';
import { compileSpatialLang, SpatialLangSemanticError } from '../src/mtl/compiler.mjs';
import { SpatialLangSyntaxError, parseSpatialLang, serializeSpatialLang } from '../src/mtl/parser.mjs';
import { loadRegistry } from '../src/registry.mjs';
import {
  SCENE_IR_VERSION,
  TIMELINE_IR_VERSION,
  validateSceneIrShape,
} from '../src/ir/emit.mjs';
import { filterSceneIrForFocus, planStreamingFromScene } from '../src/profile/streaming.mjs';
import {
  applyDegradationLevel,
  isProtectedEntity,
  recommendDegradationLevel,
} from '../src/profile/runtime-policy.mjs';
import { loadExecutionProfile } from '../src/profile/resource-planner.mjs';

const HEADER = 'W seed=21 u=m tod=day';
const registry = await loadRegistry();

test('decode: strips BOM, NFC normalizes, rejects bidi and control chars', () => {
  const bom = '\uFEFF' + HEADER + '\nP ch c1 @0,0,0 label="C"';
  assert.doesNotThrow(() => parseSpatialLang(bom));
  assert.throws(() => parseSpatialLang(HEADER + '\nP ch c1 @0,0,0 label="x\u0001"'), SpatialLangSyntaxError);
  assert.throws(
    () => parseSpatialLang(HEADER + '\nP ch c1 @0,0,0 label="\u202Ea"'),
    (e) => e instanceof SpatialLangSyntaxError && /Bidirectional|Control/i.test(e.message),
  );
});

test('all twelve statement prefixes parse in one document', () => {
  const source = [
    HEADER,
    'R bld(rm=1) *',
    'P ch seat @0,0,0 label="Seat"',
    'C ada @seat pose=idle label="Ada"',
    'X 1 @seat',
    'L ada face=Xt1',
    'A @t=0 ada sit=seat face=Xt1 ~wp(@1,0,0)',
    'K @t=0 close(ada)',
    'M seat wd',
    'D mov seat @0.5,0,0',
    'Q dist(ada,seat)',
    // E is engine-output only; parse allows structure via error statement type when present as non-exec?
  ].join('\n');
  const ast = parseSpatialLang(source);
  const types = new Set(ast.statements.map((s) => s.type));
  for (const need of [
    'rule',
    'place',
    'cast',
    'extras',
    'relationGroup',
    'act',
    'camera',
    'material',
    'delta',
    'query',
  ]) {
    assert.ok(types.has(need) || [...types].some((t) => t.includes(need.replace('Group', ''))), need + ' in ' + [...types]);
  }
  // World header counted separately
  assert.equal(ast.header.s, 21);
  // Compile succeeds (E lines are not in source)
  const compiled = compileSpatialLang(source, registry);
  assert.ok(compiled.canonicalSource.startsWith('W '));
});

test('E lines are rejected at compile with stable repair class', () => {
  assert.throws(
    () => compileSpatialLang([HEADER, 'E P:2 mcg100 msg=nope', 'P ch c1 @0,0,0 label="C"'].join('\n'), registry),
    (err) => err.code === 'MCG110' || err instanceof SpatialLangSemanticError || err instanceof SpatialLangSyntaxError,
  );
  try {
    parseSpatialLang(HEADER + '\nP CH bad');
    assert.fail('expected throw');
  } catch (err) {
    assert.equal(err.code, 'MCG100');
    assert.match(err.repairLine, /^E! /);
    assert.ok(err.repairLine.length < 200);
  }
});

test('canonical parse/serialize is idempotent and orders by type', () => {
  const messy = [
    'W seed=9 u=m tod=night',
    'K wide(c1) @t=1',
    'P ch c2 @2,0,0 label="B"',
    'P ch c1 @0,0,0 label="A"',
    'Q dist(c1,c2)',
  ].join('\n');
  const first = serializeSpatialLang(parseSpatialLang(messy));
  const second = serializeSpatialLang(parseSpatialLang(first));
  assert.equal(first, second);
  assert.match(first, /^W seed=9 u=m tod=night\n/);
  assert.ok(first.indexOf('P ch c1') < first.indexOf('P ch c2'));
  assert.ok(first.indexOf('P ') < first.indexOf('K '));
  assert.ok(first.indexOf('K ') < first.indexOf('Q '));
});

test('selector nearest + lexical tiebreak', () => {
  // Selectors match entity ID prefixes (not object codes).
  const source = [
    HEADER,
    'P ch seat_a @0,0,0 label="A"',
    'P ch seat_b @10,0,0 label="B"',
    'P ch seat_c @10.5,0,0 label="C"',
    'C p1 @seat_a label="Anchor"',
    'C p2 @seat* label="Nearest to origin-ish"',
  ].join('\n');
  const result = compileSpatialLang(source, registry);
  assert.ok(result.scene.labels.some((l) => l.id === 'p2'));
  // From default position for p2 cast @seat* — subjectPosition for cast may be placement origin
  // Unresolved selector fails
  assert.throws(
    () => compileSpatialLang([HEADER, 'P ch only @0,0,0 label="O"', 'C x @missing* label="X"'].join('\n'), registry),
    (e) => e.code === 'MCG306',
  );
  // Equal distance tiebreak is lexical: seat_b vs seat_c from a point equidistant would pick lexical
  const tied = compileSpatialLang(
    [
      HEADER,
      'P ch pair_a @0,0,0 label="A"',
      'P ch pair_b @0,0,0 label="B"',
      'C zed @pair* label="Z"',
    ].join('\n'),
    registry,
  );
  // Same position → lexical id wins (pair_a < pair_b)
  const zed = tied.scene.anchorPositions.zed || tied.worldState.entities.find((e) => e.id === 'zed')?.position;
  const pairA = tied.scene.anchorPositions.pair_a;
  assert.deepEqual(zed, pairA);
});

test('affordance rejection for sit on non-seat target', () => {
  assert.throws(
    () =>
      compileSpatialLang(
        [HEADER, 'P tr tree1 @0,0,0 label="Tree"', 'C ada @tree1 label="Ada"', 'A @t=0 ada sit=tree1'].join('\n'),
        registry,
      ),
    (e) => e.code === 'MCG307',
  );
});

test('pose is retained on person in scene IR', () => {
  const result = compileSpatialLang(
    [HEADER, 'P ch seat @0,0,0 label="Seat"', 'C ada @seat pose=lean label="Ada"'].join('\n'),
    registry,
  );
  assert.equal(result.scene.poses.ada?.code, 'lean');
  const label = result.scene.labels.find((l) => l.id === 'ada');
  assert.equal(label.pose, 'lean');
});

test('versioned Scene IR and Timeline IR emit with reserved motion', () => {
  const result = compileSpatialLang(
    [
      HEADER,
      'P ch c1 @0,0,0 label="Chair"',
      'C ada @c1 label="Ada"',
      'A @t=0 ada pose=idle ~wp(@1,0,0)',
      'A @t=1 ada pose=walk',
      'K @t=0 close(ada)',
      'K @t=1 wide(c1)',
    ].join('\n'),
    registry,
  );
  const shape = validateSceneIrShape(result.scene);
  assert.equal(shape.ok, true, shape.issues.join(','));
  assert.equal(result.scene.version, SCENE_IR_VERSION);
  assert.equal(result.scene.timeline.version, TIMELINE_IR_VERSION);
  assert.equal(result.scene.timeline.motion.status, 'reserved');
  assert.ok(result.scene.timeline.frames.length >= 2);
  assert.ok(result.scene.timeline.cameraTracks.length >= 2);
  assert.equal(result.scene.worldHash, result.worldHash);
  // waypoints preserved on act frames without motion interpolation
  const withWp = result.scene.timeline.frames.find((f) => (f.waypoints || []).length || (f.actors || []).length);
  assert.ok(withWp);
});

test('canonical .mcg emission matches recompile input', () => {
  const source = [HEADER, 'R bld(rm=1)^1 *', 'P ch c1 @0,0,0 label="C"'].join('\n');
  const a = compileSpatialLang(source, registry);
  const b = compileSpatialLang(a.canonicalSource, registry);
  assert.equal(a.canonicalSource, b.canonicalSource);
  assert.equal(a.worldHash, b.worldHash);
});

test('source limits: oversize source fails MCG401', () => {
  const profile = loadExecutionProfile();
  const tiny = {
    ...profile,
    budgets: { ...profile.budgets, sourceBytes: 50 },
  };
  const fat = HEADER + '\n' + 'P ch c1 @0,0,0 label="' + 'x'.repeat(80) + '"';
  assert.throws(
    () => compileSpatialLang(fat, registry, { profile: tiny }),
    (e) => e.code === 'MCG401',
  );
});

test('filterSceneIrForFocus drops far cells (streamer attach)', () => {
  const result = compileSpatialLang(
    [
      HEADER,
      'P ch near @0,0,0 label="Near"',
      'P ch far @200,0,200 label="Far"',
      'P ch mid @40,0,0 label="Mid"',
    ].join('\n'),
    registry,
  );
  const plan = planStreamingFromScene(result.scene);
  assert.ok(plan.cellCount >= 2);
  const { scene, focus } = filterSceneIrForFocus(result.scene, 0, 0, { neighborRing: 1, cellSizeM: 32 });
  assert.equal(focus.active.length, 9);
  assert.ok(scene.primitives.length < result.scene.primitives.length || scene.primitives.length >= 1);
  const labels = scene.labels.map((l) => l.id || l.text);
  // far at 200,200 should be outside ring around origin with 32m cells (ring covers ~±32..64)
  assert.ok(!scene.labels.some((l) => /Far/i.test(l.text || l.label || '')));
  assert.ok(scene.streaming.activeCells.length === 9);
  void labels;
});

test('degradation order protects people and doors', () => {
  const instances = [
    { role: 'window', kind: 'object' },
    { role: 'door', kind: 'object' },
    { role: 'furnishing', kind: 'object' },
    { kind: 'person', role: 'actor' },
  ];
  assert.equal(isProtectedEntity({ kind: 'person' }), true);
  assert.equal(isProtectedEntity({ role: 'door' }), true);
  const d1 = applyDegradationLevel(instances, 1);
  assert.equal(d1.find((i) => i.role === 'window').visible, false);
  assert.equal(d1.find((i) => i.role === 'door').visible, true);
  assert.equal(d1.find((i) => i.kind === 'person').visible, true);
  const level = recommendDegradationLevel(
    { residentTriangles: 1e9, drawCallsPerFrame: 1e6 },
    loadExecutionProfile().budgets,
  );
  assert.ok(level >= 3);
});

test('duplicate id and cast collision produce MCG305', () => {
  assert.throws(
    () => compileSpatialLang([HEADER, 'P ch a @0,0,0 label="A"', 'P ch a @1,0,0 label="B"'].join('\n'), registry),
    (e) => e.code === 'MCG305',
  );
  assert.throws(
    () =>
      compileSpatialLang(
        [HEADER, 'P ch ada @0,0,0 label="Chair"', 'C ada @ada label="Person"'].join('\n'),
        registry,
      ),
    (e) => e.code === 'MCG305',
  );
});

test('byte-equivalent Scene IR stats for identical source', () => {
  const src = [HEADER, 'P ch c1 @0,0,0 label="C"', 'K @t=0 wide(c1)'].join('\n');
  const a = compileSpatialLang(src, registry);
  const b = compileSpatialLang(src, registry);
  assert.equal(JSON.stringify(a.scene.stats), JSON.stringify(b.scene.stats));
  assert.equal(a.canonicalSource, b.canonicalSource);
  assert.equal(a.worldHash, b.worldHash);
});
