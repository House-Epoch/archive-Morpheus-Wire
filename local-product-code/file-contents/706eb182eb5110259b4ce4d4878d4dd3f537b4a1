import crypto from 'node:crypto';

export const GUIDED_STAGE_ORDER = Object.freeze([
  'story',
  'cards',
  'spatial_previs',
  'production',
  'delivery',
]);

export const GUIDED_DEPENDENCY_TABLE = Object.freeze({
  story: Object.freeze({
    stage: 'story',
    label: 'Story Intake & Two-Step Comprehension',
    requires: Object.freeze([]),
    description: 'Ingest script (.docx/.pdf/.txt) and establish Class Lexicon, Time Points, and story scenes.',
  }),
  cards: Object.freeze({
    stage: 'cards',
    label: 'Engine-Made Starter Cards & Orthogonal References',
    requires: Object.freeze(['story']),
    description: 'Synthesize character sheets, state references, prop references, actor-free location references, and virtual sets.',
  }),
  spatial_previs: Object.freeze({
    stage: 'spatial_previs',
    label: 'SpatialLang 3D Previs & 3-Stage CheckReport',
    requires: Object.freeze(['story', 'cards']),
    description: 'Build SpatialLang 3D scene, pass static/sampled_state/rendered CheckReport (>=60% & Zero Dead Frames), and capture actor-free Location Grid + previs MP4.',
  }),
  production: Object.freeze({
    stage: 'production',
    label: 'Video Quality Gate, 7-Part Shot Compile & Generation',
    requires: Object.freeze(['story', 'cards', 'spatial_previs', 'references_approved']),
    description: 'Approve video quality tier (One Human Gate), compile 7-part shot packets with 3D previs grounding, and generate clips/pages.',
  }),
  delivery: Object.freeze({
    stage: 'delivery',
    label: 'Perceivable Validation, Assembly & Delivery Scorecard',
    requires: Object.freeze(['production']),
    description: 'Verify dialogue alignment, stitch final deliverables/flipbook, and emit quality/accuracy/completion scorecard.',
  }),
});

function hasStoryReady(state) {
  const timePoints = Array.isArray(state?.timePoints) ? state.timePoints : [];
  const sources = Array.isArray(state?.sources) ? state.sources : [];
  return timePoints.length > 0 || (sources.length > 0 && Boolean(state?.comprehended));
}

function hasCardsReady(state) {
  const cards = Array.isArray(state?.cards) ? state.cards : [];
  const lexicon = Array.isArray(state?.lexicon) ? state.lexicon : [];
  return cards.length > 0 || lexicon.length > 0;
}

function hasSpatialPrevisReady(state) {
  const checkReport = state?.spatial?.checkReport ?? state?.checkReport ?? null;
  const locationGrid = state?.spatial?.locationGrid ?? state?.locationGrid ?? null;
  const completedStages = Array.isArray(checkReport?.completedStages) ? checkReport.completedStages : [];
  const hasAllStages = ['static', 'sampled_state', 'rendered'].every((st) => completedStages.includes(st));
  const checks = Array.isArray(checkReport?.checks) ? checkReport.checks : [];
  const anyFailed = checks.some((c) => c.result === 'failed');
  return Boolean(checkReport && hasAllStages && !anyFailed && locationGrid);
}

function hasReferencesApproved(state) {
  const refs = Array.isArray(state?.references) ? state.references : [];
  if (refs.length === 0) {
    const cards = Array.isArray(state?.cards) ? state.cards : [];
    const refCards = cards.filter((c) =>
      ['character_sheet', 'state_reference', 'prop_reference', 'location_reference'].includes(c.card),
    );
    return refCards.length > 0 && refCards.every((c) => Boolean(c.approved));
  }
  return refs.every((r) => Boolean(r.approved ?? r.assetId));
}

function hasProductionReady(state) {
  const outputs = Array.isArray(state?.production?.outputs)
    ? state.production.outputs
    : Array.isArray(state?.outputs)
      ? state.outputs
      : [];
  if (outputs.length === 0) return false;
  return outputs.some((o) => o.status === 'approved' || o.stage === 'Ready' || o.stage === 'Delivered with gaps');
}

