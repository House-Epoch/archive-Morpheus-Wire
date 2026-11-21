import {
  buildConflictAlert,
  detectWardrobeStateConflict,
  validateContract,
} from '@morpheus/contracts';

/**
 * Deterministically slices contiguous `State` interval outlines (`tpSpan`) for an entity
 * across ordered `TimePoint`s from a baseline state and ordered `Progression` transitions.
 * Never mutates earlier intervals when a later `Progression` occurs.
 *
 * @param {{
 *   entityId: string,
 *   timePoints: Array<{ tp_id: string, ordinal: number }>,
 *   baseline?: { stateLabel?: string, wearTags?: string[], facets?: Record<string, unknown> },
 *   progressions?: Array<{
 *     progressionId: string,
 *     triggerTpId: string,
 *     toStateLabel: string,
 *     toWearTags?: string[],
 *     toFacets?: Record<string, unknown>,
 *     toStateCardRef?: string,
 *     fromStateCardRef?: string,
 *   }>,
 * }} params
 */
export function sliceStateIntervals({ entityId, timePoints, baseline = {}, progressions = [] }) {
  const orderedTps = [...timePoints].sort((a, b) => a.ordinal - b.ordinal);
  if (orderedTps.length === 0) return [];

  const indexByTpId = new Map(orderedTps.map((tp, idx) => [tp.tp_id, idx]));
  const orderedProgs = progressions
    .filter((p) => indexByTpId.has(p.triggerTpId))
    .map((p) => ({ ...p, triggerIdx: indexByTpId.get(p.triggerTpId) }))
    .sort((a, b) => a.triggerIdx - b.triggerIdx);

  const outlines = [];
  const baseLabel = baseline.stateLabel ?? 'baseline';
  const baseWear = Array.isArray(baseline.wearTags) ? [...baseline.wearTags] : [];
  const baseFacets = baseline.facets ? { ...baseline.facets } : {};

  let cursorIdx = 0;
  let currentLabel = baseLabel;
  let currentWear = baseWear;
  let currentFacets = baseFacets;
  let currentFromProg = null;

  for (const prog of orderedProgs) {
    if (prog.triggerIdx > cursorIdx) {
      const sliceTps = orderedTps.slice(cursorIdx, prog.triggerIdx);
      outlines.push({
        stateOutlineId: `${entityId}_state_${outlines.length + 1}`,
        entityId,
        stateLabel: currentLabel,
        wearTags: [...currentWear],
        facets: { ...currentFacets },
        tpSpan: [sliceTps[0].tp_id, sliceTps[sliceTps.length - 1].tp_id],
        tpIds: sliceTps.map((t) => t.tp_id),
        fromProgressionId: currentFromProg,
        source: 'engine_sliced',
      });
    }
    cursorIdx = prog.triggerIdx;
    currentLabel = prog.toStateLabel;
    currentWear = Array.isArray(prog.toWearTags) ? [...prog.toWearTags] : [...currentWear];
    currentFacets = { ...currentFacets, ...(prog.toFacets || {}) };
    currentFromProg = prog.progressionId;
  }

  if (cursorIdx < orderedTps.length) {
    const sliceTps = orderedTps.slice(cursorIdx);
    outlines.push({
      stateOutlineId: `${entityId}_state_${outlines.length + 1}`,
      entityId,
      stateLabel: currentLabel,
      wearTags: [...currentWear],
      facets: { ...currentFacets },
      tpSpan: [sliceTps[0].tp_id, sliceTps[sliceTps.length - 1].tp_id],
      tpIds: sliceTps.map((t) => t.tp_id),
      fromProgressionId: currentFromProg,
      source: 'engine_sliced',
    });
  }

  return outlines;
}

/**
 * Pure, order-independent lookup of the active State interval at `tpId` (supports backward seek).
 * @param {{
 *   intervals: Array<{ tpSpan: [string, string], tpIds?: string[] }>,
 *   tpId: string,
 *   timePoints?: Array<{ tp_id: string, ordinal: number }>,
 * }} params
 */
export function resolveStateAtTp({ intervals, tpId, timePoints = [] }) {
  const ordById = new Map(timePoints.map((t) => [t.tp_id, t.ordinal]));
  const targetOrd = ordById.get(tpId);

  for (const iv of intervals) {
    if (Array.isArray(iv.tpIds) && iv.tpIds.includes(tpId)) {
      return iv;
    }
    if (targetOrd !== undefined && Array.isArray(iv.tpSpan) && iv.tpSpan.length === 2) {
      const startOrd = ordById.get(iv.tpSpan[0]);
      const endOrd = ordById.get(iv.tpSpan[1]);
      if (startOrd !== undefined && endOrd !== undefined && targetOrd >= startOrd && targetOrd <= endOrd) {
        return iv;
      }
    }
  }
  return null;
}

