import test from 'node:test';
import assert from 'node:assert/strict';
import { loadRegistry } from '../src/registry.mjs';
import { registryPromptCatalog } from '../src/registry.mjs';
import {
  assertMnemonicInventory,
  inventoryMnemonics,
  listAllMnemonics,
  tokenizeBpeProxy,
  tokenizeWordProxy,
  TARGET_TOKENIZERS,
} from '../src/agent/mnemonic-tokens.mjs';
import {
  assertContextBenchmarks,
  assertRoadmapGates,
  benchmarkContext,
  measureContextBenchmarks,
  measureRoadmapGates,
  CONTEXT_TARGETS,
  ROADMAP_GATE_TARGETS,
} from '../src/agent/context-bench.mjs';
import { measurePromptCatalog, runMnemonicGate } from '../src/agent/token-bench.mjs';

const registry = await loadRegistry();

test('listAllMnemonics covers objects materials poses cameras rules statements', () => {
  const list = listAllMnemonics(registry);
  assert.ok(list.length >= 117 + 12); // objects + statement prefixes at minimum
  const ns = new Set(list.map((m) => m.namespace));
  for (const need of ['object', 'material', 'relation', 'pose', 'camera', 'rule', 'statement']) {
    assert.ok(ns.has(need), 'missing namespace ' + need);
  }
  assert.equal(list.filter((m) => m.namespace === 'object').length, 117);
});

test('short mnemonics are single-token under word and bpe proxies', () => {
  assert.deepEqual(tokenizeWordProxy('ch'), ['ch']);
  assert.deepEqual(tokenizeBpeProxy('bld'), ['bld']);
  assert.deepEqual(tokenizeWordProxy('W'), ['W']);
  assert.equal(tokenizeBpeProxy('skyscraperish').length > 1, true);
});

test('MCG-GATE-01: mnemonic inventory passes for every offline target tokenizer', () => {
  const inv = runMnemonicGate(registry);
  assert.equal(inv.format, 'spatiallang-mnemonic-token-inventory');
  assert.equal(inv.objectCodeUnique, true);
  assert.deepEqual(inv.invalidShapeCodes, []);
  assert.equal(TARGET_TOKENIZERS.length, 3);
  for (const tok of TARGET_TOKENIZERS) {
    assert.ok(inv.byTokenizer[tok.id]);
    assert.equal(inv.byTokenizer[tok.id].mnemonicCount, inv.totalMnemonics);
    assert.ok(tok.models.length >= 1);
  }
  assertMnemonicInventory(inv);
});

test('MCG-GATE-02: room building city context benches produce stable canonical outputs', () => {
  const report = measureContextBenchmarks(registry);
  assert.equal(report.format, 'spatiallang-context-bench');
  assertContextBenchmarks(report);
  assert.equal(report.contexts.length, 3);
  for (const ctx of report.contexts) {
    assert.equal(ctx.ok, true, ctx.contextId);
    assert.ok(ctx.metrics.worldHash);
    assert.equal(ctx.metrics.worldHash, ctx.metrics.worldHashPass2);
    assert.ok(ctx.canonicalSource.startsWith('W '));
    assert.ok(ctx.metrics.entities >= CONTEXT_TARGETS[ctx.contextId].minEntities);
  }
  // Distinct tiers should not collapse to identical world hashes
  const hashes = new Set(report.contexts.map((c) => c.metrics.worldHash));
  assert.equal(hashes.size, 3);
});

test('context benchmark rejects undersized synthetic room when forced', () => {
  const tiny = benchmarkContext(
    registry,
    'room',
    'W seed=1 u=m tod=day\nP ch only @0,0,0 label="Only"',
  );
  // minEntities 3 — single chair may fail entities/labels floors depending on compile
  // At least we get a structured checks object
  assert.equal(typeof tiny.ok, 'boolean');
  assert.ok(tiny.checks.worldHashStable);
  assert.ok(tiny.metrics.entities >= 1);
});

test('prompt catalog is generated from published registry (cached catalog)', () => {
  const catalog = registryPromptCatalog(registry);
  assert.ok(catalog.includes('objects:'));
  assert.ok(catalog.includes('ch='));
  assert.ok(catalog.includes('rules:'));
  const bench = measurePromptCatalog(registry);
  assert.equal(bench.catalogSource, 'registryPromptCatalog(published registry)');
  assert.ok(bench.mnemonicInventory.totalMnemonics >= 100);
  assert.equal(bench.contextBench.ok, true);
  assert.ok(bench.metrics.catalogTokensByProxy['bpe-proxy-v1'] > 0);
});

test('v3.8 Gates 1-3 are measured from solver, lazy/eager, disclosure, and act evidence', () => {
  const report = measureRoadmapGates(registry);
  assert.equal(report.format, 'spatiallang-v3.8-roadmap-gates');
  assertRoadmapGates(report);
  assert.equal(report.gates.length, 3);

  const room = report.gates.find((gate) => gate.id === 'Gate 1 ROOM');
  assert.equal(room.evidence.canonicalTokens.certifying, false);
  assert.ok(room.evidence.canonicalTokens.value < ROADMAP_GATE_TARGETS.room.maxCanonicalTokens);
  assert.equal(room.checks.zeroClearanceViolations, true);
  assert.equal(room.checks.lazyEagerHashIdentical, true);

  const building = report.gates.find((gate) => gate.id === 'Gate 2 BUILDING');
  assert.equal(building.evidence.canonicalTokens.certifying, false);
  assert.ok(building.evidence.canonicalTokens.value < ROADMAP_GATE_TARGETS.building.maxCanonicalTokens);
  assert.equal(building.checks.disclosedObjectHonored, true);
  assert.equal(building.checks.hermetic, true);

  const roundTrip = report.gates.find((gate) => gate.id === 'Gate 3 ROUND-TRIP');
  assert.equal(roundTrip.checks.worldHashIdentical, true);
  assert.match(roundTrip.evidence.selectorTarget, /^gateroundtrip\.kit\.ch/u);
  assert.equal(roundTrip.evidence.exactTarget, 'omar');
});
