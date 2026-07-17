import test from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { loadRegistry } from '../src/registry.mjs';
import {
  loadGate4Fixture,
  renderSemanticProseBaseline,
  runGate4CompressionBenchmark,
  verifyGate4Fixture,
} from '../src/bench/gate4-compression.mjs';
import {
  createInjectedXaiTokenizerAdapter,
  createProxyTokenizerAdapter,
  createXaiUsageEvidenceAdapter,
  tokenTextSha256,
} from '../src/bench/gate4-tokenizers.mjs';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const FIXTURE_PATH = resolve(ROOT, 'bench/fixtures/gate4-settlement-40.fixture.json');
const SCRIPT_PATH = resolve(ROOT, 'scripts/gate4-compression.mjs');
const registry = await loadRegistry();
const fixture = await loadGate4Fixture(FIXTURE_PATH);
const SHA256 = /^sha256:[0-9a-f]{64}$/u;

test('Gate 4 fixture pins exactly forty semantic objects and a stable solve', () => {
  const verified = verifyGate4Fixture(fixture, registry);
  assert.equal(verified.valid, true);
  assert.equal(verified.objectCount, 40);
  assert.equal(verified.worldHash, fixture.expected.worldHash);
  assert.equal(verified.semanticDigest, fixture.expected.semanticDigest);
  assert.deepEqual(verified.semanticCounts, {
    'module.city.plaza': 1,
    'module.city.road': 20,
    'prefab.building.house': 14,
    'prefab.building.skyscraper': 5,
  });
  assert.equal(new Set(verified.snapshot.map((item) => item.id)).size, 40);
});

test('all offline proxy measurements are deterministic and explicitly non-certifying', async () => {
  for (const id of ['char-proxy-v1', 'word-proxy-v1', 'bpe-proxy-v1']) {
    const adapter = createProxyTokenizerAdapter(id);
    const first = await runGate4CompressionBenchmark({ fixture, registry, tokenizerAdapter: adapter });
    const second = await runGate4CompressionBenchmark({ fixture, registry, tokenizerAdapter: adapter });
    assert.deepEqual(first, second);
    assert.equal(first.semantics.objectCount, 40);
    assert.equal(first.certificate.status, 'not-certified');
    assert.equal(first.certificate.headlineClaimAllowed, false);
    assert.equal(first.certificate.headline, null);
    assert.deepEqual(first.certificate.blockers, ['TOKENIZER_PROXY']);
    assert.match(first.certificate.watermark, /NOT CERTIFIED/u);
    assert.match(first.certificate.stamp, SHA256);
    assert.ok(first.certificate.measurements.compressionRatio > 1);
  }
});

test('an injected real-tokenizer adapter requires explicit xAI provenance', async () => {
  assert.throws(
    () =>
      createInjectedXaiTokenizerAdapter({
        model: 'grok-proxy',
        tokenizerRevision: 'test',
        evidenceId: 'test-evidence',
        countTokens: () => 1,
      }),
    /non-proxy xAI model/,
  );
  const adapter = createInjectedXaiTokenizerAdapter({
    model: 'grok-4.3',
    tokenizerRevision: 'fixture-revision-1',
    evidenceId: 'injected-test-attestation',
    countTokens(text) {
      return Math.max(1, text.split(/\s+/u).filter(Boolean).length);
    },
  });
  const report = await runGate4CompressionBenchmark({ fixture, registry, tokenizerAdapter: adapter });
  assert.equal(report.certificate.status, 'certified');
  assert.equal(report.certificate.headlineClaimAllowed, true);
  assert.match(report.certificate.headline, /SpatialLang used/u);
  assert.equal(report.certificate.tokenizer.provider, 'xai');
  assert.equal(report.certificate.tokenizer.evidenceId, 'injected-test-attestation');
});

test('captured xAI usage evidence is bound to the exact benchmark text hashes', async () => {
  const semantics = verifyGate4Fixture(fixture, registry);
  const source = semantics.canonicalSource;
  const prose = renderSemanticProseBaseline(fixture, semantics.snapshot);
  const evidence = {
    format: 'spatiallang-xai-token-usage-evidence',
    formatVersion: '1.0.0',
    provider: 'xai',
    model: 'grok-4.3',
    tokenizerRevision: 'fixture-revision-1',
    evidenceId: 'usage-evidence-test',
    method: 'xai-usage-delta',
    measurements: [
      {
        label: 'spatiallang',
        textSha256: tokenTextSha256(source),
        tokens: 24,
        reference: 'test-source-measurement',
      },
      {
        label: 'prose',
        textSha256: tokenTextSha256(prose),
        tokens: 1440,
        reference: 'test-prose-measurement',
      },
    ],
  };
  const adapter = createXaiUsageEvidenceAdapter(evidence);
  const report = await runGate4CompressionBenchmark({ fixture, registry, tokenizerAdapter: adapter });
  assert.equal(report.certificate.status, 'certified');
  assert.equal(report.certificate.measurements.spatialLangTokens, 24);
  assert.equal(report.certificate.measurements.proseTokens, 1440);
  await assert.rejects(() => adapter.count(source + '\n', { label: 'changed-source' }), /does not cover exact text hash/);
});

test('semantic fixture drift blocks measurement before any certificate is built', async () => {
  const drifted = structuredClone(fixture);
  drifted.expected.semanticDigest = 'sha256:' + '0'.repeat(64);
  await assert.rejects(
    () =>
      runGate4CompressionBenchmark({
        fixture: drifted,
        registry,
        tokenizerAdapter: createProxyTokenizerAdapter(),
      }),
    (error) => {
      assert.equal(error.code, 'GATE4_FIXTURE_DRIFT');
      assert.ok(error.failures.includes('semantic-digest'));
      return true;
    },
  );
});

test('CLI defaults to a non-certifying proxy and can enforce the certificate boundary', () => {
  const normal = spawnSync(process.execPath, [SCRIPT_PATH], { cwd: ROOT, encoding: 'utf8' });
  assert.equal(normal.status, 0, normal.stderr);
  const report = JSON.parse(normal.stdout);
  assert.equal(report.semantics.objectCount, 40);
  assert.equal(report.certificate.status, 'not-certified');
  assert.equal(report.certificate.headlineClaimAllowed, false);

  const required = spawnSync(process.execPath, [SCRIPT_PATH, '--require-certified'], {
    cwd: ROOT,
    encoding: 'utf8',
  });
  assert.equal(required.status, 2);
  assert.match(required.stderr, /not certified: TOKENIZER_PROXY/u);
  assert.equal(JSON.parse(required.stdout).certificate.status, 'not-certified');
});

