export async function stageThreading(
  sourceId: string,
  scenes: SceneFrame[] | null,
  entityRecords: EntityDbRecord[],
  pointRecords: PointDbRecord[],
  logger: PipelineLogger,
): Promise<void> {
  void scenes;

  // Idempotent rebuild: wipe prior threads for this source (thread_points cascade)
  const deletedThreads = await db
    .delete(narrativeThreads)
    .where(eq(narrativeThreads.sourceId, sourceId))
    .returning({ id: narrativeThreads.id });
  if (deletedThreads.length > 0) {
    logger.info('threading', `Wiped ${deletedThreads.length} existing narrative threads before rebuild`);
  }

  // THREAD_REFINE_MODE: deterministic (default) | grok
  const threadRefineMode = (process.env.THREAD_REFINE_MODE ?? 'deterministic').toLowerCase();

  logger.info('threading', 'Building narrative threads', {
    entityCount: entityRecords.length,
    pointCount: pointRecords.length,
    mode: 'story-evidence',
    threadRefineMode,
  });
  logger.startTimer('threading');

  const scenePoints = pointRecords.filter((point) => point.pointType === 'scene' && point.grainLevel === 1);
  const beatPoints = pointRecords.filter((point) => point.pointType === 'beat' && point.grainLevel === 2);

  if (scenePoints.length === 0 || entityRecords.length === 0) {
    logger.warn('threading', 'Skipping threading - no scenes or entities available');
    logger.endTimer('threading');
    return;
  }

  const scenePointIds = scenePoints.map((point) => point.id);
  const beatPointIds = beatPoints.map((point) => point.id);
  const entityById = new Map(entityRecords.map((record) => [record.id, record]));
  // Include aliases so story-thread relatedEntityNames resolve to gated canon
  const entityNameMap = await buildEntityNameMap(entityRecords);
  const entityIdByName = new Map<string, string>();
  for (const [name, id] of Object.entries(entityNameMap)) {
    entityIdByName.set(name.toLowerCase(), id);
  }
  for (const record of entityRecords) {
    entityIdByName.set(record.name.toLowerCase(), record.id);
  }

  const sceneRows = await db
    .select({
      id: points.id,
      title: points.title,
      summary: points.summary,
      ordinal: points.ordinal,
      prose: points.prose,
      parentId: points.parentId,
    })
    .from(points)
    .where(inArray(points.id, scenePointIds));

  const sceneRowMap = new Map(sceneRows.map((row) => [row.id, row]));
  const beatPointMap = new Map(beatPoints.map((point) => [point.id, point]));

  const beatsBySceneId = new Map<string, ThreadingBeatRecord[]>();
  for (const beatPoint of beatPoints) {
    if (!beatPoint.parentId) continue;
    const record: ThreadingBeatRecord = {
      beatPointId: beatPoint.id,
      scenePointId: beatPoint.parentId,
      ordinal: beatPoint.ordinal ?? 0,
      prose: beatPoint.prose ?? '',
      shorthandLine: null,
      beatType: null,
      itemEntityId: null,
      objectEntityId: null,
      itemText: null,
      objectText: null,
      verbCanonical: null,
    };
    if (!beatsBySceneId.has(beatPoint.parentId)) beatsBySceneId.set(beatPoint.parentId, []);
    beatsBySceneId.get(beatPoint.parentId)!.push(record);
  }

  if (beatPointIds.length > 0) {
    const beatRows = await db
      .select({
        pointId: beats.pointId,
        ordinal: beats.ordinal,
        beatType: beats.beatType,
        itemEntityId: beats.itemEntityId,
        objectEntityId: beats.objectEntityId,
        itemText: beats.itemText,
        objectText: beats.objectText,
        verbCanonical: beats.verbCanonical,
        shorthandLine: beats.shorthandLine,
        proseSpan: beats.proseSpan,
      })
      .from(beats)
      .where(inArray(beats.pointId, beatPointIds));

    const beatRecordById = new Map<string, ThreadingBeatRecord>();
    for (const beatList of beatsBySceneId.values()) {
      for (const beat of beatList) beatRecordById.set(beat.beatPointId, beat);
    }

    for (const row of beatRows) {
      const beat = beatRecordById.get(row.pointId);
      if (!beat) continue;
      beat.ordinal = row.ordinal ?? beat.ordinal;
      beat.beatType = row.beatType ?? null;
      beat.itemEntityId = row.itemEntityId ?? null;
      beat.objectEntityId = row.objectEntityId ?? null;
      beat.itemText = row.itemText ?? null;
      beat.objectText = row.objectText ?? null;
      beat.verbCanonical = row.verbCanonical ?? null;
      beat.shorthandLine = row.shorthandLine ?? null;
      beat.prose = row.proseSpan ?? beat.prose;
    }
  }

  for (const beatList of beatsBySceneId.values()) {
    beatList.sort((left, right) => left.ordinal - right.ordinal);
  }

  const scenePresenceRows = await db
    .select({
      pointId: sceneEntityPresence.pointId,
      entityId: sceneEntityPresence.entityId,
      entityType: sceneEntityPresence.entityType,
    })
    .from(sceneEntityPresence)
    .where(inArray(sceneEntityPresence.pointId, scenePointIds));

  const legacyScenePresenceRows = await db
    .select({
      pointId: pointEntityPresence.pointId,
      entityId: pointEntityPresence.entityId,
      entityType: pointEntityPresence.entityType,
    })
    .from(pointEntityPresence)
    .where(inArray(pointEntityPresence.pointId, scenePointIds));

  const beatPresenceRows = beatPointIds.length === 0
    ? []
    : await db
        .select({
          pointId: pointEntityPresence.pointId,
          entityId: pointEntityPresence.entityId,
          entityType: pointEntityPresence.entityType,
        })
        .from(pointEntityPresence)
        .where(inArray(pointEntityPresence.pointId, beatPointIds));

  const scenePresenceBySceneId = new Map<string, Map<string, EntityDbRecord>>();
  const beatPresenceIdsByBeatId = new Map<string, Set<string>>();

  const addScenePresence = (scenePointId: string, entityId: string) => {
    const entity = entityById.get(entityId);
    if (!entity) return;
    if (!scenePresenceBySceneId.has(scenePointId)) {
      scenePresenceBySceneId.set(scenePointId, new Map());
    }
    scenePresenceBySceneId.get(scenePointId)!.set(entityId, entity);
  };

  const addBeatPresence = (beatPointId: string, entityId: string) => {
    if (!beatPresenceIdsByBeatId.has(beatPointId)) {
      beatPresenceIdsByBeatId.set(beatPointId, new Set());
    }
    beatPresenceIdsByBeatId.get(beatPointId)!.add(entityId);
  };

  for (const row of [...scenePresenceRows, ...legacyScenePresenceRows]) {
    addScenePresence(row.pointId, row.entityId);
  }

  for (const row of beatPresenceRows) {
    addBeatPresence(row.pointId, row.entityId);
    const beatPoint = beatPointMap.get(row.pointId);
    if (beatPoint?.parentId) addScenePresence(beatPoint.parentId, row.entityId);
  }

  for (const beatList of beatsBySceneId.values()) {
    for (const beat of beatList) {
      if (beat.itemEntityId) {
        addBeatPresence(beat.beatPointId, beat.itemEntityId);
        addScenePresence(beat.scenePointId, beat.itemEntityId);
      }
      if (beat.objectEntityId) {
        addBeatPresence(beat.beatPointId, beat.objectEntityId);
        addScenePresence(beat.scenePointId, beat.objectEntityId);
      }
    }
  }

  const sceneEvidence: ThreadSynthesisScene[] = scenePoints
    .map((scenePoint, index) => {
      const sceneRow = sceneRowMap.get(scenePoint.id);
      const sceneEntities = [...(scenePresenceBySceneId.get(scenePoint.id)?.values() ?? [])];
      const characterNames = sceneEntities
        .filter((entity) => entity.entityType === 'character')
        .map((entity) => entity.name)
        .sort((left, right) => left.localeCompare(right));
      const locationNames = sceneEntities
        .filter((entity) => entity.entityType === 'location')
        .map((entity) => entity.name)
        .sort((left, right) => left.localeCompare(right));
      const nonCharacterNames = sceneEntities
        .filter((entity) => entity.entityType !== 'character' && entity.entityType !== 'world')
        .map((entity) => entity.name)
        .sort((left, right) => left.localeCompare(right));
      const entityNames = sceneEntities
        .filter((entity) => entity.entityType !== 'world')
        .map((entity) => entity.name)
        .sort((left, right) => left.localeCompare(right));
      const beatLines = (beatsBySceneId.get(scenePoint.id) ?? [])
        .map((beat) => fallbackBeatLine(beat))
        .filter(Boolean);

      return {
        scenePointId: scenePoint.id,
        sceneNumber: (sceneRow?.ordinal ?? scenePoint.ordinal ?? index) + 1,
        title: sceneRow?.title ?? scenePoint.title ?? `Scene ${index + 1}`,
        summary: sceneRow?.summary ?? sceneRow?.prose?.slice(0, 240) ?? null,
        locationNames,
        characterNames,
        nonCharacterNames,
        entityNames,
        beatLines,
      } satisfies ThreadSynthesisScene;
    })
    .sort((left, right) => left.sceneNumber - right.sceneNumber);

  const synthesisEntities = entityRecords.filter((entity) => entity.entityType !== 'world');
  const deterministicStoryCandidates = buildDeterministicStoryThreadCandidates(
    sceneEvidence,
    synthesisEntities,
    10,
  );

  const refineStoryThreads = async () => {
    if (threadRefineMode === 'grok') {
      return refineStoryThreadsWithGrok(sceneEvidence, synthesisEntities, deterministicStoryCandidates);
    }
    // Default: pure deterministic fallback (no LLM) — chronograph still fills
    return buildFallbackStoryThreads(deterministicStoryCandidates, 6);
  };

  const [storyThreads, arcRun] = await Promise.all([
    refineStoryThreads(),
    runEntityArcInference(sourceId).catch(() => ({
      sourceId,
      processed: 0,
      skipped: 0,
      results: [],
    })),
  ]);

  const sceneNumberToSceneId = new Map(sceneEvidence.map((scene) => [scene.sceneNumber, scene.scenePointId]));
  const sceneOrdinalById = new Map(
    sceneEvidence.map((scene, index) => [scene.scenePointId, (sceneRowMap.get(scene.scenePointId)?.ordinal ?? index)]),
  );
  const arcByEntityId = new Map(arcRun.results.map((result) => [result.entityId, result]));

  let totalThreadPoints = 0;
  let totalSceneTags = 0;
  let threadCount = 0;

  const activeCharacters = entityRecords
    .filter((entity) => entity.entityType === 'character')
    .map((entity) => ({
      entity,
      sceneIds: sceneEvidence
        .filter((scene) => scene.characterNames.some((name) => name.toLowerCase() === entity.name.toLowerCase()))
        .map((scene) => scene.scenePointId),
    }))
    .filter((entry) => entry.sceneIds.length > 0)
    .sort((left, right) => {
      if (right.sceneIds.length !== left.sceneIds.length) return right.sceneIds.length - left.sceneIds.length;
      return left.entity.name.localeCompare(right.entity.name);
    });

  logger.info('threading', 'Synthesized candidate thread evidence', {
    characterArcCandidates: activeCharacters.length,
    deterministicStoryCandidates: deterministicStoryCandidates.length,
    refinedStoryThreads: storyThreads.length,
  });

  for (let index = 0; index < activeCharacters.length; index += 1) {
    const { entity, sceneIds } = activeCharacters[index];
    const arc = arcByEntityId.get(entity.id);
    const description = arc
      ? `${arc.arcLabel}. ${arc.currentTrajectory}`.trim()
      : `${entity.name} remains active across ${sceneIds.length} scenes in the current source.`;

    const [thread] = await db
      .insert(narrativeThreads)
      .values({
        sourceId,
        name: `${entity.name}'s Arc`,
        description,
        threadType: 'character_arc',
        narrativeType: 'character_arc',
        isMainPlot: false,
        color: getColor(CHARACTER_THREAD_COLORS, index),
      })
      .returning();

    const sceneTagPayload: Array<{
      pointId: string;
      threadId: string;
      addedBy: 'auto';
      intensity: number;
    }> = [];
    const threadPointPayload: Array<{
      threadId: string;
      pointId: string;
      intensity: number;
      position: number;
    }> = [];

    for (const sceneId of sceneIds) {
      const sceneOrdinal = sceneOrdinalById.get(sceneId) ?? 0;
      const sceneBeats = beatsBySceneId.get(sceneId) ?? [];
      const sceneIntensity = getCharacterSceneIntensity(
        sceneOrdinal,
        sceneEvidence.length,
        sceneBeats,
        entity.id,
        entity.name,
        beatPresenceIdsByBeatId,
      );

      sceneTagPayload.push({
        pointId: sceneId,
        threadId: thread.id,
        addedBy: 'auto',
        intensity: sceneIntensity,
      });
      threadPointPayload.push({
        threadId: thread.id,
        pointId: sceneId,
        intensity: sceneIntensity,
        position: sceneOrdinal,
      });

      const beatCount = Math.max(1, sceneBeats.length);
      for (let beatIndex = 0; beatIndex < sceneBeats.length; beatIndex += 1) {
        const beat = sceneBeats[beatIndex];
        const beatPresenceIds = beatPresenceIdsByBeatId.get(beat.beatPointId) ?? new Set<string>();
        const beatScore = getBeatMatchScore(beat, [entity.name], new Set([entity.id]), beatPresenceIds);
        if (beatScore < 0.24) continue;

        threadPointPayload.push({
          threadId: thread.id,
          pointId: beat.beatPointId,
          intensity: Math.min(1, Math.max(0.22, beatScore)),
          position: sceneOrdinal + (beatIndex + 1) / (beatCount + 1),
        });
      }
    }

    if (sceneTagPayload.length > 0) {
      await db
        .insert(sceneTags)
        .values(sceneTagPayload)
        .onConflictDoUpdate({
          target: [sceneTags.pointId, sceneTags.threadId],
          set: {
            addedBy: 'auto',
            intensity: sql`EXCLUDED.intensity`,
          },
        });
      totalSceneTags += sceneTagPayload.length;
    }

    if (threadPointPayload.length > 0) {
      await db.insert(threadPoints).values(threadPointPayload);
      totalThreadPoints += threadPointPayload.length;
    }

    threadCount += 1;
  }

  const orderedStoryThreads = storyThreads
    .slice()
    .sort((left, right) => {
      if (left.isMainPlot !== right.isMainPlot) return left.isMainPlot ? -1 : 1;
      if (right.sceneNumbers.length !== left.sceneNumbers.length) {
        return right.sceneNumbers.length - left.sceneNumbers.length;
      }
      return left.name.localeCompare(right.name);
    });

  for (let index = 0; index < orderedStoryThreads.length; index += 1) {
    const threadSeed = orderedStoryThreads[index];
    const relatedEntityNames = [...new Set(threadSeed.relatedEntityNames)]
      .filter((name) => entityIdByName.has(name.toLowerCase()));
    if (relatedEntityNames.length === 0 || threadSeed.sceneNumbers.length === 0) continue;
    const relatedEntityIds = new Set(
      relatedEntityNames
        .map((name) => entityIdByName.get(name.toLowerCase()))
        .filter((value): value is string => Boolean(value)),
    );
    const sceneWeightByNumber = new Map(
      threadSeed.sceneWeights.map((weight) => [weight.sceneNumber, weight.intensity]),
    );

    const [thread] = await db
      .insert(narrativeThreads)
      .values({
        sourceId,
        name: threadSeed.name,
        description: threadSeed.description,
        threadType: 'story_thread',
        narrativeType: threadSeed.narrativeType,
        isMainPlot: threadSeed.isMainPlot,
        color: getColor(STORY_THREAD_COLORS, index),
      })
      .returning();

    const sceneTagPayload: Array<{
      pointId: string;
      threadId: string;
      addedBy: 'auto';
      intensity: number;
    }> = [];
    const threadPointPayload: Array<{
      threadId: string;
      pointId: string;
      intensity: number;
      position: number;
    }> = [];

    for (const sceneNumber of threadSeed.sceneNumbers) {
      const sceneId = sceneNumberToSceneId.get(sceneNumber);
      if (!sceneId) continue;

      const sceneOrdinal = sceneOrdinalById.get(sceneId) ?? sceneNumber - 1;
      const sceneEvidenceRow = sceneEvidence.find((scene) => scene.scenePointId === sceneId);
      const sceneBeats = beatsBySceneId.get(sceneId) ?? [];
      const baseIntensity = sceneWeightByNumber.get(sceneNumber) ?? 0.45;
      const presentCount = sceneEvidenceRow
        ? relatedEntityNames.filter((name) => sceneEvidenceRow.entityNames.some((sceneName) => sceneName.toLowerCase() === name.toLowerCase())).length
        : 0;
      const sceneBoost = relatedEntityNames.length > 0
        ? Math.min(0.25, (presentCount / relatedEntityNames.length) * 0.25)
        : 0;
      const beatBoost = sceneBeats.length === 0
        ? 0
        : Math.min(
            0.25,
            Math.max(
              ...sceneBeats.map((beat) => {
                const beatPresenceIds = beatPresenceIdsByBeatId.get(beat.beatPointId) ?? new Set<string>();
                return getBeatMatchScore(beat, relatedEntityNames, relatedEntityIds, beatPresenceIds);
              }),
            ) * 0.25,
          );
      const sceneIntensity = Math.min(1, Math.max(0.2, baseIntensity + sceneBoost + beatBoost));

      sceneTagPayload.push({
        pointId: sceneId,
        threadId: thread.id,
        addedBy: 'auto',
        intensity: sceneIntensity,
      });
      threadPointPayload.push({
        threadId: thread.id,
        pointId: sceneId,
        intensity: sceneIntensity,
        position: sceneOrdinal,
      });

      const beatCount = Math.max(1, sceneBeats.length);
      for (let beatIndex = 0; beatIndex < sceneBeats.length; beatIndex += 1) {
        const beat = sceneBeats[beatIndex];
        const beatPresenceIds = beatPresenceIdsByBeatId.get(beat.beatPointId) ?? new Set<string>();
        const beatScore = getBeatMatchScore(beat, relatedEntityNames, relatedEntityIds, beatPresenceIds);
        if (beatScore < 0.24) continue;

        threadPointPayload.push({
          threadId: thread.id,
          pointId: beat.beatPointId,
          intensity: Math.min(1, Math.max(0.22, beatScore)),
          position: sceneOrdinal + (beatIndex + 1) / (beatCount + 1),
        });
      }
    }

    if (sceneTagPayload.length > 0) {
      await db
        .insert(sceneTags)
        .values(sceneTagPayload)
        .onConflictDoUpdate({
          target: [sceneTags.pointId, sceneTags.threadId],
          set: {
            addedBy: 'auto',
            intensity: sql`EXCLUDED.intensity`,
          },
        });
      totalSceneTags += sceneTagPayload.length;
    }

    if (threadPointPayload.length > 0) {
      await db.insert(threadPoints).values(threadPointPayload);
      totalThreadPoints += threadPointPayload.length;
    }

    threadCount += 1;
  }

  const durationMs = logger.endTimer('threading');
  logger.info('threading', 'Narrative threads created', {
    threadCount,
    characterArcCount: activeCharacters.length,
    storyThreadCount: orderedStoryThreads.length,
    totalSceneTags,
    totalThreadPoints,
    durationMs,
  });
}

/**
 * Bootstrap Pipeline ÃƒÂ¢Ã¢â€šÂ¬Ã¢â‚¬Â the core ingestion + enrichment engine for Lucid Lines.
 *
 * Pipeline Architecture:
 *   Phase 1: ingest ÃƒÂ¢Ã¢â‚¬Â Ã¢â‚¬â„¢ extract_entities ÃƒÂ¢Ã¢â‚¬Â Ã¢â‚¬â„¢ awaiting_confirmation (user gate)
 *   Phase 2: extract_points ÃƒÂ¢Ã¢â‚¬Â Ã¢â‚¬â„¢ world_context ÃƒÂ¢Ã¢â‚¬Â Ã¢â‚¬â„¢ threading ÃƒÂ¢Ã¢â‚¬Â Ã¢â‚¬â„¢ glyphing ÃƒÂ¢Ã¢â‚¬Â Ã¢â‚¬â„¢ complete
 *   Post:    image_generation (fire-and-forget after enrichment)
 *            aftereffects (grain summaries ÃƒÂ¢Ã¢â‚¬Â Ã¢â‚¬â„¢ coarse summary bubbling)
 *
 * Handlers:
 *   handleBootstrapPhase1 ÃƒÂ¢Ã¢â€šÂ¬Ã¢â‚¬Â Phase 1 (BullMQ job name: 'bootstrap-phase1')
 *   handleBootstrapPhase2 ÃƒÂ¢Ã¢â€šÂ¬Ã¢â‚¬Â Phase 2 (BullMQ job name: 'bootstrap-phase2')
 *   handleRerun           ÃƒÂ¢Ã¢â€šÂ¬Ã¢â‚¬Â Selective stage re-run (BullMQ job name: 'rerun')
 *   handleBootstrap       ÃƒÂ¢Ã¢â€šÂ¬Ã¢â‚¬Â Legacy single-pass (fallback for unknown job names)
 *
 * Stage functions are exported for direct use in re-runs and testing.
 */
import type { Job as BullJob } from 'bullmq';
import { eq, and, inArray, sql, isNull } from 'drizzle-orm';
import { db } from '../db/index.js';
import {
  jobs,
  sources,
  projects,
  entities,
  entityFields,
  entitySubEntries,
  entityEvidence,
  entityAliases,
  entityRelationships,
  entityFactions,
  entityGlyphs,
  entityImages,
  points,
  pointEntityPresence,
  sceneEntityPresence,
  frameComponents,
  pointGlyphs,
  worldContext,
  narrativeThreads,
  threadPoints,
  sceneTags,
  beats,
} from '../db/schema.js';
import type { BootstrapStage } from '../types/index.js';
import { runAftereffects } from './aftereffects.js';
import { PipelineLogger } from '../lib/pipeline-logger.js';
import { createTag } from '../lib/tags.js';
import {
  buildWorldSubEntries,
  getFieldCategory,
  normalizeNarrativeFieldInput,
  normalizeRelationshipEdgeType,
  type NarrativeFieldScope,
  serializeSubEntryValue,
  WORLD_ENTITY_NAME,
} from '../lib/narrative-model.js';
import {
  matchBeatEntityMentions,
  selectBeatEntitiesFromMentions,
  type BeatEntitySelection,
  type BeatSelectableEntity,
} from '../lib/beat-entity-selection.js';
import { chat as grokChat } from '../api/grok.js';
import { lookupVerbWithType } from '../modules/compiler/verb-dictionary.js';
import { formatBeatLine, formatEntityRef, type BeatType } from '../types/v2/beats.js';

// ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ V1ÃƒÂ¢Ã¢â‚¬Â Ã¢â‚¬â„¢V2 entity type mapping ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬
// The v1 pipeline uses 'faction' as an entity type, but v2 replaced it with
// 'world_detail'. This helper transparently maps old types to new ones so the
// rest of the pipeline code can keep using v1 type literals.
type V1EntityType = 'character' | 'location' | 'faction' | 'prop' | 'world';
type V2EntityType = 'character' | 'location' | 'prop' | 'world' | 'world_detail';

function mapEntityType(v1Type: V1EntityType): V2EntityType {
  if (v1Type === 'faction') return 'world_detail';
  return v1Type;
}

// ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ Dialogue cleaning (safety net before DB insertion) ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬

/** Clean dialogue text: strip residual parentheticals, stage directions, normalize whitespace. */
function cleanDialogueText(text: string): string {
  let t = text;
  // Strip parenthetical directions: (beat), (sobbing), (to Sarah), etc.
  t = t.replace(/\s*\([^)]*\)\s*/g, ' ');
  // Remove orphan ellipsis / dash fragments at start or end
  t = t.replace(/^[\s.ÃƒÂ¢Ã¢â€šÂ¬Ã‚Â¦\-ÃƒÂ¢Ã¢â€šÂ¬Ã¢â‚¬Â]+/, '').replace(/[\s.ÃƒÂ¢Ã¢â€šÂ¬Ã‚Â¦\-ÃƒÂ¢Ã¢â€šÂ¬Ã¢â‚¬Â]+$/, '');
  // Collapse multiple spaces
  t = t.replace(/\s{2,}/g, ' ');
  return t.trim();
}

// Pre-processing imports
import { normalizeSourceText } from '../context_engine/extraction/script-linter.js';
import { normalizePronouns } from '../context_engine/extraction/pronoun-normalizer.js';
import type { BehaviorHints } from '../context_engine/types.js';
import { fastExtractEntities } from '../context_engine/extraction/fast-extract.js';
import { verifyEntitiesWithGrok } from '../context_engine/extraction/grok-entity-verifier.js';
import {
  gateEntitiesDeterministic,
  type EntityGateSeed,
} from '../context_engine/extraction/deterministic-entity-gate.js';
import { runResolve } from '../context_engine/extraction/resolve-pipeline.js';

// Context engine imports
import {
  parseScriptAuto,
  buildGraph,
  EntityEnricher,
  CompositionEngine,
  getGlyphChainFromResult,
  buildFramePrompt,
  findKeyword,
  findAllKeywords,
  ENV_GLYPH,
  MOOD_GLYPH,
  TIME_GLYPH,
  HAIR_LENGTH_GLYPH,
  HAIR_STYLE_GLYPH,
  HAIR_COLOR_GLYPH,
  BUILD_GLYPH,
  SKIN_GLYPH,
  CLOTHING_GLYPH,
  CLOTHING_STYLE_GLYPH,
  CLOTHING_LOWER_GLYPH,
  CLOTHING_FEET_GLYPH,
  CLOTHING_ACCESSORY_GLYPH,
  CLOTHING_FIT_GLYPH,
  CLOTHING_FABRIC_GLYPH,
  CLOTHING_INNER_GLYPH,
  CLOTHING_OUTFIT_GLYPH,
  CLOTHING_STYLE_EXTENDED,
  PROP_GLYPH,
  ERA_GLYPH,
  ACTION_KEYWORDS,
  POSTURE_GLYPH,
  MATERIAL_MAP,
  VOCAL_TONE_MAP,
  VOCAL_PACE_MAP,
  COLOR_GLYPH,
  SCENE_EVENT_KEYWORDS,
  DYNAMICS_KEYWORDS,
  DY_EMOTION_KEYWORDS,
  SCENE_INTENSITY_MAP,
  SPATIAL_POSITION_MAP,
  SPATIAL_FOCAL_MAP,
  NARRATIVE_BEAT_MAP,
  NARRATIVE_SCOPE_MAP,
  LIGHTING_KEYWORD_MAP,
  resolveCharacterFactionGlyphs,
} from '../context_engine/index.js';
import type { SceneFrame, ScriptFormat, EntityProfile } from '../context_engine/index.js';
import { generateEntityPortrait, generateProjectCover } from '../services/image-generator.js';
import { fullSync } from '../services/enrichment-sync.js';
import { runEntityArcInference } from '../services/entity-arc-inference.js';
import {
  buildDeterministicStoryThreadCandidates,
  buildFallbackStoryThreads,
  refineStoryThreadsWithGrok,
  type ThreadSynthesisScene,
} from '../services/thread-synthesis.js';

/** Job payload for Phase 1 (ingest + entity extraction) and legacy bootstrap. */
interface BootstrapData {
  sourceId: string;
  jobId: string;
  projectId: string;
  projectTitle?: string;
}

/** Job payload for Phase 2 (points + enrichment + threading + glyphing). */
interface BootstrapPhase2Data extends BootstrapData {
  /** Entity IDs confirmed by the user (already in DB). */
  entityIds: string[];
}

/** Legacy stage weights ÃƒÂ¢Ã¢â€šÂ¬Ã¢â‚¬Â used only by handleBootstrap (single-pass, no confirmation gate). */
const STAGES: { name: BootstrapStage; weight: number }[] = [
  { name: 'ingest', weight: 10 },
  { name: 'extract_entities', weight: 25 },
  { name: 'extract_points', weight: 25 },
  { name: 'world_context', weight: 15 },
  { name: 'threading', weight: 15 },
  { name: 'glyphing', weight: 10 },
];

/** Phase 1 weights ÃƒÂ¢Ã¢â€šÂ¬Ã¢â‚¬Â ingest + entity extraction ÃƒÂ¢Ã¢â‚¬Â Ã¢â‚¬â„¢ awaiting_confirmation. */
const PHASE1_STAGES: { name: BootstrapStage; weight: number }[] = [
  { name: 'ingest', weight: 40 },
  { name: 'extract_entities', weight: 60 },
];

/** Phase 2 weights ÃƒÂ¢Ã¢â€šÂ¬Ã¢â‚¬Â points + enrichment + threading + glyphing ÃƒÂ¢Ã¢â‚¬Â Ã¢â‚¬â„¢ complete. */
const PHASE2_STAGES: { name: BootstrapStage; weight: number }[] = [
  { name: 'extract_points', weight: 25 },
  { name: 'world_context', weight: 25 },
  { name: 'threading', weight: 25 },
  { name: 'glyphing', weight: 25 },
];

// ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ Helpers ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬

/**
 * Build entity name ÃƒÂ¢Ã¢â‚¬Â Ã¢â‚¬â„¢ ID map including aliases from DB.
 * This ensures renamed entities still match scene parser names.
 */
async function buildEntityNameMap(entityRecords: EntityDbRecord[]): Promise<Record<string, string>> {
  const map: Record<string, string> = {};
  for (const e of entityRecords) {
    map[e.name] = e.id;
    // Also map aliases to this entity's ID
    const aliases = await db
      .select({ aliasName: entityAliases.aliasName })
      .from(entityAliases)
      .where(eq(entityAliases.entityId, e.id));
    for (const a of aliases) {
      map[a.aliasName] = e.id;
    }
  }
  return map;
}

/** Case-insensitive + slug-insensitive + fragment-aware entity name lookup. */
function findEntityId(nameToId: Record<string, string>, needle: string): string | undefined {
  // Exact match first
  if (nameToId[needle]) return nameToId[needle];
  // Case-insensitive
  const lower = needle.toLowerCase();
  for (const [name, id] of Object.entries(nameToId)) {
    if (name.toLowerCase() === lower) return id;
  }
  // Strip scene heading prefixes (INT./EXT./INT/EXT) and time suffixes (- DAY/- NIGHT)
  const stripped = lower
    .replace(/^(int\.?\/ext\.?|ext\.?\/int\.?|int\.?|ext\.?)\s*/i, '')
    .replace(/\s*-\s*(day|night|dawn|dusk|evening|morning|continuous|later|same)$/i, '')
    .trim();
  if (stripped !== lower) {
    for (const [name, id] of Object.entries(nameToId)) {
      if (name.toLowerCase() === stripped) return id;
    }
  }
  // Fragment match: needle is a substring of a known entity name (word-boundary)
  // e.g. "PETEY" matches "Petey Sarutobi", "EARL" matches "Earl of Wessex"
  if (stripped.length >= 2) {
    const target = stripped;
    let bestMatch: { id: string; nameLen: number } | null = null;
    for (const [name, id] of Object.entries(nameToId)) {
      const nameLower = name.toLowerCase();
      // Check if needle is a whole-word fragment of this entity name
      const idx = nameLower.indexOf(target);
      if (idx === -1) continue;
      const before = idx === 0 || /\s/.test(nameLower[idx - 1]);
      const after = idx + target.length >= nameLower.length || /\s/.test(nameLower[idx + target.length]);
      if (before && after) {
        // Prefer shortest matching name (closest to the needle)
        if (!bestMatch || name.length < bestMatch.nameLen) {
          bestMatch = { id, nameLen: name.length };
        }
      }
    }
    if (bestMatch) return bestMatch.id;
  }
  return undefined;
}

async function updateJobProgress(
  jobId: string,
  progress: number,
  stage: BootstrapStage,
): Promise<void> {
  await db
    .update(jobs)
    .set({
      progress,
      stage,
      result: { stage, message: `Running ${stage}...` },
      updatedAt: new Date(),
    })
    .where(eq(jobs.id, jobId));
}

async function seedCurrentTextFromRawTextIfMissing(
  sourceId: string,
  logger?: PipelineLogger,
): Promise<void> {
  const seeded = await db
    .update(sources)
    .set({ currentText: sources.rawText })
    .where(and(eq(sources.id, sourceId), isNull(sources.currentText)))
    .returning({ id: sources.id });

  if (seeded.length > 0) {
    logger?.info('pipeline', 'current_text seeded from raw_text (if null)', { sourceId });
  }
}

// ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ Stage 1: Ingest ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬

/**
 * Stage 1: Ingest ÃƒÂ¢Ã¢â€šÂ¬Ã¢â‚¬Â reads source text, normalizes formatting, parses into scenes.
 *
 * @param sourceId - UUID of the source document in the DB
 * @param logger   - Pipeline logger instance for structured logging
 * @returns Parsed format, scene frames, raw text, and behavior hints from the linter
 */
export async function stageIngest(
  sourceId: string,
  logger: PipelineLogger,
  pipelineStage: 'initial' | 'enrichment' = 'initial',
): Promise<{ format: ScriptFormat; scenes: SceneFrame[]; rawText: string; behaviorHints: Map<string, BehaviorHints> }> {
  logger.info('ingest', 'Reading source text from DB', { sourceId, pipelineStage });
  logger.startTimer('ingest');

  const [source] = await db
    .select({ rawText: sources.rawText, currentText: sources.currentText })
    .from(sources)
    .where(eq(sources.id, sourceId))
    .limit(1);

  if (!source?.rawText) {
    throw new Error(`Source ${sourceId} has no rawText`);
  }

  // Stage 1 (initial): always read from immutable raw_text.
  // Stage 2 (enrichment): read from current_text (writer's live version) if available, else fall back to raw_text.
  const rawText = pipelineStage === 'enrichment' && source.currentText
    ? source.currentText
    : source.rawText;
  logger.debug('ingest', 'Raw text retrieved', { rawTextLength: rawText.length });

  // Pre-process: normalize scene markers + auto-fix formatting
  const { text: normalizedText, report: lintReport } = normalizeSourceText(rawText);
  logger.info('ingest', 'Script normalization complete', {
    totalIssues: lintReport.totalIssues,
    autoFixed: lintReport.suggestions.filter(s => s.autoFixable).length,
    warnings: lintReport.warnings,
  });

  // Pronoun normalization: uppercase all pronouns so entity extraction can skip them
  const pronounNormalized = normalizePronouns(normalizedText);
  logger.info('ingest', 'Pronoun normalization complete');

  const [format, scenes] = parseScriptAuto(pronounNormalized);

  const durationMs = logger.endTimer('ingest');
  logger.info('ingest', 'Ingestion complete', {
    format,
    sceneCount: scenes.length,
    rawTextLength: rawText.length,
    durationMs,
  });

  // Update source format in DB
  await db
    .update(sources)
    .set({ format })
    .where(eq(sources.id, sourceId));

  return { format, scenes, rawText, behaviorHints: lintReport.vocabulary.behaviorHints };
}

// Stage 2: Extract Entities

/** Lightweight entity record used throughout the pipeline stages. */
interface EntityDbRecord {
  id: string;
  name: string;
  /** One of: character, location, prop, world, world_detail (v2; was 'faction' in v1) */
  entityType: string;
}

async function upsertEntitySubEntry(
  entityId: string,
  fieldName: string,
  rawValue: unknown,
  origin: string,
  categoryOverride?: string,
  scopeHint: NarrativeFieldScope = 'entity',
): Promise<boolean> {
  const normalized = normalizeNarrativeFieldInput(fieldName, rawValue, {
    scopeHint,
    categoryHint: categoryOverride,
  });
  if (!normalized || normalized.temporal) return false;

  const [existing] = await db
    .select({ id: entitySubEntries.id })
    .from(entitySubEntries)
    .where(and(eq(entitySubEntries.entityId, entityId), eq(entitySubEntries.fieldName, normalized.fieldName)))
    .limit(1);

  if (existing) {
    await db
      .update(entitySubEntries)
      .set({
        fieldCategory: normalized.category,
        value: normalized.value,
        origin,
        updatedAt: new Date(),
      })
      .where(eq(entitySubEntries.id, existing.id));
  } else {
    await db.insert(entitySubEntries).values({
      entityId,
      fieldCategory: normalized.category,
      fieldName: normalized.fieldName,
      value: normalized.value,
      origin,
    });
  }

  return true;
}

async function getOrCreateWorldEntity(sourceId: string): Promise<string | null> {
  const [sourceRow] = await db
    .select({ projectId: sources.projectId })
    .from(sources)
    .where(eq(sources.id, sourceId))
    .limit(1);

  if (!sourceRow?.projectId) return null;

  const [existingWorld] = await db
    .select({ id: entities.id })
    .from(entities)
    .where(
      and(
        eq(entities.projectId, sourceRow.projectId),
        eq(entities.entityType, 'world'),
        eq(entities.name, WORLD_ENTITY_NAME),
      ),
    )
    .limit(1);

  if (existingWorld) return existingWorld.id;

  const [createdWorld] = await db
    .insert(entities)
    .values({
      projectId: sourceRow.projectId,
      sourceId,
      name: WORLD_ENTITY_NAME,
      entityType: 'world',
      tag: 'wld_world',
      isNoise: false,
    })
    .returning({ id: entities.id });

  return createdWorld?.id ?? null;
}

/**
 * Stage 2: Extract Entities - identifies characters, locations, factions, and props from parsed scenes.
 *
 * Uses the fast SP1 extraction path (script-parser heuristics, no LLM).
 * Persists entity rows + evidence to DB, then creates prop entities from possessive patterns.
 *
 * @param sourceId      - UUID of the source document
 * @param scenes        - Parsed scene frames from stageIngest
 * @param rawText       - Original source text
 * @param projectTitle  - Project name (used for filtering false-positive entities)
 * @param logger        - Pipeline logger
 * @param behaviorHints - Optional behavior hints from the linter (possessives, dialogue counts)
 * @returns Array of persisted entity records (id, name, entityType)
 */
