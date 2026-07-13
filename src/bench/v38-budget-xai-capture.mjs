import { createHash } from 'node:crypto';
import { mkdir, writeFile } from 'node:fs/promises';
import path from 'node:path';

import { ROADMAP_GATE_SOURCES, ROADMAP_GATE_TARGETS, measureRoadmapGates } from '../agent/context-bench.mjs';
import { compileSpatialLang } from '../mtl/compiler.mjs';
import { GATE4_XAI_MODEL, tokenizeText, tokenTextSha256 } from './gate4-tokenizers.mjs';

export const V38_BUDGET_CERTIFICATE_FILES = Object.freeze({
  room: 'gate1-room-target-tokenizer.json',
  building: 'gate2-building-target-tokenizer.json'
});

const BUDGET_CONFIG = Object.freeze({
  room: Object.freeze({
    gate: 'GATE-1',
    measurement: 'room-token-budget',
    roadmapGateId: 'Gate 1 ROOM',
    seed: 4471
  }),
  building: Object.freeze({
    gate: 'GATE-2',
    measurement: 'building-token-budget',
    roadmapGateId: 'Gate 2 BUILDING',
    seed: 7731
  })
});

function stableValue(value) {
  if (Array.isArray(value)) return value.map(stableValue);
  if (!value || typeof value !== 'object') return value;
  return Object.fromEntries(
    Object.keys(value)
      .sort()
      .filter((key) => value[key] !== undefined)
      .map((key) => [key, stableValue(value[key])])
  );
}

export function v38BudgetSha256(value) {
  const serialized = typeof value === 'string' ? value : JSON.stringify(stableValue(value));
  return `sha256:${createHash('sha256').update(serialized, 'utf8').digest('hex')}`;
}

function prefixedWorldHash(worldHash) {
  return String(worldHash).startsWith('sha256:') ? String(worldHash) : `sha256:${worldHash}`;
}

function assertSecretFree(value, apiKey) {
  const serialized = JSON.stringify(value);
  if (typeof apiKey === 'string' && apiKey.length >= 8 && serialized.includes(apiKey)) {
    const error = new Error('Refusing to persist an artifact containing API key material');
    error.code = 'SECRET_LEAK_BLOCKED';
    throw error;
  }
  return serialized;
}

function bindingForContext(registry, roadmapReport, contextId) {
  const config = BUDGET_CONFIG[contextId];
  if (!config) throw new Error(`Unknown v3.8 budget context ${contextId}`);
  const declaredSource = ROADMAP_GATE_SOURCES[contextId];
  const eager = compileSpatialLang(declaredSource, registry, { solveMode: 'eager' });
  const lazy = compileSpatialLang(declaredSource, registry, { solveMode: 'lazy' });
  const roadmapGate = roadmapReport.gates.find(({ id }) => id === config.roadmapGateId);
  if (!roadmapGate) throw new Error(`Missing roadmap solver evidence for ${config.roadmapGateId}`);
  const assertions = Object.fromEntries(
    Object.entries(roadmapGate.checks).filter(([name]) => name !== 'underTokenBudgetProxy')
  );
  const solve = {
    seed: config.seed,
    eagerWorldHash: prefixedWorldHash(eager.worldHash),
    lazyWorldHash: prefixedWorldHash(lazy.worldHash),
    worldHashIdentical: eager.worldHash === lazy.worldHash,
    canonicalIdentical: eager.canonicalSource === lazy.canonicalSource,
    assertions,
    assertionDigest: v38BudgetSha256(assertions),
    passed: Object.values(assertions).every(Boolean) && eager.worldHash === lazy.worldHash && eager.canonicalSource === lazy.canonicalSource
  };
  return Object.freeze({
    contextId,
    gate: config.gate,
    measurement: config.measurement,
    maxTokensExclusive: ROADMAP_GATE_TARGETS[contextId].maxCanonicalTokens,
    canonicalSource: eager.canonicalSource,
    source: Object.freeze({
      contextId,
      declaredSourceSha256: tokenTextSha256(declaredSource),
      canonicalSourceSha256: tokenTextSha256(eager.canonicalSource),
      canonicalSourceBytes: Buffer.byteLength(eager.canonicalSource, 'utf8')
    }),
    solve: Object.freeze(solve)
  });
}

