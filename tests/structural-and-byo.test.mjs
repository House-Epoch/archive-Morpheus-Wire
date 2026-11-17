import test from 'node:test';
import assert from 'node:assert/strict';
import {
  BYO_PROVIDERS,
  CONTRACT_BY_ID,
  projectMaskedUserConnection,
  scanForForbiddenByoOrWalletFields,
  validateContract,
  validateStructural,
  validatePromptTextClean,
  validateFiveGroupSlotOrder,
  validateImageOverTextBaseline,
  validateContiguousHalfOpenIntervals,
  buildConflictAlert,
  detectWardrobeStateConflict,
} from '../src/index.mjs';
import {
  FIXTURE_BYO_CONNECTION_RAW,
  FIXTURE_SHOT_PACKET_VALID,
  FIXTURE_TIMEPOINT_OPUS,
  VALID_ENTITY_ULID,
  VALID_PROP_ULID,
  VALID_OWNER_UUID,
} from '../conformance/fixtures.mjs';

test('100% BYO studio.user_connection/1 projects masked DTOs and rejects wallet/credit-ledger/secret fields', () => {
  assert.deepEqual(BYO_PROVIDERS, [
    'higgsfield_api_key',
    'higgsfield_connector',
    'anthropic_api_key',
    'openai_api_key',
    'cli_subscription',
  ]);

  const projected = projectMaskedUserConnection(FIXTURE_BYO_CONNECTION_RAW);
  assert.equal(validateContract('studio.user_connection/1', projected).valid, true);
  assert.equal('ciphertext_b64' in projected, false);
  assert.equal(projected.key_hint_last4, '9F2A');

  // Closed schema & BYO scanner reject any wallet/credit-ledger/pricing-ceiling or raw secret field
  for (const badField of [
    ['wallet_balance', 100],
    ['credit_ledger', []],
    ['pricing_ceiling', 50],
    ['budget_ceiling', 25],
    ['api_key', 'hf_secret_1234567890'],
  ]) {
    const polluted = { ...projected, [badField[0]]: badField[1] };
    assert.equal(validateContract('studio.user_connection/1', polluted).valid, false);
    assert.equal(scanForForbiddenByoOrWalletFields(polluted).valid, false);
  }

  // Also rejects plaintext secret leaked inside label
  const secretInLabel = { ...projected, label: 'my sk-ant-api03-secretkeyvalue12345' };
  assert.equal(scanForForbiddenByoOrWalletFields(secretInLabel).valid, false);

  // CLI subscription provider round-trips cleanly
  const cliProjected = projectMaskedUserConnection({
    connection_id: 'conn-cli-01',
    owner_auth_id: VALID_OWNER_UUID,
    provider: 'cli_subscription',
    connected: true,
    cli_command_ref: 'claude',
    status: 'connected',
  });
  assert.equal(validateContract('studio.user_connection/1', cliProjected).valid, true);
});

test('5-group slot order requires style_sheet LAST and sequential Image1..ImageN ordinals', () => {
  assert.equal(validateFiveGroupSlotOrder(FIXTURE_SHOT_PACKET_VALID.orderedSlots).valid, true);

  const styleNotLast = [
    FIXTURE_SHOT_PACKET_VALID.orderedSlots[0],
    { ...FIXTURE_SHOT_PACKET_VALID.orderedSlots[4], slotOrdinal: 'Image2' },
    { ...FIXTURE_SHOT_PACKET_VALID.orderedSlots[1], slotOrdinal: 'Image3' },
  ];
  const res = validateFiveGroupSlotOrder(styleNotLast);
  assert.equal(res.valid, false);
  assert.ok(res.errors.some((e) => e.code === 'style_sheet_not_last'));
});

test('Banned prompt regex catches render/rendering/renderer and raw internal IDs', () => {
  assert.equal(validatePromptTextClean(FIXTURE_SHOT_PACKET_VALID.compiledPromptText).valid, true);

  for (const badPrompt of [
    'Please render the pier at dusk.',
    'High-detail rendering of wet cobbles.',
    'Use a photorealistic renderer style.',
    `Show ${VALID_ENTITY_ULID} walking slowly.`,
    'Cut on tp_0001 across shot_01JH.',
  ]) {
    const res = validatePromptTextClean(badPrompt);
    assert.equal(res.valid, false, `Expected failure for: ${badPrompt}`);
  }
});

