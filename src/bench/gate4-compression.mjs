import { createHash } from 'node:crypto';
import { readFile } from 'node:fs/promises';
import { compileSpatialLang } from '../mtl/compiler.mjs';
import { assertTokenizerAdapter, isSemver, tokenTextSha256 } from './gate4-tokenizers.mjs';

const SHA256 = /^sha256:[0-9a-f]{64}$/u;

function stableValue(value) {
  if (Array.isArray(value)) return value.map(stableValue);
  if (!value || typeof value !== 'object') return value;
  return Object.fromEntries(
    Object.keys(value)
      .sort()
      .filter((key) => value[key] !== undefined)
      .map((key) => [key, stableValue(value[key])]),
  );
}

export function stableGate4Json(value) {
  return JSON.stringify(stableValue(value));
}

export function gate4Sha256(value) {
  const text = typeof value === 'string' ? value : stableGate4Json(value);
  return 'sha256:' + createHash('sha256').update(text, 'utf8').digest('hex');
}

function rounded(value) {
  return Number(Number(value).toPrecision(12));
}

function vector(values) {
  return values.map(rounded);
}

export function buildSemanticSnapshot(scene, options = {}) {
  const primitivesByEntity = new Map();
  for (const primitive of scene.primitives) {
    const id = primitive.entityId ?? primitive.id;
    if (!primitivesByEntity.has(id)) primitivesByEntity.set(id, []);
    primitivesByEntity.get(id).push(primitive);
  }
  const entriesById = new Map((options.registry?.entries ?? []).map((entry) => [entry.id, entry]));
  const semanticEntities = options.entities ?? [];
  if (semanticEntities.length) {
    return semanticEntities
      .filter((entity) => primitivesByEntity.has(entity.id))
      .map((entity) => {
        const item = primitivesByEntity.get(entity.id)[0];
        const entry = entriesById.get(entity.semanticId);
        const size = entity.size ?? item.size;
        return {
          id: entity.id,
          semanticId: entity.semanticId,
          code: entry?.code ?? item.entityCode,
          role: item.role,
          shape: entry?.preview?.shape ?? item.shape,
          size: vector(size),
          // World-state positions use grounded base anchors; the historical
          // Gate 4 snapshot stores the representative envelope center.
          position: vector([entity.position[0], entity.position[1] + size[1] / 2, entity.position[2]]),
          rotation: vector(entity.rotation ?? [0, 0, 0]),
          scale: [1, 1, 1],
          color: entry?.preview?.color ?? item.color,
          opacity: rounded(item.opacity),
          wireframe: Boolean(item.wireframe),
        };
      })
      .sort((left, right) => left.id.localeCompare(right.id));
  }
  // Compatibility fallback for callers that only have Scene IR: still count
  // one semantic root rather than treating low-poly visual parts as objects.
  return [...primitivesByEntity.entries()]
    .map(([id, parts]) => {
      const item = parts[0];
      return {
        id,
        semanticId: item.semanticId,
        code: item.entityCode,
        role: item.role,
        shape: item.shape,
        size: vector(item.size),
        position: vector(item.position),
        rotation: vector(item.rotation),
        scale: vector(item.scale),
        color: item.color,
        opacity: rounded(item.opacity),
        wireframe: Boolean(item.wireframe),
      };
    })
    .sort((left, right) => left.id.localeCompare(right.id));
}

function semanticCounts(snapshot) {
  const counts = {};
  for (const item of snapshot) counts[item.semanticId] = (counts[item.semanticId] ?? 0) + 1;
  return Object.fromEntries(Object.entries(counts).sort(([left], [right]) => left.localeCompare(right)));
}

function proseVector(values) {
  return values.map((value) => String(value)).join(', ');
}

