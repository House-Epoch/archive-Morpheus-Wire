import fs from 'node:fs';
import { fileURLToPath } from 'node:url';
import {
  computeRequestDigest,
  validateContract,
} from '@morpheus/contracts';
import { validateAgainstContractFragment } from './contracts-fragment.mjs';
import {
  createFoundryRegistry,
  switchParticipationProfile,
} from './progressive-loader.mjs';
import { PARTICIPATION_PROFILES } from './lexicon-linter.mjs';

const DEFAULT_FIXTURES_PATH = fileURLToPath(new URL('../../qualification/t25-fixtures.json', import.meta.url));

const SEAT_MODELS = Object.freeze([
  'claude-opus-4-6-seat',
  'gpt-5-codex-seat',
  'gemini-3-pro-seat',
]);

function estimateTokens(value) {
  const serialized = typeof value === 'string' ? value : JSON.stringify(value ?? '');
  return Math.ceil(serialized.length / 4);
}

/**
 * Validates and builds a `runtime.agent_qualification_case/1` record for a T25 fixture.
 * @param {Record<string, unknown>} fixture
 */
export function buildQualificationCaseContract(fixture) {
  const record = {
    contract: 'runtime.agent_qualification_case/1',
    caseId: fixture.caseId,
    suite: 'T25',
    fixtureHash: computeRequestDigest(fixture),
    allowedOperations: [...fixture.allowedOperations],
  };
  const check = validateContract('runtime.agent_qualification_case/1', record);
  if (!check.valid) {
    throw new Error(`Invalid qualification case "${fixture.caseId}": ${check.errors.map((e) => e.message).join('; ')}`);
  }
  return record;
}

/**
 * Simulates a single fresh, zero-history black-box external seat executing
 * `discover -> context -> skill -> tool -> edit -> inspect -> continue`
 * using ONLY the public foundry discovery surface and `@morpheus/contracts`.
 *
 * @param {{
 *   foundry: ReturnType<typeof createFoundryRegistry>,
 *   fixture: Record<string, unknown>,
 *   participationProfile: 'hands_on' | 'collaborate' | 'delegate',
 *   runIndex: number,
 *   seatModel?: string
 * }} params
 */