test('Image-Over-Text smart baseline allows unaltered Character sheet / Prop Identity and blocks altered-state fallback', () => {
  // Unaltered character reuses Character sheet directly; unaltered prop reuses Identity directly
  const unalteredOk = validateImageOverTextBaseline([
    { entityId: VALID_ENTITY_ULID, entityKind: 'character', hasAlteredState: false, referenceRoleUsed: 'character_sheet' },
    { entityId: VALID_PROP_ULID, entityKind: 'prop', hasAlteredState: false, referenceRoleUsed: 'identity' },
  ]);
  assert.equal(unalteredOk.valid, true);

  // Altered state with State reference passes
  const alteredWithState = validateImageOverTextBaseline([
    {
      entityId: VALID_ENTITY_ULID,
      entityKind: 'character',
      hasAlteredState: true,
      stateCardId: 'card_state_soaked',
      referenceRoleUsed: 'state_reference',
    },
  ]);
  assert.equal(alteredWithState.valid, true);

  // Altered state falling back to clean Character sheet or Prop Identity FAILS
  const alteredFallback = validateImageOverTextBaseline([
    {
      entityId: VALID_ENTITY_ULID,
      entityKind: 'character',
      hasAlteredState: true,
      wardrobeOverride: 'torn_coat',
      referenceRoleUsed: 'character_sheet',
    },
    {
      entityId: VALID_PROP_ULID,
      entityKind: 'prop',
      progressionActive: true,
      referenceRoleUsed: 'identity',
    },
  ]);
  assert.equal(alteredFallback.valid, false);
  assert.equal(alteredFallback.errors.length, 2);
  assert.equal(alteredFallback.errors[0].code, 'missing_state_reference');
  assert.equal(alteredFallback.errors[1].code, 'missing_state_reference');
});

test('Positive contiguous half-open intervals [start, end) reject gaps, overlaps, and zero-length clips', () => {
  assert.equal(
    validateContiguousHalfOpenIntervals(
      [
        { start: 0, end: 3.75 },
        { start: 3.75, end: 8.15 },
      ],
      8.15,
    ).valid,
    true,
  );
  assert.equal(
    validateContiguousHalfOpenIntervals([
      { start: 0, end: 3.0 },
      { start: 3.5, end: 8.15 },
    ]).valid,
    false,
  );
  assert.equal(
    validateContiguousHalfOpenIntervals([
      { start: 0, end: 4.0 },
      { start: 3.9, end: 8.15 },
    ]).valid,
    false,
  );
});

test('validateStructural() integrates schema, dual-index, intervals, smart baseline, slots, EXIF-1, ModelRegistry, and prompt clean check', () => {
  const receipt = validateStructural({
    validationId: 'val-struct-pass',
    targetContract: 'media.shot_packet/1',
    targetRevision: 2,
    schema: CONTRACT_BY_ID['media.shot_packet/1'].schema,
    payload: FIXTURE_SHOT_PACKET_VALID,
    links: [
      { kind: 'entity', ref: VALID_ENTITY_ULID },
      { kind: 'card', ref: '@state:soaked_coat', cardType: 'state' },
    ],
    indices: {
      classLexicon: new Set([VALID_ENTITY_ULID]),
      cards: new Set(['@state:soaked_coat']),
    },
    intervals: [
      { start: 0, end: FIXTURE_TIMEPOINT_OPUS.duration_seconds },
      { start: FIXTURE_TIMEPOINT_OPUS.duration_seconds, end: 8.15 },
    ],
    expectedTotalDuration: 8.15,
    entityBindings: [
      {
        entityId: VALID_ENTITY_ULID,
        entityKind: 'character',
        hasAlteredState: true,
        stateCardId: '@state:soaked_coat',
        referenceRoleUsed: 'state_reference',
      },
      {
        entityId: VALID_PROP_ULID,
        entityKind: 'prop',
        hasAlteredState: false,
        referenceRoleUsed: 'identity',
      },
    ],
    modelSelection: { provider: 'higgsfield', modelId: 'seedance_2_5', kind: 'video' },
    exifOrientations: [1, 1, 1, 1, 1],
  });

  assert.equal(receipt.contract, 'contract.validation.structural/1');
  assert.equal(receipt.blocking, true);
  assert.equal(receipt.passed, true);

  // Replicate or non-EXIF-1 fails closed
  const failedReceipt = validateStructural({
    validationId: 'val-struct-fail',
    targetContract: 'media.shot_packet/1',
    payload: { ...FIXTURE_SHOT_PACKET_VALID, compiledPromptText: 'Render Elena clearly.' },
    modelSelection: { provider: 'replicate', modelId: 'flux-pro', kind: 'image' },
    exifOrientations: [6],
  });
  assert.equal(failedReceipt.passed, false);
  assert.equal(failedReceipt.checks.find((c) => c.rule === 'banned_render_or_id_leak').passed, false);
  assert.equal(failedReceipt.checks.find((c) => c.rule === 'model_registry_pin').passed, false);
  assert.equal(failedReceipt.checks.find((c) => c.rule === 'exif1_normalized_canvas').passed, false);
});

