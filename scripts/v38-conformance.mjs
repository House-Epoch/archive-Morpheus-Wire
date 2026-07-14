#!/usr/bin/env node

import { createHash } from 'node:crypto';
import { spawn } from 'node:child_process';
import {
  access,
  mkdir,
  readFile,
  writeFile
} from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const SCRIPT_PATH = fileURLToPath(import.meta.url);
const DEFAULT_ROOT = path.resolve(path.dirname(SCRIPT_PATH), '..');
const DEFAULT_REQUIREMENTS = 'spec/v38-conformance-requirements.json';
const DEFAULT_OUTPUT = 'spec/v38-conformance-matrix.json';
const GENERATOR_VERSION = '1.0.1';
const STATUS_ORDER = ['missing', 'implemented', 'verified', 'empirical_pending', 'deferred', 'certified'];
const SHA256_PATTERN = /^sha256:[0-9a-f]{64}$/;

function sha256(value) {
  return `sha256:${createHash('sha256').update(value).digest('hex')}`;
}

/** Canonicalize repository text so evidence is stable across Git EOL modes. */
export function canonicalEvidenceText(value) {
  const text = Buffer.isBuffer(value) ? value.toString('utf8') : String(value);
  return text.replace(/\r\n?/gu, '\n');
}

export function canonicalEvidenceSha256(value) {
  return sha256(canonicalEvidenceText(value));
}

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

function stableSha256(value) {
  return sha256(JSON.stringify(stableValue(value)));
}

function asPosix(relativePath) {
  return relativePath.replaceAll('\\', '/');
}

function assertSafeRelativePath(relativePath, label = 'evidence path') {
  if (typeof relativePath !== 'string' || relativePath.length === 0) {
    throw new Error(`${label} must be a non-empty string`);
  }
  const normalized = asPosix(relativePath);
  if (path.isAbsolute(relativePath) || normalized === '..' || normalized.startsWith('../') || normalized.includes('/../')) {
    throw new Error(`${label} must stay below the repository root: ${relativePath}`);
  }
  return normalized;
}

function absoluteEvidencePath(rootDir, relativePath) {
  const safePath = assertSafeRelativePath(relativePath);
  const absolutePath = path.resolve(rootDir, safePath);
  const relative = path.relative(rootDir, absolutePath);
  if (relative.startsWith('..') || path.isAbsolute(relative)) {
    throw new Error(`Evidence path escapes repository root: ${relativePath}`);
  }
  return absolutePath;
}

async function fileExists(filePath) {
  try {
    await access(filePath);
    return true;
  } catch {
    return false;
  }
}

function assertUnique(items, label) {
  const seen = new Set();
  for (const item of items) {
    if (seen.has(item)) throw new Error(`Duplicate ${label}: ${item}`);
    seen.add(item);
  }
}

function assertAllowedKeys(object, allowed, label, errors) {
  if (!object || typeof object !== 'object' || Array.isArray(object)) return;
  for (const key of Object.keys(object)) {
    if (!allowed.includes(key)) errors.push(`${label}.${key} is not allowed`);
  }
}

export async function loadRequirements({ rootDir = DEFAULT_ROOT, requirementsPath = DEFAULT_REQUIREMENTS } = {}) {
  const safePath = assertSafeRelativePath(requirementsPath, 'requirements path');
  const raw = await readFile(absoluteEvidencePath(rootDir, safePath), 'utf8');
  const manifest = JSON.parse(raw);

  if (manifest.format !== 'spatiallang-v38-conformance-requirements') {
    throw new Error(`Unexpected requirements format: ${manifest.format ?? '<missing>'}`);
  }
  if (!Array.isArray(manifest.phases) || !Array.isArray(manifest.requirements) || !Array.isArray(manifest.gates)) {
    throw new Error('Requirements manifest must declare phases, requirements, and gates arrays');
  }

  assertUnique(manifest.phases.map(({ id }) => id), 'phase id');
  assertUnique(manifest.requirements.map(({ id }) => id), 'requirement id');
  assertUnique(manifest.gates.map(({ id }) => id), 'gate id');
  assertUnique((manifest.certificates ?? []).map(({ id }) => id), 'certificate id');

  const phaseIds = new Set(manifest.phases.map(({ id }) => id));
  const requirementIds = new Set(manifest.requirements.map(({ id }) => id));
  const certificateIds = new Set((manifest.certificates ?? []).map(({ id }) => id));
  const phaseReferences = [];

  for (const phase of manifest.phases) {
    if (!Array.isArray(phase.requirementIds)) throw new Error(`Phase ${phase.id} lacks requirementIds`);
    for (const requirementId of phase.requirementIds) {
      if (!requirementIds.has(requirementId)) throw new Error(`Phase ${phase.id} references unknown requirement ${requirementId}`);
      phaseReferences.push(requirementId);
    }
  }
  assertUnique(phaseReferences, 'phase requirement reference');
  for (const requirementId of requirementIds) {
    if (!phaseReferences.includes(requirementId)) throw new Error(`Requirement ${requirementId} is absent from the phase plan`);
  }

  for (const requirement of manifest.requirements) {
    if (!phaseIds.has(requirement.phase)) throw new Error(`Requirement ${requirement.id} references unknown phase ${requirement.phase}`);
    if (requirement.empiricalCertificate && !certificateIds.has(requirement.empiricalCertificate)) {
      throw new Error(`Requirement ${requirement.id} references unknown certificate ${requirement.empiricalCertificate}`);
    }
    for (const evidence of [...(requirement.implementation ?? []), ...(requirement.verification ?? [])]) {
      assertSafeRelativePath(evidence.path, `${requirement.id} evidence path`);
      if (!Array.isArray(evidence.markers)) throw new Error(`${requirement.id} evidence ${evidence.path} lacks markers`);
    }
  }

  for (const gate of manifest.gates) {
    for (const requirementId of gate.requirementIds ?? []) {
      if (!requirementIds.has(requirementId)) throw new Error(`Gate ${gate.id} references unknown requirement ${requirementId}`);
    }
    if (gate.certificateId && !certificateIds.has(gate.certificateId)) {
      throw new Error(`Gate ${gate.id} references unknown certificate ${gate.certificateId}`);
    }
  }

  for (const certificate of manifest.certificates ?? []) {
    assertSafeRelativePath(certificate.path, `${certificate.id} certificate path`);
    for (const companionKey of ['evidencePath', 'reportPath', 'fixturePath']) {
      if (certificate[companionKey]) assertSafeRelativePath(certificate[companionKey], `${certificate.id} ${companionKey}`);
    }
  }

  return { manifest, raw, path: safePath };
}

