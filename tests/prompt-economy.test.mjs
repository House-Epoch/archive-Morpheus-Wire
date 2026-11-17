import test from 'node:test';
import assert from 'node:assert/strict';

import {
  ALLOWED_ROLES,
  BLOCK_ORDER,
  CONFLICT_ALERT_CONTRACT,
  buildConflictAlert,
  compilePromptEconomy,
  detectPromptAndWardrobeConflicts,
} from '../src/index.mjs';

function makeValidBaseParams(overrides = {}) {
  return {
    role: 'worker',
    contract: {
      contractId: 'media.shot_compose/1',
      objective: 'Compose active directing brief for Shot 04',
      tools: [
        { name: 'story.context.read', scope: 'job' },
        { name: 'cards.lookup', scope: 'job' },
      ],
    },
    boundary: [
      'Read only job-scoped context.',
      'Never emit internal database IDs or model-dispatch calls.',
    ],
    inputs: {
      styleSheetApproved: true,
      sceneLabel: 'Alleyway Rainstorm',
      dialogue: [
        'MARA: "Do not go near the dock."',
        'KAI: "I already have the lantern."',
      ],
    },
    output: 'Return shot directing cues only.',
    shotProse: 'Rain hitting a coat as Mara steps back, torn hem snagging a chair.',
    entityRefs: [
      {
        entityId: 'ent_01JABCDEFGHJKMNPQRSTUVWXYZ',
        name: 'Mara',
        entityKind: 'character',
        hasStateChange: true,
        referenceType: 'State reference',
      },
      {
        entityId: 'ent_01JZZZZZZZZZZZZZZZZZZZZZZZ',
        name: 'Brass Lantern',
        entityKind: 'prop',
        hasStateChange: false,
        referenceType: 'Identity',
      },
    ],
    ...overrides,
  };
}

test('enforces explicit 4-layer roles only and rejects generic "agent" labels', () => {
  for (const validRole of ALLOWED_ROLES) {
    const res = compilePromptEconomy(makeValidBaseParams({ role: validRole }));
    assert.equal(res.ok, true, `expected role "${validRole}" to compile cleanly`);
    assert.equal(res.role, validRole);
  }

  for (const badRole of ['agent', 'the agent', 'ai agent', 'assistant', '']) {
    const res = compilePromptEconomy(makeValidBaseParams({ role: badRole }));
    assert.equal(res.ok, false);
    assert.equal(res.compiledText, null);
    assert.ok(res.errors.some((e) => e.code === 'invalid_role'));
  }

  const phraseRes = compilePromptEconomy(
    makeValidBaseParams({
      role: { layer: 'worker', description: 'You are an agent handling shots.' },
    }),
  );
  assert.equal(phraseRes.ok, false);
  assert.ok(phraseRes.errors.some((e) => e.code === 'invalid_role'));
});

test('assembles strictly the 5 deterministic blocks with D12 job-scoped tools in CONTRACT', () => {
  const res = compilePromptEconomy(makeValidBaseParams());
  assert.equal(res.ok, true);
  assert.deepEqual(res.blockOrder, ['ROLE', 'CONTRACT', 'BOUNDARY', 'INPUTS', 'OUTPUT']);
  assert.deepEqual(Object.keys(res.blocks), [...BLOCK_ORDER]);

  const headings = [...res.compiledText.matchAll(/^\[(ROLE|CONTRACT|BOUNDARY|INPUTS|OUTPUT)\]$/gm)].map(
    (m) => m[1],
  );
  assert.deepEqual(headings, ['ROLE', 'CONTRACT', 'BOUNDARY', 'INPUTS', 'OUTPUT']);
  assert.match(res.blocks.CONTRACT, /D12 Job-Scoped Tools: story\.context\.read \[job\], cards\.lookup \[job\]/);

  const badToolsRes = compilePromptEconomy(
    makeValidBaseParams({
      contract: {
        objective: 'Compose shot',
        tools: [{ name: 'raw_sql.query', scope: 'global' }],
      },
    }),
  );
  assert.equal(badToolsRes.ok, false);
  assert.ok(badToolsRes.errors.some((e) => e.code === 'forbidden_unscoped_tool'));
});

