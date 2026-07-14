import test from 'node:test';
import assert from 'node:assert/strict';
import { compileSpatialLang } from '../src/mtl/compiler.mjs';
import { loadRegistry } from '../src/registry.mjs';
import { buildSceneIr } from '../src/ir/emit.mjs';
import { encodePngRgba, pngSha256 } from '../src/render/png.mjs';
import { buildStoryboard, renderShotPng, SOFTPNG_TIME_PALETTES } from '../src/render/softpng.mjs';
import { AGENT_EXAMPLES, exampleIds, formatExamplesForPrompt } from '../src/agent/examples.mjs';
import { assertFiveExamplesPresent, estimateTokens, measurePromptCatalog } from '../src/agent/token-bench.mjs';
import { systemPromptLength } from './_agent_prompt_probe.mjs';

const HEADER = 'W seed=5 u=m tod=day';
const registry = await loadRegistry();

const FIDELITY_SHOT = Object.freeze({
  operation: 'wide',
  target: 'subject',
  time: 0,
  eye: [9, 7, 11],
  look: [0, 2, 0],
  fov: 48,
});

function fidelityScene(shape, { timeOfDay = 'day', size = [4, 4, 4], rotation = [0, 0, 0] } = {}) {
  return buildSceneIr({
    seed: 5,
    timeOfDay,
    primitives: [{
      id: 'subject:body',
      entityId: 'subject',
      shape,
      size,
      position: [0, size[1] / 2, 0],
      rotation,
      color: '#c88448',
      opacity: 1,
      wireframe: false,
      visible: true,
    }],
    anchorPositions: { subject: [0, 0, 0] },
  });
}

test('PNG encoder writes a valid signature and stable hash', () => {
  const w = 8;
  const h = 4;
  const rgba = new Uint8ClampedArray(w * h * 4);
  for (let i = 0; i < rgba.length; i += 4) {
    rgba[i] = 10;
    rgba[i + 1] = 20;
    rgba[i + 2] = 30;
    rgba[i + 3] = 255;
  }
  const png = encodePngRgba(w, h, rgba);
  assert.equal(png[0], 137);
  assert.equal(png[1], 80);
  assert.equal(png[2], 78);
  assert.equal(png[3], 71);
  assert.equal(pngSha256(png), pngSha256(png));
  assert.ok(png.length > 40);
});

test('renderShotPng is deterministic for the same scene/shot', () => {
  const compiled = compileSpatialLang(
    [HEADER, 'P hs lab @0,0,0 s=8,6,4 label="Lab"', 'K @t=0 orbit(lab,a=30)'].join('\n'),
    registry,
  );
  const shot = compiled.scene.cameras[0];
  const a = renderShotPng(compiled.scene, shot, { width: 160, height: 90 });
  const b = renderShotPng(compiled.scene, shot, { width: 160, height: 90 });
  assert.equal(a.sha256, b.sha256);
  assert.equal(a.bytes, b.bytes);
  assert.ok(a.png[0] === 137);
});

test('soft PNG uses shape-aware silhouettes instead of one bounds ellipse', () => {
  const options = { width: 180, height: 120 };
  const box = renderShotPng(fidelityScene('box'), FIDELITY_SHOT, options);
  const sphere = renderShotPng(fidelityScene('sphere'), FIDELITY_SHOT, options);
  const cylinder = renderShotPng(fidelityScene('cylinder'), FIDELITY_SHOT, options);
  const cone = renderShotPng(fidelityScene('cone'), FIDELITY_SHOT, options);

  assert.equal(new Set([box.sha256, sphere.sha256, cylinder.sha256, cone.sha256]).size, 4);
  assert.deepEqual(box.rasterization.shapes, { box: 1 });
  assert.deepEqual(sphere.rasterization.shapes, { sphere: 1 });
  assert.deepEqual(cylinder.rasterization.shapes, { cylinder: 1 });
  assert.deepEqual(cone.rasterization.shapes, { cone: 1 });
  assert.ok(box.rasterization.triangles >= 8);
  assert.ok(sphere.rasterization.triangles > box.rasterization.triangles);
  assert.ok(cylinder.rasterization.triangles > box.rasterization.triangles);
  assert.ok(cone.rasterization.pixelWrites > 0);
});

test('soft PNG preserves oriented box silhouettes when rotated AABBs are identical', () => {
  const options = { width: 180, height: 120 };
  const clockwise = renderShotPng(
    fidelityScene('box', { size: [6, 2, 1], rotation: [35, 0, 0] }),
    FIDELITY_SHOT,
    options,
  );
  const counterclockwise = renderShotPng(
    fidelityScene('box', { size: [6, 2, 1], rotation: [-35, 0, 0] }),
    FIDELITY_SHOT,
    options,
  );

  assert.notEqual(clockwise.sha256, counterclockwise.sha256);
  assert.ok(clockwise.rasterization.pixelWrites > 0);
  assert.ok(counterclockwise.rasterization.pixelWrites > 0);
});