export function validateBudgetTargetTokenizerCertificate(certificate, specification, artifacts = {}) {
  const errors = [];
  const binding = artifacts.budgetBinding;
  const positiveInteger = (value) => Number.isSafeInteger(value) && value > 0;
  if (!certificate || typeof certificate !== 'object' || Array.isArray(certificate)) {
    return { valid: false, errors: ['certificate must be a JSON object'] };
  }

  assertAllowedKeys(certificate, ['format', 'formatVersion', 'gate', 'measurement', 'status', 'realTargetTokenizer', 'targetModel', 'tokenizer', 'source', 'solve', 'budget', 'blockers', 'watermark', 'headline', 'stamp'], 'certificate', errors);
  if (certificate.format !== 'spatiallang-v38-budget-certificate') errors.push('certificate.format is not the v3.8 budget capture format');
  if (certificate.formatVersion !== '1.0.0') errors.push('certificate.formatVersion is invalid');
  if (certificate.gate !== specification.gate) errors.push(`certificate.gate must be ${specification.gate}`);
  if (certificate.measurement !== specification.measurement) errors.push(`certificate.measurement must be ${specification.measurement}`);
  if (certificate.status !== 'certified') errors.push('certificate.status must be certified');
  if (certificate.realTargetTokenizer !== true) errors.push('certificate.realTargetTokenizer must be true');
  if (certificate.targetModel !== specification.targetModel) errors.push(`certificate.targetModel must be ${specification.targetModel}`);
  if (!Array.isArray(certificate.blockers) || certificate.blockers.length !== 0) errors.push('certificate.blockers must be empty');
  if (certificate.watermark !== null) errors.push('certificate.watermark must be null');

  const certificateBase = { ...certificate };
  delete certificateBase.stamp;
  if (!SHA256_PATTERN.test(certificate.stamp ?? '') || certificate.stamp !== stableSha256(certificateBase)) {
    errors.push('certificate.stamp does not match the certificate body');
  }

  const tokenizer = certificate.tokenizer;
  if (!tokenizer || typeof tokenizer !== 'object' || Array.isArray(tokenizer)) {
    errors.push('certificate.tokenizer is required');
  } else {
    assertAllowedKeys(tokenizer, ['kind', 'provider', 'implementation', 'version', 'proxy', 'requestId'], 'certificate.tokenizer', errors);
    if (tokenizer.kind !== 'target-model') errors.push('certificate.tokenizer.kind must be target-model');
    if (tokenizer.provider !== 'xai') errors.push('certificate.tokenizer.provider must be xai');
    if (tokenizer.implementation !== '/v1/tokenize-text') errors.push('certificate tokenizer must use /v1/tokenize-text');
    if (typeof tokenizer.version !== 'string' || tokenizer.version.trim() === '') errors.push('certificate tokenizer version is required');
    if (tokenizer.proxy !== false) errors.push('certificate.tokenizer.proxy must be false');
    if (typeof tokenizer.requestId !== 'string' || !/^[A-Za-z0-9._:-]{3,160}$/u.test(tokenizer.requestId)) errors.push('certificate tokenizer requestId is required');
    if (/proxy|offline|estim(?:ate|ated|ator)|approxim/i.test(Object.values(tokenizer).join(' '))) errors.push('certificate tokenizer provenance describes a proxy or estimate');
  }

  const source = certificate.source;
  if (!source || typeof source !== 'object' || Array.isArray(source)) {
    errors.push('certificate.source is required');
  } else {
    assertAllowedKeys(source, ['contextId', 'declaredSourceSha256', 'canonicalSourceSha256', 'canonicalSourceBytes'], 'certificate.source', errors);
    if (source.contextId !== specification.contextId) errors.push(`certificate.source.contextId must be ${specification.contextId}`);
    if (!SHA256_PATTERN.test(source.declaredSourceSha256 ?? '')) errors.push('certificate declared source hash is invalid');
    if (!SHA256_PATTERN.test(source.canonicalSourceSha256 ?? '')) errors.push('certificate canonical source hash is invalid');
    if (!positiveInteger(source.canonicalSourceBytes)) errors.push('certificate canonical source bytes must be positive');
  }

  const solve = certificate.solve;
  if (!solve || typeof solve !== 'object' || Array.isArray(solve)) {
    errors.push('certificate.solve is required');
  } else {
    assertAllowedKeys(solve, ['seed', 'eagerWorldHash', 'lazyWorldHash', 'worldHashIdentical', 'canonicalIdentical', 'assertions', 'assertionDigest', 'passed'], 'certificate.solve', errors);
    if (!Number.isSafeInteger(solve.seed)) errors.push('certificate solve seed must be an integer');
    if (!SHA256_PATTERN.test(solve.eagerWorldHash ?? '') || !SHA256_PATTERN.test(solve.lazyWorldHash ?? '')) errors.push('certificate solve world hashes are invalid');
    if (solve.eagerWorldHash !== solve.lazyWorldHash || solve.worldHashIdentical !== true) errors.push('certificate eager/lazy world hashes are not identical');
    if (solve.canonicalIdentical !== true) errors.push('certificate eager/lazy canonical output is not identical');
    if (!solve.assertions || typeof solve.assertions !== 'object' || Array.isArray(solve.assertions) || !Object.values(solve.assertions).every((value) => value === true)) {
      errors.push('certificate solver assertions must all pass');
    }
    if (solve.assertionDigest !== stableSha256(solve.assertions ?? null)) errors.push('certificate solver assertion digest is invalid');
    if (solve.passed !== true) errors.push('certificate solve must pass');
  }

  const budget = certificate.budget;
  if (!budget || typeof budget !== 'object' || Array.isArray(budget)) {
    errors.push('certificate.budget is required');
  } else {
    assertAllowedKeys(budget, ['maxTokensExclusive', 'spatialLangTokens', 'passed'], 'certificate.budget', errors);
    if (budget.maxTokensExclusive !== specification.maxTokensExclusive) errors.push(`certificate token threshold must be ${specification.maxTokensExclusive}`);
    if (!positiveInteger(budget.spatialLangTokens)) errors.push('certificate SpatialLang token count must be positive');
    if (!(budget.spatialLangTokens < specification.maxTokensExclusive)) errors.push(`certificate SpatialLang token count must be below ${specification.maxTokensExclusive}`);
    if (budget.passed !== true) errors.push('certificate token budget must pass');
    const expectedHeadline = `${specification.gate} ${specification.contextId} canonical source used ${budget.spatialLangTokens} target-model tokens (<${specification.maxTokensExclusive}).`;
    if (certificate.headline !== expectedHeadline) errors.push('certificate headline does not match the measured token budget');
  }

  if (!binding) {
    errors.push('current canonical solver binding is unavailable');
  } else {
    if (binding.gate !== specification.gate || binding.measurement !== specification.measurement || binding.maxTokensExclusive !== specification.maxTokensExclusive) {
      errors.push('current roadmap binding does not match the certificate specification');
    }
    if (JSON.stringify(stableValue(source)) !== JSON.stringify(stableValue(binding.source))) errors.push('certificate source hashes do not match the current canonical roadmap output');
    if (JSON.stringify(stableValue(solve)) !== JSON.stringify(stableValue(binding.solve))) errors.push('certificate solver evidence does not match the current eager/lazy solve');
  }

  return { valid: errors.length === 0, errors };
}