/** Exact, deterministic verbose baseline generated from the same semantic snapshot. */
export function renderSemanticProseBaseline(fixture, snapshot) {
  const lines = [
    'Create the following exact deterministic SpatialLang scene in meters.',
    'Use world seed ' +
      fixture.world.seed +
      ', time of day ' +
      fixture.world.timeOfDay +
      ', and preserve every identifier and transform listed below.',
    'The scene contains exactly ' + snapshot.length + ' semantic objects; do not add, remove, rename, or relocate any object.',
  ];
  for (const item of snapshot) {
    lines.push(
      'Entity ' +
        item.id +
        ' is catalog object ' +
        item.semanticId +
        ' with code ' +
        item.code +
        ', role ' +
        item.role +
        ', geometry ' +
        item.shape +
        ', size (' +
        proseVector(item.size) +
        '), center (' +
        proseVector(item.position) +
        '), rotation (' +
        proseVector(item.rotation) +
        '), scale (' +
        proseVector(item.scale) +
        '), color ' +
        item.color +
        ', opacity ' +
        item.opacity +
        ', and wireframe ' +
        item.wireframe +
        '.',
    );
  }
  return lines.join('\n');
}

export async function loadGate4Fixture(pathOrUrl) {
  return JSON.parse(await readFile(pathOrUrl, 'utf8'));
}

function assertFixtureShape(fixture) {
  if (fixture?.format !== 'spatiallang-gate4-semantic-fixture' || fixture.formatVersion !== '1.0.0') {
    throw new Error('Unsupported Gate 4 semantic fixture format');
  }
  if (!isSemver(fixture.version)) throw new Error('Gate 4 fixture version must be semantic version');
  if (typeof fixture.id !== 'string' || !fixture.id.startsWith('gate4.')) throw new Error('Gate 4 fixture requires a stable gate4.* ID');
  if (fixture.objectCount !== 40) throw new Error('Gate 4 fixture must declare exactly 40 objects');
  if (fixture.semanticProseVersion !== '1.0.0') throw new Error('Unsupported semantic prose template version');
  if (typeof fixture.spatialLangSource !== 'string' || !fixture.spatialLangSource.startsWith('W ')) {
    throw new Error('Gate 4 fixture requires canonical SpatialLang source');
  }
  if (!Number.isSafeInteger(fixture.world?.seed) || typeof fixture.world?.timeOfDay !== 'string') {
    throw new Error('Gate 4 fixture requires fixed world semantics');
  }
  if (!fixture.expected || !SHA256.test(fixture.expected.worldHash ?? '') || !SHA256.test(fixture.expected.semanticDigest ?? '')) {
    throw new Error('Gate 4 fixture requires pinned world and semantic SHA-256 values');
  }
}

export function verifyGate4Fixture(fixture, registry) {
  assertFixtureShape(fixture);
  const compiled = compileSpatialLang(fixture.spatialLangSource, registry);
  const snapshot = buildSemanticSnapshot(compiled.scene, {
    entities: compiled.worldState.entities,
    registry,
  });
  const counts = semanticCounts(snapshot);
  const semanticDigest = gate4Sha256(snapshot);
  const failures = [];
  if (compiled.canonicalSource !== fixture.spatialLangSource) failures.push('canonical-source');
  if (snapshot.length !== fixture.objectCount) failures.push('object-count');
  if ('sha256:' + compiled.worldHash !== fixture.expected.worldHash) failures.push('world-hash');
  if (semanticDigest !== fixture.expected.semanticDigest) failures.push('semantic-digest');
  if (stableGate4Json(counts) !== stableGate4Json(fixture.expected.semanticCounts)) failures.push('semantic-counts');
  if (compiled.scene.seed !== fixture.world.seed || compiled.scene.timeOfDay !== fixture.world.timeOfDay) failures.push('world-fields');
  if (failures.length) {
    const error = new Error('Gate 4 semantic fixture drift: ' + failures.join(', '));
    error.code = 'GATE4_FIXTURE_DRIFT';
    error.failures = failures;
    throw error;
  }
  return Object.freeze({
    valid: true,
    objectCount: snapshot.length,
    worldHash: fixture.expected.worldHash,
    semanticDigest,
    semanticCounts: Object.freeze(counts),
    snapshot: Object.freeze(snapshot),
    canonicalSource: compiled.canonicalSource,
  });
}

