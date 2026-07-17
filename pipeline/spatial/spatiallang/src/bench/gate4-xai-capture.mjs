import { mkdir, writeFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import {
  gate4Sha256,
  renderSemanticProseBaseline,
  runGate4CompressionBenchmark,
  verifyGate4Fixture,
} from './gate4-compression.mjs';
import {
  createXaiUsageEvidenceAdapter,
  GATE4_XAI_MODEL,
  tokenizeText,
  tokenTextSha256,
} from './gate4-tokenizers.mjs';

export const GATE4_XAI_ARTIFACT_FILES = Object.freeze({
  evidence: 'gate4-xai-token-evidence.json',
  report: 'gate4-xai-compression-report.json',
  certificate: 'gate4-xai-certificate.json',
});

function assertSecretFree(value, apiKey) {
  const serialized = JSON.stringify(value);
  if (typeof apiKey === 'string' && apiKey.length >= 8 && serialized.includes(apiKey)) {
    const error = new Error('Refusing to persist an artifact containing API key material');
    error.code = 'SECRET_LEAK_BLOCKED';
    throw error;
  }
  return serialized;
}

export async function captureGate4WithXai({
  fixture,
  registry,
  apiKey,
  model = GATE4_XAI_MODEL,
  tokenizerRevision = 'xai-tokenize-text-v1',
  fetchImpl = globalThis.fetch,
}) {
  if (model !== GATE4_XAI_MODEL) throw new Error('Gate 4 xAI capture is pinned to ' + GATE4_XAI_MODEL);
  const semantics = verifyGate4Fixture(fixture, registry);
  const source = semantics.canonicalSource;
  const prose = renderSemanticProseBaseline(fixture, semantics.snapshot);
  const sourceResult = await tokenizeText({ text: source, apiKey, model, fetchImpl });
  const proseResult = await tokenizeText({ text: prose, apiKey, model, fetchImpl });
  const measurementCore = [
    {
      label: 'spatiallang',
      textSha256: tokenTextSha256(source),
      bytes: Buffer.byteLength(source, 'utf8'),
      tokens: sourceResult.tokenCount,
      requestId: sourceResult.requestId,
    },
    {
      label: 'prose',
      textSha256: tokenTextSha256(prose),
      bytes: Buffer.byteLength(prose, 'utf8'),
      tokens: proseResult.tokenCount,
      requestId: proseResult.requestId,
    },
  ];
  const evidenceId =
    'gate4-xai-' +
    gate4Sha256({ fixture: fixture.id, version: fixture.version, model, tokenizerRevision, measurementCore })
      .slice('sha256:'.length, 'sha256:'.length + 20);
  const evidence = {
    format: 'spatiallang-xai-token-usage-evidence',
    formatVersion: '1.0.0',
    provider: 'xai',
    model,
    tokenizerRevision,
    evidenceId,
    method: 'xai-tokenizer',
    endpoint: '/v1/tokenize-text',
    fixture: {
      id: fixture.id,
      version: fixture.version,
      semanticDigest: semantics.semanticDigest,
    },
    measurements: measurementCore.map((item) => ({
      label: item.label,
      textSha256: item.textSha256,
      bytes: item.bytes,
      tokens: item.tokens,
      reference: item.requestId ?? evidenceId + ':' + item.label,
    })),
  };
  const report = await runGate4CompressionBenchmark({
    fixture,
    registry,
    tokenizerAdapter: createXaiUsageEvidenceAdapter(evidence),
  });
  assertSecretFree(evidence, apiKey);
  assertSecretFree(report, apiKey);
  return Object.freeze({
    evidence: Object.freeze(evidence),
    report,
    certificate: report.certificate,
  });
}

export async function writeGate4XaiArtifacts(capture, outputDirectory, apiKey = null) {
  const output = resolve(outputDirectory);
  await mkdir(output, { recursive: true });
  const artifacts = {
    [GATE4_XAI_ARTIFACT_FILES.evidence]: capture.evidence,
    [GATE4_XAI_ARTIFACT_FILES.report]: capture.report,
    [GATE4_XAI_ARTIFACT_FILES.certificate]: capture.certificate,
  };
  for (const [filename, value] of Object.entries(artifacts)) {
    assertSecretFree(value, apiKey);
    await writeFile(resolve(output, filename), JSON.stringify(value, null, 2) + '\n', 'utf8');
  }
  return Object.freeze({ output, files: Object.freeze(Object.keys(artifacts)) });
}

