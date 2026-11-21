import test from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import { join, resolve, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  CONTRACT_DEFINITIONS,
  CONTRACT_BY_ID,
  ModelRegistry,
  validateContract,
  resolveModelForKind,
  validateModelSelection,
  buildPerceivableReceipt,
} from '../src/index.mjs';
import {
  FIXTURE_TIMEPOINT_OPUS,
  FIXTURE_TIMEPOINT_AUDIO_FIRST,
  FIXTURE_SHOT_PACKET_VALID,
  FIXTURE_COMIC_BALLOON_PATCH,
  FIXTURE_COMIC_FLIPBOOK,
  SHA256_A,
  SHA256_B,
  VALID_ENTITY_ULID,
} from '../conformance/fixtures.mjs';

const __dirname = dirname(fileURLToPath(import.meta.url));
const repoRoot = resolve(__dirname, '..');

test('Registry exposes 60+ versioned contracts including all Goal 9 namespaces and generated artifacts exist', () => {
  assert.ok(CONTRACT_DEFINITIONS.length >= 60, `Expected >= 60 contracts, got ${CONTRACT_DEFINITIONS.length}`);
  for (const requiredId of [
    'runtime.command/1',
    'runtime.result/1',
    'contract.validation.structural/1',
    'contract.validation.perceivable/1',
    'story.class_lexicon/1',
    'story.time_point/1',
    'story.time_graph_batch/1',
    'media.shot_packet/1',
    'media.comic_balloon_patch/1',
    'media.comic_flipbook/1',
    'media.retry_episode/1',
    'spatial.world_bundle/2',
    'studio.user_connection/1',
    'skills.binding/1',
  ]) {
    assert.ok(CONTRACT_BY_ID[requiredId], `Missing contract ${requiredId}`);
  }

  assert.equal(existsSync(join(repoRoot, 'catalog.json')), true);
  assert.equal(existsSync(join(repoRoot, 'generated', 'types.d.ts')), true);
  const catalog = JSON.parse(readFileSync(join(repoRoot, 'catalog.json'), 'utf8'));
  assert.equal(catalog.namespaceCount, CONTRACT_DEFINITIONS.length);
  assert.equal(catalog.goalVersion, 9);
  for (const entry of catalog.contracts) {
    assert.equal(existsSync(join(repoRoot, entry.schemaFile)), true, `Missing ${entry.schemaFile}`);
  }
});

test('Higgsfield-only ModelRegistry pins nano_banana_2_1, seedance_2_5, text2speech_v2 and retires Replicate', () => {
  assert.equal(ModelRegistry.provider, 'higgsfield');
  assert.equal(resolveModelForKind('image').modelId, 'nano_banana_2_1');
  assert.equal(resolveModelForKind('video').modelId, 'seedance_2_5');
  assert.equal(resolveModelForKind('tts').modelId, 'text2speech_v2');

  assert.equal(validateModelSelection({ provider: 'higgsfield', modelId: 'nano_banana_2_1', kind: 'image' }).valid, true);
  assert.equal(validateModelSelection({ provider: 'higgsfield', modelId: 'seedance_2_5', kind: 'video' }).valid, true);
  assert.equal(validateModelSelection({ provider: 'higgsfield', modelId: 'text2speech_v2', kind: 'tts' }).valid, true);

  const rep = validateModelSelection({ provider: 'replicate', modelId: 'flux-pro', kind: 'image' });
  assert.equal(rep.valid, false);
  assert.equal(rep.code, 'retired_provider_replicate');

  const other = validateModelSelection({ provider: 'openai', modelId: 'gpt-image-1', kind: 'image' });
  assert.equal(other.valid, false);
  assert.equal(other.code, 'unsupported_provider');
});

