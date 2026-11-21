import test from 'node:test';
import assert from 'node:assert/strict';
import {
  canonicalizeJcs,
  computeRequestDigest,
  buildDedupeKey,
  evaluateIdempotency,
  STRIPPED_WORKER_OPERATIONAL_FIELDS,
  computeOutOfDate,
  evaluateDependencies,
  validateContract,
  validateDualLinkIndex,
} from '../src/index.mjs';
import {
  FIXTURE_COMMAND_A,
  FIXTURE_COMMAND_A_REORDERED_WITH_TRANSPORT,
  FIXTURE_SHOT_PACKET_VALID,
  FIXTURE_COMIC_BALLOON_PATCH,
  SHA256_A,
  SHA256_B,
  VALID_ENTITY_ULID,
} from '../conformance/fixtures.mjs';

test('RFC 8785 JCS canonicalization sorts keys, normalizes -0, and excludes transport/trace from request digest', () => {
  assert.equal(canonicalizeJcs({ b: 1, a: -0, c: { y: 2, x: 1 }, omitted: undefined }), '{"a":0,"b":1,"c":{"x":1,"y":2}}');

  const d1 = computeRequestDigest(FIXTURE_COMMAND_A);
  const d2 = computeRequestDigest(FIXTURE_COMMAND_A_REORDERED_WITH_TRANSPORT);
  assert.equal(d1, d2);
  assert.match(d1, /^[a-f0-9]{64}$/);

  const key = buildDedupeKey({
    ownerNamespace: 'media',
    principalId: 'user-1',
    projectId: 'proj-alpha',
    requestId: 'req-001',
  });
  assert.equal(key, 'media:user-1:proj-alpha:req-001');

  const replay = evaluateIdempotency({ requestDigestSha256: d1, resultPayload: { ok: true } }, FIXTURE_COMMAND_A_REORDERED_WITH_TRANSPORT);
  assert.equal(replay.status, 'replay');

  const mutated = { ...FIXTURE_COMMAND_A, payload: { shotId: 'shot_02', method: 'storyboard_guided' } };
  const conflict = evaluateIdempotency({ requestDigestSha256: d1, resultPayload: { ok: true } }, mutated);
  assert.equal(conflict.status, 'conflict');
  assert.equal(conflict.httpStatus, 409);
  assert.equal(conflict.code, 'idempotency_conflict');
});

test('Dual schema generator strips operational fields from worker_input and adds fingerprint/out_of_date to stored', () => {
  assert.deepEqual(STRIPPED_WORKER_OPERATIONAL_FIELDS, [
    'receipt',
    'attemptCount',
    'leaseToken',
    'activeEpoch',
    'deliveryStatus',
    'inputs',
    'prompt',
    'tag',
  ]);

  // worker_input rejects every stripped operational field via closed schema
  for (const forbiddenField of STRIPPED_WORKER_OPERATIONAL_FIELDS) {
    const dirtyWorkerPayload = { ...FIXTURE_COMIC_BALLOON_PATCH, [forbiddenField]: 'injected' };
    const res = validateContract('media.comic_balloon_patch/1', dirtyWorkerPayload, 'worker_input');
    assert.equal(res.valid, false, `worker_input must reject stripped field "${forbiddenField}"`);
    assert.equal(res.errors[0].code, 'unknown_field');
  }

  // Clean worker_input succeeds
  assert.equal(validateContract('media.comic_balloon_patch/1', FIXTURE_COMIC_BALLOON_PATCH, 'worker_input').valid, true);

  // stored requires input_fingerprint, output_hash, out_of_date
  assert.equal(validateContract('media.comic_balloon_patch/1', FIXTURE_COMIC_BALLOON_PATCH, 'stored').valid, false);
  const storedRecord = {
    ...FIXTURE_COMIC_BALLOON_PATCH,
    input_fingerprint: SHA256_A,
    output_hash: SHA256_B,
    out_of_date: computeOutOfDate({ input_fingerprint: SHA256_A, output_hash: SHA256_B }, SHA256_A),
  };
  assert.equal(storedRecord.out_of_date, false);
  assert.equal(validateContract('media.comic_balloon_patch/1', storedRecord, 'stored').valid, true);
  assert.equal(computeOutOfDate(storedRecord, SHA256_B), true);
  assert.equal(computeOutOfDate({ input_fingerprint: SHA256_A, output_hash: null }, SHA256_A), true);
});

test('Single dependencyTable returns pending + ordered prerequisite_notice for out-of-order submits', () => {
  const shotDepCheck = evaluateDependencies(
    'media.shot_packet/1',
    {
      ...FIXTURE_SHOT_PACKET_VALID,
      requiredReferenceAssetIds: ['asset-state-01', 'asset-style-01'],
      audioAnchorAssetId: 'asset_tts_0002',
    },
    {
      availableRevisions: { 'story.presentation_plan/1': 1 }, // needs rev 2
      availableIds: new Set(['asset-style-01']), // missing asset-state-01 & asset_tts_0002
    },
  );
  assert.equal(shotDepCheck.status, 'pending');
  assert.equal(shotDepCheck.prerequisite_notice.length, 3);
  assert.deepEqual(
    shotDepCheck.prerequisite_notice.map((n) => n.order),
    [1, 2, 3],
  );
  assert.equal(shotDepCheck.prerequisite_notice.every((n) => n.blocking === false), true);

  const readyCheck = evaluateDependencies(
    'media.shot_packet/1',
    {
      ...FIXTURE_SHOT_PACKET_VALID,
      requiredReferenceAssetIds: ['asset-state-01', 'asset-style-01'],
      audioAnchorAssetId: 'asset_tts_0002',
    },
    {
      availableRevisions: { 'story.presentation_plan/1': 2 },
      availableIds: new Set(['asset-state-01', 'asset-style-01', 'asset_tts_0002']),
    },
  );
  assert.equal(readyCheck.status, 'ready');
  assert.equal(readyCheck.prerequisite_notice.length, 0);
});

test('Dual Link Index strictly separates Class Lexicon ent_<ulid> from @card index', () => {
  const indices = {
    classLexicon: new Set([VALID_ENTITY_ULID]),
    cards: new Set(['@event:pier_meeting', '@wardrobe:blue_coat', '@state:soaked_coat']),
  };

  const good = validateDualLinkIndex(
    [
      { kind: 'entity', ref: VALID_ENTITY_ULID },
      { kind: 'card', ref: '@wardrobe:blue_coat', cardType: 'wardrobe' },
    ],
    indices,
  );
  assert.equal(good.valid, true);

  const crossed = validateDualLinkIndex(
    [
      { kind: 'entity', ref: '@event:pier_meeting' },
      { kind: 'card', ref: VALID_ENTITY_ULID },
    ],
    indices,
  );
  assert.equal(crossed.valid, false);
  assert.equal(crossed.errors.length, 2);
  assert.equal(crossed.errors[0].code, 'dual_index_mismatch');
  assert.equal(crossed.errors[1].code, 'dual_index_mismatch');
});