test('soft PNG background and object palette honor scene time of day', () => {
  const options = { width: 160, height: 100 };
  const renders = Object.fromEntries(
    ['dawn', 'day', 'dusk', 'night'].map((timeOfDay) => [
      timeOfDay,
      renderShotPng(fidelityScene('box', { timeOfDay }), FIDELITY_SHOT, options),
    ]),
  );

  assert.equal(new Set(Object.values(renders).map((rendered) => rendered.sha256)).size, 4);
  for (const [timeOfDay, rendered] of Object.entries(renders)) {
    assert.equal(rendered.timeOfDay, timeOfDay);
    assert.equal(rendered.backgroundPalette.skyTop.length, 3);
    assert.equal(rendered.backgroundPalette.skyBottom.length, 3);
  }
  const dayBrightness = renders.day.backgroundPalette.skyTop.reduce((sum, component) => sum + component, 0);
  const nightBrightness = renders.night.backgroundPalette.skyTop.reduce((sum, component) => sum + component, 0);
  assert.ok(dayBrightness > nightBrightness);
  assert.ok(SOFTPNG_TIME_PALETTES.night.ambient >= 0.45, 'night previews retain readable fill light');
  assert.ok(Math.min(...SOFTPNG_TIME_PALETTES.night.tint) >= 180, 'night tint preserves material contrast');

  const board = buildStoryboard({ ...fidelityScene('box', { timeOfDay: 'night' }), cameras: [FIDELITY_SHOT] }, options);
  assert.equal(board.frames[0].timeOfDay, 'night');
  assert.ok(board.frames[0].rasterization.triangles > 0);
});

test('soft PNG uses a clipped, side-free ground plane for oblique exterior context', () => {
  const rendered = renderShotPng(fidelityScene('box'), FIDELITY_SHOT, { width: 160, height: 100 });

  assert.equal(rendered.rasterization.ground.shapes.plane, 1);
  assert.ok(rendered.rasterization.ground.pixelWrites > 0, 'ground covers the oblique camera frustum');
  assert.equal(rendered.rasterization.ground.shapes.box, undefined, 'ground has no visible box sides');
  assert.ok(rendered.snapshotAudit.groundPixelWriteRatio > 0);
});

test('soft PNG interior cuts match the wall-plane policy instead of hiding every wall', () => {
  const compiled = compileSpatialLang(
    [HEADER, 'R hs(kit=1,liv=1) home *', 'K cut(home,story=1) @t=0'].join('\n'),
    registry,
  );
  const shot = compiled.scene.cameras[0];
  const cut = renderShotPng(compiled.scene, shot, { width: 160, height: 90 });
  const full = renderShotPng(
    compiled.scene,
    { ...shot, visibility: undefined, cutaway: undefined },
    { width: 160, height: 90 },
  );
  const floorWalls = compiled.scene.primitives.filter(({ role, floor }) => role === 'wall' && floor === 0);

  assert.equal(shot.visibility.occlusionMode, 'target-envelope');
  assert.ok(cut.hiddenPrimitiveCount > 0, 'cut hides a near wall plane plus roof/ceiling geometry');
  assert.ok(cut.hiddenPrimitiveCount < floorWalls.length + 4, 'cut must retain most wall geometry');
  assert.ok(cut.visiblePrimitiveCount < full.visiblePrimitiveCount);
  assert.notEqual(cut.sha256, full.sha256);
});

test('buildStoryboard emits one frame per K shot with hashes', () => {
  const compiled = compileSpatialLang(
    [
      HEADER,
      'P hs lab @0,0,0 s=10,8,4 label="Lab"',
      'C ada @-1,0,-3 label="Ada"',
      'K @t=0 close(ada)',
      'K @t=0 orbit(lab,a=25)',
      'K @t=1 wide(lab)',
    ].join('\n'),
    registry,
  );
  const board = buildStoryboard(compiled.scene, { width: 120, height: 68, maxShots: 8 });
  assert.equal(board.format, 'spatiallang-storyboard');
  assert.equal(board.frameCount, 3);
  assert.equal(board.frames.length, 3);
  assert.equal(board.hashes.length, 3);
  assert.ok(board.frames.every((f) => f.pngBase64 && f.sha256 && f.operation));
  // Distinct shots should not all share one hash
  assert.ok(new Set(board.hashes).size >= 2);
});

test('storyboard without cameras still produces a default fit frame', () => {
  const compiled = compileSpatialLang([HEADER, 'P ch c1 @0,0,0 label="Chair"'].join('\n'), registry);
  const board = buildStoryboard(compiled.scene, { width: 96, height: 54 });
  assert.equal(board.frameCount, 1);
  assert.equal(board.frames[0].operation, 'wide');
});

test('agent examples include five diverse scenarios that compile', () => {
  assertFiveExamplesPresent();
  assert.deepEqual(exampleIds().sort(), ['acts-cameras', 'building', 'city', 'repair-delta', 'room'].sort());
  for (const ex of AGENT_EXAMPLES) {
    const result = compileSpatialLang(ex.source, registry);
    assert.ok(result.scene.labels.length >= 1, ex.id);
    assert.ok(result.canonicalSource.startsWith('W '));
  }
  const block = formatExamplesForPrompt();
  assert.match(block, /room/);
  assert.match(block, /building/);
  assert.match(block, /city/);
});

test('token bench reports five-example prompt larger than one-example baseline', () => {
  const bench = measurePromptCatalog(registry);
  assert.equal(bench.exampleCount, 5);
  assert.ok(bench.metrics.fiveExamplePromptTokens > bench.metrics.oneExamplePromptTokens);
  assert.ok(bench.compression.meanSourceTokens < bench.compression.meanProseProxyTokens);
  assert.ok(estimateTokens('W seed=1 u=m tod=day') > 0);
});

test('system prompt includes multi-example block', () => {
  // Avoid importing full agent network stack side effects beyond module load.
  const len = systemPromptLength(registry);
  assert.ok(len > 2000, 'system prompt should include catalog + five examples');
});