test('Fluid mutable TimePoint supports opus_context, audio_first_tts, and supplied_audio with duration_seconds > 0', () => {
  assert.equal(validateContract('story.time_point/1', FIXTURE_TIMEPOINT_OPUS).valid, true);
  assert.equal(validateContract('story.time_point/1', FIXTURE_TIMEPOINT_AUDIO_FIRST).valid, true);

  const suppliedAudioTp = {
    ...FIXTURE_TIMEPOINT_AUDIO_FIRST,
    tp_id: 'tp_0003',
    ordinal: 3,
    timeAnchorMode: 'supplied_audio',
    audio_anchor_asset_id: 'asset_supplied_wav_01',
    duration_seconds: 11.25,
  };
  assert.equal(validateContract('story.time_point/1', suppliedAudioTp).valid, true);

  // Audio-anchored modes fail closed if audio_anchor_asset_id is missing/null
  const missingAudioAnchor = {
    ...FIXTURE_TIMEPOINT_AUDIO_FIRST,
    audio_anchor_asset_id: null,
  };
  assert.equal(validateContract('story.time_point/1', missingAudioAnchor).valid, false);

  // Zero or negative duration_seconds is rejected
  const zeroDuration = { ...FIXTURE_TIMEPOINT_OPUS, duration_seconds: 0 };
  assert.equal(validateContract('story.time_point/1', zeroDuration).valid, false);
});

test('Comic Graphical Normalization Patch & Voiced Comic Flipbook contracts validate cleanly', () => {
  assert.equal(validateContract('media.comic_balloon_patch/1', FIXTURE_COMIC_BALLOON_PATCH).valid, true);
  assert.equal(validateContract('media.comic_flipbook/1', FIXTURE_COMIC_FLIPBOOK).valid, true);

  const badPatch = {
    ...FIXTURE_COMIC_BALLOON_PATCH,
    balloon_bbox: { x: 10, y: 10, width: 0, height: 50 },
  };
  assert.equal(validateContract('media.comic_balloon_patch/1', badPatch).valid, false);
});

test('MediaRetryEpisode enforces attempt-count cap (initial + 2 max retries) with zero auto model fallback', () => {
  const validRetry = {
    contract: 'media.retry_episode/1',
    episodeId: 'ep-01',
    jobId: 'job-01',
    pinnedModelId: 'seedance_2_5',
    initialAttemptCount: 1,
    retriesUsed: 2,
    maxRetries: 2,
    autoModelFallback: false,
    terminalState: 'gave_up',
  };
  assert.equal(validateContract('media.retry_episode/1', validRetry).valid, true);

  const tooManyRetries = { ...validRetry, retriesUsed: 3 };
  assert.equal(validateContract('media.retry_episode/1', tooManyRetries).valid, false);

  const autoFallback = { ...validRetry, autoModelFallback: true };
  assert.equal(validateContract('media.retry_episode/1', autoFallback).valid, false);
});

test('Tier 2 Perceivable receipt strictly separates not_run from passed and requires evidenceScope', () => {
  const receiptWithNotRun = buildPerceivableReceipt({
    validationId: 'perc-01',
    evidenceScope: 'local_render',
    inputFingerprintSha256: SHA256_A,
    outputSha256: SHA256_B,
    dimensions: [
      { check: 'spatial_static_geometry', result: 'passed' },
      { check: 'spatial_rendered_visibility_12fps_jump', result: 'not_run', notes: 'low FPS preview' },
    ],
  });
  assert.equal(receiptWithNotRun.status, 'not_run');

  const allPassed = buildPerceivableReceipt({
    validationId: 'perc-02',
    evidenceScope: 'provider_sample',
    inputFingerprintSha256: SHA256_A,
    outputSha256: SHA256_B,
    dimensions: [
      { check: 'comic_graphical_normalization_contrast', result: 'passed', measuredValue: 7.4 },
      { check: 'nine_dim_media_review', result: 'passed' },
    ],
  });
  assert.equal(allPassed.status, 'passed');
  assert.equal(validateContract('contract.validation.perceivable/1', allPassed).valid, true);

  // ShotPacket base schema passes valid fixture
  assert.equal(validateContract('media.shot_packet/1', FIXTURE_SHOT_PACKET_VALID).valid, true);
  assert.ok(VALID_ENTITY_ULID.startsWith('ent_'));
});