export function validateCapturedGate4Certificate(certificate, specification, artifacts = {}) {
  const errors = [];
  const { evidence, report, fixture } = artifacts;
  const positiveInteger = (value) => Number.isSafeInteger(value) && value > 0;

  if (!certificate || typeof certificate !== 'object' || Array.isArray(certificate)) {
    return { valid: false, errors: ['certificate must be a JSON object'] };
  }
  assertAllowedKeys(certificate, ['format', 'formatVersion', 'status', 'headlineClaimAllowed', 'fixture', 'tokenizer', 'exactTexts', 'measurements', 'blockers', 'watermark', 'headline', 'stamp'], 'certificate', errors);
  if (certificate.format !== 'spatiallang-gate4-certificate') errors.push('certificate.format is not the Gate 4 capture format');
  if (certificate.formatVersion !== '1.0.0') errors.push('certificate.formatVersion is invalid');
  if (certificate.status !== 'certified') errors.push('certificate.status must be certified');
  if (certificate.headlineClaimAllowed !== true) errors.push('certificate.headlineClaimAllowed must be true');
  if (!Array.isArray(certificate.blockers) || certificate.blockers.length !== 0) errors.push('certificate.blockers must be empty');
  if (certificate.watermark !== null) errors.push('certificate.watermark must be null');
  if (typeof certificate.headline !== 'string' || certificate.headline.trim() === '') errors.push('certificate.headline is required');

  const certificateBase = { ...certificate };
  delete certificateBase.stamp;
  if (!SHA256_PATTERN.test(certificate.stamp ?? '') || certificate.stamp !== stableSha256(certificateBase)) {
    errors.push('certificate.stamp does not match the certificate body');
  }

  const fixtureClaim = certificate.fixture;
  if (!fixtureClaim || typeof fixtureClaim !== 'object') {
    errors.push('certificate.fixture is required');
  } else {
    assertAllowedKeys(fixtureClaim, ['id', 'version', 'objectCount', 'semanticDigest', 'worldHash'], 'certificate.fixture', errors);
    if (!positiveInteger(fixtureClaim.objectCount) || fixtureClaim.objectCount < specification.minimumObjectCount) {
      errors.push(`certificate.fixture.objectCount must be at least ${specification.minimumObjectCount}`);
    }
    if (!SHA256_PATTERN.test(fixtureClaim.semanticDigest ?? '')) errors.push('certificate.fixture.semanticDigest is invalid');
    if (!SHA256_PATTERN.test(fixtureClaim.worldHash ?? '')) errors.push('certificate.fixture.worldHash is invalid');
  }

  const tokenizer = certificate.tokenizer;
  if (!tokenizer || typeof tokenizer !== 'object') {
    errors.push('certificate.tokenizer is required');
  } else {
    assertAllowedKeys(tokenizer, ['id', 'provider', 'model', 'tokenizerRevision', 'mode', 'evidenceId', 'authority'], 'certificate.tokenizer', errors);
    if (tokenizer.provider !== 'xai') errors.push('certificate.tokenizer.provider must be xai');
    if (tokenizer.model !== specification.targetModel) errors.push(`certificate.tokenizer.model must be ${specification.targetModel}`);
    if (tokenizer.mode !== 'usage-evidence') errors.push('certificate.tokenizer.mode must be usage-evidence from the live capture path');
    if (tokenizer.authority !== 'xai-tokenizer') errors.push('certificate.tokenizer.authority must be xai-tokenizer');
    if (typeof tokenizer.tokenizerRevision !== 'string' || tokenizer.tokenizerRevision.trim() === '') errors.push('certificate tokenizer revision is required');
    if (typeof tokenizer.evidenceId !== 'string' || tokenizer.evidenceId.trim().length < 3) errors.push('certificate tokenizer evidenceId is required');
    if (/proxy|offline|estim(?:ate|ated|ator)|approxim/i.test(Object.values(tokenizer).join(' '))) {
      errors.push('certificate tokenizer provenance describes a proxy or estimate');
    }
  }

  const exactTexts = certificate.exactTexts;
  assertAllowedKeys(exactTexts, ['spatialLangSha256', 'proseSha256'], 'certificate.exactTexts', errors);
  if (!SHA256_PATTERN.test(exactTexts?.spatialLangSha256 ?? '')) errors.push('certificate exact SpatialLang hash is invalid');
  if (!SHA256_PATTERN.test(exactTexts?.proseSha256 ?? '')) errors.push('certificate exact prose hash is invalid');

  const measurements = certificate.measurements;
  assertAllowedKeys(measurements, ['spatialLangTokens', 'proseTokens', 'compressionRatio', 'tokenReductionPercent'], 'certificate.measurements', errors);
  if (!positiveInteger(measurements?.spatialLangTokens)) errors.push('certificate SpatialLang token count must be positive');
  if (!positiveInteger(measurements?.proseTokens)) errors.push('certificate prose token count must be positive');
  if (positiveInteger(measurements?.spatialLangTokens) && positiveInteger(measurements?.proseTokens)) {
    if (measurements.proseTokens <= measurements.spatialLangTokens) errors.push('certificate proseTokens must exceed spatialLangTokens');
    const expectedRatio = measurements.proseTokens / measurements.spatialLangTokens;
    const tolerance = Math.max(0.000001, expectedRatio * 0.000001);
    if (!Number.isFinite(measurements.compressionRatio) || measurements.compressionRatio <= 1) {
      errors.push('certificate compressionRatio must be greater than 1');
    } else if (Math.abs(measurements.compressionRatio - expectedRatio) > tolerance) {
      errors.push('certificate compressionRatio does not match the token counts');
    }
    const expectedReduction = (1 - measurements.spatialLangTokens / measurements.proseTokens) * 100;
    if (!Number.isFinite(measurements.tokenReductionPercent) || Math.abs(measurements.tokenReductionPercent - expectedReduction) > 0.000001) {
      errors.push('certificate tokenReductionPercent does not match the token counts');
    }
    const expectedHeadline = `For fixture ${fixtureClaim?.id}, SpatialLang used ${measurements.spatialLangTokens} tokens versus ${measurements.proseTokens} prose tokens (${measurements.compressionRatio}x).`;
    if (certificate.headline !== expectedHeadline) errors.push('certificate headline does not match the measured token counts');
  }

  if (!fixture || typeof fixture !== 'object') {
    errors.push('the pinned Gate 4 fixture artifact is absent or invalid');
  } else {
    if (fixture.format !== 'spatiallang-gate4-semantic-fixture') errors.push('Gate 4 fixture format is invalid');
    if (fixture.id !== fixtureClaim?.id || fixture.version !== fixtureClaim?.version) errors.push('certificate fixture identity does not match the pinned fixture');
    if (fixture.objectCount !== fixtureClaim?.objectCount) errors.push('certificate object count does not match the pinned fixture');
    if (fixture.expected?.semanticDigest !== fixtureClaim?.semanticDigest) errors.push('certificate semantic digest does not match the pinned fixture');
    if (fixture.expected?.worldHash !== fixtureClaim?.worldHash) errors.push('certificate world hash does not match the pinned fixture');
    if (typeof fixture.spatialLangSource !== 'string' || sha256(fixture.spatialLangSource) !== exactTexts?.spatialLangSha256) {
      errors.push('certificate SpatialLang text hash does not match the pinned fixture source');
    }
  }

  if (!evidence || typeof evidence !== 'object') {
    errors.push('live xAI exact-text usage evidence is absent or invalid');
  } else {
    if (evidence.format !== 'spatiallang-xai-token-usage-evidence' || evidence.formatVersion !== '1.0.0') errors.push('xAI evidence format is invalid');
    if (evidence.provider !== 'xai' || evidence.model !== specification.targetModel) errors.push('xAI evidence target model is invalid');
    if (evidence.method !== 'xai-tokenizer' || evidence.endpoint !== '/v1/tokenize-text') errors.push('xAI evidence was not captured through the target tokenizer endpoint');
    if (evidence.evidenceId !== tokenizer?.evidenceId) errors.push('xAI evidenceId does not match the certificate');
    if (evidence.tokenizerRevision !== tokenizer?.tokenizerRevision) errors.push('xAI tokenizer revision does not match the certificate');
    if (evidence.fixture?.id !== fixtureClaim?.id || evidence.fixture?.version !== fixtureClaim?.version || evidence.fixture?.semanticDigest !== fixtureClaim?.semanticDigest) {
      errors.push('xAI evidence fixture binding does not match the certificate');
    }
    const evidenceMeasurements = Array.isArray(evidence.measurements) ? evidence.measurements : [];
    const evidenceByLabel = new Map(evidenceMeasurements.map((item) => [item.label, item]));
    const spatialLangEvidence = evidenceByLabel.get('spatiallang');
    const proseEvidence = evidenceByLabel.get('prose');
    if (evidenceMeasurements.length !== 2 || evidenceByLabel.size !== 2 || !spatialLangEvidence || !proseEvidence) errors.push('xAI evidence must contain exactly SpatialLang and prose measurements');
    if (spatialLangEvidence?.textSha256 !== exactTexts?.spatialLangSha256 || spatialLangEvidence?.tokens !== measurements?.spatialLangTokens) {
      errors.push('xAI SpatialLang measurement does not match the certificate');
    }
    if (proseEvidence?.textSha256 !== exactTexts?.proseSha256 || proseEvidence?.tokens !== measurements?.proseTokens) {
      errors.push('xAI prose measurement does not match the certificate');
    }
    for (const measurement of [spatialLangEvidence, proseEvidence].filter(Boolean)) {
      if (typeof measurement.reference !== 'string' || measurement.reference.trim().length < 3) errors.push(`xAI ${measurement.label} measurement lacks an auditable reference`);
    }
  }

  if (!report || typeof report !== 'object') {
    errors.push('Gate 4 compression report is absent or invalid');
  } else {
    if (report.format !== 'spatiallang-gate4-compression-report' || report.formatVersion !== '1.0.0') errors.push('Gate 4 report format is invalid');
    if (JSON.stringify(stableValue(report.certificate)) !== JSON.stringify(stableValue(certificate))) errors.push('Gate 4 report certificate does not match the certificate artifact');
    if (report.semantics?.objectCount !== fixtureClaim?.objectCount || report.semantics?.worldHash !== fixtureClaim?.worldHash || report.semantics?.semanticDigest !== fixtureClaim?.semanticDigest) {
      errors.push('Gate 4 report semantic binding does not match the certificate');
    }
    if (report.texts?.spatialLang?.sha256 !== exactTexts?.spatialLangSha256 || report.texts?.prose?.sha256 !== exactTexts?.proseSha256) {
      errors.push('Gate 4 report text hashes do not match the certificate');
    }
    const reportBase = { ...report };
    delete reportBase.stamp;
    if (!SHA256_PATTERN.test(report.stamp ?? '') || report.stamp !== stableSha256(reportBase)) errors.push('Gate 4 report stamp does not match the report body');
  }

  return { valid: errors.length === 0, errors };
}

