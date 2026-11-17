import test from 'node:test';
import assert from 'node:assert/strict';

import {
  STRIPPED_WORKER_OPERATIONAL_FIELDS,
  validateContract,
  validatePromptTextClean,
} from '@morpheus/contracts';

import {
  ALLOWED_ROLES,
  BLOCK_ORDER,
  CONFLICT_ALERT_CONTRACT,
  PARTICIPATION_POLICIES,
  PARTICIPATION_PROFILES,
  PROGRESSIVE_LAYERS,
  buildEngineMadeStarterCards,
  compilePromptEconomy,
  createFoundryRegistry,
  getEngineMadeCardTemplates,
  getMediumPlaybook,
  lintPlaybookCatalog,
  lintPromptText,
  lintSkillMetadata,
  listMediumPlaybooks,
  runT25QualificationSuite,
  switchParticipationProfile,
} from '../src/index.mjs';

const REQUIRED_17_PLAYBOOK_IDS = [
  'storyhouse/intake-concept',
  'storyhouse/adaptation',
  'storyhouse/scene-development',
  'storyhouse/world-character',
  'storyhouse/continuity-revision',
  'storyhouse/story-atom-two-step',
  'storyhouse/reference-creation',
  'storyhouse/spatial-staging',
  'storyhouse/comic-composition',
  'storyhouse/storyboard-composition',
  'storyhouse/film-direction',
  'storyhouse/trailer-editing',
  'storyhouse/music-video-performance',
  'storyhouse/dialogue-audio',
  'storyhouse/review-correction',
  'storyhouse/assembly-delivery',
  'storyhouse/room-coordination',
];

test('foundry loads all 18 versioned playbooks with verified digests, 4-layer roles, and @morpheus/contracts parity', () => {
  const foundry = createFoundryRegistry();
  const playbooks = foundry.listPlaybooks();

  assert.equal(playbooks.length, 18);
  assert.equal(foundry.lintResult.valid, true);
  assert.equal(validateContract('skills.catalog/1', foundry.catalogContract).valid, true);

  const ids = new Set(playbooks.map((p) => p.skillId));
  for (const requiredId of REQUIRED_17_PLAYBOOK_IDS) {
    assert.ok(ids.has(requiredId), `Missing required playbook ${requiredId}`);
  }
  assert.ok(ids.has('storyhouse/media-execution'), 'Expected 18th playbook storyhouse/media-execution');

  // Verify legacy aliases resolve seamlessly
  assert.equal(foundry.resolveSkillId('source-adoption'), 'storyhouse/adaptation');
  assert.equal(foundry.resolveSkillId('reference-direction'), 'storyhouse/reference-creation');
  assert.equal(foundry.resolveSkillId('trailer-direction'), 'storyhouse/trailer-editing');
  assert.equal(foundry.resolveSkillId('music-video-direction'), 'storyhouse/music-video-performance');
  assert.equal(foundry.resolveSkillId('timed-shot-direction'), 'storyhouse/film-direction');

  // Every playbook uses one of the 4 explicit roles and compiles cleanly through 5-block Prompt Economy
  for (const pb of playbooks) {
    assert.ok(ALLOWED_ROLES.includes(pb.role), `Playbook ${pb.skillId} has invalid role ${pb.role}`);
    assert.deepEqual(Object.keys(pb.participationProfiles).sort(), [...PARTICIPATION_PROFILES].sort());

    const compiled = foundry.compilePlaybookPrompt(pb.skillId, {
      participationProfile: 'collaborate',
      inputs: {
        styleSheetApproved: true,
        sceneLabel: 'Rainy Harbor Pier',
      },
      shotProse: 'Elena steps onto the wet timber dock and lowers her lantern.',
    });
    assert.equal(compiled.ok, true, `Prompt compilation failed for ${pb.skillId}: ${JSON.stringify(compiled.errors)}`);
    assert.deepEqual(compiled.blockOrder, [...BLOCK_ORDER]);
    for (const blockKey of ['ROLE', 'BOUNDARY', 'INPUTS', 'OUTPUT']) {
      assert.equal(
        validatePromptTextClean(compiled.blocks[blockKey]).valid,
        true,
        `Block ${blockKey} failed prompt cleanliness for ${pb.skillId}`,
      );
    }
  }
});