test('Gentle conflict alerts (contract.conflict_alert/1 & story.advisory_notice/1) enforce blocking:false + whereToFix + howToFix + suggestedPatches', () => {
  const alert = detectWardrobeStateConflict({
    projectId: 'proj-alpha',
    wardrobeCard: { cardId: '@wardrobe:blue_silk_dress', garmentSummary: 'sleeveless sapphire silk dress' },
    stateCard: { cardId: '@state:storm_arrival', wearTags: ['rain_soaked', 'sleeve_tear'] },
  });

  assert.ok(alert);
  assert.equal(alert.contract, 'contract.conflict_alert/1');
  assert.equal(alert.blocking, false);
  assert.deepEqual(alert.whereToFix, {
    primaryCardId: '@state:storm_arrival',
    primaryCardType: 'state',
    primaryFacet: 'wearTags',
    conflictingCardId: '@wardrobe:blue_silk_dress',
    conflictingCardType: 'wardrobe',
    conflictingFacet: 'garmentSummary',
  });
  assert.ok(alert.howToFix.includes('@state:storm_arrival'));
  assert.equal(alert.suggestedPatches.length, 1);
  assert.equal(alert.suggestedPatches[0].operation, 'replace');
  assert.equal(alert.suggestedPatches[0].cardId, '@state:storm_arrival');
  assert.equal(alert.suggestedPatches[0].facet, 'wearTags');
  assert.deepEqual(alert.suggestedPatches[0].suggestedValueHint, ['rain_soaked', 'hem_fray']);
  assert.equal(validateContract('contract.conflict_alert/1', alert).valid, true);

  // Aligned story.advisory_notice/1 also requires whereToFix + howToFix + suggestedPatches + blocking:false
  const advisoryValid = {
    contract: 'story.advisory_notice/1',
    noticeId: 'adv-01',
    projectId: 'proj-alpha',
    origin: 'checker',
    blocking: false,
    code: 'wardrobe_state_wear_mismatch',
    message: alert.message,
    tpIds: ['tp_0004'],
    whereToFix: alert.whereToFix,
    howToFix: alert.howToFix,
    suggestedPatches: alert.suggestedPatches,
  };
  assert.equal(validateContract('story.advisory_notice/1', advisoryValid).valid, true);

  // Missing whereToFix/howToFix/suggestedPatches or blocking:true MUST fail closed
  const { whereToFix: _omit, ...missingWhere } = alert;
  assert.equal(validateContract('contract.conflict_alert/1', missingWhere).valid, false);
  assert.equal(validateContract('contract.conflict_alert/1', { ...alert, blocking: true }).valid, false);
  assert.equal(validateContract('story.advisory_notice/1', { ...advisoryValid, suggestedPatches: [] }).valid, false);
  assert.throws(() => buildConflictAlert({ ...alert, howToFix: '' }));
});