/**
 * Detects Wardrobe-vs-State incompatible garment wear (e.g., `sleeve_tear` on a sleeveless dress)
 * and inclusions/exclusions contradictions, returning gentle `blocking: false` `contract.conflict_alert/1` objects.
 * @param {{
 *   projectId: string,
 *   wardrobeCard?: { cardId: string, garmentSummary?: string, facets?: Record<string, unknown> },
 *   stateCard?: { cardId: string, wearTags?: string[], inclusions?: string[], exclusions?: string[], facets?: Record<string, unknown> },
 *   alertId?: string,
 * }} params
 */
export function checkWardrobeStateCompatibility({ projectId, wardrobeCard, stateCard, alertId }) {
  const alerts = [];
  if (wardrobeCard && stateCard) {
    const garmentSummary =
      wardrobeCard.garmentSummary ??
      String(wardrobeCard.facets?.garmentSummary ?? wardrobeCard.facets?.description ?? '');
    const wearTags =
      stateCard.wearTags ??
      (Array.isArray(stateCard.facets?.wearTags) ? stateCard.facets.wearTags : []);

    const wearAlert = detectWardrobeStateConflict({
      projectId,
      wardrobeCard: { cardId: wardrobeCard.cardId, garmentSummary },
      stateCard: { cardId: stateCard.cardId, wearTags },
      alertId: alertId ?? `alert_wear_${stateCard.cardId}_${wardrobeCard.cardId}`,
    });
    if (wearAlert) alerts.push(wearAlert);
  }

  // Also detect contradictory inclusions vs exclusions on a single card
  if (stateCard) {
    const inc = stateCard.inclusions ?? stateCard.facets?.inclusions ?? [];
    const exc = stateCard.exclusions ?? stateCard.facets?.exclusions ?? [];
    const overlap = inc.filter((item) => exc.includes(item));
    if (overlap.length > 0) {
      alerts.push(
        buildConflictAlert({
          alertId: alertId ?? `alert_incexc_${stateCard.cardId}`,
          projectId,
          origin: 'checker',
          code: 'inclusion_exclusion_conflict',
          message: `Card "${stateCard.cardId}" lists "${overlap[0]}" in both inclusions and exclusions.`,
          whereToFix: {
            primaryCardId: stateCard.cardId,
            primaryCardType: 'state',
            primaryFacet: 'exclusions',
          },
          howToFix: `Remove "${overlap[0]}" from either inclusions or exclusions on card "${stateCard.cardId}".`,
          suggestedPatches: [
            {
              operation: 'replace',
              cardId: stateCard.cardId,
              facet: 'exclusions',
              suggestedValueHint: exc.filter((x) => x !== overlap[0]),
            },
          ],
        }),
      );
    }
  }

  return alerts;
}

/**
 * Resolves the active prop State for a specific `(propEntityId, occurrenceId, tpId)`
 * without mutating other occurrences or resetting to base appearance when a State applies.
 * Supports `exact_grid | descriptive_layout` and Go-board visual reuse across occurrences.
 *
 * @param {{
 *   projectId: string,
 *   propEntityId: string,
 *   occurrenceId?: string,
 *   tpId: string,
 *   timePoints: Array<{ tp_id: string, ordinal: number }>,
 *   propStateCards: Array<{
 *     cardId: string,
 *     naturalKey: string,
 *     revision: number,
 *     facets: {
 *       propEntityId: string,
 *       occurrenceId?: string,
 *       arrangementMode: 'exact_grid' | 'descriptive_layout',
 *       stateLabel: string,
 *       wearTags?: string[],
 *       tpSpan: [string, string],
 *       gridLayout?: unknown,
 *       descriptiveSummary?: string,
 *     },
 *   }>,
 *   propProgressions?: Array<{
 *     progressionId: string,
 *     propEntityId: string,
 *     occurrenceId?: string,
 *     fromStateCardRef: string,
 *     toStateCardRef: string,
 *     triggerTpId: string,
 *   }>,
 * }} params
 */
