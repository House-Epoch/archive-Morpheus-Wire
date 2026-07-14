import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';

import { compileSpatialLang } from '../src/mtl/compiler.mjs';
import { loadRegistry } from '../src/registry.mjs';
import {
  exportableWorldPrimitives,
  isCastPrimitive,
  summarizeWorldGlbSelection,
  worldGlbFilename,
} from '../public/world-glb-export.js';

const registry = await loadRegistry();

test('world GLB policy excludes C, X, and legacy actor semantics without dropping actor props', () => {
  const result = compileSpatialLang([
    'W seed=8241 u=m tod=day scope=lot',
    'P hs studio @0,0,0 s=10,8,4',
    'P mq studio.mannequin @2,0,1',
    'C ava @-1,0,0',
    'X 2 @studio',
  ].join('\n'), registry);
  const source = result.scene.primitives;
  const selected = exportableWorldPrimitives(source);

  assert.ok(source.some(isCastPrimitive), 'fixture contains compiled C/X geometry');
  assert.ok(selected.length > 0);
  assert.ok(selected.every((primitive) => !isCastPrimitive(primitive)));
  assert.ok(selected.some((primitive) => primitive.semanticId === 'mesh.actor.mannequin_prop'));
  assert.ok(selected.some((primitive) => primitive.entityId === 'studio'));
  assert.ok(source.some((primitive) => primitive.kind === 'person'), 'source Scene IR remains unmodified');
});

test('world GLB selection restores all compiler-visible non-cast geometry', () => {
  const primitives = [
    { id: 'wall', entityId: 'room.wall', kind: 'object', semanticId: 'architecture.wall', visible: true },
    { id: 'hidden', entityId: 'deleted', kind: 'object', semanticId: 'prop.deleted', visible: false },
    { id: 'named', entityId: 'ava', kind: 'person', semanticId: 'actor.person.key_cast', visible: true },
    { id: 'extra', entityId: 'Xt1', kind: 'object', semanticId: 'actor.person.extra', visible: true },
    { id: 'legacy', entityId: 'old-cast', kind: 'object', semanticId: 'other', actorFidelity: 'representative', visible: true },
  ];
  const summary = summarizeWorldGlbSelection(primitives);

  assert.deepEqual(summary.primitives.map(({ id }) => id), ['wall']);
  assert.equal(summary.sourcePrimitiveCount, 4);
  assert.equal(summary.exportedPrimitiveCount, 1);
  assert.equal(summary.excludedCastPrimitiveCount, 3);
  assert.equal(summary.exportedEntityCount, 1);
});

test('world GLB filenames are bounded, safe, and explicit about cast omission', () => {
  assert.equal(worldGlbFilename('Coastal Storm Response Center'), 'coastal-storm-response-center-world-no-cast.glb');
  assert.equal(worldGlbFilename('../../'), 'spatiallang-world-no-cast.glb');
  assert.ok(worldGlbFilename('x'.repeat(100)).length <= 82);
});

test('browser and server expose the lazy binary exporter and no-cast UI flow', async () => {
  const [renderer, app, html, server] = await Promise.all([
    readFile(new URL('../public/renderer.js', import.meta.url), 'utf8'),
    readFile(new URL('../public/app.js', import.meta.url), 'utf8'),
    readFile(new URL('../public/index.html', import.meta.url), 'utf8'),
    readFile(new URL('../server.mjs', import.meta.url), 'utf8'),
  ]);

  assert.match(renderer, /import\('\/vendor\/examples\/jsm\/exporters\/GLTFExporter\.js'\)/u);
  assert.match(renderer, /new GLTFExporter\(\)\.parseAsync/u);
  assert.match(renderer, /binary: true/u);
  assert.match(renderer, /summarizeWorldGlbSelection\(this\.lastSceneIr\.primitives/u);
  assert.match(app, /model\/gltf-binary/u);
  assert.match(app, /worldGlbFilename/u);
  assert.match(html, /id="export-glb-button"/u);
  assert.match(html, /Export World GLB \(No Cast\)/u);
  assert.match(server, /\/vendor\/examples\/jsm\/exporters\/GLTFExporter\.js/u);
  assert.match(server, /\/world-glb-export\.js/u);
});