export function validateTargetTokenizerCertificate(certificate, specification, artifacts = {}) {
  if (specification.gate === 'GATE-4') {
    return validateCapturedGate4Certificate(certificate, specification, artifacts);
  }
  if (certificate?.format === 'spatiallang-v38-budget-certificate' || specification.certificateFormat === 'spatiallang-v38-budget-certificate') {
    return validateBudgetTargetTokenizerCertificate(certificate, specification, artifacts);
  }
  if (certificate?.format === 'spatiallang-gate4-certificate' || specification.certificateFormat === 'spatiallang-gate4-certificate') {
    return validateCapturedGate4Certificate(certificate, specification, artifacts);
  }
  const errors = [];
  const requiredTopLevel = ['format', 'formatVersion', 'gate', 'measurement', 'realTargetTokenizer', 'targetModel', 'tokenizer', 'inputs', 'metrics'];

  if (!certificate || typeof certificate !== 'object' || Array.isArray(certificate)) {
    return { valid: false, errors: ['certificate must be a JSON object'] };
  }

  assertAllowedKeys(certificate, requiredTopLevel, 'certificate', errors);
  for (const key of requiredTopLevel) {
    if (!(key in certificate)) errors.push(`certificate.${key} is required`);
  }
  if (certificate.format !== 'spatiallang-target-tokenizer-certificate') errors.push('certificate.format is invalid');
  if (certificate.formatVersion !== '1.0.0') errors.push('certificate.formatVersion is invalid');
  if (certificate.gate !== specification.gate) errors.push(`certificate.gate must be ${specification.gate}`);
  if (certificate.measurement !== specification.measurement) errors.push(`certificate.measurement must be ${specification.measurement}`);
  if (certificate.realTargetTokenizer !== true) errors.push('certificate.realTargetTokenizer must be true');
  if (typeof certificate.targetModel !== 'string' || certificate.targetModel.trim() === '') errors.push('certificate.targetModel is required');

  const tokenizer = certificate.tokenizer;
  if (!tokenizer || typeof tokenizer !== 'object' || Array.isArray(tokenizer)) {
    errors.push('certificate.tokenizer must be an object');
  } else {
    const tokenizerKeys = ['kind', 'provider', 'implementation', 'version', 'proxy'];
    assertAllowedKeys(tokenizer, tokenizerKeys, 'certificate.tokenizer', errors);
    for (const key of tokenizerKeys) {
      if (!(key in tokenizer)) errors.push(`certificate.tokenizer.${key} is required`);
    }
    if (tokenizer.kind !== 'target-model') errors.push('certificate.tokenizer.kind must be target-model');
    if (tokenizer.proxy !== false) errors.push('certificate.tokenizer.proxy must be false');
    for (const key of ['provider', 'implementation', 'version']) {
      if (typeof tokenizer[key] !== 'string' || tokenizer[key].trim() === '') errors.push(`certificate.tokenizer.${key} is required`);
    }
  }

  const proxyLanguage = /proxy|offline|estim(?:ate|ated|ator)|approxim/i;
  const provenanceText = [
    certificate.targetModel,
    tokenizer?.provider,
    tokenizer?.implementation,
    tokenizer?.version
  ].filter((value) => typeof value === 'string').join(' ');
  if (proxyLanguage.test(provenanceText)) errors.push('certificate tokenizer provenance describes a proxy or estimate');

  const inputs = certificate.inputs;
  const inputKeys = ['sceneSha256', 'spatialLangSha256', 'proseBaselineSha256'];
  if (!inputs || typeof inputs !== 'object' || Array.isArray(inputs)) {
    errors.push('certificate.inputs must be an object');
  } else {
    assertAllowedKeys(inputs, inputKeys, 'certificate.inputs', errors);
    for (const key of inputKeys) {
      if (!SHA256_PATTERN.test(inputs[key] ?? '')) errors.push(`certificate.inputs.${key} must be a sha256 digest`);
    }
  }

  const metrics = certificate.metrics;
  const metricKeys = ['objectCount', 'spatialLangTokens', 'proseTokens', 'compressionRatio'];
  if (!metrics || typeof metrics !== 'object' || Array.isArray(metrics)) {
    errors.push('certificate.metrics must be an object');
  } else {
    assertAllowedKeys(metrics, metricKeys, 'certificate.metrics', errors);
    if (!Number.isInteger(metrics.spatialLangTokens) || metrics.spatialLangTokens < 1) {
      errors.push('certificate.metrics.spatialLangTokens must be a positive integer');
    }

    if (Number.isFinite(specification.maxTokensExclusive) && !(metrics.spatialLangTokens < specification.maxTokensExclusive)) {
      errors.push(`certificate.metrics.spatialLangTokens must be below ${specification.maxTokensExclusive}`);
    }

    if (Number.isFinite(specification.minimumObjectCount)) {
      if (!Number.isInteger(metrics.objectCount) || metrics.objectCount < specification.minimumObjectCount) {
        errors.push(`certificate.metrics.objectCount must be at least ${specification.minimumObjectCount}`);
      }
      if (!Number.isInteger(metrics.proseTokens) || metrics.proseTokens < 1) {
        errors.push('certificate.metrics.proseTokens must be a positive integer');
      }
      if (Number.isFinite(metrics.proseTokens) && Number.isFinite(metrics.spatialLangTokens)) {
        if (metrics.proseTokens <= metrics.spatialLangTokens) errors.push('proseTokens must exceed spatialLangTokens');
        const expectedRatio = metrics.proseTokens / metrics.spatialLangTokens;
        const tolerance = Math.max(0.01, expectedRatio * 0.001);
        if (!Number.isFinite(metrics.compressionRatio) || metrics.compressionRatio <= 1) {
          errors.push('certificate.metrics.compressionRatio must be greater than 1');
        } else if (Math.abs(metrics.compressionRatio - expectedRatio) > tolerance) {
          errors.push('certificate.metrics.compressionRatio does not match the token counts');
        }
      }
    }
  }

  return { valid: errors.length === 0, errors };
}

