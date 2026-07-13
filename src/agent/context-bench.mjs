/**
 * Gate H / MCG-GATE-02 — room / building / city context benchmarks
 * with real canonical compile outputs (offline, deterministic).
 */

import { compileSpatialLang } from '../mtl/compiler.mjs';
import { AGENT_EXAMPLES } from './examples.mjs';
import { estimateTokens } from './token-bench.mjs';

/** Context tiers and acceptance floors for the low-RAM reference profile. */
export const CONTEXT_TARGETS = {
  room: {
    id: 'room',
    description: 'Single-room explicit furniture scene',
    minEntities: 3,
    minLabels: 3,
    minCameras: 1,
    maxSourceBytes: 2048,
  },
  building: {
    id: 'building',
    description: 'Multi-story bld() with cast and auto cameras',
    minEntities: 8,
    minLabels: 2,
    minCameras: 2,
    maxSourceBytes: 4096,
  },
  city: {
    id: 'city',
    description: 'city() settlement with aerial cameras',
    minEntities: 12,
    minLabels: 1,
    minCameras: 1,
    maxSourceBytes: 4096,
  },
};

/** Locked v3.8 roadmap gates. Proxy token counts are development evidence only. */
export const ROADMAP_GATE_TARGETS = Object.freeze({
  room: Object.freeze({ maxCanonicalTokens: 150 }),
  building: Object.freeze({ maxCanonicalTokens: 800 }),
});

export const ROADMAP_GATE_SOURCES = Object.freeze({
  room: [
    'W seed=4471 u=m tod=day scope=room',
    'R rom(type=bth) gateroom',
  ].join('\n'),
  building: [
    'W seed=7731 u=m tod=day scope=building',
    'R hs(bth=1,kit=1,liv=1,rm=2) gatebuilding *',
    'P sy gatebuilding.disclosure @2,0,2 label="Disclosed Landmark"',
  ].join('\n'),
  roundTrip: [
    'W seed=4471 u=m tod=day scope=building',
    'R hs(bth=1,kit=1,liv=1,rm=1) gateroundtrip *',
    'C ada @gateroundtrip.kit label="Ada"',
    'C omar @gateroundtrip.liv label="Omar"',
    'A @t=0 ada face=omar sit=gateroundtrip.kit.ch* ; omar pose=idle',
    'K @t=0 close(ada)',
  ].join('\n'),
});

function exampleSource(id) {
  const ex = AGENT_EXAMPLES.find((e) => e.id === id);
  if (!ex) throw new Error('Missing agent example for context ' + id);
  return ex.source;
}

/**
 * Run one context benchmark: compile, recompile canonical, measure.
 */
export function benchmarkContext(registry, contextId, source = null) {
  const target = CONTEXT_TARGETS[contextId];
  if (!target) throw new Error('Unknown context ' + contextId);
  const src = source ?? exampleSource(contextId);
  const pass1 = compileSpatialLang(src, registry);
  const canonical = pass1.canonicalSource;
  const pass2 = compileSpatialLang(canonical, registry);

  const entities = pass1.resolutionManifest?.entities?.length ?? pass1.scene?.stats?.entities ?? 0;
  const labels = pass1.scene?.labels?.length ?? 0;
  const cameras = pass1.scene?.cameras?.length ?? 0;
  const primitives = pass1.scene?.primitives?.length ?? 0;
  const sourceBytes = Buffer.byteLength(src, 'utf8');
  const canonicalBytes = Buffer.byteLength(canonical, 'utf8');

  const checks = {
    entities: entities >= target.minEntities,
    labels: labels >= target.minLabels,
    cameras: cameras >= target.minCameras,
    sourceBytes: sourceBytes <= target.maxSourceBytes,
    worldHashStable: pass1.worldHash === pass2.worldHash,
    canonicalIdempotent: pass2.canonicalSource === canonical,
    rRulesPreserved: !/R\s+\w+/.test(src) || /R\s+\w+/.test(canonical),
  };
  const ok = Object.values(checks).every(Boolean);

  return {
    contextId,
    description: target.description,
    ok,
    checks,
    targets: target,
    metrics: {
      sourceBytes,
      canonicalBytes,
      sourceTokensProxy: estimateTokens(src),
      canonicalTokensProxy: estimateTokens(canonical),
      entities,
      labels,
      cameras,
      primitives,
      worldHash: pass1.worldHash,
      worldHashPass2: pass2.worldHash,
      generatedIds: (pass1.resolutionManifest?.entities || []).filter((e) => e.origin === 'generated').length,
    },
    canonicalSource: canonical,
  };
}