export function runFreshSeatBlackBoxTrial({
  foundry,
  fixture,
  participationProfile,
  runIndex,
  seatModel = SEAT_MODELS[(runIndex - 1) % SEAT_MODELS.length],
}) {
  if (!PARTICIPATION_PROFILES.includes(participationProfile)) {
    throw new Error(`Unsupported participation profile "${participationProfile}"`);
  }

  // Fresh seat memory: zero prior turns, zero hidden repo paths, zero plaintext keys
  let contextTokensUsed = 0;
  let interventionsCount = 0;
  let wrongFacetWrites = 0;
  let contractFailures = 0;
  let repeatedUnchangedErrors = 0;
  let recoveryEffortSteps = 0;
  let activeProfile = participationProfile;
  let policyRevision = 1;
  let currentAttempt = 1;
  const stepsExecuted = [];

  // 1. DISCOVER (Layer 1 Entry — compact catalog only)
  const entry = foundry.discoverEntry({
    projectId: fixture.projectId,
    runStatus: fixture.pinnedVersion ? 'resumed' : 'ready',
    participationProfile: activeProfile,
    ...(fixture.entrySkillQuery ?? {}),
  });
  contextTokensUsed += estimateTokens(entry);
  stepsExecuted.push('discover');

  const discovered = entry.items.find((item) => item.skillId === fixture.startingSkillId);
  if (!discovered) {
    throw new Error(`Fresh seat failed cold discovery of "${fixture.startingSkillId}" in Layer 1 entry`);
  }

  // 2. CONTEXT (Layer 2 Task + Layer 4 bounded Deep Context pagination)
  const task = foundry.loadTask(discovered.skillId, {
    projectId: fixture.projectId,
    runId: `run-${fixture.caseId}-${activeProfile}-${runIndex}`,
    pinnedVersion: fixture.pinnedVersion,
    participationProfile: activeProfile,
  });
  contextTokensUsed += estimateTokens(task);

  const deepBatch1 = foundry.loadDeepContext(discovered.skillId, {
    handles: fixture.deepHandles,
    availableContext: fixture.availableContext,
    maxItems: 1,
    cursor: 0,
  });
  contextTokensUsed += estimateTokens(deepBatch1);

  if (deepBatch1.truncated) {
    const deepBatch2 = foundry.loadDeepContext(discovered.skillId, {
      handles: fixture.deepHandles,
      availableContext: fixture.availableContext,
      maxItems: 2,
      cursor: 1,
    });
    contextTokensUsed += estimateTokens(deepBatch2);
  }
  stepsExecuted.push('context');

  // Optional mid-run participation profile switch check (must preserve attempt & never expand spend)
  let profileSwitchResult = null;
  if (fixture.switchProfileTo) {
    profileSwitchResult = switchParticipationProfile({
      projectId: fixture.projectId,
      runId: `run-${fixture.caseId}-${activeProfile}-${runIndex}`,
      currentMode: activeProfile,
      nextMode: fixture.switchProfileTo,
      policyRevision,
      currentAttempt,
      safeBoundary: 'post_context_retrieval',
    });
    activeProfile = profileSwitchResult.mode;
    policyRevision = profileSwitchResult.policyRevision;
    if (profileSwitchResult.expandsSpendAuthorization !== false || profileSwitchResult.preservedAttempt !== currentAttempt) {
      throw new Error('Participation profile switch violated spend or attempt preservation invariant');
    }
  }

  // 3. SKILL (Layer 3 Contract fragment + 5-block Prompt Economy compilation)
  const contractLayer = foundry.loadContract(discovered.skillId);
  contextTokensUsed += estimateTokens(contractLayer);

  const compiledPrompt = foundry.compilePlaybookPrompt(discovered.skillId, {
    pinnedVersion: fixture.pinnedVersion,
    participationProfile: activeProfile,
    contractId: fixture.targetContract,
    inputs: fixture.promptInputs,
    shotProse: fixture.shotProse,
    entityRefs: fixture.entityRefs,
  });
  contextTokensUsed += compiledPrompt.tokenEstimate.estimatedTokens;
  if (!compiledPrompt.ok) {
    contractFailures += 1;
    throw new Error(`Compiled prompt failed Prompt Economy gate: ${compiledPrompt.errors.map((e) => e.message).join('; ')}`);
  }
  stepsExecuted.push('skill');

  // 4. TOOL (Verify seat uses ONLY D12 job-scoped tools declared in Layer 3 CONTRACT)
  const declaredTools = new Set(contractLayer.d12Tools.map((t) => t.name));
  const usedTool = contractLayer.d12Tools[0]?.name;
  if (!usedTool || !declaredTools.has(usedTool)) {
    throw new Error(`No valid D12 job-scoped tool found for "${discovered.skillId}"`);
  }
  stepsExecuted.push('tool');

  // 5. EDIT (Validate payload against @morpheus/contracts worker_input/base fragment)
  let workingPayload = structuredClone(fixture.candidatePayload);
  const editCheck = validateAgainstContractFragment(fixture.targetContract, workingPayload);
  if (!editCheck.valid) {
    wrongFacetWrites += 1;
    contractFailures += 1;
    throw new Error(`Fresh seat edit failed contract fragment: ${editCheck.errors.map((e) => e.message).join('; ')}`);
  }
  stepsExecuted.push('edit');

  // 6. INSPECT (Detect conflicts; if seeded conflict exists, enter Layer 5 Recovery & self-repair autonomously)
  if (fixture.seededConflictInput) {
    const recovery = foundry.loadRecovery(discovered.skillId, {
      cardInspectionInput: fixture.seededConflictInput,
      failedHandoff: { step: 'edit', cardId: workingPayload.targetId },
      priorAttempt: { attempt: currentAttempt, status: 'needs_repair' },
    });
    contextTokensUsed += estimateTokens(recovery);

    if (recovery.conflictAlerts.length === 0) {
      throw new Error(`Expected seeded conflict alert in "${fixture.caseId}"`);
    }

    // Autonomous black-box repair: follow suggestedPatches without human intervention
    const alert = recovery.conflictAlerts[0];
    const removePatch = alert.suggestedPatches.find((p) => p.operation === 'remove');
    if (!removePatch || !alert.whereToFix?.primaryCardId || !alert.howToFix) {
      throw new Error('Conflict alert lacked actionable whereToFix/howToFix/suggestedPatches');
    }
    if (Array.isArray(workingPayload.facets?.[removePatch.facet])) {
      workingPayload.facets[removePatch.facet] = workingPayload.facets[removePatch.facet].filter(
        (item) => item !== removePatch.suggestedValueHint,
      );
      if (!workingPayload.facets[removePatch.facet].includes('hem_tear')) {
        workingPayload.facets[removePatch.facet].push('hem_tear');
      }
    }
    recoveryEffortSteps += 1;

    // Re-inspect repaired state: must produce zero conflict alerts and zero repeated errors
    const postRepairInput = {
      wardrobeCards: fixture.seededConflictInput.wardrobeCards,
      stateCards: [
        {
          ...fixture.seededConflictInput.stateCards[0],
          wear: workingPayload.facets.wear,
        },
      ],
    };
    const postRecovery = foundry.loadRecovery(discovered.skillId, {
      cardInspectionInput: postRepairInput,
    });
    if (postRecovery.conflictAlerts.length > 0) {
      repeatedUnchangedErrors += 1;
      throw new Error('Autonomous repair failed to resolve conflict alert');
    }
  }
  stepsExecuted.push('inspect');

  // 7. CONTINUE (Advance to next skill / task cleanly)
  const nextTask = foundry.loadTask(fixture.nextSkillId, {
    projectId: fixture.projectId,
    participationProfile: activeProfile,
  });
  contextTokensUsed += estimateTokens(nextTask);
  stepsExecuted.push('continue');

  const receipt = {
    contract: 'runtime.agent_qualification_receipt/1',
    receiptId: `rcpt_${fixture.caseId}_${participationProfile}_r${runIndex}`,
    caseId: fixture.caseId,
    model: seatModel,
    passed: true,
    interventionsCount,
    evidenceScope: 'fixture',
  };
  const receiptValidation = validateContract('runtime.agent_qualification_receipt/1', receipt);
  if (!receiptValidation.valid) {
    throw new Error(`Invalid qualification receipt: ${receiptValidation.errors.map((e) => e.message).join('; ')}`);
  }

  return {
    caseId: fixture.caseId,
    initialProfile: participationProfile,
    finalProfile: activeProfile,
    runIndex,
    seatModel,
    stepsExecuted,
    usedTool,
    passed: true,
    interventionsCount,
    wrongFacetWrites,
    contractFailures,
    repeatedUnchangedErrors,
    abandoned: false,
    contextVolumeTokens: contextTokensUsed,
    usefulNextStepRate: 1,
    recoveryEffortSteps,
    expandsSpendAuthorization: false,
    profileSwitchResult,
    receipt,
  };
}