function roundMetric(value) {
  return Math.round(value * 1_000_000) / 1_000_000;
}

function buildCertificate({ fixture, semantics, tokenizer, source, prose, sourceTokens, proseTokens }) {
  const eligible = tokenizer.provider === 'xai' && tokenizer.certification.eligible === true;
  const ratio = roundMetric(proseTokens / sourceTokens);
  const reductionPercent = roundMetric((1 - sourceTokens / proseTokens) * 100);
  const base = {
    format: 'spatiallang-gate4-certificate',
    formatVersion: '1.0.0',
    status: eligible ? 'certified' : 'not-certified',
    headlineClaimAllowed: eligible,
    fixture: {
      id: fixture.id,
      version: fixture.version,
      objectCount: semantics.objectCount,
      semanticDigest: semantics.semanticDigest,
      worldHash: semantics.worldHash,
    },
    tokenizer: {
      id: tokenizer.id,
      provider: tokenizer.provider,
      model: tokenizer.model,
      tokenizerRevision: tokenizer.tokenizerRevision ?? null,
      mode: tokenizer.mode,
      evidenceId: tokenizer.evidenceId ?? null,
      authority: tokenizer.certification.authority,
    },
    exactTexts: {
      spatialLangSha256: tokenTextSha256(source),
      proseSha256: tokenTextSha256(prose),
    },
    measurements: {
      spatialLangTokens: sourceTokens,
      proseTokens,
      compressionRatio: ratio,
      tokenReductionPercent: reductionPercent,
    },
    blockers: eligible ? [] : [tokenizer.certification.blocker ?? 'TOKENIZER_NOT_CERTIFYING'],
    watermark: eligible ? null : 'DEVELOPMENT ESTIMATE — NOT CERTIFIED — DO NOT PITCH',
    headline: eligible
      ? 'For fixture ' + fixture.id + ', SpatialLang used ' + sourceTokens + ' tokens versus ' + proseTokens + ' prose tokens (' + ratio + 'x).'
      : null,
  };
  return Object.freeze({ ...base, stamp: gate4Sha256(base) });
}

export async function runGate4CompressionBenchmark({ fixture, registry, tokenizerAdapter }) {
  const tokenizer = assertTokenizerAdapter(tokenizerAdapter);
  const semantics = verifyGate4Fixture(fixture, registry);
  const source = semantics.canonicalSource;
  const prose = renderSemanticProseBaseline(fixture, semantics.snapshot);
  const sourceTokens = await tokenizer.count(source, { label: 'spatiallang', textSha256: tokenTextSha256(source) });
  const proseTokens = await tokenizer.count(prose, { label: 'prose', textSha256: tokenTextSha256(prose) });
  if (!Number.isSafeInteger(sourceTokens) || sourceTokens <= 0 || !Number.isSafeInteger(proseTokens) || proseTokens <= 0) {
    throw new Error('Gate 4 tokenizer counts must be positive safe integers');
  }
  const certificate = buildCertificate({
    fixture,
    semantics,
    tokenizer,
    source,
    prose,
    sourceTokens,
    proseTokens,
  });
  const report = {
    format: 'spatiallang-gate4-compression-report',
    formatVersion: '1.0.0',
    fixture: {
      id: fixture.id,
      version: fixture.version,
      stamp: gate4Sha256(fixture),
    },
    semantics: {
      valid: semantics.valid,
      objectCount: semantics.objectCount,
      worldHash: semantics.worldHash,
      semanticDigest: semantics.semanticDigest,
      semanticCounts: semantics.semanticCounts,
    },
    texts: {
      spatialLang: { bytes: Buffer.byteLength(source, 'utf8'), sha256: tokenTextSha256(source) },
      prose: { bytes: Buffer.byteLength(prose, 'utf8'), sha256: tokenTextSha256(prose) },
    },
    certificate,
  };
  return Object.freeze({ ...report, stamp: gate4Sha256(report) });
}
