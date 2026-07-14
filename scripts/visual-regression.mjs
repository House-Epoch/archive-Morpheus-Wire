/**
 * Export a deliberately varied set of deterministic world tours for visual
 * review. These are evaluation inputs, not few-shots or training fixtures.
 */
import { mkdir, writeFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import { compileSpatialLang } from '../src/mtl/compiler.mjs';
import { loadRegistry } from '../src/registry.mjs';
import { buildStoryboard } from '../src/render/softpng.mjs';

const defaultOutput = resolve(
  process.env.CENTRAL_DOCS_DIR ?? 'C:/Users/Nikoles/Dropbox/01-Central-Docs',
  'SpatialLang',
  'logs',
  new Date().toISOString().replace(/[:.]/gu, '-').replace('T', '_').replace('Z', ''),
  'visual-regression',
);
const output = resolve(process.argv[2] ?? defaultOutput);

// Keep every source distinct. None is added to the agent prompt catalog.
const CASES = Object.freeze([
  Object.freeze({
    id: 'realistic-two-storey-home',
    source: [
      'W seed=88321 u=m tod=day scope=lot',
      'R hs(rm=3,kit=1,liv=1,bth=2,off=1)^2 scalehome *',
      'C ada @scalehome.liv label="Ada"',
      'K @t=0 orbit(scalehome,a=35)',
      'K @t=0 cut(scalehome,story=1)',
      'K @t=0 close(scalehome.liv)',
      'K @t=0 auto(int)',
    ].join('\n'),
  }),
  Object.freeze({
    id: 'rural-river-market',
    source: [
      'W seed=31107 u=m tod=dawn scope=region',
      'R stl(pop=280,hs=8,sy=0,pz=1,dn=2,fill=0,morph=rural) hamlet1',
      'P hs hamlet1.market @-70,0,-36 s=22,8,12 label="River Market Hall"',
      'P hs hamlet1.mill @-32,0,-36 s=18,10,14 label="Water Mill"',
      'P tr hamlet1.grove @-14,0,-8 n=9 label="Riverside Grove"',
      'K @t=0 high(hamlet1)',
      'K @t=0 wide(hamlet1.market)',
      'K @t=0 orbit(hamlet1.mill,a=34)',
    ].join('\n'),
  }),
  Object.freeze({
    id: 'suburban-civic-quarter',
    source: [
      'W seed=52791 u=m tod=day scope=region',
      'R stl(pop=7200,hs=20,sy=2,pz=2,dn=7,fill=2,morph=suburban) civic1',
      'P hs civic1.library @-72,0,44 s=30,12,18 label="Public Library"',
      'P hs civic1.clinic @-28,0,44 s=24,10,14 label="Neighborhood Clinic"',
      'P tr civic1.park_trees @-48,0,12 n=12 label="Civic Park Trees"',
      'K @t=0 high(civic1)',
      'K @t=0 wide(civic1.library)',
      'K @t=0 orbit(civic1.clinic,a=36)',
    ].join('\n'),
  }),
  Object.freeze({
    id: 'industrial-crossroads',
    source: [
      'W seed=84023 u=m tod=dusk scope=region',
      'R stl(pop=65000,hs=28,sy=5,pz=2,dn=11,fill=1,morph=urban) works1',
      'P hs works1.depot @-84,0,-30 s=34,12,18 label="Freight Depot"',
      'P hs works1.workshop @-38,0,-30 s=28,10,16 label="Repair Workshop"',
      'P tk works1.trucks @-54,0,-6 n=4 label="Delivery Truck"',
      'K @t=0 high(works1)',
      'K @t=0 wide(works1.depot)',
      'K @t=0 orbit(works1.workshop,a=38)',
    ].join('\n'),
  }),
  Object.freeze({
    id: 'dense-metro-edge',
    source: [
      'W seed=91841 u=m tod=night scope=region',
      'R stl(pop=500000,hs=40,sy=12,pz=4,dn=16,fill=3,morph=urban) metro1',
      'P sy metro1.hotel @-92,0,30 s=22,72,22 label="Station Hotel"',
      'P hs metro1.terminal @-46,0,30 s=36,14,20 label="Transit Terminal"',
      'P pz metro1.gateway @-68,0,-12 s=32,0.08,32 label="Gateway Square"',
      'K @t=0 high(metro1)',
      'K @t=0 wide(metro1.terminal)',
      'K @t=0 orbit(metro1.hotel,a=46)',
    ].join('\n'),
  }),
  Object.freeze({
    id: 'heldout-orchid-city',
    source: [
      'W seed=16243 u=m tod=dawn scope=region',
      'R stl(pop=120000,hs=30,sy=8,pz=3,dn=12) orchidcity',
      'P hs orchidcity.pavilion @-80,0,-20 s=36,18,20 label="Courtesan Pavilion"',
      'P hs orchidcity.florist @-42,0,-20 s=12,8,8 label="Orchid Florist"',
      'P tr orchidcity.orchids @-42,0,-12 n=8 label="Orchid Garden"',
      'C meiling @orchidcity.pavilion label="Mei-Ling"',
      'C chen @orchidcity.florist label="Chen Wei"',
      'C zhao @orchidcity.pavilion label="General Zhao"',
      'K @t=0 high(orchidcity)',
      'K @t=0 wide(orchidcity.pavilion)',
      'K @t=0 orbit(orchidcity.florist,a=28)',
      'K @t=0 close(meiling)',
    ].join('\n'),
  }),
]);

await mkdir(output, { recursive: true });
const registry = await loadRegistry();
const report = [];

for (const testCase of CASES) {
  const compiled = compileSpatialLang(testCase.source, registry, {
    presentationTour: true,
    presentationMaxShots: 20,
  });
  const storyboard = buildStoryboard(compiled.scene, { width: 512, height: 288, maxShots: 20 });
  const caseDirectory = resolve(output, testCase.id);
  await mkdir(caseDirectory, { recursive: true });
  await writeFile(resolve(caseDirectory, 'source.mcg'), compiled.canonicalSource + '\n', 'utf8');
  for (const [index, frame] of storyboard.frames.entries()) {
    const filename = `${String(index + 1).padStart(2, '0')}-${frame.operation}-${frame.target ?? 'world'}.png`
      .replace(/[^a-zA-Z0-9._-]/gu, '_');
    await writeFile(resolve(caseDirectory, filename), Buffer.from(frame.pngBase64, 'base64'));
  }
  const rule = compiled.resolutionManifest.rules.find((candidate) => candidate.code === 'stl');
  report.push({
    id: testCase.id,
    worldHash: compiled.worldHash,
    entities: compiled.scene.stats.entities,
    primitives: compiled.scene.stats.primitives,
    cameras: storyboard.frames.map(({
      operation,
      target,
      sha256,
      bytes,
      rasterization,
      visiblePrimitiveCount,
      hiddenPrimitiveCount,
      snapshotAudit,
    }) => ({
      operation,
      target,
      sha256,
      bytes,
      triangles: rasterization.triangles,
      pixelWrites: rasterization.pixelWrites,
      visiblePrimitiveCount,
      hiddenPrimitiveCount,
      snapshotAudit,
    })),
    roadPattern: rule?.roadPattern,
    roads: rule?.roads?.length ?? 0,
    accessRoads: rule?.roads?.filter((road) => road.kind === 'disclosure-access').length ?? 0,
    resourcePlan: compiled.resourcePlan.estimates,
  });
}

await writeFile(resolve(output, 'report.json'), JSON.stringify({ format: 'spatiallang-visual-regression', cases: report }, null, 2) + '\n', 'utf8');
const markdown = [
  '# SpatialLang visual-regression export',
  '',
  'These are deliberately varied evaluation inputs, not agent few-shots or training fixtures.',
  '',
  '| Case | Entities | Roads | Frames | Lowest object raster activity | Snapshot notices |',
  '| --- | ---: | ---: | ---: | ---: | --- |',
  ...report.map((entry) => {
    const coverages = entry.cameras.map((camera) => camera.snapshotAudit.objectPixelWriteRatio);
    const notices = [...new Set(entry.cameras.flatMap((camera) => camera.snapshotAudit.notices))].join(', ') || 'none';
    return `| ${entry.id} | ${entry.entities} | ${entry.roads} | ${entry.cameras.length} | ${Math.min(...coverages).toFixed(4)} | ${notices} |`;
  }),
  '',
  'See `report.json` for deterministic hashes, camera metrics, and per-frame rasterization data.',
  '',
].join('\n');
await writeFile(resolve(output, 'README.md'), markdown, 'utf8');
console.log(JSON.stringify({ output, cases: report.map(({ id, entities, cameras }) => ({ id, entities, frames: cameras.length })) }));