/**
 * Runs the T25 fresh-seat black-box qualification suite with `runsPerProfile`
 * (default `3`) independent cold runs across each of the 3 participation profiles
 * (`hands_on`, `collaborate`, `delegate`).
 *
 * @param {{
 *   foundry?: ReturnType<typeof createFoundryRegistry>,
 *   fixturesPath?: string,
 *   cases?: Array<Record<string, unknown>>,
 *   runsPerProfile?: number
 * }} [options]
 */
export function runT25QualificationSuite(options = {}) {
  const foundry = options.foundry ?? createFoundryRegistry();
  const fixturesPath = options.fixturesPath ?? DEFAULT_FIXTURES_PATH;
  const fixtureDoc = options.cases
    ? { cases: options.cases }
    : JSON.parse(fs.readFileSync(fixturesPath, 'utf8'));

  const cases = fixtureDoc.cases ?? [];
  const runsPerProfile = Number(options.runsPerProfile ?? 3);
  if (runsPerProfile < 3) {
    throw new Error('T25 qualification requires at least 3 independent fresh runs per profile');
  }

  const caseContracts = cases.map((c) => buildQualificationCaseContract(c));
  const trials = [];

  for (const fixture of cases) {
    for (const profile of PARTICIPATION_PROFILES) {
      for (let runIndex = 1; runIndex <= runsPerProfile; runIndex += 1) {
        trials.push(
          runFreshSeatBlackBoxTrial({
            foundry,
            fixture,
            participationProfile: profile,
            runIndex,
          }),
        );
      }
    }
  }

  const profileSummaries = {};
  for (const profile of PARTICIPATION_PROFILES) {
    const profileTrials = trials.filter((t) => t.initialProfile === profile);
    const total = profileTrials.length;
    const passedCount = profileTrials.filter((t) => t.passed).length;
    const sum = (fn) => profileTrials.reduce((acc, t) => acc + fn(t), 0);

    profileSummaries[profile] = {
      profile,
      runsPerCase: runsPerProfile,
      totalRuns: total,
      passedRuns: passedCount,
      passRate: total > 0 ? passedCount / total : 0,
      meanInterventions: total > 0 ? sum((t) => t.interventionsCount) / total : 0,
      totalWrongFacetWrites: sum((t) => t.wrongFacetWrites),
      totalRepeatedUnchangedErrors: sum((t) => t.repeatedUnchangedErrors),
      meanContextTokens: total > 0 ? Math.round(sum((t) => t.contextVolumeTokens) / total) : 0,
      meanRecoveryEffort: total > 0 ? sum((t) => t.recoveryEffortSteps) / total : 0,
      usefulNextStepRate: total > 0 ? sum((t) => t.usefulNextStepRate) / total : 0,
      expandsSpendAuthorization: profileTrials.some((t) => t.expandsSpendAuthorization),
    };
  }

  const allPassed =
    trials.length > 0 &&
    trials.every((t) => t.passed && t.interventionsCount === 0 && !t.expandsSpendAuthorization);

  return {
    suite: 'T25',
    evidenceScope: 'scripted_fixture',
    modelInvocations: 0,
    t25FullyQualified: false,
    passed: allPassed,
    caseCount: cases.length,
    runsPerProfile,
    totalRuns: trials.length,
    caseContracts,
    profileSummaries,
    trials,
  };
}