test('Goal 9 key playbooks encode locked Two-Step, Nano Banana 2.1, Comic Overlay, Audio-First/S-14/Flipbook, and where/how repair semantics', () => {
  const foundry = createFoundryRegistry();

  const twoStep = foundry.loadTask('story-atom-two-step');
  assert.equal(twoStep.role, 'orchestrator');
  assert.match(twoStep.playbookMarkdown, /Step 1/i);
  assert.match(twoStep.playbookMarkdown, /medium/i);
  assert.match(twoStep.playbookMarkdown, /Step 2/i);
  assert.match(twoStep.playbookMarkdown, /50.*TP|50`-TP/i);
  assert.match(twoStep.playbookMarkdown, /Opus Context Duration/i);
  assert.match(twoStep.playbookMarkdown, /Audio-Anchored Duration/i);

  const refCreation = foundry.loadTask('reference-creation');
  assert.match(refCreation.playbookMarkdown, /Smart Baseline Reuse/);
  assert.match(refCreation.playbookMarkdown, /Nano Banana 2\.1/);
  assert.match(refCreation.playbookMarkdown, /style_sheet/);

  const comicComp = foundry.loadTask('comic-composition');
  assert.match(comicComp.playbookMarkdown, /Nano Banana 2\.1/);
  assert.match(comicComp.playbookMarkdown, /Graphical Normalization & Correction Layer/);
  assert.match(comicComp.playbookMarkdown, /media\.comic_balloon_patch\/1/);

  const dialogueAudio = foundry.loadTask('dialogue-audio');
  assert.match(dialogueAudio.playbookMarkdown, /Generate Audio First/);
  assert.match(dialogueAudio.playbookMarkdown, /text2speech_v2/);
  assert.match(dialogueAudio.playbookMarkdown, /S-14/);
  assert.match(dialogueAudio.playbookMarkdown, /Animated Voiced Comic Flipbook/);

  const reviewCorr = foundry.loadTask('review-correction');
  assert.match(reviewCorr.playbookMarkdown, /whereToFix/);
  assert.match(reviewCorr.playbookMarkdown, /howToFix/);
});

test('5-layer progressive discovery bounds context, pins versions, generates worker_input schemas, and surfaces Layer 5 recovery', () => {
  const foundry = createFoundryRegistry();
  assert.deepEqual(PROGRESSIVE_LAYERS, ['entry', 'task', 'contract', 'deep_context', 'recovery']);

  // Layer 1: Entry returns compact catalog only with pagination
  const entryPage1 = foundry.discoverEntry({
    projectId: 'proj-01',
    participationProfile: 'hands_on',
    limit: 6,
    cursor: 0,
  });
  assert.equal(entryPage1.layer, 'entry');
  assert.equal(entryPage1.returnedCount, 6);
  assert.equal(entryPage1.remainingItems, 12);
  assert.equal(entryPage1.truncated, true);
  assert.ok(entryPage1.continuationHandle);
  assert.equal(entryPage1.items[0].playbookMarkdown, undefined);

  // Layer 2: Task loads single playbook body and supports version pinning
  const task = foundry.loadTask('storyhouse/film-direction', {
    projectId: 'proj-01',
    runId: 'run-01',
    pinnedVersion: '1.0.0',
    participationProfile: 'collaborate',
  });
  assert.equal(task.layer, 'task');
  assert.equal(task.version, '1.0.0');
  assert.equal(task.role, 'worker');
  assert.equal(validateContract('skills.release/1', task.releaseContract).valid, true);
  assert.throws(() => foundry.loadTask('storyhouse/film-direction', { pinnedVersion: '9.9.9' }));

  // Layer 3: Contract generates closed worker_input schemas from @morpheus/contracts
  const contractLayer = foundry.loadContract('storyhouse/film-direction');
  assert.equal(contractLayer.layer, 'contract');
  assert.equal(validateContract('skills.binding/1', contractLayer.bindingContract).valid, true);
  assert.equal(validateContract('skills.prompt_template/1', contractLayer.promptTemplateContract).valid, true);

  const shotPacketFrag = contractLayer.contractFragments.find((f) => f.contractId === 'media.shot_packet/1');
  assert.ok(shotPacketFrag);
  assert.equal(shotPacketFrag.schemaVariant, 'worker_input');
  assert.equal(shotPacketFrag.higgsfieldModelRegistry.provider, 'higgsfield');
  for (const strippedField of STRIPPED_WORKER_OPERATIONAL_FIELDS) {
    assert.equal(strippedField in (shotPacketFrag.schema.properties ?? {}), false);
  }

  // Layer 4: Bounded deep context retrieval preserves provisional vs authored provenance
  const deep1 = foundry.loadDeepContext('storyhouse/adaptation', {
    handles: ['context.source_window', 'context.provisional_proposals'],
    availableContext: {
      'context.source_window': { provenance: 'authored', data: { excerpt: 'Pier scene' } },
      'context.provisional_proposals': { provenance: 'provisional', data: { candidates: 3 } },
    },
    maxItems: 1,
    cursor: 0,
  });
  assert.equal(deep1.truncated, true);
  assert.equal(deep1.remainingItems, 1);
  assert.equal(deep1.records[0].provenance, 'authored');

  const deep2 = foundry.loadDeepContext('storyhouse/adaptation', {
    handles: ['context.source_window', 'context.provisional_proposals'],
    availableContext: {
      'context.source_window': { provenance: 'authored', data: { excerpt: 'Pier scene' } },
      'context.provisional_proposals': { provenance: 'provisional', data: { candidates: 3 } },
    },
    maxItems: 1,
    cursor: 1,
  });
  assert.equal(deep2.truncated, false);
  assert.equal(deep2.records[0].provenance, 'provisional');

  // Layer 5: Recovery returns gentle contract.conflict_alert/1 with whereToFix & howToFix
  const recovery = foundry.loadRecovery('storyhouse/continuity-revision', {
    cardInspectionInput: {
      wardrobeCards: [{ cardId: 'wardrobe_dress', entityId: 'mara', garment: 'sleeveless linen dress' }],
      stateCards: [{ cardId: 'state_mara', entityId: 'mara', wardrobeCardId: 'wardrobe_dress', wear: ['sleeve_tear'] }],
    },
  });
  assert.equal(recovery.layer, 'recovery');
  assert.equal(recovery.conflictAlerts.length, 1);
  assert.equal(recovery.conflictAlerts[0].contract, CONFLICT_ALERT_CONTRACT);
  assert.equal(recovery.conflictAlerts[0].blocking, false);
  assert.equal(recovery.conflictAlerts[0].whereToFix.primaryCardId, 'state_mara');
  assert.equal(recovery.conflictAlerts[0].whereToFix.primaryFacet, 'wear');
  assert.match(recovery.conflictAlerts[0].howToFix, /state_mara/);
});

test('ubiquitous lexicon linter rejects generic agent roles, banned render tokens, retired providers, wallet terms, and unknown contracts', () => {
  const baseSkill = {
    skillId: 'storyhouse/test-skill',
    version: '1.0.0',
    role: 'worker',
    lifecycleState: 'draft',
    compatibleContracts: ['story.card_patch/1'],
    d12Tools: [{ name: 'story.card.patch', scope: 'job' }],
    ownedFacets: ['action_beats'],
    participationProfiles: {
      hands_on: { checkpointRule: 'Confirm every beat.', expandsSpendAuthorization: false },
      collaborate: { checkpointRule: 'Confirm major beats.', expandsSpendAuthorization: false },
      delegate: { checkpointRule: 'Execute within brief.', expandsSpendAuthorization: false },
    },
  };

  assert.equal(lintSkillMetadata(baseSkill).valid, true);

  // Reject generic "agent" role
  const badRole = lintSkillMetadata({ ...baseSkill, role: 'agent' });
  assert.equal(badRole.valid, false);
  assert.ok(badRole.errors.some((e) => e.code === 'invalid_role'));

  // Reject banned render/rendering/renderer token
  const badRender = lintSkillMetadata(
    { ...baseSkill, purpose: 'Use rendering pass on scene' },
    { markdownBody: 'Run the renderer now.' },
  );
  assert.equal(badRender.valid, false);
  assert.ok(badRender.errors.some((e) => e.code === 'banned_prompt_token'));

  // Reject retired provider & model
  const badProvider = lintSkillMetadata({ ...baseSkill, purpose: 'Dispatch via replicate zimage' });
  assert.equal(badProvider.valid, false);
  assert.ok(badProvider.errors.some((e) => e.code === 'retired_provider_reference'));
  assert.ok(badProvider.errors.some((e) => e.code === 'retired_model_reference'));

  // Reject wallet/credit budget terms
  const badWallet = lintSkillMetadata({ ...baseSkill, purpose: 'Check morpheus_wallet credit_budget first' });
  assert.equal(badWallet.valid, false);
  assert.ok(badWallet.errors.some((e) => e.code === 'forbidden_wallet_or_budget_term'));

  // Reject unknown @morpheus/contracts namespace & unscoped D12 tool
  const badContractAndTool = lintSkillMetadata({
    ...baseSkill,
    compatibleContracts: ['story.nonexistent/9'],
    d12Tools: [{ name: 'raw_sql.query', scope: 'global' }],
  });
  assert.equal(badContractAndTool.valid, false);
  assert.ok(badContractAndTool.errors.some((e) => e.code === 'unknown_contract_ref'));
  assert.ok(badContractAndTool.errors.some((e) => e.code === 'forbidden_unscoped_tool'));

  // Reject spend-expanding participation profile
  const badProfile = lintSkillMetadata({
    ...baseSkill,
    participationProfiles: {
      ...baseSkill.participationProfiles,
      delegate: { checkpointRule: 'Auto-spend.', expandsSpendAuthorization: true },
    },
  });
  assert.equal(badProfile.valid, false);
  assert.ok(badProfile.errors.some((e) => e.code === 'participation_widens_spend'));

  // Prompt text linter rejects leaked IDs and banned tokens
  assert.equal(lintPromptText('Use renderer on ent_01JH8Z9X2M4K6P7Q8R9S0T1V2W').valid, false);
  assert.equal(lintPromptText('Rain hits the wooden dock as Elena lifts her lantern.').valid, true);
});

test('participation profile switches preserve attempt state and never expand spend authorization', () => {
  for (const mode of PARTICIPATION_PROFILES) {
    assert.equal(PARTICIPATION_POLICIES[mode].expandsSpendAuthorization, false);
    assert.equal(PARTICIPATION_POLICIES[mode].silenceIsPermission, false);
  }

  const switched = switchParticipationProfile({
    projectId: 'proj-01',
    runId: 'run-01',
    currentMode: 'hands_on',
    nextMode: 'delegate',
    policyRevision: 2,
    currentAttempt: 2,
    safeBoundary: 'post_scene_review',
  });

  assert.equal(switched.mode, 'delegate');
  assert.equal(switched.policyRevision, 3);
  assert.equal(switched.preservedAttempt, 2);
  assert.equal(switched.expandsSpendAuthorization, false);
  assert.equal(
    validateContract('runtime.participation/1', {
      contract: switched.contract,
      projectId: switched.projectId,
      runId: switched.runId,
      mode: switched.mode,
    }).valid,
    true,
  );
});

test('T25 fresh-seat black-box qualification harness passes 3 independent runs per profile without human handholding', () => {
  const result = runT25QualificationSuite({ runsPerProfile: 3 });

  assert.equal(result.suite, 'T25');
  assert.equal(result.passed, true);
  assert.equal(result.caseCount, 5);
  assert.equal(result.runsPerProfile, 3);
  assert.equal(result.totalRuns, 45); // 5 cases * 3 profiles * 3 runs

  // Verify every qualification case and receipt validates against @morpheus/contracts
  for (const qc of result.caseContracts) {
    assert.equal(validateContract('runtime.agent_qualification_case/1', qc).valid, true);
  }
  for (const trial of result.trials) {
    assert.equal(validateContract('runtime.agent_qualification_receipt/1', trial.receipt).valid, true);
    assert.deepEqual(trial.stepsExecuted, ['discover', 'context', 'skill', 'tool', 'edit', 'inspect', 'continue']);
    assert.equal(trial.interventionsCount, 0);
    assert.equal(trial.wrongFacetWrites, 0);
    assert.equal(trial.repeatedUnchangedErrors, 0);
    assert.equal(trial.abandoned, false);
    assert.equal(trial.expandsSpendAuthorization, false);
  }

  // Verify all 3 participation profiles hit 100% pass rate with 0 interventions
  for (const profile of PARTICIPATION_PROFILES) {
    const summary = result.profileSummaries[profile];
    assert.equal(summary.runsPerCase, 3);
    assert.equal(summary.totalRuns, 15);
    assert.equal(summary.passedRuns, 15);
    assert.equal(summary.passRate, 1);
    assert.equal(summary.meanInterventions, 0);
    assert.equal(summary.totalWrongFacetWrites, 0);
    assert.equal(summary.totalRepeatedUnchangedErrors, 0);
    assert.equal(summary.usefulNextStepRate, 1);
    assert.equal(summary.expandsSpendAuthorization, false);
    assert.ok(summary.meanContextTokens > 0);
  }

  // Verify autonomous conflict self-repair occurred in case-03 without human help
  const conflictTrials = result.trials.filter((t) => t.caseId === 't25-case-03-revision-and-conflict-repair');
  assert.equal(conflictTrials.length, 9);
  for (const ct of conflictTrials) {
    assert.equal(ct.recoveryEffortSteps, 1);
    assert.equal(ct.interventionsCount, 0);
  }

  // Existing compilePromptEconomy remains intact
  const smoke = compilePromptEconomy({
    role: 'worker',
    contract: { objective: 'Smoke check', tools: [{ name: 'story.card.patch', scope: 'job' }] },
    boundary: 'Read only scoped cards.',
    inputs: { styleSheetApproved: true },
    output: 'Return CardPatch.',
  });
  assert.equal(smoke.ok, true);
});

test('medium playbooks and Engine-Made Cards starter templates cover all 5 mediums cleanly', () => {
  const mediums = listMediumPlaybooks();
  assert.equal(mediums.length, 5);

  const film = getMediumPlaybook('film_cut');
  assert.equal(film.shotKind, 'clip');
  assert.equal(film.requiresPrevisVideo, true);
  assert.equal(film.requiresActorFreeLocationGrid, true);
  assert.equal(film.requiresHumanQualityGate, true);
  assert.equal(film.sevenPartShotOrder.length, 7);

  const comic = getMediumPlaybook('comic');
  assert.equal(comic.medium, 'comic_book');
  assert.equal(comic.aspectRatio, '2:3');
  assert.equal(comic.shotKind, 'page');
  assert.equal(comic.requiresPrevisVideo, false);

  const sb = getMediumPlaybook('storyboard');
  assert.equal(sb.requiresBlockingStill, true);
  assert.equal(sb.shotKind, 'frame');

  const templates = getEngineMadeCardTemplates();
  for (const key of [
    'style_sheet',
    'identity',
    'character_sheet',
    'prop_reference',
    'state_reference',
    'location_reference',
    'virtual_set',
    'clip',
    'page',
  ]) {
    assert.ok(templates[key], `Missing Engine-Made Card template "${key}"`);
    assert.equal(templates[key].ownerLayer, 'engine');
  }

  const starter = buildEngineMadeStarterCards({
    projectId: 'proj_starter',
    medium: 'film_cut',
    entities: [
      { name: 'Maya Lin', kind: 'character' },
      { name: 'Brass Lantern', kind: 'prop' },
      { name: 'Wet Dock', kind: 'location' },
    ],
    states: [{ owner: 'Maya Lin', name: 'maya_soaked' }],
    scenes: ['dock_arrival'],
    shots: [{ name: 'dock_wide' }],
  });
  const cardTypes = new Set(starter.cards.map((c) => c.card));
  for (const expected of [
    'style_sheet',
    'generation_settings',
    'identity',
    'character_sheet',
    'state_reference',
    'prop_reference',
    'location_reference',
    'virtual_set',
    'clip',
  ]) {
    assert.ok(cardTypes.has(expected), `Starter pack missing "${expected}"`);
  }
});