async function stageExtractEntities(
  sourceId: string,
  scenes: SceneFrame[],
  rawText: string,
  projectTitle: string | undefined,
  logger: PipelineLogger,
  behaviorHints?: Map<string, BehaviorHints> | null,
  additiveOnly?: boolean,
  projectId?: string,
): Promise<EntityDbRecord[]> {
  logger.info('extract_entities', 'Starting fast extraction (SP1 path)', {
    sceneCount: scenes.length,
    projectTitle,
    hasBehaviorHints: !!behaviorHints,
  });
  logger.startTimer('extract_entities');

  const [sourceRow] = await db
    .select({ projectId: sources.projectId })
    .from(sources)
    .where(eq(sources.id, sourceId))
    .limit(1);

  const effectiveProjectId = projectId ?? sourceRow?.projectId;
  if (!effectiveProjectId) {
    throw new Error(`Source ${sourceId} is missing projectId`);
  }

  if (!additiveOnly) {
    const existingEnts = await db.select({ id: entities.id }).from(entities).where(eq(entities.sourceId, sourceId));
    if (existingEnts.length > 0) {
      const entIds = existingEnts.map((entity) => entity.id);
      await db.delete(entityFields).where(inArray(entityFields.entityId, entIds));
      await db.delete(entityEvidence).where(inArray(entityEvidence.entityId, entIds));
      await db.delete(entityAliases).where(inArray(entityAliases.entityId, entIds));
      await db.delete(entityRelationships).where(inArray(entityRelationships.sourceEntityId, entIds));
      await db.delete(entityFactions).where(inArray(entityFactions.entityId, entIds));
      await db.delete(entityGlyphs).where(inArray(entityGlyphs.entityId, entIds));
      await db.delete(entityImages).where(inArray(entityImages.entityId, entIds));
      await db.delete(entities).where(eq(entities.sourceId, sourceId));
      logger.info('extract_entities', `Wiped ${entIds.length} existing entities before rebuild`);
    }
  } else {
    logger.info('extract_entities', 'Additive mode: existing entities preserved as baseline');
  }

  const countMentions = (name: string) => {
    const escaped = name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    return (rawText.match(new RegExp(escaped, 'gi')) || []).length || 1;
  };

  const findSceneEvidence = (name: string, aliases: string[] = []) => {
    const names = [name, ...aliases]
      .map((value) => value.trim().toLowerCase())
      .filter(Boolean);
    const evidence: { sceneNumber: number; contextWindow: string }[] = [];
    for (const scene of scenes) {
      const haystack = [
        ...scene.characters_present,
        scene.location,
        scene.action_description,
        scene.raw_text,
      ].join(' ').toLowerCase();
      if (names.some((candidate) => haystack.includes(candidate))) {
        evidence.push({
          sceneNumber: scene.scene_number,
          contextWindow: scene.action_description.slice(0, 300),
        });
      }
    }
    return evidence;
  };

  const fastEntities = fastExtractEntities(scenes, rawText, projectTitle);
  logger.info('extract_entities', 'Fast extract complete', {
    candidateCount: fastEntities.length,
    candidates: fastEntities.map((entity) => ({
      name: entity.name,
      type: entity.suggestedType,
      mentions: entity.mentionCount,
    })),
  });

  type ExtractedEntity = (typeof fastEntities)[number];
  const extractedByName = new Map<string, ExtractedEntity>();
  const mergeExtractedEntity = (entity: ExtractedEntity) => {
    const key = entity.name.toLowerCase();
    const existing = extractedByName.get(key);
    if (!existing) {
      extractedByName.set(key, {
        ...entity,
        scenes: [...new Set(entity.scenes)],
        aliases: [...new Set(entity.aliases ?? [])],
      });
      return;
    }

    existing.mentionCount = Math.max(existing.mentionCount, entity.mentionCount);
    existing.confidence = Math.max(existing.confidence, entity.confidence);
    existing.scenes = [...new Set([...existing.scenes, ...entity.scenes])];
    existing.aliases = [...new Set([...(existing.aliases ?? []), ...(entity.aliases ?? [])])];
    if (existing.suggestedType === 'unknown' && entity.suggestedType !== 'unknown') {
      existing.suggestedType = entity.suggestedType;
    }
  };

  for (const entity of fastEntities) {
    mergeExtractedEntity(entity);
  }

  if (behaviorHints) {
    const lintIgnoreBase = [
      'He', 'She', 'It', 'They', 'We', 'You', 'I', 'Me', 'My', 'His', 'Her',
      'Him', 'Us', 'Them', 'Your', 'Our', 'Their', 'Its',
      'Mine', 'Yours', 'Hers', 'Ours', 'Theirs',
      'Myself', 'Yourself', 'Himself', 'Herself', 'Itself', 'Ourselves', 'Yourselves', 'Themselves',
      'But', 'And', 'The', 'This', 'That', 'For', 'Not', 'All', 'How', 'What',
      'Do', 'Did', 'Let', 'Come', 'Look', 'See', 'Well', 'Why', 'Are', 'Was',
      'Should', 'Does', 'Sir', 'One', 'As', 'If', 'So', 'Or', 'No', 'Yes',
      'Stay', 'Listen', 'Wait', 'Big', 'Deep', 'Class', 'Smaller', 'Dad',
      'Seriously', 'Patience', 'Schedule', 'Destination', 'Confinement',
    ];
    const lintIgnore = new Set([
      ...lintIgnoreBase,
      ...lintIgnoreBase.map((value) => value.toUpperCase()),
    ]);

    for (const [name, hints] of behaviorHints) {
      const key = name.toLowerCase();
      if (extractedByName.has(key)) continue;
      if (lintIgnore.has(name)) continue;
      if (name.includes(' ') && lintIgnore.has(name.split(' ')[0])) continue;
      if (hints.dialogueCount <= 0 && hints.actionSubject < 3) continue;

      const mentionCount = countMentions(name);
      if (mentionCount < 2) continue;

      const evidence = findSceneEvidence(name);
      mergeExtractedEntity({
        name,
        suggestedType: 'character',
        mentionCount,
        confidence: 0.7,
        scenes: evidence.map((item) => item.sceneNumber),
      });
      logger.info('extract_entities', `Linter supplemented entity "${name}"`, {
        dialogueCount: hints.dialogueCount,
        actionSubject: hints.actionSubject,
        mentionCount,
      });
    }
  }

  const extractedEntities = [...extractedByName.values()];
  const graph = buildGraph(scenes);
  const graphEdges: Record<string, Set<string>> = {};
  for (const edge of graph.edges) {
    if (!graphEdges[edge.source]) graphEdges[edge.source] = new Set();
    if (!graphEdges[edge.target]) graphEdges[edge.target] = new Set();
    graphEdges[edge.source].add(edge.target);
    graphEdges[edge.target].add(edge.source);
  }

  const resolveResult = runResolve(
    extractedEntities.map((entity) => ({
      name: entity.name,
      mentionCount: entity.mentionCount,
      contexts: [] as string[],
      entityType: entity.suggestedType === 'unknown' ? 'character' : entity.suggestedType,
    })),
    rawText,
    {
      minMentions: 2,
      confirmThreshold: 0.65,
      graphEdges,
      behaviorHints,
    },
  );

  logger.info('extract_entities', 'Resolve pipeline complete', {
    confirmed: resolveResult.confirmed.length,
    noiseRemoved: resolveResult.noise.length,
    aliasesMerged: resolveResult.stats.aliases_merged,
    noise: resolveResult.noise.map((entity) => ({ name: entity.name, reason: entity.reasoning })),
  });

  const fastByName = new Map(extractedEntities.map((entity) => [entity.name.toLowerCase(), entity]));
  const aliasesByCanonical = new Map<string, Set<string>>();
  for (const aliasGroup of resolveResult.aliases) {
    const key = aliasGroup.canonical.toLowerCase();
    if (!aliasesByCanonical.has(key)) aliasesByCanonical.set(key, new Set());
    const aliases = aliasesByCanonical.get(key)!;
    for (const alias of aliasGroup.aliases) {
      if (alias.toLowerCase() !== key) aliases.add(alias);
    }
  }

  const resolveEntityType = (deducedType: string, fallbackType?: string): V1EntityType | null => {
    if (deducedType === 'noise' || deducedType === 'partial') return null;
    if (deducedType === 'character' || deducedType === 'location' || deducedType === 'faction' || deducedType === 'prop' || deducedType === 'world') {
      return deducedType;
    }
    if (fallbackType === 'character' || fallbackType === 'location' || fallbackType === 'faction' || fallbackType === 'prop') {
      return fallbackType;
    }
    return 'character';
  };

  const confirmedSeeds = resolveResult.confirmed
    .map((scored) => {
      const extracted = fastByName.get(scored.name.toLowerCase());
      const entityType = resolveEntityType(scored.deducedType, extracted?.suggestedType);
      if (!entityType) return null;
      const aliasSet = new Set<string>([
        ...(extracted?.aliases ?? []),
        ...(aliasesByCanonical.get(scored.name.toLowerCase()) ?? []),
      ]);
      aliasSet.delete(scored.name);
      return {
        name: scored.name,
        entityType,
        confidence: scored.confidence,
        mentionCount: scored.mentionCount,
        aliases: [...aliasSet],
      };
    })
    .filter((seed): seed is { name: string; entityType: V1EntityType; confidence: number; mentionCount: number; aliases: string[] } => Boolean(seed));

  const fallbackSeeds = extractedEntities
    .filter((entity) => entity.mentionCount >= 2 && entity.suggestedType !== 'unknown')
    .sort((a, b) => {
      if (b.mentionCount !== a.mentionCount) return b.mentionCount - a.mentionCount;
      return b.confidence - a.confidence;
    })
    .map((entity) => ({
      name: entity.name,
      entityType: resolveEntityType(entity.suggestedType, entity.suggestedType) ?? 'character',
      confidence: entity.confidence,
      mentionCount: entity.mentionCount,
      aliases: [...new Set([...(entity.aliases ?? []), ...(aliasesByCanonical.get(entity.name.toLowerCase()) ?? [])])],
    }));

  let effectiveSeeds = confirmedSeeds.length > 0 ? confirmedSeeds : fallbackSeeds;
  if (confirmedSeeds.length === 0) {
    logger.warn('extract_entities', 'Resolve confirmed no entities; falling back to fast-extract candidates', {
      fallbackCount: effectiveSeeds.length,
      candidates: effectiveSeeds.map((entity) => ({
        name: entity.name,
        type: entity.entityType,
        mentions: entity.mentionCount,
      })),
    });
  }

  // Re-inject structural locations from fast-extract that resolve sometimes drops
  // (slug-line places like "PIKE STREET", dialogue places like "Harbor Station").
  const seedKeys = new Set(effectiveSeeds.map((s) => s.name.toLowerCase()));
  const structuralLocRe =
    /\b(station|street|avenue|road|bridge|harbor|harbour|shop|park|deck|hold|bus|brothel|airport|hospital|temple|palace|market|plaza|square)\b/i;
  for (const entity of extractedEntities) {
    if (entity.suggestedType !== 'location') continue;
    if (seedKeys.has(entity.name.toLowerCase())) continue;
    if (entity.mentionCount < 1) continue;
    if (!entity.name.includes(' ') && !structuralLocRe.test(entity.name)) continue;
    if (!structuralLocRe.test(entity.name) && entity.mentionCount < 2) continue;
    effectiveSeeds.push({
      name: entity.name,
      entityType: 'location',
      confidence: Math.max(entity.confidence, 0.75),
      mentionCount: Math.max(entity.mentionCount, 2),
      aliases: [...new Set(entity.aliases ?? [])],
    });
    seedKeys.add(entity.name.toLowerCase());
  }

  // Entity validation mode:
  //   deterministic (default) — pure TS gate, no LLM, reproducible
  //   grok                    — optional Grok pass (ENTITY_VERIFY_MODE=grok)
  //   off                     — skip gating, use resolve/fast seeds as-is
  const verifyMode = (process.env.ENTITY_VERIFY_MODE ?? 'deterministic').toLowerCase();
  let finalSeeds = effectiveSeeds;

  if (effectiveSeeds.length > 0 && verifyMode === 'deterministic') {
    logger.info('extract_entities', 'Starting deterministic entity gate', {
      candidateCount: effectiveSeeds.length,
      mode: 'deterministic',
    });

    const gateInput: EntityGateSeed[] = effectiveSeeds.map((seed) => ({
      name: seed.name,
      entityType: seed.entityType,
      mentionCount: seed.mentionCount,
      confidence: seed.confidence,
      aliases: seed.aliases,
    }));
    const gated = gateEntitiesDeterministic(rawText, gateInput);
    finalSeeds = gated.seeds.map((seed) => ({
      name: seed.name,
      entityType: seed.entityType,
      confidence: seed.confidence,
      mentionCount: seed.mentionCount,
      aliases: seed.aliases,
    }));

    logger.info('extract_entities', 'Completed deterministic entity gate', {
      keptCount: finalSeeds.length,
      droppedCount: Math.max(0, effectiveSeeds.length - finalSeeds.length),
      entities: finalSeeds.map((seed) => ({
        name: seed.name,
        type: seed.entityType,
        mentions: seed.mentionCount,
      })),
      rejections: gated.decisions
        .filter((d) => !d.valid)
        .map((d) => ({ name: d.name, reason: d.reasoning, confidence: d.confidence })),
    });
  } else if (effectiveSeeds.length > 0 && verifyMode === 'grok') {
    logger.info('extract_entities', 'Starting Grok entity validation pass', {
      candidateCount: effectiveSeeds.length,
      sampleWindowTokens: 20,
      maxSamplesPerEntity: 10,
    });

    const verificationDecisions = await verifyEntitiesWithGrok(
      rawText,
      effectiveSeeds.map((seed) => ({
        name: seed.name,
        entityType: seed.entityType,
        mentionCount: seed.mentionCount,
        confidence: seed.confidence,
        aliases: seed.aliases,
      })),
    );

    const verificationByName = new Map(
      verificationDecisions.map((decision) => [decision.name.toLowerCase(), decision]),
    );

    const verifiedSeeds = effectiveSeeds.flatMap((seed) => {
      const decision = verificationByName.get(seed.name.toLowerCase());
      if (!decision) return [seed];
      if (!decision.valid && decision.confidence >= 0.6) return [];

      const correctedType = decision.correctedType !== 'noise' && decision.confidence >= 0.55
        ? decision.correctedType
        : seed.entityType;

      return [{
        ...seed,
        entityType: correctedType,
        confidence: Math.max(seed.confidence, decision.confidence),
      }];
    });

    if (verifiedSeeds.length > 0) {
      finalSeeds = verifiedSeeds;
    }

    logger.info('extract_entities', 'Completed Grok entity validation pass', {
      keptCount: finalSeeds.length,
      droppedCount: Math.max(0, effectiveSeeds.length - finalSeeds.length),
      corrections: verificationDecisions
        .filter((decision) => {
          const original = effectiveSeeds.find((seed) => seed.name.toLowerCase() === decision.name.toLowerCase());
          if (!original) return false;
          if (!decision.valid && decision.confidence >= 0.6) return true;
          return decision.correctedType !== 'noise' && decision.correctedType !== original.entityType && decision.confidence >= 0.55;
        })
        .map((decision) => ({
          name: decision.name,
          valid: decision.valid,
          correctedType: decision.correctedType,
          confidence: decision.confidence,
          sampledMentions: decision.sampledMentions,
        })),
    });
  } else if (verifyMode === 'off') {
    logger.info('extract_entities', 'Entity verification disabled (ENTITY_VERIFY_MODE=off)');
  }

  const entityRecords: EntityDbRecord[] = [];
  const entityNameToId: Record<string, string> = {};
  const insertedTags = new Set<string>();
  if (additiveOnly) {
    const existingTags = await db
      .select({ tag: entities.tag })
      .from(entities)
      .where(eq(entities.projectId, effectiveProjectId));
    for (const row of existingTags) {
      if (row.tag) insertedTags.add(row.tag);
    }
  }

  async function seedEntity(
    name: string,
    entityTypeRaw: V1EntityType,
    confidence: number,
    aliases: string[],
    mentionCountOverride?: number,
  ): Promise<string | null> {
    const entityType = mapEntityType(entityTypeRaw);
    let tag = createTag(entityTypeRaw, name);
    if (insertedTags.has(tag)) {
      let suffix = 2;
      while (insertedTags.has(`${tag}_${suffix}`)) suffix++;
      tag = `${tag}_${suffix}`;
      logger.info('extract_entities', `Tag collision for "${name}", using "${tag}"`);
    }
    insertedTags.add(tag);

    const mentionCount = mentionCountOverride ?? countMentions(name);
    const [existingByTag] = await db
      .select({ id: entities.id })
      .from(entities)
      .where(and(eq(entities.sourceId, sourceId), eq(entities.tag, tag)))
      .limit(1);

    let inserted: { id: string } | undefined;
    if (existingByTag) {
      if (additiveOnly) return null;
      await db.update(entities).set({
        name,
        entityType,
        detailType: entityTypeRaw === 'faction' ? 'faction' : null,
        mentionCount,
        confidence,
        isNoise: false,
      }).where(eq(entities.id, existingByTag.id));
      inserted = existingByTag;
    } else {
      const [existingByIdentity] = await db
        .select({ id: entities.id })
        .from(entities)
        .where(and(
          eq(entities.projectId, effectiveProjectId),
          eq(entities.name, name),
          eq(entities.entityType, entityType),
        ))
        .limit(1);

      if (existingByIdentity) {
        if (additiveOnly) return null;
        await db.update(entities).set({
          mentionCount,
          confidence,
          isNoise: false,
          tag,
          sourceId,
          detailType: entityTypeRaw === 'faction' ? 'faction' : null,
        }).where(eq(entities.id, existingByIdentity.id));
        inserted = existingByIdentity;
      } else {
        const [result] = await db.insert(entities).values({
          sourceId,
          projectId: effectiveProjectId,
          name,
          entityType,
          detailType: entityTypeRaw === 'faction' ? 'faction' : null,
          mentionCount,
          confidence,
          isNoise: false,
          tag,
        }).returning({ id: entities.id });
        inserted = result;
      }
    }

    if (!inserted) return null;

    entityNameToId[name] = inserted.id;
    entityRecords.push({ id: inserted.id, name, entityType });

    for (const alias of new Set(aliases.map((value) => value.trim()).filter((value) => value && value !== name))) {
      entityNameToId[alias] = inserted.id;
      await db.insert(entityAliases).values({
        entityId: inserted.id,
        aliasName: alias,
        origin: 'opus_import',
      }).onConflictDoNothing();
    }

    const evidence = findSceneEvidence(name, aliases);
    for (const item of evidence) {
      await db.insert(entityEvidence).values({
        entityId: inserted.id,
        sceneNumber: item.sceneNumber,
        mentionText: name,
        contextWindow: item.contextWindow,
      });
    }

    return inserted.id;
  }

  for (const seed of finalSeeds) {
    await seedEntity(seed.name, seed.entityType, seed.confidence, seed.aliases, seed.mentionCount);
  }

  if (additiveOnly) {
    const allCurrentEntities = await db
      .select({ id: entities.id, name: entities.name })
      .from(entities)
      .where(eq(entities.sourceId, sourceId));
    for (const entity of allCurrentEntities) {
      if (!entityNameToId[entity.name]) entityNameToId[entity.name] = entity.id;
    }
    logger.info('extract_entities', `Additive mode: ${entityRecords.length} new entities added; ${allCurrentEntities.length} total in source`);
  }

  if (behaviorHints) {
    const propOwners = new Map<string, Set<string>>();
    for (const [name, hints] of behaviorHints) {
      if (!hints.possessedObjects?.length) continue;
      const ownerId = findEntityId(entityNameToId, name);
      if (!ownerId) continue;

      for (const propName of [...new Set(hints.possessedObjects.map((value) => value.trim()).filter(Boolean))]) {
        if (!propOwners.has(propName)) propOwners.set(propName, new Set());
        propOwners.get(propName)!.add(name);
      }
    }

    for (const [propName, owners] of propOwners) {
      if (findEntityId(entityNameToId, propName)) continue;
      const propId = await seedEntity(propName, 'prop', 0.6, [], owners.size);
      if (!propId) continue;

      for (const ownerName of owners) {
        const ownerId = findEntityId(entityNameToId, ownerName);
        if (!ownerId) continue;
        await db.insert(entityRelationships).values({
          sourceEntityId: ownerId,
          targetEntityId: propId,
          relationshipType: 'possession',
          edgeType: normalizeRelationshipEdgeType('possession'),
          weight: 1,
        });
      }
    }

    if (propOwners.size > 0) {
      logger.info('extract_entities', `Extracted ${propOwners.size} props from possessive patterns`, {
        props: [...propOwners.entries()].map(([prop, owners]) => ({ prop, owners: [...owners] })),
      });
    }
  }

  // Persist relationships only among gated entity IDs (chronograph-safe graph)
  const gatedEdges = buildGatedGraphEdges(scenes, entityNameToId, entityRecords, graph.edges);
  logger.debug('extract_entities', 'Gated graph built', {
    rawEdgeCount: graph.edges.length,
    gatedEdgeCount: gatedEdges.length,
  });
  for (const edge of gatedEdges) {
    await db.insert(entityRelationships).values({
      sourceEntityId: edge.sourceId,
      targetEntityId: edge.targetId,
      relationshipType: edge.edgeType,
      edgeType: normalizeRelationshipEdgeType(edge.edgeType),
      weight: edge.weight,
    });
  }

  const durationMs = logger.endTimer('extract_entities');
  logger.info('extract_entities', 'Entities persisted to DB', {
    entityCount: entityRecords.length,
    relationshipCount: gatedEdges.length,
    durationMs,
    entities: entityRecords.map((entity) => ({ name: entity.name, type: entity.entityType })),
  });

  return entityRecords;
}

/**
 * Prefer structural headings already on SceneFrames (Chapter/Act/Part/Episode).
 * Source-agnostic: uses only heading patterns, not project-specific names.
 */
function inferBoundariesFromSceneHeadings(
  scenes: SceneFrame[],
): { label: string; startOrdinal: number; endOrdinal: number }[] | null {
  if (scenes.length === 0) return null;

  const STRUCTURAL =
    /^(Chapter|Act|Part|Episode|Section|Book|Volume)\b[\s:.\-–—]*(.*)$/i;
  const groups: { label: string; startOrdinal: number; endOrdinal: number }[] = [];

  for (let i = 0; i < scenes.length; i++) {
    const heading = (scenes[i].scene_heading || '').trim();
    const match = heading.match(STRUCTURAL);
    if (!match) continue;

    const kind = match[1];
    const rest = (match[2] || '').trim().replace(/^[:.\-–—]\s*/, '');
    const label = rest ? `${kind} ${rest}`.replace(/\s+/g, ' ').slice(0, 120) : heading.slice(0, 120);

    // Close previous open group
    if (groups.length > 0) {
      const prev = groups[groups.length - 1];
      if (prev.endOrdinal < i - 1) prev.endOrdinal = i - 1;
    }

    // Start new group if label differs from last
    const last = groups[groups.length - 1];
    if (!last || last.label.toLowerCase() !== label.toLowerCase()) {
      groups.push({ label, startOrdinal: i, endOrdinal: i });
    } else {
      last.endOrdinal = i;
    }
  }

  if (groups.length === 0) return null;

  // Extend last group through end
  groups[groups.length - 1].endOrdinal = scenes.length - 1;
  // Fill gaps: any scenes before first heading attach to first group
  if (groups[0].startOrdinal > 0) {
    groups[0].startOrdinal = 0;
  }
  // Ensure contiguous coverage
  for (let g = 0; g < groups.length - 1; g++) {
    if (groups[g].endOrdinal + 1 < groups[g + 1].startOrdinal) {
      groups[g].endOrdinal = groups[g + 1].startOrdinal - 1;
    }
  }

  // Need at least 2 structural units or 1 covering all scenes with a real chapter heading
  if (groups.length === 1 && groups[0].startOrdinal === 0 && scenes.length > 1) {
    // Single chapter spanning all — still useful as one CP2 column
    return groups;
  }
  return groups.length >= 1 ? groups : null;
}

/**
 * Compute act/season/chapter boundaries for chronograph CP2 columns.
 * Prefer structural scene headings; fall back to project-type heuristics.
 */
function computeActBoundaries(
  sceneCount: number,
  projectType: string,
  scenes?: SceneFrame[],
): { label: string; startOrdinal: number; endOrdinal: number }[] {
  if (sceneCount === 0) return [];

  if (scenes && scenes.length === sceneCount) {
    const structural = inferBoundariesFromSceneHeadings(scenes);
    if (structural && structural.length > 0) return structural;
  }

  if (projectType === 'novel' || projectType === 'book') {
    const chapterSize = 15;
    const boundaries: { label: string; startOrdinal: number; endOrdinal: number }[] = [];
    let chapterNum = 1;
    for (let start = 0; start < sceneCount; start += chapterSize) {
      boundaries.push({
        label: `Chapter ${chapterNum++}`,
        startOrdinal: start,
        endOrdinal: Math.min(start + chapterSize - 1, sceneCount - 1),
      });
    }
    return boundaries;
  }

  if (projectType === 'comic_book' || projectType === 'comic' || projectType === 'short_film') {
    const mid = Math.floor(sceneCount / 2) - 1;
    return [
      { label: 'Part 1', startOrdinal: 0, endOrdinal: Math.max(0, mid) },
      { label: 'Part 2', startOrdinal: mid + 1, endOrdinal: sceneCount - 1 },
    ];
  }

  // Default: series / feature / unknown → 3-act (25/50/25)
  if (sceneCount === 1) {
    return [{ label: 'Act I', startOrdinal: 0, endOrdinal: 0 }];
  }
  const act1End = Math.max(0, Math.floor(sceneCount * 0.25) - 1);
  const act2End = Math.max(act1End + 1, Math.floor(sceneCount * 0.75) - 1);
  return [
    { label: 'Act I', startOrdinal: 0, endOrdinal: act1End },
    { label: 'Act II', startOrdinal: act1End + 1, endOrdinal: act2End },
    { label: 'Act III', startOrdinal: act2End + 1, endOrdinal: sceneCount - 1 },
  ];
}

/**
 * Build co-occurrence / containment edges only among gated entity IDs.
 * Used for entityRelationships persistence and chronograph evidence quality.
 */
function buildGatedGraphEdges(
  scenes: SceneFrame[],
  entityNameToId: Record<string, string>,
  entityRecords: EntityDbRecord[],
  rawGraphEdges: Array<{ source: string; target: string; weight: number; edgeType: string }>,
): Array<{ sourceId: string; targetId: string; edgeType: string; weight: number }> {
  const out = new Map<string, { sourceId: string; targetId: string; edgeType: string; weight: number }>();
  const idToType = new Map(entityRecords.map((e) => [e.id, e.entityType]));

  // Index surface forms → entity id (names already in entityNameToId including aliases)
  const surfaces = Object.entries(entityNameToId).map(([name, id]) => ({
    name,
    id,
    lower: name.toLowerCase(),
  }));

  const entitiesInScene = (scene: SceneFrame): string[] => {
    const hay = [
      ...(scene.characters_present ?? []),
      scene.location ?? '',
      scene.action_description ?? '',
      scene.raw_text ?? '',
      scene.scene_heading ?? '',
    ].join(' ').toLowerCase();

    const present = new Set<string>();
    for (const surface of surfaces) {
      if (surface.lower.length < 2) continue;
      // Word-boundary-ish check via simple includes for multi-word; for short names require boundary
      if (hay.includes(surface.lower)) {
        present.add(surface.id);
      }
    }
    // Always include characters_present resolved via findEntityId
    for (const charName of scene.characters_present ?? []) {
      const id = findEntityId(entityNameToId, charName);
      if (id) present.add(id);
    }
    if (scene.location) {
      const locId = findEntityId(entityNameToId, scene.location);
      if (locId) present.add(locId);
    }
    return [...present];
  };

  for (const scene of scenes) {
    const ids = entitiesInScene(scene);
    for (let i = 0; i < ids.length; i++) {
      for (let j = i + 1; j < ids.length; j++) {
        const a = ids[i];
        const b = ids[j];
        const [sourceId, targetId] = a < b ? [a, b] : [b, a];
        const key = `co-occurrence|${sourceId}|${targetId}`;
        const existing = out.get(key);
        if (existing) existing.weight += 1;
        else out.set(key, { sourceId, targetId, edgeType: 'co-occurrence', weight: 1 });
      }
      // containment: location contains others
      const typeA = idToType.get(ids[i]);
      if (typeA === 'location') {
        for (let j = 0; j < ids.length; j++) {
          if (i === j) continue;
          if (idToType.get(ids[j]) === 'location') continue;
          const key = `containment|${ids[i]}|${ids[j]}`;
          const existing = out.get(key);
          if (existing) existing.weight += 1;
          else out.set(key, { sourceId: ids[i], targetId: ids[j], edgeType: 'containment', weight: 1 });
        }
      }
    }
  }

  // Keep semantic edges from raw graph only when both ends resolve to gated entities
  for (const edge of rawGraphEdges) {
    const srcId = findEntityId(entityNameToId, edge.source);
    const tgtId = findEntityId(entityNameToId, edge.target);
    if (!srcId || !tgtId || srcId === tgtId) continue;
    if (edge.edgeType === 'co-occurrence') continue; // already rebuilt cleanly
    const key = `${edge.edgeType}|${srcId}|${tgtId}`;
    const existing = out.get(key);
    if (existing) existing.weight += edge.weight;
    else out.set(key, { sourceId: srcId, targetId: tgtId, edgeType: edge.edgeType, weight: edge.weight });
  }

  return [...out.values()];
}

/**
 * Lightweight point record used throughout the pipeline stages.
 *
 * Grain levels: 1 = Scene, 2 = Beat, 3 = Frame (null for coarse points).
 * Coarse levels: 3 = CP3 (project), 2 = CP2 (act/season), 1 = CP1 (episode/sequence).
 */
interface PointDbRecord {
  id: string;
  pointClass: 'coarse' | 'grain';
  pointType: string | null;
  title: string | null;
  ordinal: number | null;
  parentId: string | null;
  grainLevel: number | null;
  prose: string | null;
}

