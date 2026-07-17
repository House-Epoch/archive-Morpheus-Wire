import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { readFile } from 'node:fs/promises';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

import {
  assertMatrixInvariants,
  buildConformanceMatrix,
  canonicalEvidenceSha256,
  canonicalEvidenceText,
  loadRequirements,
  validateCapturedGate4Certificate,
  validateTargetTokenizerCertificate
} from '../scripts/v38-conformance.mjs';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const MATRIX_PATH = path.join(ROOT, 'spec', 'v38-conformance-matrix.json');
const DIGEST = `sha256:${'a'.repeat(64)}`;

test('conformance evidence hashes are stable across checkout line endings', () => {
  const lf = 'alpha\nbeta\n';
  const crlf = 'alpha\r\nbeta\r\n';
  assert.equal(canonicalEvidenceText(crlf), lf);
  assert.equal(canonicalEvidenceSha256(crlf), canonicalEvidenceSha256(lf));
  assert.notEqual(canonicalEvidenceSha256(lf), canonicalEvidenceSha256('alpha\nbeta'));
});

function targetTokenizerCertificate(overrides = {}) {
  return {
    format: 'spatiallang-target-tokenizer-certificate',
    formatVersion: '1.0.0',
    gate: 'GATE-4',
    measurement: 'forty-object-compression',
    realTargetTokenizer: true,
    targetModel: 'target-model-v1',
    tokenizer: {
      kind: 'target-model',
      provider: 'target-provider',
      implementation: 'target-tokenizer-sdk',
      version: '1.2.3',
      proxy: false
    },
    inputs: {
      sceneSha256: DIGEST,
      spatialLangSha256: DIGEST,
      proseBaselineSha256: DIGEST
    },
    metrics: {
      objectCount: 40,
      spatialLangTokens: 100,
      proseTokens: 250,
      compressionRatio: 2.5
    },
    ...overrides
  };
}

test('v3.8 roadmap phases preserve the authoritative section 15 order and OIds', async () => {
  const { manifest } = await loadRequirements({ rootDir: ROOT });
  assert.deepEqual(
    manifest.phases.map(({ id, mapPath, mapOId }) => ({ id, mapPath, mapOId })),
    [
      { id: 'phase-0', mapPath: '15.4.1', mapOId: 't6/ZCaM/C8nYz5nN1dq024KM' },
      { id: 'phase-1', mapPath: '15.4.2', mapOId: 'nHeqhlxAofOU3qnj8sMiGElO' },
      { id: 'phase-2', mapPath: '15.4.3', mapOId: 'muZUvpQETFjGDPOq3PxUxCc4' },
      { id: 'phase-3', mapPath: '15.4.4', mapOId: 'c49R/yJFKoYbFNKNyunly9rs' },
      { id: 'phase-4', mapPath: '15.4.5', mapOId: '9PQj4lihEeVsBBG0HeVZiEmK' },
      { id: 'continuous', mapPath: '15.4.6', mapOId: 'BzELPZ801GvTQ8v4yD2PacvV' },
      { id: 'horizon', mapPath: '15.5', mapOId: '231ntTgF/vGfYyT6n632+ph5' }
    ]
  );
  assert.equal(new Set(manifest.phases.flatMap(({ requirementIds }) => requirementIds)).size, manifest.requirements.length);
});

test('static conformance assessment is deterministic and does not confuse implementation with verification', async () => {
  const first = await buildConformanceMatrix({ rootDir: ROOT, runTests: false });
  const second = await buildConformanceMatrix({ rootDir: ROOT, runTests: false });
  assert.deepEqual(first, second);
  assert.equal(first.summary.statusCounts.verified, 0);
  assert.ok(first.requirements.some(({ assessment }) => assessment.status === 'implemented'));
  assert.ok(first.requirements.every(({ assessment }) => !assessment.verified));
});