function hasDeliveryReady(state) {
  const deliveries = Array.isArray(state?.deliveries) ? state.deliveries : [];
  return deliveries.length > 0;
}

function computeStageSatisfaction(state) {
  const story = hasStoryReady(state);
  const cards = story && hasCardsReady(state);
  const spatialPrevis = story && cards && hasSpatialPrevisReady(state);
  const referencesApproved = cards && hasReferencesApproved(state);
  const production = spatialPrevis && hasProductionReady(state);
  const delivery = production && hasDeliveryReady(state);

  return {
    story,
    cards,
    spatial_previs: spatialPrevis,
    references_approved: referencesApproved,
    production,
    delivery,
  };
}

function buildPrerequisiteNotice({ targetStage, cardType = null, missingDependencies, state }) {
  const orderedSteps = [];
  if (missingDependencies.includes('story')) {
    orderedSteps.push('1. Ingest a script (.docx/.pdf/.txt) and run Two-Step Story Comprehension.');
  }
  if (missingDependencies.includes('cards')) {
    orderedSteps.push('2. Synthesize Engine-Made Starter Cards from the Story Lexicon and Time Points.');
  }
  if (missingDependencies.includes('spatial_previs')) {
    orderedSteps.push('3. Build SpatialLang 3D Previs, pass 3-stage CheckReport (static, sampled_state, rendered >=60%), and capture actor-free Location Grid.');
  }
  if (missingDependencies.includes('references_approved')) {
    orderedSteps.push('4. Prepare & approve Style Sheet, Location Reference (actor-free), and Entity/Prop References.');
  }
  if (missingDependencies.includes('production')) {
    orderedSteps.push('5. Approve One Human Gate Video Quality selection and complete Production clip/page generation.');
  }
  const medium = state?.medium ?? 'film_cut';
  if (targetStage === 'production' && medium !== 'comic_book' && !state?.videoQualityGate?.approved) {
    orderedSteps.push('6. Select and approve video resolution (480p/720p/1080p) at the One Human Gate before clip dispatch.');
  }

  return {
    contract: 'runtime.prerequisite_notice/1',
    noticeId: `prereq_${crypto.randomUUID().slice(0, 12)}`,
    targetStage,
    ...(cardType ? { cardType } : {}),
    code: 'prerequisite_missing',
    missingDependencies,
    orderedActionPlan: orderedSteps,
    message: `Step "${cardType ?? targetStage}" is held as pending until prerequisites complete: ${missingDependencies.join(', ')}.`,
  };
}

/**
 * Computes the deterministic Guided Harness dependency queue (`ready`, `pending`, `completed`)
 * and `prerequisite_notice` objects from canonical project state.
 */