async function inspectEvidence(rootDir, declarations) {
  const results = [];
  for (const declaration of declarations ?? []) {
    const relativePath = assertSafeRelativePath(declaration.path);
    const absolutePath = absoluteEvidencePath(rootDir, relativePath);
    const exists = await fileExists(absolutePath);
    const contents = exists ? await readFile(absolutePath, 'utf8') : '';
    const markers = (declaration.markers ?? []).map((marker) => ({ marker, present: exists && contents.includes(marker) }));
    results.push({
      path: relativePath,
      exists,
      sha256: exists ? canonicalEvidenceSha256(contents) : null,
      markers,
      satisfied: exists && markers.every(({ present }) => present)
    });
  }
  return results;
}

function runSingleTest(rootDir, relativePath, timeoutMs) {
  return new Promise((resolve) => {
    const child = spawn(process.execPath, ['--test', relativePath], {
      cwd: rootDir,
      env: { ...process.env, NODE_ENV: 'test' },
      stdio: ['ignore', 'ignore', 'ignore'],
      windowsHide: true
    });
    let timedOut = false;
    const timer = setTimeout(() => {
      timedOut = true;
      child.kill();
    }, timeoutMs);
    child.once('error', (error) => {
      clearTimeout(timer);
      resolve({ path: relativePath, passed: false, exitCode: null, signal: null, timedOut, error: error.code ?? error.name });
    });
    child.once('close', (exitCode, signal) => {
      clearTimeout(timer);
      resolve({ path: relativePath, passed: !timedOut && exitCode === 0, exitCode, signal, timedOut, error: null });
    });
  });
}