export function buildV38BudgetBindings(registry) {
  const roadmapReport = measureRoadmapGates(registry);
  return Object.freeze({
    room: bindingForContext(registry, roadmapReport, 'room'),
    building: bindingForContext(registry, roadmapReport, 'building')
  });
}

function buildCertificate(binding, tokenResult, { tokenizerRevision, model }) {
  const tokens = tokenResult.tokenCount;
  const budgetPassed = Number.isSafeInteger(tokens) && tokens > 0 && tokens < binding.maxTokensExclusive;
  const hasRequestReference = typeof tokenResult.requestId === 'string' && tokenResult.requestId.length >= 3;
  const eligible = binding.solve.passed && budgetPassed && hasRequestReference;
  const blockers = [];
  if (!binding.solve.passed) blockers.push('SOLVER_ASSERTIONS_FAILED');
  if (!budgetPassed) blockers.push('TOKEN_BUDGET_EXCEEDED');
  if (!hasRequestReference) blockers.push('TOKENIZER_REQUEST_REFERENCE_MISSING');
  const base = {
    format: 'spatiallang-v38-budget-certificate',
    formatVersion: '1.0.0',
    gate: binding.gate,
    measurement: binding.measurement,
    status: eligible ? 'certified' : 'not-certified',
    realTargetTokenizer: true,
    targetModel: model,
    tokenizer: {
      kind: 'target-model',
      provider: 'xai',
      implementation: '/v1/tokenize-text',
      version: tokenizerRevision,
      proxy: false,
      requestId: tokenResult.requestId ?? null
    },
    source: binding.source,
    solve: binding.solve,
    budget: {
      maxTokensExclusive: binding.maxTokensExclusive,
      spatialLangTokens: tokens,
      passed: budgetPassed
    },
    blockers,
    watermark: eligible ? null : 'NOT CERTIFIED',
    headline: eligible
      ? `${binding.gate} ${binding.source.contextId} canonical source used ${tokens} target-model tokens (<${binding.maxTokensExclusive}).`
      : null
  };
  return Object.freeze({ ...base, stamp: v38BudgetSha256(base) });
}

export async function captureV38BudgetCertificates({
  registry,
  apiKey,
  model = GATE4_XAI_MODEL,
  tokenizerRevision = 'xai-tokenize-text-v1',
  fetchImpl = globalThis.fetch
}) {
  if (!registry) throw new Error('captureV38BudgetCertificates requires a registry');
  if (model !== GATE4_XAI_MODEL) throw new Error(`v3.8 budget capture is pinned to ${GATE4_XAI_MODEL}`);
  if (typeof tokenizerRevision !== 'string' || tokenizerRevision.trim() === '') throw new Error('tokenizerRevision is required');
  const bindings = buildV38BudgetBindings(registry);
  const certificates = {};
  for (const contextId of ['room', 'building']) {
    const binding = bindings[contextId];
    const tokenResult = await tokenizeText({
      text: binding.canonicalSource,
      apiKey,
      model,
      fetchImpl
    });
    certificates[contextId] = buildCertificate(binding, tokenResult, { tokenizerRevision, model });
  }
  assertSecretFree(certificates, apiKey);
  return Object.freeze({
    format: 'spatiallang-v38-budget-capture',
    formatVersion: '1.0.0',
    model,
    tokenizerRevision,
    certificates: Object.freeze(certificates)
  });
}

export async function writeV38BudgetCertificates(capture, outputDirectory, apiKey = null) {
  const output = path.resolve(outputDirectory);
  await mkdir(output, { recursive: true });
  const files = [];
  for (const contextId of ['room', 'building']) {
    const filename = V38_BUDGET_CERTIFICATE_FILES[contextId];
    const certificate = capture.certificates[contextId];
    assertSecretFree(certificate, apiKey);
    await writeFile(path.join(output, filename), `${JSON.stringify(certificate, null, 2)}\n`, 'utf8');
    files.push(filename);
  }
  return Object.freeze({ output, files: Object.freeze(files) });
}