export function buildGuidedHarnessQueue(projectState = {}) {
  const projectId = projectState.projectId ?? 'proj_default';
  const medium = projectState.medium ?? 'film_cut';
  const satisfied = computeStageSatisfaction(projectState);
  const videoRequired = medium === 'film_cut' || medium === 'trailer' || medium === 'music_video';
  const videoGateApproved = Boolean(projectState?.videoQualityGate?.approved);

  const stageItems = [
    {
      taskId: 'task_story_intake_comprehend',
      stage: 'story',
      cardType: 'story_comprehension',
      label: 'Ingest Script & Two-Step Story Comprehension',
      priority: 1,
      done: satisfied.story,
      requires: [],
    },
    {
      taskId: 'task_engine_starter_cards',
      stage: 'cards',
      cardType: 'engine_made_cards',
      label: 'Synthesize Engine-Made Starter Cards',
      priority: 2,
      done: satisfied.cards,
      requires: ['story'],
    },
    {
      taskId: 'task_spatial_3d_previs',
      stage: 'spatial_previs',
      cardType: 'spatial_previs',
      label: 'Build SpatialLang 3D Previs, Location Grid & 3-Stage CheckReport',
      priority: 3,
      done: satisfied.spatial_previs,
      requires: ['story', 'cards'],
    },
    {
      taskId: 'task_references_approve',
      stage: 'cards',
      cardType: 'references_approval',
      label: 'Prepare & Approve Style Sheet, Actor-Free Location & Entity References',
      priority: 4,
      done: satisfied.references_approved,
      requires: ['story', 'cards'],
    },
    {
      taskId: 'task_production_generate',
      stage: 'production',
      cardType: medium === 'comic_book' || medium === 'storyboard' ? 'page_generation' : 'clip_generation',
      label: videoRequired
        ? 'Approve Video Quality Gate & Generate Grounded 7-Part Clips'
        : 'Compile 7-Part Shots & Generate Grounded Pages/Storyboard',
      priority: 5,
      done: satisfied.production,
      requires: videoRequired
        ? ['story', 'cards', 'spatial_previs', 'references_approved']
        : ['story', 'cards', 'spatial_previs', 'references_approved'],
      extraNotice: videoRequired && !videoGateApproved ? 'video_quality_gate_required' : null,
    },
    {
      taskId: 'task_delivery_scorecard',
      stage: 'delivery',
      cardType: 'delivery_scorecard',
      label: 'Validate Perceivable Quality & Assemble Final Deliverables',
      priority: 6,
      done: satisfied.delivery,
      requires: ['story', 'cards', 'spatial_previs', 'production'],
    },
  ];

  const ready = [];
  const pending = [];
  const completed = [];
  const prerequisite_notices = [];

  for (const item of stageItems) {
    if (item.done) {
      completed.push({
        taskId: item.taskId,
        stage: item.stage,
        cardType: item.cardType,
        label: item.label,
        priority: item.priority,
        status: 'completed',
      });
      continue;
    }

    const missing = item.requires.filter((dep) => !satisfied[dep]);
    if (missing.length === 0) {
      const entry = {
        taskId: item.taskId,
        stage: item.stage,
        cardType: item.cardType,
        label: item.label,
        priority: item.priority,
        status: 'ready',
        dependenciesMet: true,
        ...(item.extraNotice ? { gateWarning: item.extraNotice } : {}),
      };
      ready.push(entry);
    } else {
      const notice = buildPrerequisiteNotice({
        targetStage: item.stage,
        cardType: item.cardType,
        missingDependencies: missing,
        state: projectState,
      });
      prerequisite_notices.push(notice);
      pending.push({
        taskId: item.taskId,
        stage: item.stage,
        cardType: item.cardType,
        label: item.label,
        priority: item.priority,
        status: 'pending',
        dependenciesMet: false,
        waitingOn: missing,
        prerequisite_notice: notice,
      });
    }
  }

  const currentStage = completed.length === stageItems.length
    ? 'delivery'
    : (ready[0]?.stage ?? pending[0]?.stage ?? 'story');

  return {
    contract: 'runtime.guided_harness_queue/1',
    projectId,
    medium,
    stage: currentStage,
    satisfied,
    ready,
    pending,
    completed,
    prerequisite_notices,
    summary: {
      readyCount: ready.length,
      pendingCount: pending.length,
      completedCount: completed.length,
      nextRecommendedAction: ready[0]?.label ?? 'All guided pipeline stages complete.',
    },
  };
}

/**
 * Evaluates an out-of-order worker/UI submission against the Guided Harness dependency table.
 * Never discards out-of-order work: returns `status: 'pending'` + `prerequisite_notice`.
 */
export function evaluateHarnessSubmission(projectState = {}, submission = {}) {
  const targetStage = submission.stage ?? 'production';
  const cardType = submission.cardType ?? submission.card ?? targetStage;
  const spec = GUIDED_DEPENDENCY_TABLE[targetStage];
  if (!spec) {
    return {
      ok: false,
      status: 'refused',
      code: 'unknown_harness_stage',
      message: `Unknown Guided Harness stage "${targetStage}"`,
    };
  }

  const satisfied = computeStageSatisfaction(projectState);
  const missing = spec.requires.filter((dep) => !satisfied[dep]);
  if (missing.length > 0) {
    const notice = buildPrerequisiteNotice({
      targetStage,
      cardType,
      missingDependencies: missing,
      state: projectState,
    });
    return {
      ok: false,
      status: 'pending',
      kept: true,
      submissionId: submission.submissionId ?? `sub_${crypto.randomUUID().slice(0, 10)}`,
      prerequisite_notice: notice,
    };
  }

  return {
    ok: true,
    status: 'accepted',
    kept: true,
    stage: targetStage,
    cardType,
    submissionId: submission.submissionId ?? `sub_${crypto.randomUUID().slice(0, 10)}`,
  };
}