test('enforces Image-Over-Text delineation while permitting active story-moment directing prose', () => {
  // Active directing prose is permitted
  const cleanRes = compilePromptEconomy(
    makeValidBaseParams({
      shotProse: 'Rain hitting a coat; she pulls the wet collar tighter, torn hem snagging a chair as she turns.',
    }),
  );
  assert.equal(cleanRes.ok, true);

  // Baseline style dump after approved Style Sheet is rejected
  const styleFieldDumpRes = compilePromptEconomy(
    makeValidBaseParams({
      inputs: {
        styleSheetApproved: true,
        styleProse: 'Muted watercolor wash with heavy ink outlines',
      },
    }),
  );
  assert.equal(styleFieldDumpRes.ok, false);
  assert.ok(styleFieldDumpRes.errors.some((e) => e.code === 'image_over_text_violation'));

  const styleProseDumpRes = compilePromptEconomy(
    makeValidBaseParams({
      shotProse: 'Oil painting look with pastel color palette as Mara opens the door.',
    }),
  );
  assert.equal(styleProseDumpRes.ok, false);
  assert.ok(styleProseDumpRes.errors.some((e) => e.code === 'image_over_text_violation'));

  // Appearance descriptor dump in shot prose is rejected
  const appearanceDumpRes = compilePromptEconomy(
    makeValidBaseParams({
      shotProse: 'A tall woman with long auburn hair and piercing green eyes wearing a crimson wool coat steps forward.',
    }),
  );
  assert.equal(appearanceDumpRes.ok, false);
  assert.ok(appearanceDumpRes.errors.some((e) => e.code === 'image_over_text_violation'));
});

test('enforces Smart Baseline Reuse and hard-blocks Character sheet fallback when hasStateChange === true', () => {
  // Unchanged character -> Character sheet allowed; unchanged prop -> Identity allowed
  const baselineOk = compilePromptEconomy(
    makeValidBaseParams({
      entityRefs: [
        { name: 'Mara', entityKind: 'character', hasStateChange: false, referenceType: 'Character sheet' },
        { name: 'Brass Lantern', entityKind: 'prop', hasStateChange: false, referenceType: 'Identity' },
      ],
    }),
  );
  assert.equal(baselineOk.ok, true);

  // Altered state -> fallback to Character sheet hard-blocked
  const fallbackBlocked = compilePromptEconomy(
    makeValidBaseParams({
      entityRefs: [
        { name: 'Mara', entityKind: 'character', hasStateChange: true, referenceType: 'Character sheet' },
      ],
    }),
  );
  assert.equal(fallbackBlocked.ok, false);
  assert.ok(fallbackBlocked.errors.some((e) => e.code === 'missing_state_reference'));

  // Altered state -> State reference allowed
  const stateRefOk = compilePromptEconomy(
    makeValidBaseParams({
      entityRefs: [
        { name: 'Mara', entityKind: 'character', hasStateChange: true, referenceType: 'State reference' },
      ],
    }),
  );
  assert.equal(stateRefOk.ok, true);
});