test('checked-in matrix distinguishes verified gates from Gate 4 certification', async () => {
  const matrix = JSON.parse(await readFile(MATRIX_PATH, 'utf8'));
  assertMatrixInvariants(matrix);
  for (const gateId of ['GATE-1', 'GATE-2', 'GATE-3']) assert.equal(matrix.gates.find(({ id }) => id === gateId).status, 'verified');
  const gate1 = matrix.gates.find(({ id }) => id === 'GATE-1');
  const gate2 = matrix.gates.find(({ id }) => id === 'GATE-2');
  assert.equal(gate1.certificate.valid, true);
  assert.equal(gate1.certificate.claims.metrics.spatialLangTokens, 23);
  assert.equal(gate2.certificate.valid, true);
  assert.equal(gate2.certificate.claims.metrics.spatialLangTokens, 54);
  const gate4 = matrix.gates.find(({ id }) => id === 'GATE-4');
  assert.equal(gate4.status, 'empirical_pending');
  assert.equal(gate4.certificate.valid, false);
  assert.equal(gate4.certificate.claims.targetModel, 'grok-4.3');
  assert.equal(gate4.certificate.claims.metrics.spatialLangTokens, 30);
  assert.equal(gate4.certificate.claims.metrics.proseTokens, 3871);
  assert.equal(gate4.certificationBlockedReason, 'A valid real-target-tokenizer Gate 4 certificate is absent.');
  assert.equal(matrix.summary.certifiedGateCount, 0);
});

test('native Gate 4 capture certificate is rejected when its fixture is superseded', async () => {
  const { manifest } = await loadRequirements({ rootDir: ROOT });
  const specification = manifest.certificates.find(({ id }) => id === 'gate4-compression-target-tokenizer');
  const readJson = async (relativePath) => JSON.parse(await readFile(path.join(ROOT, relativePath), 'utf8'));
  const certificate = await readJson(specification.path);
  const artifacts = {
    evidence: await readJson(specification.evidencePath),
    report: await readJson(specification.reportPath),
    fixture: await readJson(specification.fixturePath)
  };
  const superseded = validateCapturedGate4Certificate(certificate, specification, artifacts);
  assert.equal(superseded.valid, false);
  assert.ok(superseded.errors.some((error) => /pinned fixture/.test(error)));

  const tampered = structuredClone(artifacts);
  tampered.evidence.measurements.find(({ label }) => label === 'spatiallang').tokens += 1;
  const rejected = validateCapturedGate4Certificate(certificate, specification, tampered);
  assert.equal(rejected.valid, false);
  assert.ok(rejected.errors.some((error) => /SpatialLang measurement/.test(error)));
});

test('Gate 4 validator rejects standalone self-attestation and proxy claims', () => {
  const specification = {
    gate: 'GATE-4',
    measurement: 'forty-object-compression',
    minimumObjectCount: 40
  };
  const selfAttested = validateTargetTokenizerCertificate(targetTokenizerCertificate(), specification);
  assert.equal(selfAttested.valid, false);
  assert.ok(selfAttested.errors.some((error) => /capture format/.test(error)));

  const proxy = targetTokenizerCertificate({
    tokenizer: {
      kind: 'target-model',
      provider: 'offline proxy',
      implementation: 'estimated-token-counter',
      version: '1.0.0',
      proxy: false
    }
  });
  const result = validateTargetTokenizerCertificate(proxy, specification);
  assert.equal(result.valid, false);
  assert.ok(result.errors.some((error) => /proxy or estimate|provider must be xai/.test(error)));
});

test('Gate 4 invariant rejects a forged certification without valid empirical evidence', async () => {
  const matrix = JSON.parse(await readFile(MATRIX_PATH, 'utf8'));
  const forged = structuredClone(matrix);
  const gate4 = forged.gates.find(({ id }) => id === 'GATE-4');
  gate4.status = 'certified';
  gate4.certificate.valid = false;
  assert.throws(() => assertMatrixInvariants(forged), /cannot be certified/);
});

test('generated v3.8 matrix is current', () => {
  const result = spawnSync(process.execPath, ['scripts/v38-conformance.mjs', '--check'], {
    cwd: ROOT,
    encoding: 'utf8',
    windowsHide: true,
    timeout: 120_000
  });
  assert.equal(result.status, 0, `${result.stdout}\n${result.stderr}`);
});