export async function runVerificationTests(testPaths, {
  rootDir = DEFAULT_ROOT,
  concurrency = 4,
  timeoutMs = 120_000
} = {}) {
  const paths = [...new Set(testPaths.map((item) => assertSafeRelativePath(item)))].sort();
  const results = new Map();
  let cursor = 0;
  const workers = Array.from({ length: Math.min(Math.max(1, concurrency), paths.length) }, async () => {
    while (cursor < paths.length) {
      const index = cursor++;
      const relativePath = paths[index];
      results.set(relativePath, await runSingleTest(rootDir, relativePath, timeoutMs));
    }
  });
  await Promise.all(workers);
  return paths.map((relativePath) => results.get(relativePath));
}

async function inspectCertificates(rootDir, manifest) {
  async function loadJsonArtifact(relativePath) {
    if (!relativePath) return null;
    const safePath = assertSafeRelativePath(relativePath);
    const absolutePath = absoluteEvidencePath(rootDir, safePath);
    const exists = await fileExists(absolutePath);
    if (!exists) return { path: safePath, exists: false, sha256: null, parsed: null, parseError: null };
    const raw = await readFile(absolutePath, 'utf8');
    try {
      return { path: safePath, exists: true, sha256: canonicalEvidenceSha256(raw), parsed: JSON.parse(raw), parseError: null };
    } catch (error) {
      return { path: safePath, exists: true, sha256: canonicalEvidenceSha256(raw), parsed: null, parseError: error.message };
    }
  }

  const results = [];
  let budgetBindingsPromise = null;
  function currentBudgetBindings() {
    if (!budgetBindingsPromise) {
      budgetBindingsPromise = Promise.all([
        import(pathToFileURL(absoluteEvidencePath(rootDir, 'src/bench/v38-budget-xai-capture.mjs')).href),
        import(pathToFileURL(absoluteEvidencePath(rootDir, 'src/registry.mjs')).href)
      ]).then(async ([captureModule, registryModule]) => {
        const registry = await registryModule.loadRegistry();
        return captureModule.buildV38BudgetBindings(registry);
      });
    }
    return budgetBindingsPromise;
  }

  for (const specification of manifest.certificates ?? []) {
    const certificatePath = assertSafeRelativePath(specification.path);
    const absolutePath = absoluteEvidencePath(rootDir, certificatePath);
    const exists = await fileExists(absolutePath);
    let raw = null;
    let parsed = null;
    let parseError = null;
    if (exists) {
      try {
        raw = await readFile(absolutePath, 'utf8');
        parsed = JSON.parse(raw);
      } catch (error) {
        parseError = error.message;
      }
    }
    const evidenceArtifact = await loadJsonArtifact(specification.evidencePath);
    const reportArtifact = await loadJsonArtifact(specification.reportPath);
    const fixtureArtifact = await loadJsonArtifact(specification.fixturePath);
    let budgetBinding = null;
    let budgetBindingError = null;
    if (parsed && specification.certificateFormat === 'spatiallang-v38-budget-certificate') {
      try {
        budgetBinding = (await currentBudgetBindings())[specification.contextId];
      } catch (error) {
        budgetBindingError = error.message;
      }
    }
    const validation = parsed
      ? validateTargetTokenizerCertificate(parsed, specification, {
          evidence: evidenceArtifact?.parsed,
          report: reportArtifact?.parsed,
          fixture: fixtureArtifact?.parsed,
          budgetBinding
        })
      : { valid: false, errors: [parseError ? `invalid JSON: ${parseError}` : 'certificate file is absent'] };
    if (budgetBindingError) validation.errors.push(`current budget binding failed: ${budgetBindingError}`);
    const nativeGate4 = parsed?.format === 'spatiallang-gate4-certificate';
    const nativeBudget = parsed?.format === 'spatiallang-v38-budget-certificate';
    results.push({
      id: specification.id,
      path: certificatePath,
      gate: specification.gate,
      measurement: specification.measurement,
      exists,
      sha256: raw === null ? null : canonicalEvidenceSha256(raw),
      valid: validation.valid,
      errors: validation.errors,
      claims: parsed ? {
        targetModel: nativeGate4 ? parsed.tokenizer?.model ?? null : parsed.targetModel ?? null,
        tokenizer: parsed.tokenizer ?? null,
        inputs: nativeGate4 ? parsed.exactTexts ?? null : nativeBudget ? parsed.source ?? null : parsed.inputs ?? null,
        metrics: nativeGate4 ? parsed.measurements ?? null : nativeBudget ? parsed.budget ?? null : parsed.metrics ?? null,
        solve: nativeBudget ? parsed.solve ?? null : null
      } : null,
      companions: {
        evidence: evidenceArtifact ? {
          path: evidenceArtifact.path,
          exists: evidenceArtifact.exists,
          sha256: evidenceArtifact.sha256,
          parseError: evidenceArtifact.parseError
        } : null,
        report: reportArtifact ? {
          path: reportArtifact.path,
          exists: reportArtifact.exists,
          sha256: reportArtifact.sha256,
          parseError: reportArtifact.parseError
        } : null,
        fixture: fixtureArtifact ? {
          path: fixtureArtifact.path,
          exists: fixtureArtifact.exists,
          sha256: fixtureArtifact.sha256,
          parseError: fixtureArtifact.parseError
        } : null
      }
    });
  }
  return results;
}

async function calculateEvidenceDigest(rootDir, manifestRaw, manifest) {
  const evidencePaths = new Set([
    'scripts/v38-conformance.mjs',
    'spec/v38-target-tokenizer-certificate.schema.json',
    manifest.northstar.path
  ]);
  for (const requirement of manifest.requirements) {
    for (const declaration of [...(requirement.implementation ?? []), ...(requirement.verification ?? [])]) evidencePaths.add(declaration.path);
  }
  for (const certificate of manifest.certificates ?? []) evidencePaths.add(certificate.path);
  for (const certificate of manifest.certificates ?? []) {
    for (const companionKey of ['evidencePath', 'reportPath', 'fixturePath']) {
      if (certificate[companionKey]) evidencePaths.add(certificate[companionKey]);
    }
  }

  const digest = createHash('sha256');
  digest.update('requirements\0');
  digest.update(canonicalEvidenceText(manifestRaw));
  for (const relativePath of [...evidencePaths].map(asPosix).sort()) {
    const absolutePath = absoluteEvidencePath(rootDir, relativePath);
    digest.update(`\0${relativePath}\0`);
    digest.update(await fileExists(absolutePath)
      ? canonicalEvidenceText(await readFile(absolutePath))
      : '<missing>');
  }
  return `sha256:${digest.digest('hex')}`;
}