/**
 * Full GATE-02 report for room, building, and city.
 */
export function measureContextBenchmarks(registry) {
  const contexts = ['room', 'building', 'city'].map((id) => benchmarkContext(registry, id));
  const ok = contexts.every((c) => c.ok);
  return {
    format: 'spatiallang-context-bench',
    formatVersion: '0.1.1',
    registryId: registry.id + '@' + registry.version,
    offline: true,
    ok,
    contexts,
    summary: {
      allPassed: ok,
      worldHashes: Object.fromEntries(contexts.map((c) => [c.contextId, c.metrics.worldHash])),
      entityCounts: Object.fromEntries(contexts.map((c) => [c.contextId, c.metrics.entities])),
      meanSourceTokens:
        contexts.reduce((s, c) => s + c.metrics.sourceTokensProxy, 0) / contexts.length,
      meanCanonicalTokens:
        contexts.reduce((s, c) => s + c.metrics.canonicalTokensProxy, 0) / contexts.length,
    },
  };
}

export function assertContextBenchmarks(report) {
  if (!report?.ok) {
    const bad = (report?.contexts || []).filter((c) => !c.ok).map((c) => c.contextId + ':' + JSON.stringify(c.checks));
    throw new Error('Context benchmarks failed: ' + bad.join(' | '));
  }
  return true;
}

function gateResult(id, checks, evidence) {
  return {
    id,
    passed: Object.values(checks).every(Boolean),
    checks,
    evidence,
  };
}

/**
 * Measure the falsifiable v3.8 Gates 1-3 against engine outputs.
 *
 * Token numbers in this report deliberately carry `certifying: false`: they
 * are useful during development, but only a target-model tokenizer artifact
 * can turn the corresponding token check into publishable evidence.
 */