export function resolvePropStateAt({
  projectId,
  propEntityId,
  occurrenceId = 'default',
  tpId,
  timePoints,
  propStateCards,
  propProgressions = [],
}) {
  const ordById = new Map(timePoints.map((t) => [t.tp_id, t.ordinal]));
  const targetOrd = ordById.get(tpId);

  const scopedStates = propStateCards.filter(
    (c) =>
      c.facets?.propEntityId === propEntityId &&
      (c.facets?.occurrenceId ?? 'default') === occurrenceId,
  );
  const scopedProgs = propProgressions.filter(
    (p) =>
      p.propEntityId === propEntityId &&
      (p.occurrenceId ?? 'default') === occurrenceId,
  );

  // Validate transition integrity for nonblocking advisory notices (T44)
  const advisories = [];
  const stateKeys = new Set(
    scopedStates.flatMap((s) => [s.cardId, s.naturalKey].filter(Boolean)),
  );
  for (const prog of scopedProgs) {
    if (!stateKeys.has(prog.fromStateCardRef) || !stateKeys.has(prog.toStateCardRef)) {
      const missingRef = !stateKeys.has(prog.fromStateCardRef)
        ? prog.fromStateCardRef
        : prog.toStateCardRef;
      const notice = {
        contract: 'story.advisory_notice/1',
        noticeId: `adv_prop_trans_${prog.progressionId}`,
        projectId,
        origin: 'checker',
        blocking: false,
        code: 'missing_prop_state_transition_target',
        message: `Prop progression "${prog.progressionId}" for occurrence "${occurrenceId}" references missing state "${missingRef}".`,
        tpIds: [prog.triggerTpId],
        whereToFix: {
          primaryCardId: prog.progressionId,
          primaryCardType: 'prop_progression',
          primaryFacet: !stateKeys.has(prog.fromStateCardRef) ? 'fromStateCardRef' : 'toStateCardRef',
        },
        howToFix: `Create or link state card "${missingRef}" under occurrence "${occurrenceId}" for prop "${propEntityId}".`,
        suggestedPatches: [
          {
            operation: 'add',
            cardId: missingRef,
            facet: 'prop_state_facet',
            suggestedValueHint: { propEntityId, occurrenceId, tpSpan: [prog.triggerTpId, prog.triggerTpId] },
          },
        ],
      };
      validateContract('story.advisory_notice/1', notice);
      advisories.push(notice);
    }
  }

  let matched = null;
  if (targetOrd !== undefined) {
    // Prefer the most specific / latest matching span covering targetOrd
    const candidates = scopedStates.filter((s) => {
      const span = s.facets?.tpSpan;
      if (!Array.isArray(span) || span.length !== 2) return false;
      const startOrd = ordById.get(span[0]);
      const endOrd = ordById.get(span[1]);
      return startOrd !== undefined && endOrd !== undefined && targetOrd >= startOrd && targetOrd <= endOrd;
    });
    candidates.sort((a, b) => {
      const aStart = ordById.get(a.facets.tpSpan[0]) ?? 0;
      const bStart = ordById.get(b.facets.tpSpan[0]) ?? 0;
      return bStart - aStart || (b.revision ?? 1) - (a.revision ?? 1);
    });
    matched = candidates[0] ?? null;
  }

  return {
    propEntityId,
    occurrenceId,
    tpId,
    resolvedState: matched
      ? {
          cardId: matched.cardId,
          revision: matched.revision,
          arrangementMode: matched.facets.arrangementMode,
          stateLabel: matched.facets.stateLabel,
          wearTags: matched.facets.wearTags ?? [],
          tpSpan: matched.facets.tpSpan,
          gridLayout: matched.facets.gridLayout ?? null,
          descriptiveSummary: matched.facets.descriptiveSummary ?? null,
        }
      : null,
    reusesBaseAppearance: true,
    advisories,
  };
}

/**
 * Builds the `frameManifest` (`StoryReadPort` output) for a single TimePoint,
 * strictly separating `visibleEntityIds` vs `presentEntityIds`, resolving disguise/persona
 * canonical performers (`persona_of`), wardrobe, states, props, and verbatim dialogue.
 */