function aggregateStatus(requirements, { gate4 = false, certificateValid = false } = {}) {
  const statuses = requirements.map(({ assessment }) => assessment.status);
  if (statuses.includes('missing')) return 'missing';
  if (statuses.includes('empirical_pending')) return 'empirical_pending';
  if (statuses.includes('deferred')) return 'deferred';
  const allVerified = statuses.every((status) => status === 'verified' || status === 'certified');
  if (gate4 && allVerified && certificateValid) return 'certified';
  if (allVerified) return 'verified';
  return 'implemented';
}

export function assertMatrixInvariants(matrix) {
  if (matrix.format !== 'spatiallang-v38-conformance-matrix') throw new Error('Invalid matrix format');
  for (const requirement of matrix.requirements) {
    if (!STATUS_ORDER.includes(requirement.assessment.status)) throw new Error(`Invalid status for ${requirement.id}`);
    if (requirement.assessment.verified && requirement.assessment.status !== 'verified') {
      throw new Error(`${requirement.id} claims verified with status ${requirement.assessment.status}`);
    }
    if (requirement.assessment.status === 'verified' && !requirement.assessment.verified) {
      throw new Error(`${requirement.id} has verified status without passing evidence`);
    }
    if (requirement.assessment.status === 'empirical_pending' && !requirement.assessment.empiricalRequired) {
      throw new Error(`${requirement.id} is empirical_pending without empirical evidence policy`);
    }
  }

  const gate4 = matrix.gates.find(({ id }) => id === 'GATE-4');
  if (!gate4) throw new Error('Matrix lacks GATE-4');
  for (const gate of matrix.gates) {
    if (gate.evidencePolicy === 'verification-and-empirical' && gate.status === 'verified' && !gate.certificate?.valid) {
      throw new Error(`${gate.id} cannot be verified without a valid target-tokenizer certificate`);
    }
  }
  if (gate4.status === 'certified') {
    if (!gate4.certificate?.valid || !gate4.requirements.every(({ status }) => status === 'verified')) {
      throw new Error('GATE-4 cannot be certified without complete verified evidence and a valid real-target-tokenizer certificate');
    }
  }
  if (!gate4.certificate?.valid && gate4.status === 'certified') {
    throw new Error('GATE-4 certificate invariant violated');
  }
  return true;
}

export async function buildConformanceMatrix({
  rootDir = DEFAULT_ROOT,
  requirementsPath = DEFAULT_REQUIREMENTS,
  runTests = true,
  testConcurrency = 4,
  testTimeoutMs = 120_000
} = {}) {
  const { manifest, raw: manifestRaw, path: loadedRequirementsPath } = await loadRequirements({ rootDir, requirementsPath });
  const verificationPaths = manifest.requirements.flatMap(({ verification = [] }) => verification.map(({ path: testPath }) => testPath));
  const uniqueTestPaths = [...new Set(verificationPaths.map(asPosix))].sort();
  const testRuns = runTests
    ? await runVerificationTests(uniqueTestPaths, { rootDir, concurrency: testConcurrency, timeoutMs: testTimeoutMs })
    : uniqueTestPaths.map((testPath) => ({ path: testPath, passed: null, exitCode: null, signal: null, timedOut: false, error: null }));
  const testByPath = new Map(testRuns.map((result) => [result.path, result]));
  const certificates = await inspectCertificates(rootDir, manifest);
  const certificateById = new Map(certificates.map((certificate) => [certificate.id, certificate]));
  const requirements = [];

  for (const requirement of manifest.requirements) {
    const implementationEvidence = await inspectEvidence(rootDir, requirement.implementation);
    const verificationEvidence = await inspectEvidence(rootDir, requirement.verification);
    const implemented = implementationEvidence.length > 0 && implementationEvidence.every(({ satisfied }) => satisfied);
    const verificationDeclared = verificationEvidence.length > 0 && verificationEvidence.every(({ satisfied }) => satisfied);
    const testsPassed = verificationDeclared && verificationEvidence.every(({ path: testPath }) => testByPath.get(testPath)?.passed === true);
    const empirical = requirement.empiricalCertificate ? certificateById.get(requirement.empiricalCertificate) : null;
    const empiricalRequired = Boolean(requirement.empiricalCertificate);
    const deferred = requirement.classification === 'deferred';
    let status;
    if (deferred) status = 'deferred';
    else if (!implemented) status = 'missing';
    else if (empiricalRequired && !empirical?.valid) status = 'empirical_pending';
    else if (testsPassed) status = 'verified';
    else status = 'implemented';

    requirements.push({
      id: requirement.id,
      title: requirement.title,
      phase: requirement.phase,
      classification: requirement.classification,
      ongoing: requirement.ongoing === true,
      map: requirement.map,
      assessment: {
        status,
        implemented,
        verificationDeclared,
        testsPassed,
        verified: status === 'verified',
        empiricalRequired,
        empiricalValid: empirical?.valid ?? null,
        deferred
      },
      implementationEvidence,
      verificationEvidence,
      empiricalEvidence: empirical,
      notes: requirement.notes ?? null
    });
  }

  const requirementById = new Map(requirements.map((requirement) => [requirement.id, requirement]));
  const phases = manifest.phases.map((phase) => {
    const phaseRequirements = phase.requirementIds.map((id) => requirementById.get(id));
    const status = aggregateStatus(phaseRequirements);
    return {
      id: phase.id,
      order: phase.order,
      title: phase.title,
      mapPath: phase.mapPath,
      mapOId: phase.mapOId,
      status,
      ongoing: phaseRequirements.some(({ ongoing }) => ongoing),
      requirements: phaseRequirements.map(({ id, assessment }) => ({ id, status: assessment.status })),
      exitGates: phase.exitGates
    };
  });

  const gates = manifest.gates.map((gate) => {
    const gateRequirements = gate.requirementIds.map((id) => requirementById.get(id));
    const certificate = gate.certificateId ? certificateById.get(gate.certificateId) : null;
    const status = aggregateStatus(gateRequirements, {
      gate4: gate.id === 'GATE-4',
      certificateValid: certificate?.valid === true
    });
    const pendingEmpirical = gateRequirements
      .filter(({ assessment }) => assessment.status === 'empirical_pending')
      .map(({ id }) => id);
    let certificationBlockedReason = null;
    if (gate.id === 'GATE-4' && status !== 'certified') {
      certificationBlockedReason = !certificate?.valid
        ? 'A valid real-target-tokenizer Gate 4 certificate is absent.'
        : 'One or more Gate 4 requirements lack verified code/test evidence.';
    } else if (pendingEmpirical.length > 0) {
      certificationBlockedReason = `Required real-target-tokenizer evidence is pending: ${pendingEmpirical.join(', ')}.`;
    }
    return {
      id: gate.id,
      title: gate.title,
      mapPath: gate.mapPath,
      mapOId: gate.mapOId,
      evidencePolicy: gate.certification,
      status,
      requirements: gateRequirements.map(({ id, assessment }) => ({ id, status: assessment.status })),
      certificate,
      certificationBlockedReason
    };
  });

  const statusCounts = Object.fromEntries(STATUS_ORDER.map((status) => [status, requirements.filter(({ assessment }) => assessment.status === status).length]));
  const residualGaps = [
    ...requirements
      .filter(({ assessment }) => !['verified', 'certified'].includes(assessment.status))
      .map(({ id, phase, title, assessment }) => ({ kind: 'requirement', id, phase, status: assessment.status, title })),
    ...gates
      .filter(({ status }) => !['verified', 'certified'].includes(status))
      .map(({ id, title, status, certificationBlockedReason }) => ({ kind: 'gate', id, status, title, reason: certificationBlockedReason }))
  ];

  const matrix = {
    format: 'spatiallang-v38-conformance-matrix',
    formatVersion: '1.0.0',
    generator: { path: 'scripts/v38-conformance.mjs', version: GENERATOR_VERSION },
    requirementsSource: loadedRequirementsPath,
    northstar: {
      ...manifest.northstar,
      sha256: canonicalEvidenceSha256(await readFile(absoluteEvidencePath(rootDir, manifest.northstar.path)))
    },
    evidenceDigest: await calculateEvidenceDigest(rootDir, manifestRaw, manifest),
    policy: {
      statuses: manifest.statusModel,
      gate4: 'Certification is impossible without both verified requirements and a valid certificate produced by the real target-model tokenizer. Proxy and estimated counts are rejected.'
    },
    summary: {
      requirementCount: requirements.length,
      statusCounts,
      verifiedGateCount: gates.filter(({ status }) => ['verified', 'certified'].includes(status)).length,
      certifiedGateCount: gates.filter(({ status }) => status === 'certified').length,
      residualGapCount: residualGaps.length
    },
    phases,
    requirements,
    gates,
    certificates,
    testRuns,
    residualGaps
  };
  assertMatrixInvariants(matrix);
  return matrix;
}