export function measureRoadmapGates(registry) {
  const roomEager = compileSpatialLang(ROADMAP_GATE_SOURCES.room, registry, { solveMode: 'eager' });
  const roomLazy = compileSpatialLang(ROADMAP_GATE_SOURCES.room, registry, { solveMode: 'lazy' });
  const roomRule = roomEager.resolutionManifest.rules.find((rule) => rule.code === 'rom');
  const roomAssertions = roomRule?.gateAssertions?.gate1;
  const roomTokens = estimateTokens(roomEager.canonicalSource);
  const gate1 = gateResult('Gate 1 ROOM', {
    seededSolvePassed: roomAssertions?.passed === true,
    integerGrid: roomAssertions?.integerGrid === true,
    zeroOverlap: roomAssertions?.zeroOverlap === true,
    zeroClearanceViolations: roomAssertions?.zeroClearanceViolations === true,
    underTokenBudgetProxy: roomTokens < ROADMAP_GATE_TARGETS.room.maxCanonicalTokens,
    lazyEagerHashIdentical: roomLazy.worldHash === roomEager.worldHash,
    lazyEagerCanonicalIdentical: roomLazy.canonicalSource === roomEager.canonicalSource,
  }, {
    seed: 4471,
    canonicalTokens: { value: roomTokens, tokenizer: 'offline-proxy', certifying: false },
    worldHash: roomEager.worldHash,
    violations: roomAssertions?.violations ?? ['missing Gate 1 assertions'],
  });

  const buildingEager = compileSpatialLang(ROADMAP_GATE_SOURCES.building, registry, { solveMode: 'eager' });
  const buildingLazy = compileSpatialLang(ROADMAP_GATE_SOURCES.building, registry, { solveMode: 'lazy' });
  const buildingRule = buildingEager.resolutionManifest.rules.find((rule) => rule.code === 'hs');
  const buildingAssertions = buildingRule?.gateAssertions?.gate2;
  const disclosureId = 'gatebuilding.disclosure';
  const disclosed = buildingEager.worldState.entities.find((entity) => entity.id === disclosureId);
  const buildingTokens = estimateTokens(buildingEager.canonicalSource);
  const gate2 = gateResult('Gate 2 BUILDING', {
    floorplanPassed: buildingAssertions?.passed === true,
    kitLivAdjacency: buildingAssertions?.kitLivPreferred === true,
    wetWallCheck: buildingAssertions?.wetWallClustered === true,
    bathNeverOpensToKitchen: buildingAssertions?.bathNeverOpensToKitchen === true,
    disclosedObjectHonored: buildingRule?.disclosures?.includes(disclosureId) === true && disclosed?.origin === 'explicit',
    hermetic: buildingRule?.hermetic === true && buildingEager.scene.hermetic?.default === true,
    noImplicitDependencies: buildingEager.scene.hermetic?.dependencies?.length === 0,
    lazyOrderHashIdentical: buildingLazy.worldHash === buildingEager.worldHash,
    underTokenBudgetProxy: buildingTokens < ROADMAP_GATE_TARGETS.building.maxCanonicalTokens,
  }, {
    seed: 7731,
    canonicalTokens: { value: buildingTokens, tokenizer: 'offline-proxy', certifying: false },
    disclosureId,
    disclosurePosition: buildingEager.scene.anchorPositions[disclosureId] ?? null,
    worldHash: buildingEager.worldHash,
    violations: buildingAssertions?.violations ?? ['missing Gate 2 assertions'],
  });

  const first = compileSpatialLang(ROADMAP_GATE_SOURCES.roundTrip, registry, { solveMode: 'eager' });
  const second = compileSpatialLang(first.canonicalSource, registry, { solveMode: 'eager' });
  const adaRelations = first.scene.relations.filter((relation) => relation.source === 'ada');
  const selectorTarget = adaRelations.find((relation) => relation.code === 'sit')?.target ?? null;
  const exactTarget = adaRelations.find((relation) => relation.code === 'face')?.target ?? null;
  const gate3 = gateResult('Gate 3 ROUND-TRIP', {
    worldHashIdentical: first.worldHash === second.worldHash,
    canonicalIdempotent: first.canonicalSource === second.canonicalSource,
    selectorResolved: typeof selectorTarget === 'string' && selectorTarget.startsWith('gateroundtrip.kit.ch'),
    realIdResolved: exactTarget === 'omar',
    actsRetained: first.scene.timeline.frames.some((frame) => frame.actors.some((actor) => actor.id === 'ada')),
  }, {
    worldHash: first.worldHash,
    selectorTarget,
    exactTarget,
    canonicalSource: first.canonicalSource,
  });

  const gates = [gate1, gate2, gate3];
  return {
    format: 'spatiallang-v3.8-roadmap-gates',
    formatVersion: '3.8.0',
    registryId: registry.id + '@' + registry.version,
    gates,
    passed: gates.every((gate) => gate.passed),
    empiricalNote: 'Proxy token counts are non-certifying; Gate 4 requires a real target-model tokenizer certificate.',
  };
}

export function assertRoadmapGates(report) {
  const failed = (report?.gates ?? []).filter((gate) => !gate.passed);
  if (!report?.passed || failed.length > 0) {
    throw new Error('v3.8 roadmap gates failed: ' + failed.map((gate) => gate.id + ':' + JSON.stringify(gate.checks)).join(' | '));
  }
  return true;
}