test('regex safety gate bans render/rendering/renderer and leaked internal IDs without altering verbatim dialogue', () => {
  // Valid non-boundary words ("surrender", "tender") pass and verbatim dialogue stays untouched
  const verbatimLines = [
    'MARA: "Do not surrender the key — keep it safe!"',
    'KAI: "I won\'t."',
  ];
  const okRes = compilePromptEconomy(
    makeValidBaseParams({
      inputs: {
        styleSheetApproved: true,
        dialogue: verbatimLines,
      },
      shotProse: 'Mara holds the tender envelope over the candle flame.',
    }),
  );
  assert.equal(okRes.ok, true);
  assert.deepEqual(okRes.preservedDialogue, verbatimLines);
  for (const line of verbatimLines) {
    assert.ok(okRes.compiledText.includes(line));
  }
  // Structured entityId metadata does not leak into compiled prompt text
  assert.equal(/ent_01/.test(okRes.compiledText), false);

  // Word-boundary case-insensitive ban on render / rendering / renderer
  for (const token of ['Render', 'rendering', 'RENDERER']) {
    const res = compilePromptEconomy(
      makeValidBaseParams({
        shotProse: `Use the ${token} pass for Mara stepping through the doorway.`,
      }),
    );
    assert.equal(res.ok, false);
    assert.equal(res.compiledText, null);
    assert.ok(res.errors.some((e) => e.code === 'banned_prompt_token'));
    assert.deepEqual(res.preservedDialogue, makeValidBaseParams().inputs.dialogue);
  }

  // Leaked internal IDs (ent_*, tp_*, sha256:*)
  for (const leakedId of [
    'ent_01JABCDEFGHJKMNPQRSTUVWXYZ',
    'tp_0042',
    'sha256:9f86d081884c7d659a2feaa0c55ad015',
  ]) {
    const res = compilePromptEconomy(
      makeValidBaseParams({
        shotProse: `Mara picks up ${leakedId} from the desk.`,
      }),
    );
    assert.equal(res.ok, false);
    assert.ok(res.errors.some((e) => e.code === 'raw_id_leak'));
  }

  // softTokenWarn emits non-blocking advisory warning
  const warnRes = compilePromptEconomy(makeValidBaseParams({ softTokenWarn: 10 }));
  assert.equal(warnRes.ok, true);
  assert.equal(warnRes.tokenEstimate.exceedsSoftWarn, true);
  assert.ok(warnRes.warnings.some((w) => w.code === 'soft_token_warn' && w.blocking === false));
});

test('buildConflictAlert enforces gentle contract.conflict_alert/1 with mandatory WHERE and HOW fields', () => {
  const alert = buildConflictAlert({
    code: 'wardrobe_state_wear_conflict',
    message: 'Sleeveless dress conflicts with sleeve_tear.',
    whereToFix: {
      primaryCardId: 'state_mara_act2',
      primaryCardType: 'state',
      primaryFacet: 'wear',
      conflictingCardId: 'wardrobe_blue_dress',
      conflictingCardType: 'wardrobe',
      conflictingFacet: 'garment',
    },
    howToFix: 'Remove "sleeve_tear" from State card "state_mara_act2" field "wear".',
    suggestedPatches: [
      { operation: 'remove', cardId: 'state_mara_act2', facet: 'wear', suggestedValueHint: 'sleeve_tear' },
    ],
  });

  assert.equal(alert.contract, CONFLICT_ALERT_CONTRACT);
  assert.equal(alert.blocking, false);
  assert.equal(alert.whereToFix.primaryCardId, 'state_mara_act2');
  assert.equal(alert.whereToFix.conflictingCardId, 'wardrobe_blue_dress');
  assert.match(alert.howToFix, /state_mara_act2/);
  assert.equal(alert.suggestedPatches.length, 1);

  assert.throws(() =>
    buildConflictAlert({
      code: 'bad_blocking',
      blocking: true,
      message: 'Should fail',
      whereToFix: { primaryCardId: 'c1', primaryCardType: 'shot', primaryFacet: 'shotProse' },
      howToFix: 'Fix it.',
      suggestedPatches: [{ operation: 'remove', cardId: 'c1', facet: 'shotProse' }],
    }),
  );

  assert.throws(() =>
    buildConflictAlert({
      code: 'missing_how',
      message: 'Should fail',
      whereToFix: { primaryCardId: 'c1', primaryCardType: 'shot', primaryFacet: 'shotProse' },
      howToFix: '',
      suggestedPatches: [{ operation: 'remove', cardId: 'c1', facet: 'shotProse' }],
    }),
  );

  assert.throws(() =>
    buildConflictAlert({
      code: 'missing_patches',
      message: 'Should fail',
      whereToFix: { primaryCardId: 'c1', primaryCardType: 'shot', primaryFacet: 'shotProse' },
      howToFix: 'Fix field shotProse on c1.',
      suggestedPatches: [],
    }),
  );
});

