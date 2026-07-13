/**
 * Gate H / MCG-GATE-02 — room / building / city context benchmarks
 * with real canonical compile outputs (offline, deterministic).
 */

import { compileMapcog } from '../mtl/compiler.mjs';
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
  const pass1 = compileMapcog(src, registry);
  const canonical = pass1.canonicalSource;
  const pass2 = compileMapcog(canonical, registry);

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
    format: 'mapcog-context-bench',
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
