import test from 'node:test';
import assert from 'node:assert/strict';
import { compileSpatialLang } from '../src/mtl/compiler.mjs';
import { loadRegistry } from '../src/registry.mjs';
import {
  deserializeWorldState,
  hashWorldState,
  roundTripWorldHash,
  serializeWorldState,
  validateEntityProvenance,
} from '../src/world/world-state.mjs';
import { assertRegistryFrozen, editDistance, reviewRegistryFreeze } from '../src/registry/freeze.mjs';
import { generateValidatedScene } from '../src/agent-pipeline.mjs';
import { PRNG_ID } from '../src/pcg/prng.mjs';
import { readFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { dirname, resolve } from 'node:path';

const HEADER = 'W seed=17 u=m tod=day';
const registry = await loadRegistry();
const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');

test('compile emits serializable worldState with provenance', () => {
  const result = compileSpatialLang(
    [HEADER, 'R bld(rm=1,liv=1)^1 *', 'C ada @liv label="Ada"', 'P ch c1 @0,0,0 label="Chair"'].join('\n'),
    registry,
  );
  assert.equal(result.worldState.format, 'spatiallang-world-state');
  assert.equal(result.worldState.worldHash, result.worldHash);
  assert.ok(result.worldState.entities.length >= 2);
  const prov = validateEntityProvenance(result.worldState.entities);
  assert.equal(prov.ok, true, prov.issues.join(';'));
  const generated = result.worldState.entities.filter((e) => e.origin === 'generated');
  assert.ok(generated.length >= 1);
  assert.ok(generated.every((e) => e.ruleId != null));
  const cast = result.worldState.entities.find((e) => e.id === 'ada');
  assert.equal(cast.origin, 'cast');
});

test('deserializeWorldState preserves worldHash', () => {
  const result = compileSpatialLang([HEADER, 'P ch a @0,0,0 label="A"', 'P ch b @2,0,0 label="B"'].join('\n'), registry);
  const again = hashWorldState(deserializeWorldState(result.worldState));
  assert.equal(again, result.worldHash);
  assert.equal(serializeWorldState(deserializeWorldState(result.worldState)).worldHash, result.worldHash);
});

test('source→world→canonical→world round-trip helper', () => {
  const rt = roundTripWorldHash(
    compileSpatialLang,
    registry,
    [HEADER, 'R bld(rm=1,kit=1)^2 *', 'C nia @kit label="Nia"'].join('\n'),
  );
  assert.equal(rt.ok, true);
  assert.equal(rt.hash1, rt.hash2);
  assert.equal(rt.rehydrateAgrees, true);
});

test('tombstone non-reuse: deleted id cannot be re-placed (MCG305)', () => {
  const source = [
    HEADER,
    'P ch keep @0,0,0 label="Keep"',
    'P ch gone @2,0,0 label="Gone"',
    'D del gone',
    'P ch gone @3,0,0 label="Reuse"',
  ].join('\n');
  assert.throws(
    () => compileSpatialLang(source, registry),
    (err) => err.code === 'MCG305',
  );
});

test('editDistance and registry freeze review pass ND-008', () => {
  assert.equal(editDistance('ch', 'ch'), 0);
  assert.equal(editDistance('ch', 'cn'), 1);
  assert.equal(editDistance('bld', 'city'), 4);
  const report = reviewRegistryFreeze(registry);
  assert.equal(report.objectCount, 117);
  assert.equal(report.ok, true, JSON.stringify(report.issues));
  assertRegistryFrozen(report);
  assert.equal(report.tiers.primitive, 7);
  assert.equal(report.tiers.A, 37);
  assert.equal(report.tiers.B, 73);
  assert.ok(report.nearEditDistance1Count >= 0);
  assert.equal(PRNG_ID, 'SpatialLangPRNG-0.1.1');
});

test('PCG algorithms doc is published', async () => {
  const doc = await readFile(resolve(ROOT, 'spec/PCG_ALGORITHMS.md'), 'utf8');
  assert.match(doc, /SpatialLangPRNG-0\.1\.1/);
  assert.match(doc, /bld\(\)/);
  assert.match(doc, /city\(\)/);
  assert.match(doc, /Generated ID/);
});

test('agent pipeline never trusts model spatial query payloads', async () => {
  const clean = [
    HEADER,
    'P ch left @-2,0,0 label="L"',
    'P ch right @2,0,0 label="R"',
    'Q dist(left,right)',
  ].join('\n');
  const { compiled, queryPolicy, agent } = await generateValidatedScene({
    apiKey: 'test',
    prompt: 'two chairs',
    registry,
    traceId: 't-query',
    generate: async () => ({
      title: 'T',
      summary: 'S',
      source: clean,
      // Hostile: claim false spatial answers on the agent object
      queryResults: [{ query: 'dist', result: { distance: 0 } }],
      queries: [{ query: 'vis', result: { visible: false } }],
      spatialAnswers: ['ignore-me'],
      warnings: [],
      model: 'grok-4.3',
      responseId: 'r',
      usage: { inputTokens: 1, outputTokens: 1, totalTokens: 2, cachedTokens: 0, costUsdTicks: 1 },
      zeroDataRetention: true,
    }),
  });
  assert.equal(queryPolicy, 'engine-only');
  assert.equal(agent.queryPolicy, 'engine-only');
  assert.equal(agent.queryResults, undefined);
  assert.equal(agent.spatialAnswers, undefined);
  const dist = compiled.scene.queries.find((q) => q.query === 'dist');
  assert.ok(dist);
  const meters = dist.result.meters ?? dist.result.distance ?? dist.result.value;
  assert.ok(typeof meters === 'number' && meters > 3, JSON.stringify(dist.result));
});
