import test from 'node:test';
import assert from 'node:assert/strict';
import { compileSpatialLang } from '../src/mtl/compiler.mjs';
import { loadRegistry } from '../src/registry.mjs';
import { applyAdjoin, applySeparate, SEP_MIN_CENTER_M } from '../src/world/structural.mjs';
import { buildPortableBundle, serializeBundle } from '../src/bundle/writer.mjs';

const HEADER = 'W seed=3 u=m tod=day';
const registry = await loadRegistry();

test('L a | b forces minimum center separation', () => {
  const source = [
    HEADER,
    'P ch a @0,0,0 label="A"',
    'P ch b @1,0,0 label="B"',
    'L a | b',
  ].join('\n');
  const result = compileSpatialLang(source, registry);
  const pa = result.scene.anchorPositions.a;
  const pb = result.scene.anchorPositions.b;
  const dist = Math.hypot(pa[0] - pb[0], pa[2] - pb[2]);
  assert.ok(dist + 1e-6 >= SEP_MIN_CENTER_M, 'dist=' + dist);
  assert.ok(result.scene.relations.some((r) => r.code === 'sep'));
  assert.ok(result.scene.structuralApplied.some((a) => a.mode === 'sep'));
});

test('L a + b adjoins shared boundary without overlapping cores', () => {
  const source = [
    HEADER,
    'P hs left @0,0,0 s=4,4,3 label="Left"',
    'P hs right @10,0,0 s=4,4,3 label="Right"',
    'L left + right',
  ].join('\n');
  const result = compileSpatialLang(source, registry);
  const a = result.scene.anchorPositions.left;
  const b = result.scene.anchorPositions.right;
  // After adjoin, centers should be near half-widths sum (~4 after s= swap / size)
  const dist = Math.hypot(a[0] - b[0], a[2] - b[2]);
  assert.ok(dist < 10, 'should pull together, dist=' + dist);
  assert.ok(dist > 0.5);
  assert.ok(result.scene.structuralApplied.some((x) => x.mode === 'adj'));
});

test('structural helpers are pure and invertible directionally', () => {
  const subject = { id: 's', position: [0, 0, 0], size: [2, 1, 2], labelRecord: { position: [0, 1, 0] } };
  const target = { id: 't', position: [0.5, 0, 0], size: [2, 1, 2], labelRecord: { position: [0.5, 1, 0] } };
  applySeparate(subject, target, []);
  const d = Math.hypot(subject.position[0] - target.position[0], subject.position[2] - target.position[2]);
  assert.ok(d + 1e-6 >= SEP_MIN_CENTER_M);
  const t2 = { id: 't2', position: [8, 0, 0], size: [2, 1, 2], labelRecord: { position: [8, 1, 0] } };
  const s2 = { id: 's2', position: [0, 0, 0], size: [2, 1, 2], labelRecord: { position: [0, 1, 0] } };
  applyAdjoin(s2, t2, []);
  const d2 = Math.hypot(s2.position[0] - t2.position[0], s2.position[2] - t2.position[2]);
  assert.ok(d2 < 8);
});

test('portable bundle contains required files and stable hashes', () => {
  const compiled = compileSpatialLang(
    [
      HEADER,
      'P hs lab @0,0,0 s=8,6,4 label="Lab"',
      'C ada @-1,0,-2 label="Ada"',
      'K @t=0 close(ada)',
      'K @t=0 wide(lab)',
    ].join('\n'),
    registry,
  );
  const bundle = buildPortableBundle(compiled, {
    includeStoryboard: true,
    includePngBase64: true,
    storyboardWidth: 96,
    storyboardHeight: 54,
    maxShots: 4,
  });
  assert.equal(bundle.format, 'spatiallang-bundle');
  assert.ok(bundle.bundleHash);
  assert.ok(bundle.manifest.files.includes('source.mcg'));
  assert.ok(bundle.manifest.files.includes('scene.json'));
  assert.ok(bundle.manifest.files.includes('resolution-manifest.json'));
  assert.ok(bundle.manifest.files.includes('resource-plan.json'));
  assert.ok(bundle.manifest.files.includes('storyboard.json'));
  assert.equal(typeof bundle.files['source.mcg'], 'string');
  assert.ok(bundle.files['source.mcg'].startsWith('W '));
  assert.ok(bundle.files['storyboard.json'].frameCount >= 1);
  const again = buildPortableBundle(compiled, {
    includeStoryboard: true,
    includePngBase64: true,
    storyboardWidth: 96,
    storyboardHeight: 54,
    maxShots: 4,
  });
  // Same content hashes for source/scene (manifest createdAt differs → bundleHash may differ)
  assert.equal(bundle.manifest.hashes['source.mcg'], again.manifest.hashes['source.mcg']);
  assert.equal(bundle.manifest.hashes['scene.json'], again.manifest.hashes['scene.json']);
  const buf = serializeBundle(bundle);
  assert.ok(buf.length > 100);
  assert.equal(JSON.parse(buf.toString('utf8')).format, 'spatiallang-bundle');
});

test('bundle without storyboard still ships core IR', () => {
  const compiled = compileSpatialLang([HEADER, 'P ch c1 @0,0,0 label="Chair"'].join('\n'), registry);
  const bundle = buildPortableBundle(compiled, { includeStoryboard: false });
  assert.ok(!bundle.files['storyboard.json']);
  assert.ok(bundle.files['resolution-manifest.json']);
  assert.ok(bundle.files['resource-plan.json'].ok);
});