/**
 * Stage 3: Extract Points ÃƒÂ¢Ã¢â€šÂ¬Ã¢â‚¬Â builds the hierarchical point structure from scenes.
 *
 * Creates: CP3 root ÃƒÂ¢Ã¢â‚¬Â Ã¢â‚¬â„¢ G1 scenes ÃƒÂ¢Ã¢â‚¬Â Ã¢â‚¬â„¢ G2 beats ÃƒÂ¢Ã¢â‚¬Â Ã¢â‚¬â„¢ G3 frames.
 * Links characters to scene/beat points. Persists frame components (action, dialogue, signals).
 * Wipes existing points first to prevent duplicates on re-run.
 *
 * @param sourceId      - UUID of the source document
 * @param scenes        - Parsed scene frames
 * @param entityRecords - Confirmed entity records for character linking
 * @param logger        - Pipeline logger
 * @returns Array of all created point records
 */
export async function stageExtractPoints(
  sourceId: string,
  scenes: SceneFrame[],
  entityRecords: EntityDbRecord[],
  logger: PipelineLogger,
): Promise<PointDbRecord[]> {
  logger.info('extract_points', 'Building point hierarchy', {
    sceneCount: scenes.length,
    entityCount: entityRecords.length,
  });
  logger.startTimer('extract_points');

  // Wipe existing points for this source to prevent duplicates on re-run
  const existingPts = await db.select({ id: points.id }).from(points).where(eq(points.sourceId, sourceId));
  if (existingPts.length > 0) {
    const ptIds = existingPts.map(p => p.id);
    await db.delete(pointGlyphs).where(inArray(pointGlyphs.pointId, ptIds));
    await db.delete(frameComponents).where(inArray(frameComponents.framePointId, ptIds));
    await db.delete(points).where(eq(points.sourceId, sourceId));
    logger.info('extract_points', `Wiped ${ptIds.length} existing points before rebuild`);
  }

  const pointRecords: PointDbRecord[] = [];
  const entityNameToId = await buildEntityNameMap(entityRecords);

  // Create top-level CP3 coarse point for the project
  const [t3Point] = await db
    .insert(points)
    .values({
      sourceId,
      parentId: null,
      pointClass: 'coarse',
      pointType: 'feature',
      coarseLevel: 3,
      title: 'Project Root',
      ordinal: 0,
      breadcrumb: '/Project Root',
    })
    .onConflictDoUpdate({
      target: [points.sourceId, points.breadcrumb],
      set: {
        pointClass: sql`EXCLUDED.point_class`,
        pointType: sql`EXCLUDED.point_type`,
        coarseLevel: sql`EXCLUDED.coarse_level`,
        title: sql`EXCLUDED.title`,
        ordinal: sql`EXCLUDED.ordinal`,
      },
    })
    .returning();

  pointRecords.push({
    id: t3Point.id,
    pointClass: 'coarse',
    pointType: 'feature',
    title: 'Project Root',
    ordinal: 0,
    parentId: null,
    grainLevel: null,
    prose: null,
  });

  let beatCount = 0;
  const beatEntityCandidates: BeatSelectableEntity[] = entityRecords.map((record) => ({
    id: record.id,
    name: record.name,
    entityType: record.entityType,
  }));

  // Create scene-level grain points (G1)
  for (let i = 0; i < scenes.length; i++) {
    const scene = scenes[i];
    const sceneTitle = (scene.scene_heading || `Scene ${scene.scene_number}`).slice(0, 500);
    const breadcrumb = `/Project Root/${sceneTitle}`;

    // Resolve location entity for this scene (used for locationId FK)
    const sceneLocId = scene.location ? findEntityId(entityNameToId, scene.location) : null;

    const [scenePoint] = await db
      .insert(points)
      .values({
        sourceId,
        parentId: t3Point.id,
        pointClass: 'grain',
        pointType: 'scene',
        grainLevel: 1,
        title: sceneTitle,
        summary: scene.action_description.slice(0, 500),
        prose: scene.raw_text?.slice(0, 2000),
        ordinal: i,
        locationId: sceneLocId ?? null,
        breadcrumb,
      })
      .onConflictDoUpdate({
        target: [points.sourceId, points.breadcrumb],
        set: {
          pointClass: sql`EXCLUDED.point_class`,
          pointType: sql`EXCLUDED.point_type`,
          grainLevel: sql`EXCLUDED.grain_level`,
          title: sql`EXCLUDED.title`,
          summary: sql`EXCLUDED.summary`,
          prose: sql`EXCLUDED.prose`,
          ordinal: sql`EXCLUDED.ordinal`,
          locationId: sql`EXCLUDED.location_id`,
        },
      })
      .returning();

    pointRecords.push({
      id: scenePoint.id,
      pointClass: 'grain',
      pointType: 'scene',
      title: sceneTitle,
      ordinal: i,
      parentId: t3Point.id,
      grainLevel: 1,
      prose: scene.raw_text?.slice(0, 2000) ?? null,
    });

    // Link gated entities present in this scene (characters_present + text scan of canon names)
    const sceneHaystack = [
      ...(scene.characters_present ?? []),
      scene.location ?? '',
      scene.action_description ?? '',
      scene.raw_text ?? '',
      scene.scene_heading ?? '',
    ].join(' ').toLowerCase();

    const linkedEntityIds = new Set<string>();

    const linkEntityToScene = async (
      entId: string,
      displayName: string,
      role?: string,
    ) => {
      if (linkedEntityIds.has(entId)) return;
      linkedEntityIds.add(entId);
      const entityRecord = entityRecords.find((e) => e.id === entId);
      const entityType = (entityRecord?.entityType ?? 'character') as V2EntityType;
      await db.insert(sceneEntityPresence).values({
        pointId: scenePoint.id,
        entityId: entId,
        entityType,
        role: role ?? (entityType === 'character' ? 'supporting' : 'mentioned'),
        characterName: entityType === 'character' ? displayName : undefined,
        origin: 'pipeline',
      }).onConflictDoNothing();
      await db.insert(pointEntityPresence).values({
        pointId: scenePoint.id,
        entityId: entId,
        entityType,
        characterName: entityType === 'character' ? displayName : undefined,
        origin: 'pipeline',
      }).onConflictDoNothing();
    };

    for (const charName of scene.characters_present) {
      const entId = findEntityId(entityNameToId, charName);
      if (entId) await linkEntityToScene(entId, charName);
    }

    if (scene.location) {
      const locId = findEntityId(entityNameToId, scene.location);
      if (locId) await linkEntityToScene(locId, scene.location, 'mentioned');
    }

    // Canon scan: every gated entity name/alias that appears in scene text
    for (const [surface, entId] of Object.entries(entityNameToId)) {
      if (surface.length < 2) continue;
      if (!sceneHaystack.includes(surface.toLowerCase())) continue;
      await linkEntityToScene(entId, surface);
    }

    // Create beat-level grain points (G2) ÃƒÂ¢Ã¢â€šÂ¬Ã¢â‚¬Â extracted from raw_text paragraphs
    const rawText = scene.raw_text ?? '';
    let beatBlocks: string[];

    if (rawText.trim().length >= 200) {
      beatBlocks = splitIntoParagraphBlocks(rawText);
    } else {
      // Fallback: construct from action_description + dialogue lines
      const fallbackParts: string[] = [];
      if (scene.action_description) fallbackParts.push(scene.action_description);
      for (const dl of scene.dialogue_lines) {
        fallbackParts.push(`${dl.character}: ${dl.text}`);
      }
      beatBlocks = fallbackParts.length > 0
        ? splitIntoParagraphBlocks(fallbackParts.join('\n\n'))
        : [];

      // Last resort: dialogue chunks
      if (beatBlocks.length === 0 && scene.dialogue_lines.length > 0) {
        const dialogueChunks = chunkDialogue(scene.dialogue_lines, 5);
        beatBlocks = dialogueChunks.map((chunk) =>
          chunk.map((dl) => `${dl.character}: ${dl.text}`).join('\n'),
        );
      }
    }

    beatCount += beatBlocks.length;
    for (let b = 0; b < beatBlocks.length; b++) {
      const prosText = beatBlocks[b];
      const beatTitle = `Beat ${b + 1}`;
      const beatBreadcrumb = `${breadcrumb}/${beatTitle}`;

      const [beatPoint] = await db
        .insert(points)
        .values({
          sourceId,
          parentId: scenePoint.id,
          pointClass: 'grain',
          pointType: 'beat',
          grainLevel: 2,
          title: beatTitle,
          summary: extractBeatSummary(prosText),
          prose: prosText,
          ordinal: b,
          breadcrumb: beatBreadcrumb,
        })
        .onConflictDoUpdate({
          target: [points.sourceId, points.breadcrumb],
          set: {
            pointClass: sql`EXCLUDED.point_class`,
            pointType: sql`EXCLUDED.point_type`,
            grainLevel: sql`EXCLUDED.grain_level`,
            title: sql`EXCLUDED.title`,
            summary: sql`EXCLUDED.summary`,
            prose: sql`EXCLUDED.prose`,
            ordinal: sql`EXCLUDED.ordinal`,
          },
        })
        .returning();

      pointRecords.push({
        id: beatPoint.id,
        pointClass: 'grain',
        pointType: 'beat',
        title: beatTitle,
        ordinal: b,
        parentId: scenePoint.id,
        grainLevel: 2,
        prose: prosText,
      });

      // Create a corresponding row in the `beats` table with canonical verb,
      // beat type, shorthand line, and import metadata.
      const beatSelection = await createBeatFromPoint(
        beatPoint.id,
        b,
        prosText,
        entityRecords,
        beatEntityCandidates,
        sceneLocId ?? null,
        scene.location || null,
      );

      for (const participant of beatSelection.participants) {
        const entityType = participant.entityType as V2EntityType;
        await db.insert(pointEntityPresence).values({
          pointId: beatPoint.id,
          entityId: participant.entityId,
          entityType,
          role: participant.role,
          characterName: entityType === 'character' ? participant.name : undefined,
          origin: 'pipeline',
        }).onConflictDoNothing();
      }
    }

    // Create frame-level grain points (G3) ÃƒÂ¢Ã¢â€šÂ¬Ã¢â‚¬Â one per scene for visual composition
    const frameTitle = `Frame ${i + 1}`;
    const frameBreadcrumb = `${breadcrumb}/${frameTitle}`;
    const frameSummary = scene.action_description
      ? scene.action_description.slice(0, 150)
      : undefined;

    const [framePoint] = await db
      .insert(points)
      .values({
        sourceId,
        parentId: scenePoint.id,
        pointClass: 'grain',
        pointType: 'frame',
        grainLevel: 3,
        title: frameTitle,
        summary: frameSummary,
        ordinal: 0,
        breadcrumb: frameBreadcrumb,
      })
      .onConflictDoUpdate({
        target: [points.sourceId, points.breadcrumb],
        set: {
          pointClass: sql`EXCLUDED.point_class`,
          pointType: sql`EXCLUDED.point_type`,
          grainLevel: sql`EXCLUDED.grain_level`,
          title: sql`EXCLUDED.title`,
          summary: sql`EXCLUDED.summary`,
          ordinal: sql`EXCLUDED.ordinal`,
        },
      })
      .returning();

    pointRecords.push({
      id: framePoint.id,
      pointClass: 'grain',
      pointType: 'frame',
      title: frameTitle,
      ordinal: 0,
      parentId: scenePoint.id,
      grainLevel: 3,
      prose: null,
    });

    // Persist frame components (dialogue, action, visual)
    let compOrdinal = 0;

    if (scene.action_description) {
      await db.insert(frameComponents).values({
        framePointId: framePoint.id,
        componentType: 'action',
        content: scene.action_description,
        ordinal: compOrdinal++,
      });
    }

    for (const dl of scene.dialogue_lines) {
      const cleanedText = cleanDialogueText(dl.text);
      if (!cleanedText) continue; // skip empty after cleaning
      await db.insert(frameComponents).values({
        framePointId: framePoint.id,
        componentType: 'dialogue',
        content: cleanedText,
        speaker: dl.character,
        ordinal: compOrdinal++,
      });
    }

    const signalsContext = [
      scene.int_ext,
      scene.location,
      scene.time_of_day,
      ...scene.mood_keywords,
    ]
      .filter(Boolean)
      .join(' | ');

    if (signalsContext) {
      await db.insert(frameComponents).values({
        framePointId: framePoint.id,
        componentType: 'signals',
        content: signalsContext,
        ordinal: compOrdinal++,
      });
    }
  }

  // ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ CP2 / CP1 coarse containers ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬
  // Resolve project type from source ÃƒÂ¢Ã¢â‚¬Â Ã¢â‚¬â„¢ project join
  const projectTypeRow = await db
    .select({ projectType: projects.projectType })
    .from(sources)
    .innerJoin(projects, eq(sources.projectId, projects.id))
    .where(eq(sources.id, sourceId))
    .limit(1);

  const projectType = projectTypeRow[0]?.projectType ?? 'series';
  const actBoundaries = computeActBoundaries(scenes.length, projectType, scenes);
  logger.info('extract_points', 'CP2 boundaries resolved', {
    projectType,
    boundaryCount: actBoundaries.length,
    labels: actBoundaries.map((b) => b.label),
    source: actBoundaries.some((b) => /chapter|act|part|episode/i.test(b.label))
      ? 'structural-or-heuristic'
      : 'heuristic',
  });

  // Track CP1 containers for GP1 reparenting after the loop
  const cp1Containers: { id: string; startOrdinal: number; endOrdinal: number }[] = [];

  for (let a = 0; a < actBoundaries.length; a++) {
    const { label, startOrdinal, endOrdinal } = actBoundaries[a];
    const cp2Breadcrumb = `/Project Root/${label}`;

    const [cp2Point] = await db
      .insert(points)
      .values({
        sourceId,
        parentId: t3Point.id,
        pointClass: 'coarse',
        pointType: projectType,
        coarseLevel: 2,
        title: label,
        ordinal: a,
        startOrdinal,
        endOrdinal,
        breadcrumb: cp2Breadcrumb,
      })
      .onConflictDoUpdate({
        target: [points.sourceId, points.breadcrumb],
        set: {
          pointClass: sql`EXCLUDED.point_class`,
          pointType: sql`EXCLUDED.point_type`,
          coarseLevel: sql`EXCLUDED.coarse_level`,
          title: sql`EXCLUDED.title`,
          ordinal: sql`EXCLUDED.ordinal`,
          startOrdinal: sql`EXCLUDED.start_ordinal`,
          endOrdinal: sql`EXCLUDED.end_ordinal`,
        },
      })
      .returning();

    pointRecords.push({
      id: cp2Point.id,
      pointClass: 'coarse',
      pointType: projectType,
      title: label,
      ordinal: a,
      parentId: t3Point.id,
      grainLevel: null,
      prose: null,
    });

    // One CP1 per CP2 (single sequence/episode per act for now)
    const cp1Label = (projectType === 'series')
      ? `Episode ${a + 1}`
      : (projectType === 'novel' || projectType === 'book')
        ? `Chapter ${a + 1}`
        : `Sequence ${a + 1}`;
    const cp1Breadcrumb = `${cp2Breadcrumb}/${cp1Label}`;

    const [cp1Point] = await db
      .insert(points)
      .values({
        sourceId,
        parentId: cp2Point.id,
        pointClass: 'coarse',
        pointType: projectType,
        coarseLevel: 1,
        title: cp1Label,
        ordinal: 0,
        startOrdinal,
        endOrdinal,
        breadcrumb: cp1Breadcrumb,
      })
      .onConflictDoUpdate({
        target: [points.sourceId, points.breadcrumb],
        set: {
          pointClass: sql`EXCLUDED.point_class`,
          pointType: sql`EXCLUDED.point_type`,
          coarseLevel: sql`EXCLUDED.coarse_level`,
          title: sql`EXCLUDED.title`,
          ordinal: sql`EXCLUDED.ordinal`,
          startOrdinal: sql`EXCLUDED.start_ordinal`,
          endOrdinal: sql`EXCLUDED.end_ordinal`,
        },
      })
      .returning();

    pointRecords.push({
      id: cp1Point.id,
      pointClass: 'coarse',
      pointType: projectType,
      title: cp1Label,
      ordinal: 0,
      parentId: cp2Point.id,
      grainLevel: null,
      prose: null,
    });

    cp1Containers.push({ id: cp1Point.id, startOrdinal, endOrdinal });
  }

  // ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ GP1 scene reparenting ÃƒÂ¢Ã¢â‚¬Â Ã¢â‚¬â„¢ CP1 ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬
  // Update each scene (GP1) point's parentId from the CP3 root to the CP1
  // container whose ordinal range covers that scene's ordinal.
  if (cp1Containers.length > 0) {
    const cp1SceneMap = new Map<string, string[]>();
    for (const container of cp1Containers) {
      cp1SceneMap.set(container.id, []);
    }

    for (const rec of pointRecords) {
      if (rec.pointClass === 'grain' && rec.grainLevel === 1 && rec.ordinal !== null) {
        const cp1 = cp1Containers.find(
          (c) => rec.ordinal! >= c.startOrdinal && rec.ordinal! <= c.endOrdinal,
        );
        if (cp1) {
          cp1SceneMap.get(cp1.id)!.push(rec.id);
          rec.parentId = cp1.id; // keep in-memory record consistent
        }
      }
    }

    for (const [cp1Id, sceneIds] of cp1SceneMap.entries()) {
      if (sceneIds.length > 0) {
        await db
          .update(points)
          .set({ parentId: cp1Id })
          .where(inArray(points.id, sceneIds));
      }
    }

    logger.info('extract_points', 'Reparented GP1 scenes to CP1 containers', {
      cp1Count: cp1Containers.length,
      totalReparented: [...cp1SceneMap.values()].reduce((sum, ids) => sum + ids.length, 0),
    });
  }

  // ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ Entity propagation: ensure every point has entity presence ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬
  // Strategy: bottom-up bubble. Children share entities with parents.
  // GP3 frames inherit from parent GP1 scene (same entities as their sibling beats).
  // CP1/CP2/CP3 aggregate all entities from their descendant scenes.

  // 1. GP3 frames inherit scene-level entities from their GP1 parent
  const gp3Points = pointRecords.filter(p => p.grainLevel === 3);
  for (const gp3 of gp3Points) {
    if (!gp3.parentId) continue;
    // Load parent scene's entity presence
    const parentPresence = await db
      .select({
        entityId: pointEntityPresence.entityId,
        entityType: pointEntityPresence.entityType,
      })
      .from(pointEntityPresence)
      .where(eq(pointEntityPresence.pointId, gp3.parentId));

    for (const pp of parentPresence) {
      await db.insert(pointEntityPresence).values({
        pointId: gp3.id,
        entityId: pp.entityId,
        entityType: pp.entityType as V2EntityType,
        origin: 'pipeline',
      }).onConflictDoNothing();
    }
  }

  // 2. Coarse points (CP1 ÃƒÂ¢Ã¢â‚¬Â Ã¢â‚¬â„¢ CP2 ÃƒÂ¢Ã¢â‚¬Â Ã¢â‚¬â„¢ CP3) aggregate entities from child grain points
  // Build parent ÃƒÂ¢Ã¢â‚¬Â Ã¢â‚¬â„¢ children map
  const parentToChildren = new Map<string, string[]>();
  for (const rec of pointRecords) {
    if (rec.parentId) {
      const siblings = parentToChildren.get(rec.parentId) ?? [];
      siblings.push(rec.id);
      parentToChildren.set(rec.parentId, siblings);
    }
  }

  // Collect all descendant IDs for a given point
  function collectDescendants(pointId: string): string[] {
    const children = parentToChildren.get(pointId) ?? [];
    const all: string[] = [...children];
    for (const child of children) {
      all.push(...collectDescendants(child));
    }
    return all;
  }

  // Process coarse points: CP1 (level 1), CP2 (level 2), CP3 (level 3)
  const coarsePoints = pointRecords
    .filter(p => p.pointClass === 'coarse')
    .sort((a, b) => (a.grainLevel ?? a.ordinal ?? 0) - (b.grainLevel ?? b.ordinal ?? 0));

  for (const cp of coarsePoints) {
    const descendantIds = collectDescendants(cp.id);
    if (descendantIds.length === 0) continue;

    // Get unique entities from all descendants
    const descPresence = await db
      .select({
        entityId: pointEntityPresence.entityId,
        entityType: pointEntityPresence.entityType,
      })
      .from(pointEntityPresence)
      .where(inArray(pointEntityPresence.pointId, descendantIds));

    const seen = new Set<string>();
    for (const dp of descPresence) {
      const key = dp.entityId;
      if (seen.has(key)) continue;
      seen.add(key);
      await db.insert(pointEntityPresence).values({
        pointId: cp.id,
        entityId: dp.entityId,
        entityType: dp.entityType as V2EntityType,
        origin: 'pipeline',
      }).onConflictDoNothing();
    }
  }

  logger.info('extract_points', 'Entity presence propagated to all point levels', {
    gp3Count: gp3Points.length,
    coarseCount: coarsePoints.length,
  });

  const durationMs = logger.endTimer('extract_points');
  logger.info('extract_points', 'Point hierarchy persisted', {
    totalPoints: pointRecords.length,
    scenePoints: scenes.length,
    beatCount,
    frameCount: scenes.length,
    actCount: actBoundaries.length,
    durationMs,
  });

  return pointRecords;
}

/** Chunk dialogue lines into groups of N for beat creation. */
function chunkDialogue<T>(lines: T[], chunkSize: number): T[][] {
  if (lines.length === 0) return [];
  const chunks: T[][] = [];
  for (let i = 0; i < lines.length; i += chunkSize) {
    chunks.push(lines.slice(i, i + chunkSize));
  }
  return chunks;
}

/** Split raw text into paragraph blocks of ~300-500 chars at natural boundaries. */
function splitIntoParagraphBlocks(text: string, targetSize = 400): string[] {
  if (!text.trim()) return [];

  const rawBlocks = text.split(/\n\n+/).map((b) => b.trim()).filter(Boolean);
  const blocks: string[] = [];

  for (const block of rawBlocks) {
    if (block.length <= targetSize * 1.5) {
      blocks.push(block);
    } else {
      // Split at sentence boundaries when a paragraph is too large
      const sentences = block.split(/(?<=[.!?])\s+/);
      let current = '';
      for (const sentence of sentences) {
        if (current.length + sentence.length > targetSize && current.length > 0) {
          blocks.push(current.trim());
          current = sentence;
        } else {
          current += (current ? ' ' : '') + sentence;
        }
      }
      if (current.trim()) blocks.push(current.trim());
    }
  }

  return blocks.filter(Boolean);
}

/** Extract a 1-2 sentence summary from prose text (max ~200 chars). */
function extractBeatSummary(prose: string, maxChars = 200): string {
  const sentences = prose.match(/[^.!?]+[.!?]+/g) ?? [];
  let summary = '';
  for (const s of sentences.slice(0, 2)) {
    summary += s.trim() + ' ';
    if (summary.length >= maxChars) break;
  }
  return summary.trim() || prose.slice(0, maxChars);
}

// ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ Beat record creation helper ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬

/** Dialogue pattern: lines like "Character: dialogue text" or quoted speech */
const DIALOGUE_PATTERN = /^[A-Z][a-z]+(?:\s[A-Z][a-z]+)*\s*:/m;
const QUOTED_SPEECH_PATTERN = /[""\u201C][^""\u201D]{5,}[""\u201D]/;

/** Location/setting indicators */
const SETTING_KEYWORDS = /\b(?:room|chamber|hall|forest|tavern|castle|village|city|street|road|path|mountain|cave|river|lake|sea|ocean|sky|garden|palace|tower|bridge|gate|door|field|desert|island|shore|cliff|valley|courtyard|temple|church|inn|house|market|port|dock|harbor|alley|throne|dungeon|cellar|attic|camp|tent|ship|deck|cabin|plaza|square)\b/i;

/** Relationship indicators */
const RELATION_KEYWORDS = /\b(?:trust|love|hate|fear|betray|ally|friend|enemy|partner|rival|master|servant|mentor|student|father|mother|brother|sister|son|daughter|husband|wife|companion|comrade|lord|lady|king|queen|prince|princess)\b/i;

/** State/internal indicators */
const STATE_KEYWORDS = /\b(?:felt|feeling|realized|understood|decided|remembered|forgot|transformed|became|thought|knew|believed|doubted|worried|hoped|wished|dreamed|resolved|wondered|ached|suffered|longed|yearned|mourned|grieved)\b/i;

/**
 * Infer beat type from prose content using heuristic patterns.
 * Priority: dialogue > setting > relation > state > action (default).
 */
function inferBeatType(prose: string): BeatType {
  // Dialogue: contains quoted speech or "Character: text" patterns
  if (DIALOGUE_PATTERN.test(prose) || QUOTED_SPEECH_PATTERN.test(prose)) {
    return 'dialogue';
  }

  // Setting: prose is dominated by location/environment description
  const settingMatches = prose.match(new RegExp(SETTING_KEYWORDS.source, 'gi'));
  const wordCount = prose.split(/\s+/).length;
  if (settingMatches && settingMatches.length >= 2 && settingMatches.length / wordCount > 0.03) {
    return 'setting';
  }

  // Relation: mentions relationship dynamics
  if (RELATION_KEYWORDS.test(prose)) {
    return 'relation';
  }

  // State: internal experience, emotion, cognition
  if (STATE_KEYWORDS.test(prose)) {
    return 'state';
  }

  // Default: action
  return 'action';
}

/**
 * Extract the primary subject (item) from beat prose.
 * Returns the first capitalized proper noun or character-like name found.
 */
function extractItemText(prose: string): string {
  // Try "Character: dialogue" format first
  const dialogueMatch = prose.match(/^([A-Z][a-z]+(?:\s[A-Z][a-z]+)*)\s*:/m);
  if (dialogueMatch) return dialogueMatch[1];

  // Try first proper noun (capitalized word not at sentence start)
  // Look for names: sequences of capitalized words
  const namePattern = /(?:^|\.\s+|!\s+|\?\s+)([A-Z][a-z]+(?:\s[A-Z][a-z]+)*)\b/;
  const nameMatch = prose.match(namePattern);
  if (nameMatch) return nameMatch[1];

  // Fallback: first capitalized word that isn't a common sentence starter
  const COMMON_STARTERS = new Set(['The', 'A', 'An', 'It', 'He', 'She', 'They', 'We', 'This', 'That', 'There', 'Here', 'But', 'And', 'Or', 'So', 'Yet', 'For', 'As', 'In', 'On', 'At', 'To', 'By', 'Of', 'With', 'From', 'Into', 'When', 'Where', 'While', 'If', 'After', 'Before', 'Once', 'No', 'Not', 'All', 'Every', 'Each', 'Some', 'His', 'Her', 'Its', 'Their', 'Our', 'My', 'Your']);
  const words = prose.split(/\s+/);
  for (const word of words) {
    const cleaned = word.replace(/[^A-Za-z]/g, '');
    if (cleaned.length >= 2 && /^[A-Z]/.test(cleaned) && !COMMON_STARTERS.has(cleaned)) {
      return cleaned;
    }
  }

  // Last resort: first few words
  return prose.split(/\s+/).slice(0, 3).join(' ');
}

/**
 * Extract an object/target text from beat prose if present.
 * Looks for a second entity or object of an action.
 */
function extractObjectText(prose: string, itemText: string): string | null {
  // Look for "ITEM verb OBJECT" patterns ÃƒÂ¢Ã¢â€šÂ¬Ã¢â‚¬Â find capitalized names after the item
  const afterItem = prose.split(itemText).slice(1).join(itemText);
  if (!afterItem) return null;

  const COMMON_STARTERS = new Set(['The', 'A', 'An', 'It', 'He', 'She', 'They', 'We', 'This', 'That', 'There', 'Here', 'But', 'And', 'Or', 'So', 'Yet']);
  const nameMatch = afterItem.match(/\b([A-Z][a-z]+(?:\s[A-Z][a-z]+)*)\b/);
  if (nameMatch && !COMMON_STARTERS.has(nameMatch[1])) {
    return nameMatch[1];
  }

  return null;
}

/**
 * Try to find a verb in the prose and map it to a canonical verb.
 * Extracts words, checks each against the verb dictionary.
 */