function stableJson(value) {
  return `${JSON.stringify(value, null, 2)}\n`;
}

function parseArguments(argv) {
  const options = {
    mode: 'report',
    runTests: true,
    json: false,
    rootDir: DEFAULT_ROOT,
    requirementsPath: DEFAULT_REQUIREMENTS,
    outputPath: DEFAULT_OUTPUT
  };
  for (let index = 0; index < argv.length; index += 1) {
    const argument = argv[index];
    if (argument === '--write' || argument === '--check') {
      if (options.mode !== 'report') throw new Error('--write and --check are mutually exclusive');
      options.mode = argument.slice(2);
    } else if (argument === '--no-tests') options.runTests = false;
    else if (argument === '--json') options.json = true;
    else if (argument === '--root') options.rootDir = path.resolve(argv[++index]);
    else if (argument === '--requirements') options.requirementsPath = argv[++index];
    else if (argument === '--output') options.outputPath = argv[++index];
    else if (argument === '--help' || argument === '-h') options.help = true;
    else throw new Error(`Unknown argument: ${argument}`);
  }
  return options;
}

function usage() {
  return [
    'Usage: node scripts/v38-conformance.mjs [--write|--check] [--no-tests] [--json]',
    '',
    '  --write          regenerate spec/v38-conformance-matrix.json',
    '  --check          fail if the checked-in matrix is stale',
    '  --no-tests       inspect declarations without executing focused tests',
    '  --json           print the complete generated matrix',
    '  --requirements   override the requirements manifest path',
    '  --output         override the generated matrix path'
  ].join('\n');
}

export async function main(argv = process.argv.slice(2)) {
  const options = parseArguments(argv);
  if (options.help) {
    process.stdout.write(`${usage()}\n`);
    return 0;
  }
  const matrix = await buildConformanceMatrix(options);
  const serialized = stableJson(matrix);
  const outputPath = absoluteEvidencePath(options.rootDir, options.outputPath);

  if (options.mode === 'write') {
    await mkdir(path.dirname(outputPath), { recursive: true });
    await writeFile(outputPath, serialized, 'utf8');
  } else if (options.mode === 'check') {
    const existing = await fileExists(outputPath) ? await readFile(outputPath, 'utf8') : null;
    if (existing === null || canonicalEvidenceText(existing) !== canonicalEvidenceText(serialized)) {
      process.stderr.write(`v3.8 conformance matrix is stale; run node scripts/v38-conformance.mjs --write\n`);
      return 1;
    }
  }

  if (options.json) process.stdout.write(serialized);
  else {
    const gateSummary = matrix.gates.map(({ id, status }) => `${id}=${status}`).join(' ');
    process.stdout.write(`v3.8 conformance: ${matrix.summary.statusCounts.verified}/${matrix.summary.requirementCount} requirements verified; ${matrix.summary.residualGapCount} residuals; ${gateSummary}\n`);
    const failedTests = matrix.testRuns.filter(({ passed }) => passed === false).map(({ path: testPath }) => testPath);
    if (failedTests.length > 0) process.stdout.write(`failing evidence tests: ${failedTests.join(', ')}\n`);
  }
  return 0;
}

const invokedPath = process.argv[1] ? pathToFileURL(path.resolve(process.argv[1])).href : null;
if (invokedPath === import.meta.url) {
  main().then((exitCode) => {
    process.exitCode = exitCode;
  }).catch((error) => {
    process.stderr.write(`${error.stack ?? error.message}\n`);
    process.exitCode = 1;
  });
}