function slugifyName(raw, fallback = 'entity') {
  const cleaned = String(raw ?? fallback)
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '_')
    .replace(/^_+|_+$/g, '');
  return cleaned || fallback;
}

function hashInputs(obj) {
  return crypto.createHash('sha256').update(JSON.stringify(obj)).digest('hex');
}

/**
 * Synthesizes Engine-Made Starter Cards (`character_sheet`, `state_reference`, `prop_reference`,
 * `location_reference`, `virtual_set`, and `clip`/`page` shots) from Story Atom lexicon, time points,
 * progressions, and scenes. Idempotently preserves user notes/exclusions/approvals and computes
 * derived inverse links.
 */
export function synthesizeEngineMadeCards(projectState = {}) {
  const projectId = projectState.projectId ?? 'proj_default';
  const medium = projectState.medium ?? 'film_cut';
  const lexicon = Array.isArray(projectState.lexicon) ? projectState.lexicon : [];
  const timePoints = Array.isArray(projectState.timePoints) ? projectState.timePoints : [];
  const scenes = Array.isArray(projectState.scenes) ? projectState.scenes : [];
  const progressions = Array.isArray(projectState.progressions) ? projectState.progressions : [];
  const existingCards = Array.isArray(projectState.cards) ? projectState.cards : [];

  const existingByKey = new Map();
  for (const c of existingCards) {
    if (c?.card && c?.name) {
      existingByKey.set(`${c.card}:${c.name}`, c);
    }
  }

  function mergeWithExisting(cardType, name, inputs, extra = {}) {
    const prev = existingByKey.get(`${cardType}:${name}`);
    const inputFingerprint = hashInputs({ cardType, name, inputs });
    const outOfDate = prev?.input_fingerprint ? prev.input_fingerprint !== inputFingerprint : false;
    return {
      card: cardType,
      card_id: prev?.card_id ?? `card_${cardType}_${slugifyName(name)}`,
      name,
      engine_owned: true,
      projectId,
      inputs,
      input_fingerprint: inputFingerprint,
      out_of_date: outOfDate,
      notes: Array.isArray(prev?.notes) ? prev.notes : [],
      exclusions: Array.isArray(prev?.exclusions) ? prev.exclusions : [],
      approved: Boolean(prev?.approved),
      image: prev?.image ?? null,
      video: prev?.video ?? null,
      ...extra,
    };
  }

  const cards = [];
  const inverseLinks = {};
  const recordInverse = (refName, shotName) => {
    if (!inverseLinks[refName]) inverseLinks[refName] = [];
    if (!inverseLinks[refName].includes(shotName)) inverseLinks[refName].push(shotName);
  };

  // Fallback synthetic lexicon entries if story has timePoints with entities but empty lexicon
  const characters = lexicon.filter((e) => e.entity_class === 'character' || e.entity_class === 'creature' || e.kind === 'character');
  const props = lexicon.filter((e) => e.entity_class === 'prop' || e.kind === 'prop');
  const locations = lexicon.filter((e) => e.entity_class === 'location' || e.kind === 'location');

  for (const ch of characters) {
    const cname = slugifyName(ch.canonical_name ?? ch.name ?? ch.entity_id, 'character');
    cards.push(
      mergeWithExisting('character_sheet', `${cname}_sheet`, {
        entity_ref: `@${cname}`,
        entity_id: ch.entity_id ?? null,
        role: ch.entity_class ?? 'character',
      }),
    );

    // Baseline state before progressions + one per progression targeting this character
    const charProgressions = progressions.filter((p) => {
      const subj = slugifyName(p.subject ?? p.entity ?? '');
      return subj === cname || p.entity_id === ch.entity_id;
    });
    const baselineName = `${cname}_baseline_state`;
    cards.push(
      mergeWithExisting('state_reference', baselineName, {
        character_sheet: `@${cname}_sheet`,
        state_kind: 'baseline',
        tp_start: timePoints[0]?.tp_id ?? 'tp_0001',
      }),
    );
    charProgressions.forEach((prog, idx) => {
      const stateName = `${cname}_state_${idx + 1}`;
      cards.push(
        mergeWithExisting('state_reference', stateName, {
          character_sheet: `@${cname}_sheet`,
          state_kind: 'progression',
          progression: prog.name ?? prog.change ?? `change_${idx + 1}`,
          tp_start: prog.tp_id ?? timePoints[0]?.tp_id ?? 'tp_0001',
        }),
      );
    });
  }

  for (const prop of props) {
    const pname = slugifyName(prop.canonical_name ?? prop.name ?? prop.entity_id, 'prop');
    cards.push(
      mergeWithExisting('prop_reference', `${pname}_ref`, {
        entity_ref: `@${pname}`,
        entity_id: prop.entity_id ?? null,
      }),
    );
  }

  const effectiveLocations = locations.length > 0
    ? locations
    : [{ canonical_name: 'main_location', entity_class: 'location' }];

  for (const loc of effectiveLocations) {
    const lname = slugifyName(loc.canonical_name ?? loc.name ?? loc.entity_id, 'location');
    cards.push(
      mergeWithExisting(
        'location_reference',
        `${lname}_loc_ref`,
        {
          entity_ref: `@${lname}`,
          entity_id: loc.entity_id ?? null,
          actor_free: true,
        },
        { actor_free: true },
      ),
    );
  }

  const effectiveScenes = scenes.length > 0
    ? scenes
    : [
        {
          sceneId: 'scene_01',
          title: 'Scene 1',
          location: effectiveLocations[0]?.canonical_name ?? 'main_location',
          tpIds: timePoints.map((t) => t.tp_id),
        },
      ];

  for (const sc of effectiveScenes) {
    const sname = slugifyName(sc.sceneId ?? sc.title, 'scene_01');
    const locName = slugifyName(sc.location ?? effectiveLocations[0]?.canonical_name, 'main_location');
    cards.push(
      mergeWithExisting('virtual_set', `${sname}_set`, {
        scene_id: sc.sceneId ?? sname,
        location_ref: `@${locName}_loc_ref`,
      }),
    );
  }

  // Synthesize one Clip or Page starter card per TimePoint (or Shot)
  const shotCardType = medium === 'comic_book' || medium === 'storyboard' ? 'page' : 'clip';
  const shotsSource = Array.isArray(projectState.shots) && projectState.shots.length > 0
    ? projectState.shots
    : timePoints.map((tp, idx) => ({
        shotId: `shot_${String(idx + 1).padStart(3, '0')}`,
        tpIds: [tp.tp_id],
        durationSeconds: tp.duration_seconds ?? 4,
        location: effectiveLocations[0]?.canonical_name ?? 'main_location',
      }));

  for (const sh of shotsSource) {
    const shotName = slugifyName(sh.shotId ?? sh.name, 'shot_001');
    const locName = slugifyName(sh.location ?? effectiveLocations[0]?.canonical_name, 'main_location');
    const locRef = `@${locName}_loc_ref`;
    recordInverse(locRef, shotName);

    const charRefs = characters.map((ch) => {
      const ref = `@${slugifyName(ch.canonical_name ?? ch.name, 'character')}_baseline_state`;
      recordInverse(ref, shotName);
      return ref;
    });

    cards.push(
      mergeWithExisting(shotCardType, `${shotName}_${shotCardType}`, {
        shot: `@${shotName}`,
        tp_ids: sh.tpIds ?? [],
        duration_seconds: sh.durationSeconds ?? 4,
        location_references: [locRef],
        entity_references: charRefs,
        style_sheet: '@project_style_sheet',
      }),
    );
  }

  return {
    contract: 'story.engine_made_cards/1',
    projectId,
    medium,
    totalCards: cards.length,
    countsByType: cards.reduce((acc, c) => {
      acc[c.card] = (acc[c.card] ?? 0) + 1;
      return acc;
    }, {}),
    cards,
    inverse_links: inverseLinks,
  };
}