test('detectPromptAndWardrobeConflicts detects sleeveless vs sleeve_tear, inclusions vs exclusions, and shot prose look leaks with WHERE & HOW', () => {
  const alerts = detectPromptAndWardrobeConflicts({
    wardrobeCards: [
      {
        cardId: 'wardrobe_summer_dress',
        entityId: 'mara',
        garment: 'sleeveless navy linen dress',
      },
    ],
    stateCards: [
      {
        cardId: 'state_mara_alley',
        entityId: 'mara',
        wardrobeCardId: 'wardrobe_summer_dress',
        wear: ['muddy_hem', 'sleeve_tear'],
      },
    ],
    shotCards: [
      {
        cardId: 'shot_04',
        entityCardId: 'char_mara',
        styleSheetCardId: 'style_noir_01',
        inclusions: ['fedora hat', 'heavy rain'],
        exclusions: ['without fedora hat', 'dry'],
        shotProse: 'Mara has piercing blue eyes and oil painting look as she crosses the alley.',
      },
    ],
  });

  // (a) sleeveless Wardrobe vs sleeve_tear State wear
  const wardrobeAlert = alerts.find((a) => a.code === 'wardrobe_state_wear_conflict');
  assert.ok(wardrobeAlert);
  assert.equal(wardrobeAlert.contract, 'contract.conflict_alert/1');
  assert.equal(wardrobeAlert.blocking, false);
  assert.deepEqual(wardrobeAlert.whereToFix, {
    primaryCardId: 'state_mara_alley',
    primaryCardType: 'state',
    primaryFacet: 'wear',
    conflictingCardId: 'wardrobe_summer_dress',
    conflictingCardType: 'wardrobe',
    conflictingFacet: 'garment',
  });
  assert.match(wardrobeAlert.howToFix, /state_mara_alley/);
  assert.match(wardrobeAlert.howToFix, /wear/);
  assert.ok(
    wardrobeAlert.suggestedPatches.some(
      (p) => p.operation === 'remove' && p.cardId === 'state_mara_alley' && p.facet === 'wear' && p.suggestedValueHint === 'sleeve_tear',
    ),
  );

  // (b) contradictory inclusions vs exclusions
  const contradictionAlerts = alerts.filter((a) => a.code === 'contradictory_inclusions_exclusions');
  assert.equal(contradictionAlerts.length, 2);
  for (const cAlert of contradictionAlerts) {
    assert.equal(cAlert.blocking, false);
    assert.equal(cAlert.whereToFix.primaryCardId, 'shot_04');
    assert.equal(cAlert.whereToFix.primaryFacet, 'inclusions');
    assert.equal(cAlert.whereToFix.conflictingFacet, 'exclusions');
    assert.match(cAlert.howToFix, /shot_04/);
    assert.ok(cAlert.suggestedPatches.length >= 1);
  }

  // (c) accidental look-descriptor leak in shot prose
  const leakAlerts = alerts.filter((a) => a.code === 'shot_prose_look_leak');
  assert.ok(leakAlerts.length >= 2);
  for (const lAlert of leakAlerts) {
    assert.equal(lAlert.blocking, false);
    assert.equal(lAlert.whereToFix.primaryCardId, 'shot_04');
    assert.equal(lAlert.whereToFix.primaryCardType, 'shot');
    assert.equal(lAlert.whereToFix.primaryFacet, 'shotProse');
    assert.match(lAlert.howToFix, /shot_04/);
    assert.match(lAlert.howToFix, /shotProse/);
    assert.ok(lAlert.suggestedPatches.some((p) => p.operation === 'remove' && p.cardId === 'shot_04' && p.facet === 'shotProse'));
  }

  // Clean active directing prose produces zero alerts
  const cleanAlerts = detectPromptAndWardrobeConflicts({
    shotCards: [
      {
        cardId: 'shot_05',
        inclusions: ['brass lantern'],
        exclusions: ['umbrella'],
        shotProse: 'Rain hitting a coat as the torn hem snags a chair.',
      },
    ],
  });
  assert.deepEqual(cleanAlerts, []);
});