function findVerbInProse(prose: string): { verbCanonical: string; verbOriginal: string; beatType: BeatType } | null {
  // Extract candidate verbs: lowercase words from the prose
  const words = prose
    .replace(/[""\u201C\u201D]/g, ' ')
    .split(/\s+/)
    .map(w => w.replace(/[^a-zA-Z'-]/g, '').toLowerCase())
    .filter(w => w.length >= 2);

  for (const word of words) {
    const result = lookupVerbWithType(word);
    if (result) {
      return {
        verbCanonical: result.verb,
        verbOriginal: word,
        beatType: result.type,
      };
    }
  }
  return null;
}

/**
 * Create a beat record in the `beats` table for an imported GP2 point.
 *
 * Called after each GP2 beat point is inserted during bootstrap.
 * Sets beatOrigin='import', isConfirmed=true, confidence=0.8, confidenceTier='high'.
 *
 * @param pointId       - UUID of the GP2 point record
 * @param ordinal       - Beat ordinal within the scene
 * @param prose         - The beat's prose text
 * @param entityNameToId - Map of entity names ÃƒÂ¢Ã¢â‚¬Â Ã¢â‚¬â„¢ IDs for entity resolution
 */
async function createBeatFromPoint(
  pointId: string,
  ordinal: number,
  prose: string,
  entityRecords: EntityDbRecord[],
  beatEntityCandidates: BeatSelectableEntity[],
  sceneLocationId: string | null,
  sceneLocationName: string | null,
): Promise<BeatEntitySelection> {
  // 1. Try verb-dictionary lookup first ÃƒÂ¢Ã¢â€šÂ¬Ã¢â‚¬Â it gives us both verb and beat type
  const verbResult = findVerbInProse(prose);

  // 2. Infer beat type from content heuristics (verb type takes priority if found)
  const beatType: BeatType = verbResult?.beatType ?? inferBeatType(prose);

  const beatSelection = selectBeatEntitiesFromMentions({
    prose,
    mentions: matchBeatEntityMentions(prose, beatEntityCandidates),
    beatType,
    sceneLocationId,
    sceneLocationName,
  });

  // 3. Extract item (subject) text
  const itemText = beatSelection.item?.name ?? extractItemText(prose);
  const itemEntityId = beatSelection.item?.entityId ?? null;

  // 5. Extract object text and resolve entity ID
  const objectText = beatSelection.object?.name ?? extractObjectText(prose, itemText);
  const objectEntityId = beatSelection.object?.entityId ?? null;

  // 6. Detect attempted/failed actions
  const isAttempted = /\b(?:tried to|failed to|attempted to|couldn't|could not|unable to)\b/i.test(prose);

  const entityById = new Map(entityRecords.map((record) => [record.id, record]));
  const itemEntity = itemEntityId ? entityById.get(itemEntityId) : null;
  const objectEntity = objectEntityId ? entityById.get(objectEntityId) : null;
  const itemRef = itemEntity
    ? formatEntityRef(itemEntity.entityType, itemEntity.id, itemEntity.name)
    : itemText;
  const objectRef = objectText
    ? objectEntity
      ? formatEntityRef(objectEntity.entityType, objectEntity.id, objectEntity.name)
      : objectText
    : undefined;
  const shorthandLine = verbResult?.verbCanonical
    ? formatBeatLine(beatType, itemRef, verbResult.verbCanonical, objectRef, isAttempted)
    : null;

  // 7. Insert the beat record (upsert on pointId + ordinal)
  await db
    .insert(beats)
    .values({
      pointId,
      ordinal,
      beatType,
      itemEntityId,
      itemText,
      verbCanonical: verbResult?.verbCanonical ?? null,
      verbOriginal: verbResult?.verbOriginal ?? null,
      objectEntityId,
      objectText,
      proseSpan: prose,
      confidence: 0.8,
      confidenceTier: 'high',
      shorthandLine,
      isConfirmed: true,
      beatOrigin: 'import',
      isAttempted,
    })
    .onConflictDoNothing();

  return beatSelection;
}

// ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ Stage 4: World Context ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬

/**
 * Stage 4: World Context ÃƒÂ¢Ã¢â€šÂ¬Ã¢â‚¬Â LLM-powered entity enrichment + world-building.
 *
 * 1. Extracts entity profiles from raw text (pure TS, no LLM)
 * 2. Builds world context via Grok (era, biome, mood, architecture, etc.)
 * 3. Synthesizes per-entity structured fields via Grok (appearance, clothing, etc.)
 * 4. Persists world context, entity fields, faction links, and glyph mappings to DB
 *
 * @param sourceId       - UUID of the source document
 * @param scenes         - Parsed scene frames
 * @param rawText        - Original source text
 * @param entityRecords  - Confirmed entity records (filters enrichment to these only)
 * @param logger         - Pipeline logger
 * @param onSubProgress  - Optional callback for mid-stage progress updates (0.0ÃƒÂ¢Ã¢â€šÂ¬Ã¢â‚¬Å“1.0)
 */
async function stageWorldContext(
  sourceId: string,
  scenes: SceneFrame[],
  rawText: string,
  entityRecords: EntityDbRecord[],
  logger: PipelineLogger,
  onSubProgress?: (fraction: number) => Promise<void>,
): Promise<void> {
  const { getLiteApiKey } = await import('../api/lite-llm.js');
  const apiKey = getLiteApiKey();
  if (!apiKey) {
    logger.warn('world_context', 'DEEPSEEK_API not set — skipping LLM enrichment');
    return;
  }

  logger.info('world_context', 'Starting entity enrichment via DeepSeek V4 Flash', {
    entityCount: entityRecords.length,
    sceneCount: scenes.length,
  });
  logger.startTimer('world_context');
  const sourceText = rawText ?? '';

  const enricher = new EntityEnricher(apiKey);

  // Step 1: Extract entity profiles (pure TS, no LLM call)
  const allProfiles = enricher.extractEntities(sourceText, scenes);

  // Filter to only confirmed entities ÃƒÂ¢Ã¢â€šÂ¬Ã¢â‚¬Â skip enriching noise/removed entities.
  // Case-insensitive + partial word match to handle name format differences
  // between the text extractor (ALL-CAPS or partial) and DB entity names (proper-case full).
  const confirmedNamesLower = new Map<string, string>(); // lowercase ÃƒÂ¢Ã¢â‚¬Â Ã¢â‚¬â„¢ DB name
  for (const e of entityRecords) {
    confirmedNamesLower.set(e.name.toLowerCase(), e.name);
    for (const word of e.name.split(/\s+/)) {
      if (word.length >= 2 && !confirmedNamesLower.has(word.toLowerCase())) {
        confirmedNamesLower.set(word.toLowerCase(), e.name);
      }
    }
  }
  // Build a quick lookup: DB name ÃƒÂ¢Ã¢â‚¬Â Ã¢â‚¬â„¢ DB entity record
  const entityRecordByName = new Map<string, EntityDbRecord>();
  for (const e of entityRecords) entityRecordByName.set(e.name, e);

  const entityProfiles: Record<string, typeof allProfiles[string]> = {};
  for (const [name, profile] of Object.entries(allProfiles)) {
    // Exact match first, then case-insensitive, then word match
    if (confirmedNamesLower.has(name.toLowerCase())) {
      const canonicalName = confirmedNamesLower.get(name.toLowerCase())!;
      // Override entityType from DB ÃƒÂ¢Ã¢â€šÂ¬Ã¢â‚¬Â text extractor guesses may be wrong
      const dbRec = entityRecordByName.get(canonicalName);
      if (dbRec) {
        profile.entityType = dbRec.entityType as EntityProfile['entityType'];
      }
      entityProfiles[canonicalName] = profile;
    }
  }
  // Ensure ALL confirmed entities have a profile entry (even if text extractor missed them).
  // Must include entityType so synthesizeFields() routes to the correct branch.
  for (const e of entityRecords) {
    if (!entityProfiles[e.name]) {
      entityProfiles[e.name] = {
        name: e.name,
        entityType: e.entityType as EntityProfile['entityType'],
        mentions: [],
        relations: {},
        sceneIds: [],
        actorHint: '',
        ageVariants: [],
        lowConfidence: true,
      } as EntityProfile;
    }
  }
  logger.debug('world_context', 'Entity profiles extracted', {
    totalProfiles: Object.keys(allProfiles).length,
    confirmedProfiles: Object.keys(entityProfiles).length,
  });

  // Step 2: Build world context ÃƒÂ¢Ã¢â€šÂ¬Ã¢â‚¬Â single LLM call
  logger.info('world_context', 'Calling Grok: buildWorldContext');
  const t0 = Date.now();
  const wc = await enricher.buildWorldContext(sourceText);
  logger.debug('world_context', 'Grok buildWorldContext returned', {
    responseTimeMs: Date.now() - t0,
    fields: Object.keys(wc as unknown as Record<string, unknown>).filter((k) => (wc as unknown as Record<string, unknown>)[k]),
  });

  // Sub-progress: world context built (~30% of this stage)
  if (onSubProgress) await onSubProgress(0.3);

  // Step 3: Synthesize per-entity structured fields ÃƒÂ¢Ã¢â€šÂ¬Ã¢â‚¬Â N LLM calls
  logger.info('world_context', 'Calling Grok: synthesizeFields', {
    entityCount: Object.keys(entityProfiles).length,
  });
  const t1 = Date.now();
  const structuredFields = await enricher.synthesizeFields(entityProfiles, wc, sourceText, scenes);
  logger.debug('world_context', 'Grok synthesizeFields returned', {
    responseTimeMs: Date.now() - t1,
    synthesizedCount: Object.keys(structuredFields).length,
  });

  // Sub-progress: fields synthesized (~70% of this stage)
  if (onSubProgress) await onSubProgress(0.7);

  // Aggregate time_of_day counts from scenes
  const timeCounts: Record<string, number> = {};
  for (const scene of scenes) {
    const tod = scene.time_of_day || 'unspecified';
    timeCounts[tod] = (timeCounts[tod] || 0) + 1;
  }

  const worldEntityId = await getOrCreateWorldEntity(sourceId);

  const worldContextValues = {
    sourceId,
    era: wc.era || null,
    culture: wc.culture || null,
    clothingNorms: wc.clothing_norms || null,
    architectureStyle: wc.architecture_style || null,
    colorPalette: wc.color_palette || null,
    lightingStyle: wc.lighting_style || null,
    mood: wc.mood || null,
    technologyLevel: wc.technology_level || null,
    technologyItems: wc.technology_items || null,
    infrastructure: wc.infrastructure || null,
    biome: wc.biome || null,
    climate: wc.climate || null,
    floraDesc: wc.flora_desc || null,
    naturalMood: wc.natural_mood || null,
    timeDistribution: timeCounts,
    rawJson: wc as unknown as Record<string, unknown>,
  };

  const [existingWorldContext] = await db
    .select({ id: worldContext.id })
    .from(worldContext)
    .where(eq(worldContext.sourceId, sourceId))
    .limit(1);

  if (existingWorldContext) {
    await db
      .update(worldContext)
      .set(worldContextValues)
      .where(eq(worldContext.sourceId, sourceId));
  } else {
    await db.insert(worldContext).values(worldContextValues);
  }

  if (worldEntityId) {
    for (const entry of buildWorldSubEntries({
      ...wc,
      time_distribution: timeCounts,
      timeDistribution: timeCounts,
    } as Record<string, unknown>)) {
      await upsertEntitySubEntry(
        worldEntityId,
        entry.fieldName,
        entry.value,
        'enrichment',
        entry.category,
        'world',
      );
    }
  }

  logger.info('world_context', 'World context persisted to DB', {
    era: wc.era,
    mood: wc.mood,
    timeDistribution: timeCounts,
  });

  // Update entity fields with structured fields from synthesis
  const entityNameToId = await buildEntityNameMap(entityRecords);
  const entityIds = entityRecords.map((entity) => entity.id);

  let fieldCount = 0;
  let glyphCount = 0;

  for (const [name, fields] of Object.entries(structuredFields)) {
    const entityId = entityNameToId[name];
    if (!entityId) continue;
    const rec = entityRecords.find((entity) => entity.id === entityId);

    // Load existing fields so enrichment doesn't duplicate seed data (age, gender, summary)
    const existingRows = await db.select({ fieldName: entityFields.fieldName })
      .from(entityFields)
      .where(eq(entityFields.entityId, entityId));
    const existingKeys = new Set(existingRows.map(r => r.fieldName));

    // TODO: Remove v1 entityFields writes in favor of v2 entity_sub_entries only.
    // This enrichment dual-write should be consolidated once all readers migrate to v2.
    for (const [fieldName, fieldValue] of Object.entries(fields)) {
      if (!fieldValue) continue;
      await upsertEntitySubEntry(entityId, fieldName, fieldValue, 'enrichment', undefined, rec?.entityType === 'world' ? 'world' : 'entity');
      if (existingKeys.has(fieldName)) continue; // preserve seed data
      await db.insert(entityFields).values({
        entityId,
        fieldName,
        fieldValue: String(fieldValue),
      });
      fieldCount++;
    }
  }

  // Persist voice_description from enrichment to entities.voiceDescription (characters only)
  for (const [name, fields] of Object.entries(structuredFields)) {
    const vd = fields.voice_description;
    if (!vd) continue;
    const entityId = entityNameToId[name];
    if (!entityId) continue;
    const rec = entityRecords.find(e => e.id === entityId);
    if (rec?.entityType !== 'character') continue;
    await db.update(entities).set({ voiceDescription: String(vd) }).where(eq(entities.id, entityId));
  }

  // Link characters to factions via faction_affiliation field
  const factionNameToId: Record<string, string> = {};
  for (const e of entityRecords) {
    if (e.entityType === 'world_detail') {
      factionNameToId[e.name.toUpperCase()] = e.id;
      if (e.name.toUpperCase().startsWith('THE ')) {
        factionNameToId[e.name.toUpperCase().slice(4)] = e.id;
      }
    }
  }

  const existingFactionLinks = entityIds.length > 0
    ? await db
        .select({
          entityId: entityFactions.entityId,
          factionId: entityFactions.factionId,
        })
        .from(entityFactions)
        .where(inArray(entityFactions.entityId, entityIds))
    : [];
  const factionLinkKeys = new Set(existingFactionLinks.map((row) => `${row.entityId}:${row.factionId}`));

  let factionLinkCount = 0;
  for (const [name, fields] of Object.entries(structuredFields)) {
    const affiliation = (fields.faction_affiliation ?? '').trim();
    if (!affiliation || affiliation.toLowerCase() === 'none') continue;

    const affilUpper = affiliation.toUpperCase();
    let matchedFactionId = factionNameToId[affilUpper];

    if (!matchedFactionId) {
      for (const [fname, fid] of Object.entries(factionNameToId)) {
        if (fname.includes(affilUpper) || affilUpper.includes(fname)) {
          matchedFactionId = fid;
          break;
        }
      }
    }

    const entityId = entityNameToId[name];
    if (matchedFactionId && entityId) {
      const key = `${entityId}:${matchedFactionId}`;
      if (factionLinkKeys.has(key)) continue;
      await db.insert(entityFactions).values({
        entityId,
        factionId: matchedFactionId,
        role: '',
      });
      factionLinkKeys.add(key);
      factionLinkCount++;
    }
  }

  logger.debug('world_context', 'Faction links created', { factionLinkCount });

  // Map enriched fields to glyphs
  // SPEC NOTE: Glyphs are acceptable for image prompt generation only. Not for beat representation.
  const glyphMap = enricher.mapGlyphsWithSourceFields(structuredFields);
  const existingGlyphRows = entityIds.length > 0
    ? await db
        .select({
          entityId: entityGlyphs.entityId,
          glyphId: entityGlyphs.glyphId,
          glyphDomain: entityGlyphs.glyphDomain,
          sourceField: entityGlyphs.sourceField,
        })
        .from(entityGlyphs)
        .where(inArray(entityGlyphs.entityId, entityIds))
    : [];
  const glyphKeys = new Set(
    existingGlyphRows.map((row) => `${row.entityId}:${row.glyphId ?? ''}:${row.glyphDomain ?? ''}:${row.sourceField ?? ''}`),
  );
  for (const [name, glyphTuples] of Object.entries(glyphMap)) {
    const entityId = entityNameToId[name];
    if (!entityId) continue;
    for (const [glyphId, sourceField] of glyphTuples) {
      const glyphKey = `${entityId}:${glyphId ?? ''}:enriched:${sourceField ?? ''}`;
      if (glyphKeys.has(glyphKey)) continue;
      await db.insert(entityGlyphs).values({
        entityId,
        glyphId,
        glyphDomain: 'enriched',
        sourceField,
      });
      glyphKeys.add(glyphKey);
      glyphCount++;
    }
  }

  const durationMs = logger.endTimer('world_context');
  logger.info('world_context', 'World context stage complete', {
    enrichedEntityCount: Object.keys(structuredFields).length,
    fieldCount,
    glyphCount,
    durationMs,
  });
}

// ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ Stage 5: Threading ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬

/**
 * Stage 5: Threading ÃƒÂ¢Ã¢â€šÂ¬Ã¢â‚¬Â builds narrative threads (character arcs, plot lines).
 *
 * Creates thread rows and links them to points via thread_points junction table.
 * Each thread tracks intensity across the story's point timeline.
 *
 * @param sourceId      - UUID of the source document
 * @param scenes        - Parsed scene frames
 * @param entityRecords - Confirmed entity records
 * @param pointRecords  - Point records from stageExtractPoints
 * @param logger        - Pipeline logger
 */
interface ThreadingBeatRecord {
  beatPointId: string;
  scenePointId: string;
  ordinal: number;
  prose: string;
  shorthandLine: string | null;
  beatType: string | null;
  itemEntityId: string | null;
  objectEntityId: string | null;
  itemText: string | null;
  objectText: string | null;
  verbCanonical: string | null;
}

const CHARACTER_THREAD_COLORS = [
  '#E63946', '#457B9D', '#2A9D8F', '#E9C46A',
  '#F4A261', '#264653', '#A8DADC', '#6D6875',
];

const STORY_THREAD_COLORS = [
  '#EF476F', '#118AB2', '#06D6A0', '#FFD166',
  '#8338EC', '#FB5607', '#3A86FF', '#5C677D',
];

function escapeRegExp(value: string): string {
  return value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

function hasWholeWord(text: string, value: string): boolean {
  if (!text || !value) return false;
  const trimmed = value.trim();
  if (!trimmed) return false;
  return new RegExp(`\\b${escapeRegExp(trimmed)}\\b`, 'i').test(text);
}

function fallbackBeatLine(beat: ThreadingBeatRecord): string {
  if (beat.shorthandLine?.trim()) return beat.shorthandLine.trim();

  const canonical = [
    beat.itemText?.trim(),
    beat.verbCanonical?.trim(),
    beat.objectText?.trim(),
  ].filter(Boolean).join(' ');

  if (canonical) return canonical;
  return beat.prose.trim().slice(0, 160);
}

function getColor(colors: string[], index: number): string {
  return colors[index % colors.length];
}

function getBeatMatchScore(
  beat: ThreadingBeatRecord,
  relatedNames: string[],
  relatedEntityIds: Set<string>,
  beatPresenceIds: Set<string>,
): number {
  const text = `${fallbackBeatLine(beat)} ${beat.prose}`.toLowerCase();
  let score = 0;

  if (beat.itemEntityId && relatedEntityIds.has(beat.itemEntityId)) score += 0.45;
  if (beat.objectEntityId && relatedEntityIds.has(beat.objectEntityId)) score += 0.45;

  let matchedPresenceCount = 0;
  for (const entityId of beatPresenceIds) {
    if (relatedEntityIds.has(entityId)) matchedPresenceCount += 1;
  }
  score += Math.min(0.3, matchedPresenceCount * 0.15);

  let matchedNameCount = 0;
  for (const name of relatedNames) {
    if (hasWholeWord(text, name.toLowerCase())) matchedNameCount += 1;
  }
  score += Math.min(0.35, matchedNameCount * 0.18);

  return Math.min(1, score);
}

function getCharacterSceneIntensity(
  sceneOrdinal: number,
  totalSceneCount: number,
  sceneBeats: ThreadingBeatRecord[],
  entityId: string,
  entityName: string,
  beatPresenceIdsByBeatId: Map<string, Set<string>>,
): number {
  const relatedNames = [entityName];
  const relatedEntityIds = new Set([entityId]);

  let strongestBeat = 0;
  for (const beat of sceneBeats) {
    const beatPresenceIds = beatPresenceIdsByBeatId.get(beat.beatPointId) ?? new Set<string>();
    strongestBeat = Math.max(
      strongestBeat,
      getBeatMatchScore(beat, relatedNames, relatedEntityIds, beatPresenceIds),
    );
  }

  const positionBias = totalSceneCount <= 1
    ? 0.1
    : sceneOrdinal === 0 || sceneOrdinal === totalSceneCount - 1
      ? 0.12
      : 0;

  return Math.min(1, Math.max(0.25, 0.42 + strongestBeat * 0.45 + positionBias));
}

async function stageThreadingLegacy(
  sourceId: string,
  scenes: SceneFrame[] | null,
  entityRecords: EntityDbRecord[],
  pointRecords: PointDbRecord[],
  logger: PipelineLogger,
): Promise<void> {
  logger.info('threading', 'Building narrative threads', {
    entityCount: entityRecords.length,
    pointCount: pointRecords.length,
    mode: scenes ? 'scene-parser' : 'db-presence',
  });
  logger.startTimer('threading');

  const scenePoints = pointRecords.filter((p) => p.pointType === 'scene');
  const beatPoints = pointRecords.filter((p) => p.pointType === 'beat' && p.grainLevel === 2);
  const framePointRecords = pointRecords.filter((p) => p.grainLevel === 3);

  // Build a map from scenePoint.id ÃƒÂ¢Ã¢â‚¬Â Ã¢â‚¬â„¢ beats (in ordinal order) for fast lookup
  const beatsBySceneId = new Map<string, PointDbRecord[]>();
  for (const beat of beatPoints) {
    if (!beat.parentId) continue;
    if (!beatsBySceneId.has(beat.parentId)) beatsBySceneId.set(beat.parentId, []);
    beatsBySceneId.get(beat.parentId)!.push(beat);
  }

  // Build framePointId ÃƒÂ¢Ã¢â‚¬Â Ã¢â‚¬â„¢ scenePointId map
  // Frames have parentId = scenePoint.id (direct parent), so map directly
  const beatIdToSceneId = new Map<string, string>();
  for (const [sceneId, beats] of beatsBySceneId) {
    for (const beat of beats) beatIdToSceneId.set(beat.id, sceneId);
  }
  const frameIdToSceneId = new Map<string, string>();
  for (const frame of framePointRecords) {
    if (frame.parentId) {
      // Frames may be children of scenes directly or children of beats
      // Try beatÃƒÂ¢Ã¢â‚¬Â Ã¢â‚¬â„¢scene lookup first, then direct parentId (which is sceneId)
      const sceneId = beatIdToSceneId.get(frame.parentId) ?? frame.parentId;
      frameIdToSceneId.set(frame.id, sceneId);
    }
  }

  // Batch-query all frame components for this source's frame points
  // to compute DB-driven intensity (dialogue ratio, action mentions)
  const allFramePointIds = framePointRecords.map((p) => p.id);
  const dbDialogueByScene = new Map<string, Array<{ speaker: string | null; content: string | null }>>();
  const dbActionByScene = new Map<string, string[]>();

  if (allFramePointIds.length > 0) {
    // Query in batches of 500 to avoid SQL limit
    for (let i = 0; i < allFramePointIds.length; i += 500) {
      const batch = allFramePointIds.slice(i, i + 500);
      const fcRows = await db
        .select({
          framePointId: frameComponents.framePointId,
          componentType: frameComponents.componentType,
          speaker: frameComponents.speaker,
          content: frameComponents.content,
        })
        .from(frameComponents)
        .where(inArray(frameComponents.framePointId, batch));

      for (const row of fcRows) {
        const sceneId = frameIdToSceneId.get(row.framePointId);
        if (!sceneId) continue;
        if (row.componentType === 'dialogue') {
          if (!dbDialogueByScene.has(sceneId)) dbDialogueByScene.set(sceneId, []);
          dbDialogueByScene.get(sceneId)!.push({ speaker: row.speaker, content: row.content });
        } else if (row.componentType === 'action') {
          if (!dbActionByScene.has(sceneId)) dbActionByScene.set(sceneId, []);
          dbActionByScene.get(sceneId)!.push(row.content ?? '');
        }
      }
    }
    logger.info('threading', `Loaded frame components for intensity: ${dbDialogueByScene.size} scenes with dialogue, ${dbActionByScene.size} with action`);
  }

  // ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ Determine character ÃƒÂ¢Ã¢â‚¬Â Ã¢â‚¬â„¢ scene presence from DB (locked entities + points) ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬
  // Prefer the scene-anchored v2 table and fall back to legacy point presence.
  const charEntities = entityRecords.filter((e) => e.entityType === 'character');
  const scenePointIds = scenePoints.map((p) => p.id);

  // Query presence: which characters appear at which scene points
  const charScenePresence = new Map<string, Set<string>>(); // entityName ÃƒÂ¢Ã¢â‚¬Â Ã¢â‚¬â„¢ Set<scenePointId>

  if (scenePointIds.length > 0) {
    const scenePresenceRows = await db
      .select({
        pointId: sceneEntityPresence.pointId,
        entityId: sceneEntityPresence.entityId,
      })
      .from(sceneEntityPresence)
      .where(inArray(sceneEntityPresence.pointId, scenePointIds));

    const presenceRows = scenePresenceRows.length > 0
      ? scenePresenceRows
      : await db
          .select({
            pointId: pointEntityPresence.pointId,
            entityId: pointEntityPresence.entityId,
          })
          .from(pointEntityPresence)
          .where(inArray(pointEntityPresence.pointId, scenePointIds));

    if (presenceRows.length > 0) {
      const entityIdToName = new Map(charEntities.map((e) => [e.id, e.name]));
      for (const row of presenceRows) {
        const name = entityIdToName.get(row.entityId);
        if (!name) continue;
        if (!charScenePresence.has(name)) charScenePresence.set(name, new Set());
        charScenePresence.get(name)!.add(row.pointId);
      }
      logger.info('threading', `Loaded ${presenceRows.length} scene presence links from ${scenePresenceRows.length > 0 ? 'sceneEntityPresence' : 'pointEntityPresence'}`);
    }
  }

  // If DB presence tables are empty, fall back to scene parser characters_present
  if (charScenePresence.size === 0 && scenes && scenes.length > 0) {
    logger.info('threading', 'No DB presence data ÃƒÂ¢Ã¢â€šÂ¬Ã¢â‚¬Â falling back to scene parser characters_present');
    const entityNameLowerMap = new Map<string, string>();
    for (const e of charEntities) {
      entityNameLowerMap.set(e.name.toLowerCase(), e.name);
      for (const word of e.name.split(/\s+/)) {
        if (word.length >= 2 && !entityNameLowerMap.has(word.toLowerCase())) {
          entityNameLowerMap.set(word.toLowerCase(), e.name);
        }
      }
    }
    for (let si = 0; si < scenes.length; si++) {
      const scenePoint = scenePoints[si];
      if (!scenePoint) continue;
      for (const c of scenes[si].characters_present) {
        const canonical = entityNameLowerMap.get(c.toLowerCase());
        if (!canonical) continue;
        if (!charScenePresence.has(canonical)) charScenePresence.set(canonical, new Set());
        charScenePresence.get(canonical)!.add(scenePoint.id);
      }
    }
  }

  // Sort characters by scene count (most present first), take top 8
  const sortedChars = Array.from(charScenePresence.entries())
    .map(([name, sceneIds]) => [name, sceneIds.size] as [string, number])
    .sort((a, b) => b[1] - a[1])
    .slice(0, 8);

  logger.debug('threading', 'Main characters selected', {
    mainChars: sortedChars.map(([name, count]) => ({ name, sceneCount: count })),
  });

  if (sortedChars.length === 0) {
    logger.warn('threading', 'No characters matched any scene points ÃƒÂ¢Ã¢â€šÂ¬Ã¢â‚¬Â 0 threads created');
    logger.endTimer('threading');
    return;
  }

  const threadColors = [
    '#E63946', '#457B9D', '#2A9D8F', '#E9C46A',
    '#F4A261', '#264653', '#A8DADC', '#6D6875',
  ];

  // Build scenePoint.id ÃƒÂ¢Ã¢â‚¬Â Ã¢â‚¬â„¢ index map for position assignment
  const scenePointIdToIdx = new Map(scenePoints.map((p, i) => [p.id, i]));

  let totalThreadPoints = 0;

  for (let ti = 0; ti < sortedChars.length; ti++) {
    const [charName, totalAppearances] = sortedChars[ti];

    // TODO: Queue for user confirmation instead of auto-creating.
    // The spec requires a confirmation step before persisting narrative threads.
    // Threads should be proposed to the user and only created upon approval.
    const [thread] = await db
      .insert(narrativeThreads)
      .values({
        sourceId,
        name: `${charName}'s Arc`,
        description: `Narrative thread tracking ${charName} across ${totalAppearances} scenes`,
        threadType: 'character_arc',
        color: threadColors[ti % threadColors.length],
      })
      .returning();

    const charNameLower = charName.toLowerCase();
    const presentSceneIds = charScenePresence.get(charName) ?? new Set();

    for (const scenePoint of scenePoints) {
      if (!presentSceneIds.has(scenePoint.id)) continue;

      const si = scenePointIdToIdx.get(scenePoint.id) ?? 0;

      // Compute intensity from DB frame components (dialogue ratio + action mentions)
      // Falls back to scene parser data if DB has no frame components, then to prose heuristic.
      let intensity = 0.5;

      const sceneDialogue = dbDialogueByScene.get(scenePoint.id) ?? [];
      const sceneAction = dbActionByScene.get(scenePoint.id) ?? [];

      if (sceneDialogue.length > 0 || sceneAction.length > 0) {
        // DB-driven intensity: dialogue ownership + action mention density
        const totalLines = sceneDialogue.length || 1;
        const charLines = sceneDialogue.filter(
          (dl) => dl.speaker?.toUpperCase() === charName.toUpperCase(),
        ).length;
        const dialogueRatio = charLines / totalLines;

        const actionText = sceneAction.join(' ').toLowerCase();
        const actionWords = actionText.split(/\s+/).length || 1;
        const actionMentions = (actionText.match(new RegExp(charNameLower.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), 'g')) ?? []).length;
        const presenceBoost = Math.min(0.3, (actionMentions / actionWords) * 20);

        const importanceBoost = si === 0 || si === scenePoints.length - 1 ? 0.1 : 0;
        intensity = Math.min(1.0, Math.max(0.15, dialogueRatio + presenceBoost + importanceBoost));
      } else if (scenes && scenes[si]) {
        // Fallback to scene parser data (alignment may be imperfect)
        const scene = scenes[si];
        const totalLines = scene.dialogue_lines.length || 1;
        const charLines = scene.dialogue_lines.filter(
          (dl) => dl.character.toUpperCase() === charName.toUpperCase(),
        ).length;
        const dialogueRatio = charLines / totalLines;
        const actionText = (scene.action_description ?? '').toLowerCase();
        const presenceBoost = actionText.includes(charNameLower) ? 0.2 : 0;
        const importanceBoost = si === 0 || si === scenePoints.length - 1 ? 0.1 : 0;
        intensity = Math.min(1.0, Math.max(0.15, dialogueRatio + presenceBoost + importanceBoost));
      } else {
        // Last resort: scan the scene point's own prose + child beat prose
        const proseText = (scenePoint.prose ?? '').toLowerCase();
        const childBeats = beatsBySceneId.get(scenePoint.id) ?? [];
        const combinedText = proseText + ' ' + childBeats.map((b) => b.prose ?? '').join(' ');
        const words = combinedText.split(/\s+/).length || 1;
        const mentions = (combinedText.match(new RegExp(charNameLower.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), 'g')) ?? []).length;
        const mentionDensity = (mentions / words) * 30;
        const importanceBoost = si === 0 || si === scenePoints.length - 1 ? 0.1 : 0;
        intensity = Math.min(1.0, Math.max(0.15, mentionDensity + importanceBoost));
      }

      // Scene-level thread point (G1 macro resolution)
      await db.insert(threadPoints).values({
        threadId: thread.id,
        pointId: scenePoint.id,
        intensity,
        position: si,
      });
      await db
        .insert(sceneTags)
        .values({
          pointId: scenePoint.id,
          threadId: thread.id,
          addedBy: 'auto',
          intensity,
        })
        .onConflictDoUpdate({
          target: [sceneTags.pointId, sceneTags.threadId],
          set: {
            addedBy: 'auto',
            intensity,
          },
        });
      totalThreadPoints++;

      // Beat-level thread points (G2 fine-grained resolution)
      const sceneBeats = beatsBySceneId.get(scenePoint.id) ?? [];
      const totalBeats = sceneBeats.length || 1;
      for (let bi = 0; bi < sceneBeats.length; bi++) {
        const beat = sceneBeats[bi];
        const prose = beat.prose ?? '';
        if (!prose.toLowerCase().includes(charNameLower)) continue;

        const words = prose.split(/\s+/).length || 1;
        const mentions = (prose.toLowerCase().match(new RegExp(charNameLower.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), 'g')) ?? []).length;
        const beatIntensity = Math.min(1.0, Math.max(0.15, (mentions / words) * 50));
        const beatPosition = si + (bi + 1) / (totalBeats + 1);

        await db.insert(threadPoints).values({
          threadId: thread.id,
          pointId: beat.id,
          intensity: beatIntensity,
          position: beatPosition,
        });
        totalThreadPoints++;
      }
    }
  }

  const durationMs = logger.endTimer('threading');
  logger.info('threading', 'Narrative threads created', {
    threadCount: sortedChars.length,
    totalThreadPoints,
    durationMs,
  });
}

// ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ Stage 6: Glyphing ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬

/**
 * Stage 6: Glyphing ÃƒÂ¢Ã¢â€šÂ¬Ã¢â‚¬Â maps enriched entity fields and scene signals to glyph tokens.
 *
 * SPEC NOTE: Glyphs are acceptable for image prompt generation only. Not for beat representation.
 *
 * Resolves field values to glyph IDs using the glyph library matcher.
 * Persists entity_glyphs and point_glyphs junction rows.
 *
 * @param sourceId      - UUID of the source document
 * @param scenes        - Parsed scene frames
 * @param entityRecords - Confirmed entity records
 * @param pointRecords  - Point records from stageExtractPoints
 * @param logger        - Pipeline logger
 */
async function stageGlyphing(
  sourceId: string,
  scenes: SceneFrame[],
  entityRecords: EntityDbRecord[],
  pointRecords: PointDbRecord[],
  logger: PipelineLogger,
): Promise<void> {
  logger.info('glyphing', 'Mapping entities and scenes to glyphs', {
    entityCount: entityRecords.length,
    sceneCount: scenes.length,
  });
  logger.startTimer('glyphing');

  const entityNameToId = await buildEntityNameMap(entityRecords);

  const glyphTables: Record<string, Record<string, string>> = {
    hairLength: HAIR_LENGTH_GLYPH,
    hairStyle: HAIR_STYLE_GLYPH,
    hairColor: HAIR_COLOR_GLYPH,
    build: BUILD_GLYPH,
    skin: SKIN_GLYPH,
    clothing: CLOTHING_GLYPH,
    clothingStyle: CLOTHING_STYLE_GLYPH,
    era: ERA_GLYPH,
  };

  let entityGlyphCount = 0;
  const entityDomainCounts: Record<string, number> = {};

  // Track which character entity IDs have clothing glyphs (for faction inheritance)
  const entityHasClothing = new Map<string, boolean>();

  for (const entityRec of entityRecords) {
    const fields = await db
      .select()
      .from(entityFields)
      .where(eq(entityFields.entityId, entityRec.id));

    let entityLocalCount = 0;
    let hasClothingGlyph = false;

    // ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ Helper: insert a single entity glyph ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬
    const insertEntityGlyph = async (glyphId: string, domain: string, sourceField: string): Promise<void> => {
      try {
        await db.insert(entityGlyphs).values({
          entityId: entityRec.id,
          glyphId,
          glyphDomain: domain,
          sourceField,
        });
        entityGlyphCount++;
        entityLocalCount++;
        entityDomainCounts[domain] = (entityDomainCounts[domain] ?? 0) + 1;
        if (domain.startsWith('clothing')) hasClothingGlyph = true;
      } catch (err) {
        const error = err instanceof Error ? err : new Error(String(err));
        logger.error('glyphing', `Entity glyph insert failed for ${entityRec.name}/${domain}`, error, {
          entityId: entityRec.id, glyphId, domain,
        });
      }
    };

    // ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ 1. Exact-match tables (hairLength, hairStyle, hairColor, build, skin, clothing, clothingStyle, era) ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬
    for (const field of fields) {
      const table = glyphTables[field.fieldName];
      if (!table || !field.fieldValue) continue;

      const values = field.fieldValue.split(', ');
      for (const val of values) {
        const lowerVal = val.toLowerCase().trim();
        const glyph = table[lowerVal];
        if (glyph) {
          await insertEntityGlyph(glyph, field.fieldName, field.fieldName);
          if (field.fieldName === 'clothing' || field.fieldName === 'clothingStyle') hasClothingGlyph = true;
        }
      }
    }

    // ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ 2. Props exact-match ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬
    for (const pf of fields.filter((f) => f.fieldName === 'props' && f.fieldValue)) {
      for (const prop of pf.fieldValue!.split(', ')) {
        const glyph = PROP_GLYPH[prop.toLowerCase().trim()];
        if (glyph) await insertEntityGlyph(glyph, 'prop', 'props');
      }
    }

    // ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ 3. Build text bags for keyword scanning ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬
    const fieldMap: Record<string, string> = {};
    for (const f of fields) { if (f.fieldValue) fieldMap[f.fieldName] = f.fieldValue; }

    const descText = [fieldMap['body'], fieldMap['posture'], fieldMap['appearance'], fieldMap['description']]
      .filter(Boolean).join(' ');
    const clothingText = [fieldMap['clothing'], fieldMap['appearance'], fieldMap['description']]
      .filter(Boolean).join(' ');
    const propsText = fieldMap['props'] ?? '';
    const voiceText = [fieldMap['voice'], fieldMap['dialogue'], descText].filter(Boolean).join(' ');

    // ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ 4. Posture ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬
    if (descText) {
      const g = findKeyword(descText, POSTURE_GLYPH);
      if (g) await insertEntityGlyph(g, 'posture', 'body');
    }

    // ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ 5. Material ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬
    const materialText = `${clothingText} ${propsText}`.trim();
    if (materialText) {
      const g = findKeyword(materialText, MATERIAL_MAP);
      if (g) await insertEntityGlyph(g, 'material', 'clothing');
    }

    // ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ 6. Vocal tone + pace ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬
    if (voiceText) {
      const tone = findKeyword(voiceText, VOCAL_TONE_MAP);
      if (tone) await insertEntityGlyph(tone, 'vocal_tone', 'voice');
      const pace = findKeyword(voiceText, VOCAL_PACE_MAP);
      if (pace) await insertEntityGlyph(pace, 'vocal_pace', 'voice');
    }

    // ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ 7. Color (from appearance/body) ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬
    if (descText) {
      const g = findKeyword(descText, COLOR_GLYPH);
      if (g) await insertEntityGlyph(g, 'color', 'appearance');
    }

    // ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ 8. Extended clothing maps ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬
    if (clothingText) {
      const extMaps: Array<[Record<string, string>, string, boolean]> = [
        [CLOTHING_LOWER_GLYPH,      'clothing_lower',          false],
        [CLOTHING_FEET_GLYPH,       'clothing_feet',           false],
        [CLOTHING_OUTFIT_GLYPH,     'clothing_outfit',         false],
        [CLOTHING_FIT_GLYPH,        'clothing_fit',            false],
        [CLOTHING_FABRIC_GLYPH,     'clothing_fabric',         false],
        [CLOTHING_INNER_GLYPH,      'clothing_inner',          false],
        [CLOTHING_STYLE_EXTENDED,   'clothing_style_extended', false],
        [CLOTHING_ACCESSORY_GLYPH,  'clothing_accessory',      true],
      ];
      for (const [table, domain, multi] of extMaps) {
        if (multi) {
          for (const g of findAllKeywords(clothingText, table, 2)) {
            await insertEntityGlyph(g, domain, 'clothing');
          }
        } else {
          const g = findKeyword(clothingText, table);
          if (g) await insertEntityGlyph(g, domain, 'clothing');
        }
      }
    }

    entityHasClothing.set(entityRec.id, hasClothingGlyph);

    if (entityLocalCount > 0) {
      logger.debug('glyphing', `Entity glyphs mapped: ${entityRec.name}`, { count: entityLocalCount, entityType: entityRec.entityType });
    }
  }

  // ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ Faction inheritance: copy clothing glyphs for bare characters ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬
  const factionEntityRecords = entityRecords.filter((e) => e.entityType === 'faction');
  const factionFieldsCache = new Map<string, Record<string, string>>();
  for (const fRec of factionEntityRecords) {
    const fFields = await db.select().from(entityFields).where(eq(entityFields.entityId, fRec.id));
    const fMap: Record<string, string> = {};
    for (const f of fFields) { if (f.fieldValue) fMap[f.fieldName] = f.fieldValue; }
    factionFieldsCache.set(fRec.id, fMap);
  }

  for (const entityRec of entityRecords) {
    if (entityRec.entityType !== 'character') continue;
    if (entityHasClothing.get(entityRec.id)) continue;

    const factionLinks = await db
      .select()
      .from(entityFactions)
      .where(eq(entityFactions.entityId, entityRec.id));

    if (factionLinks.length === 0) continue;

    const charFields = await db.select().from(entityFields).where(eq(entityFields.entityId, entityRec.id));
    const charFieldMap: Record<string, string> = {};
    for (const f of charFields) { if (f.fieldValue) charFieldMap[f.fieldName] = f.fieldValue; }

    for (const link of factionLinks) {
      const fMap = factionFieldsCache.get(link.factionId) ?? null;
      const [uniformGlyphs, equipGlyphs] = resolveCharacterFactionGlyphs(charFieldMap, fMap);

      for (const g of uniformGlyphs) {
        try {
          await db.insert(entityGlyphs).values({
            entityId: entityRec.id, glyphId: g,
            glyphDomain: 'clothing_faction', sourceField: 'faction_uniform',
          });
          entityGlyphCount++;
          entityDomainCounts['clothing_faction'] = (entityDomainCounts['clothing_faction'] ?? 0) + 1;
        } catch { /* skip duplicate */ }
      }
      for (const g of equipGlyphs) {
        try {
          await db.insert(entityGlyphs).values({
            entityId: entityRec.id, glyphId: g,
            glyphDomain: 'prop_faction', sourceField: 'faction_equipment',
          });
          entityGlyphCount++;
          entityDomainCounts['prop_faction'] = (entityDomainCounts['prop_faction'] ?? 0) + 1;
        } catch { /* skip duplicate */ }
      }
    }
  }

  logger.debug('glyphing', 'Entity field glyphs mapped', { entityGlyphCount, byDomain: entityDomainCounts });

  // Run composition engine on each scene and persist point glyphs
  const compositionEngine = new CompositionEngine();
  const scenePoints = pointRecords.filter((p) => p.pointType === 'scene');
  const framePoints = pointRecords.filter((p) => p.pointType === 'frame');
  let pointGlyphCount = 0;
  const pointDomainCounts: Record<string, number> = {};

  for (let i = 0; i < scenes.length; i++) {
    const compResult = compositionEngine.inferComposition(scenes[i], scenes, i);
    const glyphChain = getGlyphChainFromResult(compResult);

    const framePoint = framePoints[i];
    if (framePoint && glyphChain) {
      for (const [field, value] of Object.entries(compResult)) {
        if (value) {
          try {
            await db.insert(pointGlyphs).values({
              pointId: framePoint.id,
              glyphId: value,
              glyphDomain: 'composition',
              sourceField: field,
            });
            pointGlyphCount++;
            pointDomainCounts['composition'] = (pointDomainCounts['composition'] ?? 0) + 1;
          } catch (err) {
            const error = err instanceof Error ? err : new Error(String(err));
            logger.error('glyphing', `Point composition glyph insert failed for frame ${i}`, error, {
              pointId: framePoint.id, glyphId: value, field,
            });
          }
        }
      }
    }

    const scenePoint = scenePoints[i];
    if (scenePoint) {
      const scene = scenes[i];

      const locLower = scene.location.toLowerCase();
      for (const [keyword, glyph] of Object.entries(ENV_GLYPH)) {
        if (locLower.includes(keyword)) {
          try {
            await db.insert(pointGlyphs).values({
              pointId: scenePoint.id,
              glyphId: glyph,
              glyphDomain: 'environment',
              sourceField: 'location',
            });
            pointGlyphCount++;
            pointDomainCounts['environment'] = (pointDomainCounts['environment'] ?? 0) + 1;
          } catch (err) {
            const error = err instanceof Error ? err : new Error(String(err));
            logger.error('glyphing', `Point env glyph insert failed for scene ${i}`, error, { pointId: scenePoint.id, glyphId: glyph });
          }
          break;
        }
      }

      const timeGlyph = TIME_GLYPH[scene.time_of_day];
      if (timeGlyph) {
        try {
          await db.insert(pointGlyphs).values({
            pointId: scenePoint.id,
            glyphId: timeGlyph,
            glyphDomain: 'time',
            sourceField: 'time_of_day',
          });
          pointGlyphCount++;
          pointDomainCounts['time'] = (pointDomainCounts['time'] ?? 0) + 1;
        } catch (err) {
          const error = err instanceof Error ? err : new Error(String(err));
          logger.error('glyphing', `Point time glyph insert failed for scene ${i}`, error, { pointId: scenePoint.id, glyphId: timeGlyph });
        }
      }

      // ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ Multi-mood: insert up to 3 mood glyphs ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬
      for (const moodKw of scene.mood_keywords.slice(0, 3)) {
        const moodGlyph = MOOD_GLYPH[moodKw];
        if (moodGlyph) {
          try {
            await db.insert(pointGlyphs).values({
              pointId: scenePoint.id,
              glyphId: moodGlyph,
              glyphDomain: 'mood',
              sourceField: 'mood_keywords',
            });
            pointGlyphCount++;
            pointDomainCounts['mood'] = (pointDomainCounts['mood'] ?? 0) + 1;
          } catch (err) {
            const error = err instanceof Error ? err : new Error(String(err));
            logger.error('glyphing', `Point mood glyph insert failed for scene ${i}`, error, { pointId: scenePoint.id, glyphId: moodGlyph });
          }
        }
      }

      // ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ Action (first match from action_description) ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬
      const actionLower = scene.action_description.toLowerCase();
      for (const [keyword, glyph] of Object.entries(ACTION_KEYWORDS)) {
        if (actionLower.includes(keyword)) {
          try {
            await db.insert(pointGlyphs).values({
              pointId: scenePoint.id,
              glyphId: glyph,
              glyphDomain: 'action',
              sourceField: 'action_description',
            });
            pointGlyphCount++;
            pointDomainCounts['action'] = (pointDomainCounts['action'] ?? 0) + 1;
          } catch (err) {
            const error = err instanceof Error ? err : new Error(String(err));
            logger.error('glyphing', `Point action glyph insert failed for scene ${i}`, error, { pointId: scenePoint.id, glyphId: glyph });
          }
          break;
        }
      }

      // ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ Build full scene text for keyword scanning ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬
      const dialogueText = (scene.dialogue_lines ?? []).map((dl: { text: string }) => dl.text).join(' ');
      const sceneFullText = `${scene.action_description} ${dialogueText}`;
      const moodText = scene.mood_keywords.join(' ');

      // ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ Helper: insert a single point glyph ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬
      const insertPointGlyph = async (glyphId: string, domain: string, sourceField: string): Promise<void> => {
        try {
          await db.insert(pointGlyphs).values({
            pointId: scenePoint.id,
            glyphId,
            glyphDomain: domain,
            sourceField,
          });
          pointGlyphCount++;
          pointDomainCounts[domain] = (pointDomainCounts[domain] ?? 0) + 1;
        } catch { /* skip duplicate */ }
      };

      // ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ Scene event (from action_description) ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬
      const sceneEvent = findKeyword(sceneFullText, SCENE_EVENT_KEYWORDS);
      if (sceneEvent) await insertPointGlyph(sceneEvent, 'scene_event', 'action_description');

      // ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ Dynamics + emotion (from full scene text) ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬
      const dynRel = findKeyword(sceneFullText, DYNAMICS_KEYWORDS);
      if (dynRel) await insertPointGlyph(dynRel, 'dynamics', 'action_description');
      const dynEmo = findKeyword(sceneFullText, DY_EMOTION_KEYWORDS);
      if (dynEmo) await insertPointGlyph(dynEmo, 'dynamics_emotion', 'action_description');

      // ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ Scene intensity (from mood keywords) ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬
      const intensity = findKeyword(`${sceneFullText} ${moodText}`, SCENE_INTENSITY_MAP);
      if (intensity) await insertPointGlyph(intensity, 'scene_intensity', 'mood_keywords');

      // ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ Spatial position + focal anchor (from action) ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬
      const spatialPos = findKeyword(sceneFullText, SPATIAL_POSITION_MAP);
      if (spatialPos) await insertPointGlyph(spatialPos, 'spatial_position', 'action_description');
      const spatialFocal = findKeyword(sceneFullText, SPATIAL_FOCAL_MAP);
      if (spatialFocal) await insertPointGlyph(spatialFocal, 'spatial_focal', 'action_description');

      // ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ Narrative beat (position-based) ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬
      {
        const totalScenes = scenes.length;
        let beatGlyph: string;
        if (i === 0) {
          beatGlyph = 'ÃƒÂ¢Ã¢â‚¬â€Ã‹â€ NRbSt';  // setup
        } else if (i === totalScenes - 1) {
          beatGlyph = 'ÃƒÂ¢Ã¢â‚¬â€Ã‹â€ NRbCx';  // climax
        } else {
          // middle third = rising, otherwise fallback
          const mid = Math.floor(totalScenes / 3);
          beatGlyph = i <= mid ? 'ÃƒÂ¢Ã¢â‚¬â€Ã‹â€ NRbRs' : 'ÃƒÂ¢Ã¢â‚¬â€Ã‹â€ NRbFl';
        }
        // Also scan scene text for explicit beat keywords
        const textBeat = findKeyword(sceneFullText, NARRATIVE_BEAT_MAP);
        await insertPointGlyph(textBeat ?? beatGlyph, 'narrative_beat', 'action_description');
      }

      // ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ Narrative scope (from location) ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬
      const scope = findKeyword(`${scene.location} ${sceneFullText}`, NARRATIVE_SCOPE_MAP);
      if (scope) await insertPointGlyph(scope, 'narrative_scope', 'location');

      // ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ Lighting keywords (from full scene text) ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬
      const lightKw = findKeyword(sceneFullText, LIGHTING_KEYWORD_MAP);
      if (lightKw) await insertPointGlyph(lightKw, 'lighting_keyword', 'action_description');

      // ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ Color accent (from full scene text) ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬
      const colorAccent = findKeyword(sceneFullText, COLOR_GLYPH);
      if (colorAccent) await insertPointGlyph(colorAccent, 'color', 'action_description');
    }
  }

  logger.debug('glyphing', 'Point glyphs mapped by domain', { pointGlyphCount, byDomain: pointDomainCounts });

  const durationMs = logger.endTimer('glyphing');
  logger.info('glyphing', 'Glyphing stage complete', {
    entityGlyphCount,
    pointGlyphCount,
    totalGlyphs: entityGlyphCount + pointGlyphCount,
    entityByDomain: entityDomainCounts,
    pointByDomain: pointDomainCounts,
    sceneCount: scenes.length,
    durationMs,
  });

  // Mirror enrichment data to local SQLite DB
  try {
    await fullSync(sourceId);
    logger.info('glyphing', 'Enrichment DB sync complete', { sourceId });
  } catch (syncErr) {
    const err = syncErr instanceof Error ? syncErr : new Error(String(syncErr));
    logger.error('glyphing', 'Enrichment DB sync failed (non-fatal)', err, { sourceId });
  }
}

// ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ Stage 7: Image Generation (fire-and-forget, post-enrichment) ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬

/**
 * Stage 7: Image Generation ÃƒÂ¢Ã¢â€šÂ¬Ã¢â‚¬Â generates entity portraits + project cover.
 *
 * Runs as fire-and-forget after world_context enrichment completes (fields must be in DB).
 * Skips entities without enriched fields. Failures are logged but never block the pipeline.
 *
 * @param sourceId      - UUID of the source document
 * @param projectId     - UUID of the project (for cover generation)
 * @param jobId         - UUID of the job (for progress updates)
 * @param entityRecords - Confirmed entity records
 * @param logger        - Pipeline logger
 */
async function stageImageGeneration(
  sourceId: string,
  projectId: string,
  jobId: string,
  entityRecords: EntityDbRecord[],
  logger: PipelineLogger,
): Promise<void> {
  logger.info('image_generation', 'Starting image generation for all entities + project cover', {
    entityCount: entityRecords.length,
    projectId,
  });
  logger.startTimer('image_generation');

  const results: { name: string; status: 'success' | 'failed'; imageUrl?: string; error?: string }[] = [];

  // Generate portraits for ALL entities ÃƒÂ¢Ã¢â€šÂ¬Ã¢â‚¬Â enriched fields enhance prompts but are not required.
  // Entities without fields still get a basic portrait from their name + type.
  const totalItems = entityRecords.length + 1; // all entities + 1 cover

  // Generate entity portraits sequentially (Replicate rate limits)
  for (let i = 0; i < entityRecords.length; i++) {
    const entity = entityRecords[i];
    const progressPct = Math.round((i / totalItems) * 100);

    await updateJobProgress(jobId, progressPct, 'image_generation');

    try {
      // Character portraits use 3:5 (768×1280 custom) in genReference; hint kept for logs/API evolution
      const result = await generateEntityPortrait(entity.id, sourceId, '3:5');
      results.push({ name: entity.name, status: 'success', imageUrl: result.imageUrl });
      logger.info('image_generation', `Portrait generated for ${entity.name}`, {
        entityId: entity.id,
        aspectRatio: '3:5',
        glyphCount: result.glyphCount,
      });
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      results.push({ name: entity.name, status: 'failed', error: msg });
      logger.warn('image_generation', `Portrait failed for ${entity.name}`, { error: msg });
    }
  }

  // Generate project cover
  const coverProgress = Math.round((entityRecords.length / totalItems) * 100);
  await updateJobProgress(jobId, coverProgress, 'image_generation');

  try {
    const coverResult = await generateProjectCover(projectId);
    results.push({ name: 'PROJECT_COVER', status: 'success', imageUrl: coverResult.imageUrl });
    logger.info('image_generation', 'Project cover generated', {
      projectId,
      glyphCount: coverResult.glyphCount,
    });
  } catch (err) {
    const msg = err instanceof Error ? err.message : String(err);
    results.push({ name: 'PROJECT_COVER', status: 'failed', error: msg });
    logger.warn('image_generation', 'Project cover generation failed', { error: msg });
  }

  const succeeded = results.filter((r) => r.status === 'success').length;
  const failed = results.filter((r) => r.status === 'failed').length;

  const durationMs = logger.endTimer('image_generation');
  logger.info('image_generation', 'Image generation stage complete', {
    succeeded,
    failed,
    totalItems,
    durationMs,
    results,
  });
}

// ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ Main Handler (legacy ÃƒÂ¢Ã¢â€šÂ¬Ã¢â‚¬Â single phase, no confirmation gate) ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬

/**
 * Legacy handler ÃƒÂ¢Ã¢â€šÂ¬Ã¢â‚¬Â runs all stages in a single pass without entity confirmation.
 * Kept as fallback for unknown job names. New pipelines use Phase 1 + Phase 2.
 */
export async function handleBootstrap(bullJob: BullJob<BootstrapData>): Promise<void> {
  const { sourceId, jobId, projectId, projectTitle } = bullJob.data;
  const logger = new PipelineLogger(jobId);

  logger.info('pipeline', 'Starting full bootstrap pipeline', { sourceId, jobId, projectId });

  await db
    .update(jobs)
    .set({ status: 'running', progress: 0, error: null, updatedAt: new Date() })
    .where(eq(jobs.id, jobId));

  let cumulativeProgress = 0;

  let scenes: SceneFrame[] = [];
  let rawText = '';
  let entityRecords: EntityDbRecord[] = [];
  let pointRecords: PointDbRecord[] = [];
  let behaviorHints: Map<string, BehaviorHints> | null = null;

  try {
    for (const stage of STAGES) {
      await updateJobProgress(jobId, cumulativeProgress, stage.name);
      await bullJob.updateProgress(cumulativeProgress);

      try {
        switch (stage.name) {
          case 'ingest': {
            const result = await stageIngest(sourceId, logger);
            scenes = result.scenes;
            rawText = result.rawText;
            behaviorHints = result.behaviorHints;
            break;
          }
          case 'extract_entities': {
            entityRecords = await stageExtractEntities(sourceId, scenes, rawText, projectTitle, logger, behaviorHints, false, projectId);
            break;
          }
          case 'extract_points': {
            pointRecords = await stageExtractPoints(sourceId, scenes, entityRecords, logger);
            break;
          }
          case 'world_context': {
            await stageWorldContext(sourceId, scenes, rawText, entityRecords, logger);
            break;
          }
          case 'threading': {
            await stageThreading(sourceId, scenes, entityRecords, pointRecords, logger);
            break;
          }
          case 'glyphing': {
            await stageGlyphing(sourceId, scenes, entityRecords, pointRecords, logger);
            break;
          }
        }
        await logger.flush();
        logger.info('pipeline', `Stage "${stage.name}" complete`);
      } catch (stageErr) {
        const err = stageErr instanceof Error ? stageErr : new Error(String(stageErr));
        logger.error(stage.name, `Stage "${stage.name}" FAILED`, err, { sourceId, jobId });
        await logger.flush();
        throw stageErr;
      }

      cumulativeProgress += stage.weight;
    }

    // Mark complete
    const finalLog = logger.getEntries();
    logger.info('pipeline', 'Bootstrap pipeline finished');
    await db
      .update(jobs)
      .set({
        status: 'completed',
        stage: 'complete',
        progress: 100,
        result: { stage: 'complete', message: 'Bootstrap pipeline finished', log: finalLog },
        updatedAt: new Date(),
      })
      .where(eq(jobs.id, jobId));

    // Fire-and-forget aftereffects (Grok summaries, etc.)
    runAftereffects(sourceId);

    await bullJob.updateProgress(100);
  } catch (err) {
    const errorMessage = err instanceof Error ? err.message : String(err);
    const failLog = logger.getEntries();

    await db
      .update(jobs)
      .set({
        status: 'failed',
        error: errorMessage,
        result: { log: failLog },
        updatedAt: new Date(),
      })
      .where(eq(jobs.id, jobId));

    throw err;
  }
}

// ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ Phase 1 Handler (Ingest + Extract Entities ÃƒÂ¢Ã¢â‚¬Â Ã¢â‚¬â„¢ awaiting_confirmation) ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬

/**
 * Phase 1: Ingest source text ÃƒÂ¢Ã¢â‚¬Â Ã¢â‚¬â„¢ extract entities ÃƒÂ¢Ã¢â‚¬Â Ã¢â‚¬â„¢ pause for user confirmation.
 *
 * Pipeline flow: ingest ÃƒÂ¢Ã¢â‚¬Â Ã¢â‚¬â„¢ extract_entities ÃƒÂ¢Ã¢â‚¬Â Ã¢â‚¬â„¢ set job status to 'awaiting_confirmation'.
 * User reviews entities on the frontend, then POST /jobs/:id/confirm-entities triggers Phase 2.
 */
export async function handleBootstrapPhase1(bullJob: BullJob<BootstrapData>): Promise<void> {
  const { sourceId, jobId, projectId, projectTitle } = bullJob.data;
  const logger = new PipelineLogger(jobId);

  logger.info('pipeline', 'Starting Phase 1 (ingest + extract_entities + extract_points)', {
    sourceId,
    jobId,
    projectId,
    projectTitle,
  });

  await db
    .update(jobs)
    .set({ status: 'running', progress: 0, error: null, updatedAt: new Date() })
    .where(eq(jobs.id, jobId));

  let cumulativeProgress = 0;

  try {
    // ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ Stage 1: Ingest ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬
    await updateJobProgress(jobId, cumulativeProgress, 'ingest');
    await bullJob.updateProgress(cumulativeProgress);

    let scenes: SceneFrame[];
    let rawText: string;
    let behaviorHints: Map<string, BehaviorHints> | null = null;

    try {
      const result = await stageIngest(sourceId, logger);
      scenes = result.scenes;
      rawText = result.rawText;
      behaviorHints = result.behaviorHints;
      await logger.flush();
    } catch (stageErr) {
      const err = stageErr instanceof Error ? stageErr : new Error(String(stageErr));
      logger.error('ingest', 'Ingest stage FAILED', err, { sourceId });
      await logger.flush();
      throw stageErr;
    }

    cumulativeProgress += PHASE1_STAGES[0].weight;

    // Stage 2: Extract Entities
    await updateJobProgress(jobId, cumulativeProgress, 'extract_entities');
    await bullJob.updateProgress(cumulativeProgress);

    let entityRecords: EntityDbRecord[];

    try {
      entityRecords = await stageExtractEntities(sourceId, scenes, rawText, projectTitle, logger, behaviorHints, false, projectId);
      await logger.flush();
    } catch (stageErr) {
      const err = stageErr instanceof Error ? stageErr : new Error(String(stageErr));
      logger.error('extract_entities', 'Extract entities stage FAILED', err, { sourceId, sceneCount: scenes.length });
      await logger.flush();
      throw stageErr;
    }

    cumulativeProgress += PHASE1_STAGES[1].weight;

    logger.info('pipeline', 'Phase 1 complete ÃƒÂ¢Ã¢â€šÂ¬Ã¢â‚¬Â pausing for entity confirmation', {
      entityCount: entityRecords.length,
    });

    // Pause: set status to awaiting_confirmation
    const phase1Log = logger.getEntries();
    await db
      .update(jobs)
      .set({
        status: 'awaiting_confirmation',
        stage: 'awaiting_confirmation',
        progress: 100,
        result: {
          stage: 'awaiting_confirmation',
          message: `Extracted ${entityRecords.length} entities ÃƒÂ¢Ã¢â€šÂ¬Ã¢â‚¬Â awaiting user confirmation`,
          sourceId,
          entityIds: entityRecords.map((e) => e.id),
          entityCount: entityRecords.length,
          log: phase1Log,
        },
        updatedAt: new Date(),
      })
      .where(eq(jobs.id, jobId));

    // Fire-and-forget aftereffects (Grok summaries, etc.)
    runAftereffects(sourceId);

    await bullJob.updateProgress(100);
    logger.info('pipeline', 'Phase 1: job paused at awaiting_confirmation');
  } catch (err) {
    const errorMessage = err instanceof Error ? err.message : String(err);
    const failLog = logger.getEntries();

    await db
      .update(jobs)
      .set({
        status: 'failed',
        error: errorMessage,
        result: { log: failLog },
        updatedAt: new Date(),
      })
      .where(eq(jobs.id, jobId));

    throw err;
  }
}

// ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ Phase 2 Handler (Points + Enrichment + Threading + Glyphing) ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬

/**
 * Phase 2: Build point hierarchy ÃƒÂ¢Ã¢â‚¬Â Ã¢â‚¬â„¢ enrich entities via LLM ÃƒÂ¢Ã¢â‚¬Â Ã¢â‚¬â„¢ thread narrative arcs ÃƒÂ¢Ã¢â‚¬Â Ã¢â‚¬â„¢ map glyphs.
 *
 * Pipeline flow: extract_points ÃƒÂ¢Ã¢â‚¬Â Ã¢â‚¬â„¢ world_context (+ fire-and-forget image gen) ÃƒÂ¢Ã¢â‚¬Â Ã¢â‚¬â„¢ threading ÃƒÂ¢Ã¢â‚¬Â Ã¢â‚¬â„¢ glyphing ÃƒÂ¢Ã¢â‚¬Â Ã¢â‚¬â„¢ complete.
 * Triggered after user confirms entities. Aftereffects (summaries) run post-completion.
 */
export async function handleBootstrapPhase2(bullJob: BullJob<BootstrapPhase2Data>): Promise<void> {
  const { sourceId, jobId, projectId, entityIds } = bullJob.data;
  const logger = new PipelineLogger(jobId);

  logger.info('pipeline', 'Starting Phase 2 (world + threading + glyphing)', {
    sourceId,
    jobId,
    projectId,
    confirmedEntityCount: entityIds.length,
  });

  await db
    .update(jobs)
    .set({ status: 'running', progress: 0, error: null, updatedAt: new Date() })
    .where(eq(jobs.id, jobId));

  let cumulativeProgress = 0;

  try {
    // Re-read source text + scenes
    logger.info('pipeline', 'Re-reading source for Phase 2');
    const { scenes, rawText } = await stageIngest(sourceId, logger);
    await logger.flush();

    // Load confirmed entity records from DB
    const entityRecords: EntityDbRecord[] = [];
    for (const eid of entityIds) {
      const [ent] = await db
        .select({ id: entities.id, name: entities.name, entityType: entities.entityType })
        .from(entities)
        .where(eq(entities.id, eid))
        .limit(1);
      if (ent) entityRecords.push(ent);
    }
    logger.info('pipeline', 'Confirmed entities loaded', {
      requested: entityIds.length,
      loaded: entityRecords.length,
    });

    // ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ Stage 3: Extract Points (moved from Phase 1 for faster entity review) ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬
    await updateJobProgress(jobId, cumulativeProgress, 'extract_points');
    await bullJob.updateProgress(cumulativeProgress);

    let pointRecords: PointDbRecord[];
    try {
      pointRecords = await stageExtractPoints(sourceId, scenes, entityRecords, logger);
      await logger.flush();
    } catch (stageErr) {
      const err = stageErr instanceof Error ? stageErr : new Error(String(stageErr));
      logger.error('extract_points', 'Extract points stage FAILED', err, { sourceId });
      await logger.flush();
      throw stageErr;
    }
    cumulativeProgress += PHASE2_STAGES[0].weight;

    // ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ Stage 4: World Context ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬
    await updateJobProgress(jobId, cumulativeProgress, 'world_context');
    await bullJob.updateProgress(cumulativeProgress);

    try {
      const wcBaseProgress = cumulativeProgress;
      const wcWeight = PHASE2_STAGES[1].weight;
      await stageWorldContext(sourceId, scenes, rawText, entityRecords, logger, async (fraction) => {
        const subProgress = Math.round(wcBaseProgress + wcWeight * fraction);
        await updateJobProgress(jobId, subProgress, 'world_context');
        await bullJob.updateProgress(subProgress);
      });
      await logger.flush();
    } catch (stageErr) {
      const err = stageErr instanceof Error ? stageErr : new Error(String(stageErr));
      logger.error('world_context', 'World context stage FAILED', err, { sourceId });
      await logger.flush();
      throw stageErr;
    }
    cumulativeProgress += PHASE2_STAGES[1].weight;

    // ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ Fire-and-forget image gen right after enrichment hydrates fields ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬
    // Entity fields are now in DB ÃƒÂ¢Ã¢â€šÂ¬Ã¢â‚¬Â launch portrait generation in parallel with
    // threading & glyphing so images render while the graph stages continue.
    const imageGenPromise = stageImageGeneration(sourceId, projectId, jobId, entityRecords, logger).catch((stageErr) => {
      const err = stageErr instanceof Error ? stageErr : new Error(String(stageErr));
      logger.warn('image_generation', 'Image generation failed (non-blocking)', { error: err.message });
      logger.flush();
    });

    // ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ Stage 5: Threading ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬
    await updateJobProgress(jobId, cumulativeProgress, 'threading');
    await bullJob.updateProgress(cumulativeProgress);

    try {
      await stageThreading(sourceId, scenes, entityRecords, pointRecords, logger);
      await logger.flush();
    } catch (stageErr) {
      const err = stageErr instanceof Error ? stageErr : new Error(String(stageErr));
      logger.error('threading', 'Threading stage FAILED', err, { sourceId });
      await logger.flush();
      throw stageErr;
    }
    cumulativeProgress += PHASE2_STAGES[2].weight;

    // ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ Stage 6: Glyphing ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬
    await updateJobProgress(jobId, cumulativeProgress, 'glyphing');
    await bullJob.updateProgress(cumulativeProgress);

    try {
      await stageGlyphing(sourceId, scenes, entityRecords, pointRecords, logger);
      await logger.flush();
    } catch (stageErr) {
      const err = stageErr instanceof Error ? stageErr : new Error(String(stageErr));
      logger.error('glyphing', 'Glyphing stage FAILED', err, { sourceId });
      await logger.flush();
      throw stageErr;
    }
    cumulativeProgress += PHASE2_STAGES[3].weight;

    // ÃƒÂ¢Ã¢â‚¬â€Ã‹â€ TSP-4: Seed current_text from raw_text if not yet set.
    // This ensures the enrichment stage (Stage 2) has a live writer text to read.
    // Uses a conditional update so existing current_text from writer edits is never overwritten.
    await seedCurrentTextFromRawTextIfMissing(sourceId, logger);

    // Mark pipeline complete BEFORE image generation
    logger.info('pipeline', 'Phase 2 complete ÃƒÂ¢Ã¢â€šÂ¬Ã¢â‚¬Â bootstrap pipeline finished');
    const finalLog = logger.getEntries();

    await db
      .update(jobs)
      .set({
        status: 'completed',
        stage: 'complete',
        progress: 100,
        result: { stage: 'complete', message: 'Bootstrap pipeline finished', log: finalLog },
        updatedAt: new Date(),
      })
      .where(eq(jobs.id, jobId));

    // Fire-and-forget aftereffects (Grok summaries, etc.)
    runAftereffects(sourceId);

    // Image gen was already launched after world_context ÃƒÂ¢Ã¢â€šÂ¬Ã¢â‚¬Â no need to await it here,
    // but ensure it doesn't outlive the process if pipeline errors out elsewhere.

    await bullJob.updateProgress(100);
  } catch (err) {
    const errorMessage = err instanceof Error ? err.message : String(err);
    const failLog = logger.getEntries();

    await db
      .update(jobs)
      .set({
        status: 'failed',
        error: errorMessage,
        result: { log: failLog },
        updatedAt: new Date(),
      })
      .where(eq(jobs.id, jobId));

    throw err;
  }
}

// ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ Selective Re-run Support ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬

export type RerunStage = 'extract' | 'enrich' | 'points' | 'world' | 'threads' | 'glyphs' | 'images' | 'summarize' | 'all';

export interface RerunData {
  sourceId: string;
  jobId: string;
  projectId: string;
  stages: RerunStage[];
  force?: boolean;
}

/** Load all non-noise entities for a source. */
async function loadEntitiesForSource(sourceId: string): Promise<EntityDbRecord[]> {
  return db
    .select({ id: entities.id, name: entities.name, entityType: entities.entityType })
    .from(entities)
    .where(and(eq(entities.sourceId, sourceId), eq(entities.isNoise, false)));
}

/** Load all points for a source. */
async function loadPointsForSource(sourceId: string): Promise<PointDbRecord[]> {
  const rows = await db
    .select({
      id: points.id,
      pointClass: points.pointClass,
      pointType: points.pointType,
      title: points.title,
      ordinal: points.ordinal,
      parentId: points.parentId,
      grainLevel: points.grainLevel,
      prose: points.prose,
    })
    .from(points)
    .where(eq(points.sourceId, sourceId));
  return rows as PointDbRecord[];
}

/** Check whether an entity already has a generated portrait image. */
async function entityHasPortrait(entityId: string): Promise<boolean> {
  const rows = await db
    .select({ id: entityImages.id })
    .from(entityImages)
    .where(and(eq(entityImages.entityId, entityId), eq(entityImages.imageType, 'profile')))
    .limit(1);
  return rows.length > 0;
}

/**
 * Selective Re-run ÃƒÂ¢Ã¢â€šÂ¬Ã¢â‚¬Â re-executes specific pipeline stages without full bootstrap.
 *
 * Stages: extract | enrich | points | world | threads | glyphs | images | all.
 * Loads existing entities/points from DB. Skips image gen for entities that already have portraits
 * unless force=true.
 */
export async function handleRerun(bullJob: BullJob<RerunData>): Promise<void> {
  const { sourceId, jobId, projectId, stages, force } = bullJob.data;
  const logger = new PipelineLogger(jobId);
  const runAll = stages.includes('all');

  logger.info('pipeline', 'Starting selective re-run', { sourceId, jobId, projectId, stages, force });

  await db
    .update(jobs)
    .set({ status: 'running', progress: 0, error: null, updatedAt: new Date() })
    .where(eq(jobs.id, jobId));

  const stageList: RerunStage[] = runAll
    ? ['extract', 'enrich', 'points', 'world', 'threads', 'glyphs', 'images', 'summarize']
    : stages;

  const totalStages = stageList.length;
  let completed = 0;

  const stageNameMap: Record<RerunStage, BootstrapStage> = {
    extract: 'extract_entities',
    enrich: 'world_context',
    points: 'extract_points',
    world: 'world_context',
    threads: 'threading',
    glyphs: 'glyphing',
    images: 'image_generation',
    summarize: 'complete',
    all: 'ingest',
  };

  try {
    let scenes: SceneFrame[] | null = null;
    let rawText: string | null = null;
    let cachedBehaviorHints: Map<string, BehaviorHints> | null = null;

    async function ensureIngest() {
      if (!scenes) {
        const result = await stageIngest(sourceId, logger, 'enrichment');
        scenes = result.scenes;
        rawText = result.rawText;
        cachedBehaviorHints = result.behaviorHints;
      }
      return { scenes: scenes!, rawText: rawText!, behaviorHints: cachedBehaviorHints };
    }

    for (const stage of stageList) {
      const pct = Math.round((completed / totalStages) * 100);
      await updateJobProgress(jobId, pct, stageNameMap[stage]);

      try {
        switch (stage) {
          case 'extract': {
            // ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ Additive-only extraction ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬
            // Existing entities are the committed baseline ÃƒÂ¢Ã¢â€šÂ¬Ã¢â‚¬Â never wiped or modified.
            // stageExtractEntities(additiveOnly=true) runs the full extraction pipeline
            // but uses onConflictDoNothing so only genuinely new entities are inserted.
            // User-curated pointEntityPresence records are untouched (no wipe = no cascade).
            const { scenes: s, rawText: rt, behaviorHints: bh } = await ensureIngest();
            const [src] = await db.select({ projectId: sources.projectId }).from(sources).where(eq(sources.id, sourceId)).limit(1);
            const [proj] = await db.select({ name: projects.name }).from(projects).where(eq(projects.id, src.projectId)).limit(1);
            await stageExtractEntities(sourceId, s, rt, proj?.name, logger, bh, true, src.projectId);
            break;
          }
          case 'enrich':
          case 'world': {
            const { scenes: s, rawText: rt } = await ensureIngest();
            const entityRecords = await loadEntitiesForSource(sourceId);
            logger.info('world_context', 'Running additive world rebuild from existing entities', {
              sourceId,
              entityCount: entityRecords.length,
            });
            await stageWorldContext(sourceId, s, rt, entityRecords, logger);
            break;
          }
          case 'points': {
            // Wipe all existing points and related records for this source.
            // IMPORTANT: deleting points cascade-deletes ALL pointEntityPresence rows.
            // We save origin='user' records keyed by a stable composite key
            // (pointClass|coarseLevel|grainLevel|ordinal) and restore them
            // after re-extraction so user-curated entity presence survives the wipe.
            const existingPoints = await db
              .select({ id: points.id })
              .from(points)
              .where(eq(points.sourceId, sourceId));

            let savedUserPresence: Array<{
              entityId: string;
              entityType: string;
              role: string | null;
              compositeKey: string;
            }> = [];

            if (existingPoints.length > 0) {
              const pointIds = existingPoints.map((p) => p.id);

              // ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ Save user-curated presence records keyed by stable composite key ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬
              // Composite: pointClass|coarseLevel|grainLevel|ordinal
              // Deterministic across re-extractions (breadcrumbs can change with titles).
              const rawSaved = await db
                .select({
                  entityId: pointEntityPresence.entityId,
                  entityType: pointEntityPresence.entityType,
                  role: pointEntityPresence.role,
                  pointClass: points.pointClass,
                  coarseLevel: points.coarseLevel,
                  grainLevel: points.grainLevel,
                  ordinal: points.ordinal,
                })
                .from(pointEntityPresence)
                .innerJoin(points, eq(pointEntityPresence.pointId, points.id))
                .where(
                  and(
                    inArray(pointEntityPresence.pointId, pointIds),
                    eq(pointEntityPresence.origin, 'user'),
                  ),
                );
              savedUserPresence = rawSaved.map((r) => ({
                entityId: r.entityId,
                entityType: r.entityType,
                role: r.role,
                compositeKey: `${r.pointClass}|${r.coarseLevel ?? ''}|${r.grainLevel ?? ''}|${r.ordinal ?? ''}`,
              }));

              await db.delete(pointGlyphs).where(inArray(pointGlyphs.pointId, pointIds));
              await db.delete(frameComponents).where(inArray(frameComponents.framePointId, pointIds));
              await db.delete(points).where(eq(points.sourceId, sourceId));
              logger.info('extract_points', `Wiped ${pointIds.length} existing points and related records`);
            }

            // Re-ingest to get fresh scenes, then reload entities and re-extract
            const { scenes: s } = await stageIngest(sourceId, logger);
            scenes = s;
            const entityRecords = await loadEntitiesForSource(sourceId);
            await stageExtractPoints(sourceId, s, entityRecords, logger);

            // ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ Restore user-curated presence records via composite key ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬
            if (savedUserPresence.length > 0) {
              const newPointRows = await db
                .select({
                  id: points.id,
                  pointClass: points.pointClass,
                  coarseLevel: points.coarseLevel,
                  grainLevel: points.grainLevel,
                  ordinal: points.ordinal,
                })
                .from(points)
                .where(eq(points.sourceId, sourceId));
              const compositeToPointId = new Map(
                newPointRows.map((p) => [
                  `${p.pointClass}|${p.coarseLevel ?? ''}|${p.grainLevel ?? ''}|${p.ordinal ?? ''}`,
                  p.id,
                ]),
              );
              let restoredCount = 0;
              for (const saved of savedUserPresence) {
                const newPointId = compositeToPointId.get(saved.compositeKey);
                if (newPointId) {
                  await db
                    .insert(pointEntityPresence)
                    .values({
                      pointId: newPointId,
                      entityId: saved.entityId,
                      entityType: saved.entityType as V2EntityType,
                      role: saved.role,
                      origin: 'user',
                    })
                    .onConflictDoNothing();
                  restoredCount++;
                }
              }
              logger.info(
                'extract_points',
                `Restored ${restoredCount}/${savedUserPresence.length} user-curated entity presence records`,
              );
            }
            await seedCurrentTextFromRawTextIfMissing(sourceId, logger);
            break;
          }
          case 'threads': {
            // Wipe existing narrative threads (cascades to thread_points via FK)
            const deletedThreads = await db
              .delete(narrativeThreads)
              .where(eq(narrativeThreads.sourceId, sourceId))
              .returning({ id: narrativeThreads.id });
            if (deletedThreads.length > 0) {
              logger.info('threading', `Wiped ${deletedThreads.length} existing narrative threads (thread_points cascade-deleted)`);
            }
            // DB-driven: uses locked entities + existing points + pointEntityPresence.
            // No source re-ingest ÃƒÂ¢Ã¢â€šÂ¬Ã¢â‚¬Â entities and points are treated as committed truth.
            const entityRecords = await loadEntitiesForSource(sourceId);
            const pointRecords = await loadPointsForSource(sourceId);
            await stageThreading(sourceId, null, entityRecords, pointRecords, logger);
            break;
          }
          case 'glyphs': {
            // Wipe all glyphs for this source to prevent duplicates on re-run
            const glyphEntityRows = await db
              .select({ id: entities.id })
              .from(entities)
              .where(eq(entities.sourceId, sourceId));
            const glyphEntityIds = glyphEntityRows.map((e) => e.id);
            const glyphPointRows = await db
              .select({ id: points.id })
              .from(points)
              .where(eq(points.sourceId, sourceId));
            const glyphPointIds = glyphPointRows.map((p) => p.id);
            if (glyphEntityIds.length > 0) {
              await db.delete(entityGlyphs).where(inArray(entityGlyphs.entityId, glyphEntityIds));
            }
            if (glyphPointIds.length > 0) {
              await db.delete(pointGlyphs).where(inArray(pointGlyphs.pointId, glyphPointIds));
            }
            logger.info('glyphing', `Wiped existing glyphs (${glyphEntityIds.length} entities, ${glyphPointIds.length} points)`);
            const { scenes: s } = await ensureIngest();
            const entityRecords = await loadEntitiesForSource(sourceId);
            const pointRecords = await loadPointsForSource(sourceId);
            await stageGlyphing(sourceId, s, entityRecords, pointRecords, logger);
            break;
          }
          case 'images': {
            let entityRecords = await loadEntitiesForSource(sourceId);
            if (!force) {
              const filtered: EntityDbRecord[] = [];
              for (const e of entityRecords) {
                if (!(await entityHasPortrait(e.id))) {
                  filtered.push(e);
                }
              }
              logger.info('image_generation', `Skipping ${entityRecords.length - filtered.length} entities with existing portraits (use force to regenerate)`);
              entityRecords = filtered;
            }
            await stageImageGeneration(sourceId, projectId, jobId, entityRecords, logger);
            break;
          }
          case 'summarize': {
            // ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ Grok AI summary pass (ÃƒÂ¢Ã¢â‚¬â€Ã‹â€ SUM) ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬
            // Generates concise AI summaries for every point that has prose content.
            // Runs with max concurrency of 3 to avoid xAI rate limits.
            // Coarse (CP2/CP1) points use beat summaries rolled up under them.
            // Skips points that already have a summary unless force=true.
            const allPoints = await db
              .select({
                id: points.id,
                title: points.title,
                summary: points.summary,
                prose: points.prose,
                pointClass: points.pointClass,
                pointType: points.pointType,
                coarseLevel: points.coarseLevel,
                grainLevel: points.grainLevel,
              })
              .from(points)
              .where(eq(points.sourceId, sourceId));

            const toSummarize = allPoints.filter((p) => {
              const hasContent = (p.prose ?? '').length > 30;
              const needsSummary = force || !(p.summary ?? '').trim();
              return hasContent && needsSummary;
            });

            logger.info('aftereffects', `Summarize pass: ${toSummarize.length} points to process (force=${force})`);

            // Process in batches of 3 to respect rate limits
            const BATCH = 3;
            let done = 0;
            for (let i = 0; i < toSummarize.length; i += BATCH) {
              const batch = toSummarize.slice(i, i + BATCH);
              await Promise.all(batch.map(async (pt) => {
                try {
                  const prose = (pt.prose ?? '').slice(0, 1200);
                  const typeLabel = pt.grainLevel === 1 ? 'scene'
                    : pt.grainLevel === 2 ? 'beat'
                    : pt.grainLevel === 3 ? 'event'
                    : pt.coarseLevel === 1 ? 'episode'
                    : pt.coarseLevel === 2 ? 'act'
                    : 'segment';
                  const res = await grokChat([
                    {
                      role: 'system',
                      content: 'You are a screenplay analyst. Summarize the following story ' +
                        typeLabel + ' in 1-2 sentences. Focus on what happens and why it matters. ' +
                        'Return ONLY the summary text, no labels or prefixes.',
                    },
                    {
                      role: 'user',
                      content: pt.title ? `${pt.title}:\n\n${prose}` : prose,
                    },
                  ], { maxTokens: 150, temperature: 0.2 });

                  const newSummary = res.content.trim().slice(0, 500);
                  await db
                    .update(points)
                    .set({ summary: newSummary })
                    .where(eq(points.id, pt.id));
                  done++;
                } catch (e) {
                  logger.warn('aftereffects', `Summary failed for point ${pt.id}: ${(e as Error).message}`);
                }
              }));
              // Small delay between batches
              if (i + BATCH < toSummarize.length) {
                await new Promise((r) => setTimeout(r, 200));
              }
            }

            logger.info('aftereffects', `Summarize pass complete: ${done}/${toSummarize.length} points updated`);
            break;
          }
        }
        await logger.flush();
        logger.info('pipeline', `Re-run stage "${stage}" complete`);
      } catch (stageErr) {
        const err = stageErr instanceof Error ? stageErr : new Error(String(stageErr));
        logger.error(stage, `Re-run stage "${stage}" FAILED`, err, { sourceId, jobId });
        await logger.flush();
        throw stageErr;
      }

      completed++;
    }

    if (stageList.some((stage) => stage === 'extract' || stage === 'points' || stage === 'world')) {
      await seedCurrentTextFromRawTextIfMissing(sourceId, logger);
    }

    logger.info('pipeline', 'Selective re-run complete', { stages: stageList });
    const finalLog = logger.getEntries();

    await db
      .update(jobs)
      .set({
        status: 'completed',
        stage: 'complete',
        progress: 100,
        result: { stage: 'complete', message: `Re-run complete (${stageList.join(', ')})`, log: finalLog },
        updatedAt: new Date(),
      })
      .where(eq(jobs.id, jobId));
  } catch (err) {
    const errorMessage = err instanceof Error ? err.message : String(err);
    const failLog = logger.getEntries();

    await db
      .update(jobs)
      .set({
        status: 'failed',
        error: errorMessage,
        result: { log: failLog },
        updatedAt: new Date(),
      })
      .where(eq(jobs.id, jobId));

    throw err;
  }
}