export function buildFrameManifest({
  projectId,
  sceneId,
  tp,
  timePoints,
  entitiesById,
  personaOfMap,
  cards,
  overrideDurationSeconds = null,
  occurrenceByPropId = {},
}) {
  const continuity = tp.continuity || {};
  const visibleInput = Array.isArray(continuity.visibleEntityIds)
    ? continuity.visibleEntityIds
    : tp.present_entity_ids || [];

  const presentSet = new Set(tp.present_entity_ids || []);
  for (const v of visibleInput) presentSet.add(v);

  const visibleEntityIds = [...new Set(visibleInput)].filter((id) => {
    const ent = entitiesById.get(id);
    return !ent || ent.entity_class !== 'prop';
  });
  const presentEntityIds = [...presentSet].filter((id) => {
    const ent = entitiesById.get(id);
    return !ent || ent.entity_class !== 'prop';
  });
  const seenVisible = new Set(visibleEntityIds);
  const presentNotVisibleEntityIds = presentEntityIds.filter((id) => !seenVisible.has(id));

  const stateCards = cards.filter((c) => c.card_type === 'state' && c.authorship !== 'retired');
  const wardrobeCards = cards.filter((c) => c.card_type === 'wardrobe' && c.authorship !== 'retired');
  const propStateCards = cards
    .filter((c) => c.card_type === 'prop_state' && c.authorship !== 'retired')
    .map((c) => ({
      cardId: c.card_id,
      naturalKey: c.natural_key,
      revision: Number(c.revision),
      facets: c.facets,
    }));

  const ordByTp = new Map(timePoints.map((t) => [t.tp_id, t.ordinal]));
  const tpOrd = tp.ordinal ?? ordByTp.get(tp.tp_id);

  const inTpRange = (facets) => {
    if (Array.isArray(facets?.tpIds) && facets.tpIds.includes(tp.tp_id)) return true;
    if (Array.isArray(facets?.tpSpan) && facets.tpSpan.length === 2 && tpOrd !== undefined) {
      const s = ordByTp.get(facets.tpSpan[0]);
      const e = ordByTp.get(facets.tpSpan[1]);
      return s !== undefined && e !== undefined && tpOrd >= s && tpOrd <= e;
    }
    return false;
  };

  const dialogue = Array.isArray(tp.dialogue) ? tp.dialogue : [];
  const speakingIds = new Set(dialogue.map((d) => d.speaker_entity_id).filter(Boolean));

  const visible = visibleEntityIds.map((entId) => {
    const ent = entitiesById.get(entId);
    const performerEntityId = personaOfMap.get(entId) ?? null;
    const activeStates = stateCards
      .filter((c) => c.facets?.entityId === entId && inTpRange(c.facets))
      .map((c) => ({ cardId: c.card_id, stateLabel: c.facets?.stateLabel ?? c.natural_key, wearTags: c.facets?.wearTags ?? [] }));
    const activeWardrobe = wardrobeCards.find(
      (c) => (c.facets?.entityId === entId || (c.facets?.wornBy || []).includes(entId)) && (inTpRange(c.facets) || !c.facets?.tpSpan),
    );
    return {
      entityId: entId,
      canonicalName: ent?.canonical_name ?? null,
      displayLabel: ent?.display_label ?? null,
      performerEntityId,
      wardrobeCardId: activeWardrobe?.card_id ?? null,
      states: activeStates,
      speaking: speakingIds.has(entId),
    };
  });

  const propIds = new Set([
    ...(tp.present_entity_ids || []).filter((id) => entitiesById.get(id)?.entity_class === 'prop'),
    ...(tp.mentioned_entity_ids || []).filter((id) => entitiesById.get(id)?.entity_class === 'prop'),
    ...(Array.isArray(continuity.propsVisible) ? continuity.propsVisible : []),
  ]);

  const propsVisible = [...propIds].map((propId) => {
    const occId = occurrenceByPropId[propId] ?? continuity.propOccurrences?.[propId] ?? 'default';
    const propRes = resolvePropStateAt({
      projectId,
      propEntityId: propId,
      occurrenceId: occId,
      tpId: tp.tp_id,
      timePoints,
      propStateCards,
    });
    return {
      propEntityId: propId,
      occurrenceId: occId,
      resolvedState: propRes.resolvedState,
      reusesBaseAppearance: true,
    };
  });

  const effectiveDuration = overrideDurationSeconds ?? tp.duration_seconds;
  const resolvedScene = {
    contract: 'story.resolved_scene/1',
    projectId,
    sceneId: sceneId ?? tp.sequence_ref ?? tp.tp_id,
    revision: Number(tp.revision),
    frameManifest: {
      visibleEntityIds,
      presentEntityIds,
      omittedCount: presentNotVisibleEntityIds.length,
    },
  };

  return {
    ...resolvedScene,
    detail: {
      tpId: tp.tp_id,
      placeEntityId: tp.location_entity_id ?? null,
      visible,
      presentNotVisibleEntityIds,
      propsVisible,
      dialogue,
      durationSeconds: effectiveDuration,
      durationSource: overrideDurationSeconds !== null ? 'workspace_override' : tp.duration_source,
      timeAnchorMode: continuity.timeAnchorMode ?? tp.time_anchor_mode,
      audioAnchorAssetId: tp.audio_anchor_asset_id ?? null,
    },
  };
}
