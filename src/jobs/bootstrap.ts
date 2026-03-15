/**
 * Bootstrap Pipeline — the core ingestion + enrichment engine for Lucid Lines.
 *
 * Pipeline Architecture:
 *   Phase 1: ingest → extract_entities → awaiting_confirmation (user gate)
 *   Phase 2: extract_points → world_context → threading → glyphing → complete
 *   Post:    image_generation (fire-and-forget after enrichment)
 *            aftereffects (grain summaries → coarse summary bubbling)
 *
 * Handlers:
 *   handleBootstrapPhase1 — Phase 1 (BullMQ job name: 'bootstrap-phase1')
 *   handleBootstrapPhase2 — Phase 2 (BullMQ job name: 'bootstrap-phase2')
 *   handleRerun           — Selective stage re-run (BullMQ job name: 'rerun')
 *   handleBootstrap       — Legacy single-pass (fallback for unknown job names)
 *
 * Stage functions are exported for direct use in re-runs and testing.
 */
import type { Job as BullJob } from 'bullmq';
import { eq, and, inArray } from 'drizzle-orm';
import { db } from '../db/index.js';
import {
  jobs,
  sources,
  projects,
  entities,
  entityFields,
  entityEvidence,
  entityAliases,
  entityRelationships,
  entityFactions,
  entityGlyphs,
  entityImages,
  points,
  pointCharacters,
  frameComponents,
  pointGlyphs,
  worldContext,
  narrativeThreads,
  threadPoints,
} from '../db/schema.js';
import type { BootstrapStage } from '../types/index.js';
import { runAftereffects } from './aftereffects.js';
import { PipelineLogger } from '../lib/pipeline-logger.js';

// Pre-processing imports
import { normalizeSourceText } from '../context_engine/extraction/script-linter.js';
import type { BehaviorHints } from '../context_engine/types.js';
import { scoreBehavior, runResolve, buildDialogueInfo } from '../context_engine/extraction/resolve-pipeline.js';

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
import type { SceneFrame, ScriptFormat } from '../context_engine/index.js';
import { fastExtractEntities } from '../context_engine/extraction/fast-extract.js';
import { generateEntityPortrait, generateProjectCover } from '../services/image-generator.js';
import { fullSync } from '../services/enrichment-sync.js';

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

/** Legacy stage weights — used only by handleBootstrap (single-pass, no confirmation gate). */
const STAGES: { name: BootstrapStage; weight: number }[] = [
  { name: 'ingest', weight: 10 },
  { name: 'extract_entities', weight: 25 },
  { name: 'extract_points', weight: 25 },
  { name: 'world_context', weight: 15 },
  { name: 'threading', weight: 15 },
  { name: 'glyphing', weight: 10 },
];

/** Phase 1 weights — ingest + entity extraction → awaiting_confirmation. */
const PHASE1_STAGES: { name: BootstrapStage; weight: number }[] = [
  { name: 'ingest', weight: 40 },
  { name: 'extract_entities', weight: 60 },
];

/** Phase 2 weights — points + enrichment + threading + glyphing → complete. */
const PHASE2_STAGES: { name: BootstrapStage; weight: number }[] = [
  { name: 'extract_points', weight: 25 },
  { name: 'world_context', weight: 25 },
  { name: 'threading', weight: 25 },
  { name: 'glyphing', weight: 25 },
];

// ─── Helpers ──────────────────────────────────────────────────────────────────

/**
 * Build entity name → ID map including aliases from DB.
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

// ─── Stage 1: Ingest ─────────────────────────────────────────────────────────

/**
 * Stage 1: Ingest — reads source text, normalizes formatting, parses into scenes.
 *
 * @param sourceId - UUID of the source document in the DB
 * @param logger   - Pipeline logger instance for structured logging
 * @returns Parsed format, scene frames, raw text, and behavior hints from the linter
 */
export async function stageIngest(
  sourceId: string,
  logger: PipelineLogger,
): Promise<{ format: ScriptFormat; scenes: SceneFrame[]; rawText: string; behaviorHints: Map<string, BehaviorHints> }> {
  logger.info('ingest', 'Reading source rawText from DB', { sourceId });
  logger.startTimer('ingest');

  const [source] = await db
    .select({ rawText: sources.rawText })
    .from(sources)
    .where(eq(sources.id, sourceId))
    .limit(1);

  if (!source?.rawText) {
    throw new Error(`Source ${sourceId} has no rawText`);
  }

  const rawText = source.rawText;
  logger.debug('ingest', 'Raw text retrieved', { rawTextLength: rawText.length });

  // Pre-process: normalize scene markers + auto-fix formatting
  const { text: normalizedText, report: lintReport } = normalizeSourceText(rawText);
  logger.info('ingest', 'Script normalization complete', {
    totalIssues: lintReport.totalIssues,
    autoFixed: lintReport.suggestions.filter(s => s.autoFixable).length,
    warnings: lintReport.warnings,
  });

  const [format, scenes] = parseScriptAuto(normalizedText);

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

// ─── Stage 2: Extract Entities ───────────────────────────────────────────────

/** Lightweight entity record used throughout the pipeline stages. */
interface EntityDbRecord {
  id: string;
  name: string;
  /** One of: character, location, faction, prop, world */
  entityType: string;
}

/**
 * Stage 2: Extract Entities — identifies characters, locations, factions, and props from parsed scenes.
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
): Promise<EntityDbRecord[]> {
  logger.info('extract_entities', 'Starting fast extraction (SP1 path)', {
    sceneCount: scenes.length,
    projectTitle,
    hasBehaviorHints: !!behaviorHints,
  });
  logger.startTimer('extract_entities');

  // Wipe existing entities for this source to prevent duplicates on re-run
  const existingEnts = await db.select({ id: entities.id }).from(entities).where(eq(entities.sourceId, sourceId));
  if (existingEnts.length > 0) {
    const entIds = existingEnts.map(e => e.id);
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

  const fastEntities = fastExtractEntities(scenes, rawText, projectTitle);
  logger.info('extract_entities', 'Fast extract complete', {
    candidateCount: fastEntities.length,
    candidates: fastEntities.map((e) => ({ name: e.name, type: e.suggestedType, mentions: e.mentionCount })),
  });

  // ── Supplement: inject high-evidence proper nouns from linter that fast-extract missed
  // The linter discovers entities via behavioral signals (dialogue, action) that the
  // scene parser may not include in characters_present. These are real characters.
  // Pronouns and common words that the linter tracks but are never entities
  const LINT_IGNORE = new Set([
    'He', 'She', 'It', 'They', 'We', 'You', 'I', 'Me', 'My', 'His', 'Her',
    'But', 'And', 'The', 'This', 'That', 'For', 'Not', 'All', 'How', 'What',
    'Do', 'Did', 'Let', 'Come', 'Look', 'See', 'Well', 'Why', 'Are', 'Was',
    'Should', 'Does', 'Sir', 'One', 'As', 'If', 'So', 'Or', 'No', 'Yes',
    'Stay', 'Listen', 'Wait', 'Big', 'Deep', 'Class', 'Smaller', 'Dad',
    'Seriously', 'Patience', 'Schedule', 'Destination', 'Confinement',
  ]);
  const fastNames = new Set(fastEntities.map((fe) => fe.name));
  if (behaviorHints) {
    for (const [name, hints] of behaviorHints) {
      if (fastNames.has(name)) continue;
      if (LINT_IGNORE.has(name)) continue;
      // Skip multi-word fragments that start with common words (e.g. "But Petey", "As Lyra")
      if (name.includes(' ') && LINT_IGNORE.has(name.split(' ')[0])) continue;
      // Only inject if the name has strong character evidence
      if (hints.dialogueCount > 0 || hints.actionSubject >= 3) {
        const mentionCount = (rawText.toLowerCase().match(new RegExp(name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&').toLowerCase(), 'g')) || []).length;
        if (mentionCount >= 2) {
          fastEntities.push({
            name,
            suggestedType: 'character',
            mentionCount,
            confidence: 0.7,
            scenes: [],
          });
          logger.info('extract_entities', `Linter-supplemented entity: "${name}" (dialogue=${hints.dialogueCount}, action=${hints.actionSubject}, mentions=${mentionCount})`);
        }
      }
    }
  }

  // ── Run resolve pipeline: 8-signal scoring + noise filtering ──────────────
  // Convert FastEntity[] → EntityCandidate[] for resolve pipeline
  const candidates = fastEntities.map((fe) => ({
    name: fe.name,
    mentionCount: fe.mentionCount,
    contexts: [] as string[],
    entityType: fe.suggestedType === 'unknown' ? 'character' : fe.suggestedType,
  }));

  // Build co-occurrence graph edges for alias detection
  const graph = buildGraph(scenes);
  const graphEdges: Record<string, Set<string>> = {};
  for (const edge of graph.edges) {
    if (!graphEdges[edge.source]) graphEdges[edge.source] = new Set();
    if (!graphEdges[edge.target]) graphEdges[edge.target] = new Set();
    graphEdges[edge.source].add(edge.target);
    graphEdges[edge.target].add(edge.source);
  }

  const resolveResult = runResolve(candidates, rawText, {
    minMentions: 2,
    confirmThreshold: 0.65,
    graphEdges,
    behaviorHints,
  });

  logger.info('extract_entities', 'Resolve pipeline complete', {
    confirmed: resolveResult.confirmed.length,
    noiseRemoved: resolveResult.noise.length,
    aliasesMerged: resolveResult.stats.aliases_merged,
    noise: resolveResult.noise.map((e) => ({ name: e.name, reason: e.reasoning })),
  });

  // Map fast-extract data by name for scene/alias lookups
  const fastByName = new Map(fastEntities.map((fe) => [fe.name, fe]));

  // Only insert confirmed (non-noise) entities
  const entityRecords: EntityDbRecord[] = [];
  const entityNameToId: Record<string, string> = {};

  for (const scored of resolveResult.confirmed) {
    // Skip noise and partial — they were confirmed as noise
    if (scored.deducedType === 'noise' || scored.deducedType === 'partial') continue;

    const validTypes = ['character', 'location', 'faction', 'prop', 'world'] as const;
    const entityType = validTypes.includes(scored.deducedType as typeof validTypes[number])
      ? (scored.deducedType as typeof validTypes[number])
      : 'character';

    const fe = fastByName.get(scored.name);

    const [inserted] = await db
      .insert(entities)
      .values({
        sourceId,
        name: scored.name,
        entityType,
        mentionCount: scored.mentionCount,
        confidence: scored.confidence,
        isNoise: false,
      })
      .returning({ id: entities.id });

    entityNameToId[scored.name] = inserted.id;
    entityRecords.push({ id: inserted.id, name: scored.name, entityType });

    // Persist evidence per scene (from fast-extract data)
    if (fe) {
      for (const sceneNum of fe.scenes) {
        const scene = scenes.find((s) => s.scene_number === sceneNum);
        if (scene) {
          await db.insert(entityEvidence).values({
            entityId: inserted.id,
            sceneNumber: sceneNum,
            mentionText: scored.name,
            contextWindow: scene.action_description.slice(0, 300),
          });
        }
      }

      // Persist aliases detected during deduplication
      if (fe.aliases && fe.aliases.length > 0) {
        for (const alias of fe.aliases) {
          await db.insert(entityAliases).values({
            entityId: inserted.id,
            aliasName: alias,
          });
        }
      }
    }

    // Also persist aliases from resolve pipeline
    for (const aliasGroup of resolveResult.aliases) {
      if (aliasGroup.canonical === scored.name) {
        for (const alias of aliasGroup.aliases) {
          await db.insert(entityAliases).values({
            entityId: inserted.id,
            aliasName: alias,
          });
        }
      }
    }
  }

  // ── Prop extraction from possessive patterns ──────────────────────────────
  // Collect unique possessed objects across all characters and create prop entities
  if (behaviorHints) {
    const propOwners = new Map<string, string[]>(); // prop → owner names
    for (const [name, hints] of behaviorHints) {
      if (!hints.possessedObjects || hints.possessedObjects.length === 0) continue;
      // Only extract props from confirmed character entities
      if (!entityNameToId[name]) continue;
      const unique = [...new Set(hints.possessedObjects)];
      for (const obj of unique) {
        if (!propOwners.has(obj)) propOwners.set(obj, []);
        propOwners.get(obj)!.push(name);
      }
    }

    for (const [propName, owners] of propOwners) {
      // Skip props that are already entities (e.g. a character name)
      if (entityNameToId[propName]) continue;

      const [inserted] = await db
        .insert(entities)
        .values({
          sourceId,
          name: propName,
          entityType: 'prop',
          mentionCount: owners.length,
          confidence: 0.6,
          isNoise: false,
        })
        .returning({ id: entities.id });

      entityNameToId[propName] = inserted.id;
      entityRecords.push({ id: inserted.id, name: propName, entityType: 'prop' });

      // Create possession edges: character → prop
      for (const owner of owners) {
        const ownerId = entityNameToId[owner];
        if (ownerId) {
          await db.insert(entityRelationships).values({
            sourceEntityId: ownerId,
            targetEntityId: inserted.id,
            relationshipType: 'possession',
            weight: 1,
          });
        }
      }
    }

    if (propOwners.size > 0) {
      logger.info('extract_entities', `Extracted ${propOwners.size} props from possessive patterns`, {
        props: [...propOwners.entries()].map(([p, o]) => ({ prop: p, owners: o })),
      });
    }
  }

  // Persist co-occurrence relationships from graph (already built above for resolve)
  logger.debug('extract_entities', 'Graph built', { edgeCount: graph.edges.length });

  for (const edge of graph.edges) {
    const srcId = entityNameToId[edge.source];
    const tgtId = entityNameToId[edge.target];
    if (srcId && tgtId) {
      await db.insert(entityRelationships).values({
        sourceEntityId: srcId,
        targetEntityId: tgtId,
        relationshipType: edge.edgeType,
        weight: edge.weight,
      });
    }
  }

  const durationMs = logger.endTimer('extract_entities');
  logger.info('extract_entities', 'Entities persisted to DB', {
    entityCount: entityRecords.length,
    relationshipCount: graph.edges.length,
    durationMs,
    entities: entityRecords.map((e) => ({ name: e.name, type: e.entityType })),
  });

  return entityRecords;
}

// ─── Stage 3: Extract Points ─────────────────────────────────────────────────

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
 * Stage 3: Extract Points — builds the hierarchical point structure from scenes.
 *
 * Creates: CP3 root → G1 scenes → G2 beats → G3 frames.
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
    await db.delete(pointCharacters).where(inArray(pointCharacters.pointId, ptIds));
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

  // Create scene-level grain points (G1)
  for (let i = 0; i < scenes.length; i++) {
    const scene = scenes[i];
    const sceneTitle = scene.scene_heading || `Scene ${scene.scene_number}`;
    const breadcrumb = `/Project Root/${sceneTitle}`;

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
        breadcrumb,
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

    // Link characters present in this scene to the scene point
    for (const charName of scene.characters_present) {
      const entId = entityNameToId[charName];
      if (entId) {
        await db.insert(pointCharacters).values({
          pointId: scenePoint.id,
          entityId: entId,
          characterName: charName,
        });
      }
    }

    // Create beat-level grain points (G2) — extracted from raw_text paragraphs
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

      // Link characters mentioned in this beat's prose
      const beatProseLower = prosText.toLowerCase();
      for (const [name, entId] of Object.entries(entityNameToId)) {
        if (beatProseLower.includes(name.toLowerCase())) {
          await db.insert(pointCharacters).values({
            pointId: beatPoint.id,
            entityId: entId,
            characterName: name,
          });
        }
      }
    }

    // Create frame-level grain points (G3) — one per scene for visual composition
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
      await db.insert(frameComponents).values({
        framePointId: framePoint.id,
        componentType: 'dialogue',
        content: dl.text,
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

  const durationMs = logger.endTimer('extract_points');
  logger.info('extract_points', 'Point hierarchy persisted', {
    totalPoints: pointRecords.length,
    scenePoints: scenes.length,
    beatCount,
    frameCount: scenes.length,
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

// ─── Stage 4: World Context ──────────────────────────────────────────────────

/**
 * Stage 4: World Context — LLM-powered entity enrichment + world-building.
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
 * @param onSubProgress  - Optional callback for mid-stage progress updates (0.0–1.0)
 */
async function stageWorldContext(
  sourceId: string,
  scenes: SceneFrame[],
  rawText: string,
  entityRecords: EntityDbRecord[],
  logger: PipelineLogger,
  onSubProgress?: (fraction: number) => Promise<void>,
): Promise<void> {
  const apiKey = process.env.XAI_API_KEY;
  if (!apiKey) {
    logger.warn('world_context', 'XAI_API_KEY not set — skipping LLM enrichment');
    return;
  }

  logger.info('world_context', 'Starting entity enrichment via Grok', {
    entityCount: entityRecords.length,
    sceneCount: scenes.length,
  });
  logger.startTimer('world_context');

  const enricher = new EntityEnricher(apiKey);

  // Step 1: Extract entity profiles (pure TS, no LLM call)
  const allProfiles = enricher.extractEntities(rawText, scenes);

  // Filter to only confirmed entities — skip enriching noise/removed entities
  const confirmedNames = new Set(entityRecords.map((e) => e.name));
  const entityProfiles: Record<string, typeof allProfiles[string]> = {};
  for (const [name, profile] of Object.entries(allProfiles)) {
    if (confirmedNames.has(name)) {
      entityProfiles[name] = profile;
    }
  }
  logger.debug('world_context', 'Entity profiles extracted', {
    totalProfiles: Object.keys(allProfiles).length,
    confirmedProfiles: Object.keys(entityProfiles).length,
  });

  // Step 2: Build world context — single LLM call
  logger.info('world_context', 'Calling Grok: buildWorldContext');
  const t0 = Date.now();
  const wc = await enricher.buildWorldContext(rawText);
  logger.debug('world_context', 'Grok buildWorldContext returned', {
    responseTimeMs: Date.now() - t0,
    fields: Object.keys(wc as unknown as Record<string, unknown>).filter((k) => (wc as unknown as Record<string, unknown>)[k]),
  });

  // Sub-progress: world context built (~30% of this stage)
  if (onSubProgress) await onSubProgress(0.3);

  // Step 3: Synthesize per-entity structured fields — N LLM calls
  logger.info('world_context', 'Calling Grok: synthesizeFields', {
    entityCount: Object.keys(entityProfiles).length,
  });
  const t1 = Date.now();
  const structuredFields = await enricher.synthesizeFields(entityProfiles, wc, rawText, scenes);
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

  // Persist world context
  await db.insert(worldContext).values({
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
  });

  logger.info('world_context', 'World context persisted to DB', {
    era: wc.era,
    mood: wc.mood,
    timeDistribution: timeCounts,
  });

  // Update entity fields with structured fields from synthesis
  const entityNameToId = await buildEntityNameMap(entityRecords);

  let fieldCount = 0;
  let glyphCount = 0;

  for (const [name, fields] of Object.entries(structuredFields)) {
    const entityId = entityNameToId[name];
    if (!entityId) continue;

    for (const [fieldName, fieldValue] of Object.entries(fields)) {
      if (fieldValue) {
        await db.insert(entityFields).values({
          entityId,
          fieldName,
          fieldValue: String(fieldValue),
        });
        fieldCount++;
      }
    }
  }

  // Link characters to factions via faction_affiliation field
  const factionNameToId: Record<string, string> = {};
  for (const e of entityRecords) {
    if (e.entityType === 'faction') {
      factionNameToId[e.name.toUpperCase()] = e.id;
      if (e.name.toUpperCase().startsWith('THE ')) {
        factionNameToId[e.name.toUpperCase().slice(4)] = e.id;
      }
    }
  }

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
      await db.insert(entityFactions).values({
        entityId,
        factionId: matchedFactionId,
        role: '',
      });
      factionLinkCount++;
    }
  }

  logger.debug('world_context', 'Faction links created', { factionLinkCount });

  // Map enriched fields to glyphs
  const glyphMap = enricher.mapGlyphsWithSourceFields(structuredFields);
  for (const [name, glyphTuples] of Object.entries(glyphMap)) {
    const entityId = entityNameToId[name];
    if (!entityId) continue;
    for (const [glyphId, sourceField] of glyphTuples) {
      await db.insert(entityGlyphs).values({
        entityId,
        glyphId,
        glyphDomain: 'enriched',
        sourceField,
      });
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

// ─── Stage 5: Threading ──────────────────────────────────────────────────────

/**
 * Stage 5: Threading — builds narrative threads (character arcs, plot lines).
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
export async function stageThreading(
  sourceId: string,
  scenes: SceneFrame[],
  entityRecords: EntityDbRecord[],
  pointRecords: PointDbRecord[],
  logger: PipelineLogger,
): Promise<void> {
  logger.info('threading', 'Building narrative threads', {
    sceneCount: scenes.length,
    entityCount: entityRecords.length,
  });
  logger.startTimer('threading');

  const charSceneCounts: Record<string, number> = {};
  for (const scene of scenes) {
    for (const c of scene.characters_present) {
      charSceneCounts[c] = (charSceneCounts[c] || 0) + 1;
    }
  }

  const sortedChars = Object.entries(charSceneCounts)
    .filter(([name]) => entityRecords.some((e) => e.name === name && e.entityType === 'character'))
    .sort((a, b) => b[1] - a[1]);

  const mainChars = sortedChars.slice(0, Math.min(sortedChars.length, 8));
  logger.debug('threading', 'Main characters selected', {
    mainChars: mainChars.map(([name, count]) => ({ name, sceneCount: count })),
  });

  const threadColors = [
    '#E63946', '#457B9D', '#2A9D8F', '#E9C46A',
    '#F4A261', '#264653', '#A8DADC', '#6D6875',
  ];

  const entityNameToId = await buildEntityNameMap(entityRecords);

  const scenePoints = pointRecords.filter((p) => p.pointType === 'scene');
  const beatPoints = pointRecords.filter((p) => p.pointType === 'beat' && p.grainLevel === 2);

  // Build a map from scenePoint.id → beats (in ordinal order) for fast lookup
  const beatsBySceneId = new Map<string, PointDbRecord[]>();
  for (const beat of beatPoints) {
    if (!beat.parentId) continue;
    if (!beatsBySceneId.has(beat.parentId)) beatsBySceneId.set(beat.parentId, []);
    beatsBySceneId.get(beat.parentId)!.push(beat);
  }

  let totalThreadPoints = 0;

  for (let ti = 0; ti < mainChars.length; ti++) {
    const [charName, totalAppearances] = mainChars[ti];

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

    for (let si = 0; si < scenes.length; si++) {
      const scene = scenes[si];
      if (!scene.characters_present.includes(charName)) continue;

      const scenePoint = scenePoints[si];
      if (!scenePoint) continue;

      const totalLines = scene.dialogue_lines.length || 1;
      const charLines = scene.dialogue_lines.filter(
        (dl) => dl.character.toUpperCase() === charName.toUpperCase(),
      ).length;
      const dialogueRatio = charLines / totalLines;

      // Presence boost: character mentioned in action/description text
      const actionText = (scene.action_description ?? '').toLowerCase();
      const presenceBoost = actionText.includes(charNameLower) ? 0.2 : 0;

      // Importance boost: first or last scene in the story
      const importanceBoost = si === 0 || si === scenes.length - 1 ? 0.1 : 0;

      const intensity = Math.min(1.0, Math.max(0.15, dialogueRatio + presenceBoost + importanceBoost));

      // Scene-level thread point (G1 macro resolution)
      await db.insert(threadPoints).values({
        threadId: thread.id,
        pointId: scenePoint.id,
        intensity,
        position: si,
      });
      totalThreadPoints++;

      // Beat-level thread points (G2 fine-grained resolution)
      const sceneBeats = beatsBySceneId.get(scenePoint.id) ?? [];
      const totalBeats = sceneBeats.length || 1;
      for (let bi = 0; bi < sceneBeats.length; bi++) {
        const beat = sceneBeats[bi];
        const prose = beat.prose ?? '';
        if (!prose.toLowerCase().includes(charNameLower)) continue;

        // Intensity: name mention density, scaled to [0.15, 1.0]
        const words = prose.split(/\s+/).length || 1;
        const mentions = (prose.toLowerCase().match(new RegExp(charNameLower.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), 'g')) ?? []).length;
        const beatIntensity = Math.min(1.0, Math.max(0.15, (mentions / words) * 50));

        // Decimal position: sceneIndex + fractional beat offset (interleaves within scene)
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
    threadCount: mainChars.length,
    totalThreadPoints,
    durationMs,
  });
}

// ─── Stage 6: Glyphing ──────────────────────────────────────────────────────

/**
 * Stage 6: Glyphing — maps enriched entity fields and scene signals to glyph tokens.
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

    // ── Helper: insert a single entity glyph ───────────────────────────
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

    // ── 1. Exact-match tables (hairLength, hairStyle, hairColor, build, skin, clothing, clothingStyle, era) ──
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

    // ── 2. Props exact-match ────────────────────────────────────────────
    for (const pf of fields.filter((f) => f.fieldName === 'props' && f.fieldValue)) {
      for (const prop of pf.fieldValue!.split(', ')) {
        const glyph = PROP_GLYPH[prop.toLowerCase().trim()];
        if (glyph) await insertEntityGlyph(glyph, 'prop', 'props');
      }
    }

    // ── 3. Build text bags for keyword scanning ─────────────────────────
    const fieldMap: Record<string, string> = {};
    for (const f of fields) { if (f.fieldValue) fieldMap[f.fieldName] = f.fieldValue; }

    const descText = [fieldMap['body'], fieldMap['posture'], fieldMap['appearance'], fieldMap['description']]
      .filter(Boolean).join(' ');
    const clothingText = [fieldMap['clothing'], fieldMap['appearance'], fieldMap['description']]
      .filter(Boolean).join(' ');
    const propsText = fieldMap['props'] ?? '';
    const voiceText = [fieldMap['voice'], fieldMap['dialogue'], descText].filter(Boolean).join(' ');

    // ── 4. Posture ──────────────────────────────────────────────────────
    if (descText) {
      const g = findKeyword(descText, POSTURE_GLYPH);
      if (g) await insertEntityGlyph(g, 'posture', 'body');
    }

    // ── 5. Material ─────────────────────────────────────────────────────
    const materialText = `${clothingText} ${propsText}`.trim();
    if (materialText) {
      const g = findKeyword(materialText, MATERIAL_MAP);
      if (g) await insertEntityGlyph(g, 'material', 'clothing');
    }

    // ── 6. Vocal tone + pace ────────────────────────────────────────────
    if (voiceText) {
      const tone = findKeyword(voiceText, VOCAL_TONE_MAP);
      if (tone) await insertEntityGlyph(tone, 'vocal_tone', 'voice');
      const pace = findKeyword(voiceText, VOCAL_PACE_MAP);
      if (pace) await insertEntityGlyph(pace, 'vocal_pace', 'voice');
    }

    // ── 7. Color (from appearance/body) ────────────────────────────────
    if (descText) {
      const g = findKeyword(descText, COLOR_GLYPH);
      if (g) await insertEntityGlyph(g, 'color', 'appearance');
    }

    // ── 8. Extended clothing maps ───────────────────────────────────────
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

  // ── Faction inheritance: copy clothing glyphs for bare characters ───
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

      // ── Multi-mood: insert up to 3 mood glyphs ───────────────────────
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

      // ── Action (first match from action_description) ─────────────────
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

      // ── Build full scene text for keyword scanning ────────────────────
      const dialogueText = (scene.dialogue_lines ?? []).map((dl: { text: string }) => dl.text).join(' ');
      const sceneFullText = `${scene.action_description} ${dialogueText}`;
      const moodText = scene.mood_keywords.join(' ');

      // ── Helper: insert a single point glyph ──────────────────────────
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

      // ── Scene event (from action_description) ────────────────────────
      const sceneEvent = findKeyword(sceneFullText, SCENE_EVENT_KEYWORDS);
      if (sceneEvent) await insertPointGlyph(sceneEvent, 'scene_event', 'action_description');

      // ── Dynamics + emotion (from full scene text) ─────────────────────
      const dynRel = findKeyword(sceneFullText, DYNAMICS_KEYWORDS);
      if (dynRel) await insertPointGlyph(dynRel, 'dynamics', 'action_description');
      const dynEmo = findKeyword(sceneFullText, DY_EMOTION_KEYWORDS);
      if (dynEmo) await insertPointGlyph(dynEmo, 'dynamics_emotion', 'action_description');

      // ── Scene intensity (from mood keywords) ──────────────────────────
      const intensity = findKeyword(`${sceneFullText} ${moodText}`, SCENE_INTENSITY_MAP);
      if (intensity) await insertPointGlyph(intensity, 'scene_intensity', 'mood_keywords');

      // ── Spatial position + focal anchor (from action) ─────────────────
      const spatialPos = findKeyword(sceneFullText, SPATIAL_POSITION_MAP);
      if (spatialPos) await insertPointGlyph(spatialPos, 'spatial_position', 'action_description');
      const spatialFocal = findKeyword(sceneFullText, SPATIAL_FOCAL_MAP);
      if (spatialFocal) await insertPointGlyph(spatialFocal, 'spatial_focal', 'action_description');

      // ── Narrative beat (position-based) ──────────────────────────────
      {
        const totalScenes = scenes.length;
        let beatGlyph: string;
        if (i === 0) {
          beatGlyph = '◈NRbSt';  // setup
        } else if (i === totalScenes - 1) {
          beatGlyph = '◈NRbCx';  // climax
        } else {
          // middle third = rising, otherwise fallback
          const mid = Math.floor(totalScenes / 3);
          beatGlyph = i <= mid ? '◈NRbRs' : '◈NRbFl';
        }
        // Also scan scene text for explicit beat keywords
        const textBeat = findKeyword(sceneFullText, NARRATIVE_BEAT_MAP);
        await insertPointGlyph(textBeat ?? beatGlyph, 'narrative_beat', 'action_description');
      }

      // ── Narrative scope (from location) ──────────────────────────────
      const scope = findKeyword(`${scene.location} ${sceneFullText}`, NARRATIVE_SCOPE_MAP);
      if (scope) await insertPointGlyph(scope, 'narrative_scope', 'location');

      // ── Lighting keywords (from full scene text) ──────────────────────
      const lightKw = findKeyword(sceneFullText, LIGHTING_KEYWORD_MAP);
      if (lightKw) await insertPointGlyph(lightKw, 'lighting_keyword', 'action_description');

      // ── Color accent (from full scene text) ───────────────────────────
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

// ─── Stage 7: Image Generation (fire-and-forget, post-enrichment) ───────────

/**
 * Stage 7: Image Generation — generates entity portraits + project cover.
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

  // Only generate portraits for entities whose fields are populated
  // (enrichment must have completed and saved fields to DB)
  const entitiesWithFields: EntityDbRecord[] = [];
  for (const entity of entityRecords) {
    const fieldRows = await db
      .select({ fieldName: entityFields.fieldName })
      .from(entityFields)
      .where(eq(entityFields.entityId, entity.id))
      .limit(1);
    if (fieldRows.length > 0) {
      entitiesWithFields.push(entity);
    } else {
      logger.info('image_generation', `Skipping ${entity.name} — no enriched fields yet`);
    }
  }

  const totalItems = entitiesWithFields.length + 1; // entities with fields + 1 cover

  // Generate entity portraits sequentially (Replicate rate limits)
  for (let i = 0; i < entitiesWithFields.length; i++) {
    const entity = entitiesWithFields[i];
    const progressPct = Math.round((i / totalItems) * 100);

    await updateJobProgress(jobId, progressPct, 'image_generation');

    try {
      // Use '2:3' as closest supported tall portrait ratio (2:5 not standard on Replicate)
      const result = await generateEntityPortrait(entity.id, sourceId, '2:3');
      results.push({ name: entity.name, status: 'success', imageUrl: result.imageUrl });
      logger.info('image_generation', `Portrait generated for ${entity.name}`, {
        entityId: entity.id,
        aspectRatio: '2:3',
        glyphCount: result.glyphCount,
      });
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      results.push({ name: entity.name, status: 'failed', error: msg });
      logger.warn('image_generation', `Portrait failed for ${entity.name}`, { error: msg });
    }
  }

  // Generate project cover
  const coverProgress = Math.round((entitiesWithFields.length / totalItems) * 100);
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

// ─── Main Handler (legacy — single phase, no confirmation gate) ──────────────

/**
 * Legacy handler — runs all stages in a single pass without entity confirmation.
 * Kept as fallback for unknown job names. New pipelines use Phase 1 + Phase 2.
 */
export async function handleBootstrap(bullJob: BullJob<BootstrapData>): Promise<void> {
  const { sourceId, jobId, projectId, projectTitle } = bullJob.data;
  const logger = new PipelineLogger(jobId);

  logger.info('pipeline', 'Starting full bootstrap pipeline', { sourceId, jobId, projectId });

  await db
    .update(jobs)
    .set({ status: 'running', updatedAt: new Date() })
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
            entityRecords = await stageExtractEntities(sourceId, scenes, rawText, projectTitle, logger, behaviorHints);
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

// ─── Phase 1 Handler (Ingest + Extract Entities → awaiting_confirmation) ─────

/**
 * Phase 1: Ingest source text → extract entities → pause for user confirmation.
 *
 * Pipeline flow: ingest → extract_entities → set job status to 'awaiting_confirmation'.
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
    .set({ status: 'running', updatedAt: new Date() })
    .where(eq(jobs.id, jobId));

  let cumulativeProgress = 0;

  try {
    // ── Stage 1: Ingest ───────────────────────────────────────────────────────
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

    // ── Stage 2: Extract Entities ─────────────────────────────────────────────
    await updateJobProgress(jobId, cumulativeProgress, 'extract_entities');
    await bullJob.updateProgress(cumulativeProgress);

    let entityRecords: EntityDbRecord[];

    try {
      entityRecords = await stageExtractEntities(sourceId, scenes, rawText, projectTitle, logger, behaviorHints);
      await logger.flush();
    } catch (stageErr) {
      const err = stageErr instanceof Error ? stageErr : new Error(String(stageErr));
      logger.error('extract_entities', 'Extract entities stage FAILED', err, { sourceId, sceneCount: scenes.length });
      await logger.flush();
      throw stageErr;
    }

    cumulativeProgress += PHASE1_STAGES[1].weight;

    logger.info('pipeline', 'Phase 1 complete — pausing for entity confirmation', {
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
          message: `Extracted ${entityRecords.length} entities — awaiting user confirmation`,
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

// ─── Phase 2 Handler (Points + Enrichment + Threading + Glyphing) ────────────

/**
 * Phase 2: Build point hierarchy → enrich entities via LLM → thread narrative arcs → map glyphs.
 *
 * Pipeline flow: extract_points → world_context (+ fire-and-forget image gen) → threading → glyphing → complete.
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
    .set({ status: 'running', progress: 0, updatedAt: new Date() })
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

    // ── Stage 3: Extract Points (moved from Phase 1 for faster entity review) ──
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

    // ── Stage 4: World Context ────────────────────────────────────────────────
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

    // ── Fire-and-forget image gen right after enrichment hydrates fields ──────
    // Entity fields are now in DB — launch portrait generation in parallel with
    // threading & glyphing so images render while the graph stages continue.
    const imageGenPromise = stageImageGeneration(sourceId, projectId, jobId, entityRecords, logger).catch((stageErr) => {
      const err = stageErr instanceof Error ? stageErr : new Error(String(stageErr));
      logger.warn('image_generation', 'Image generation failed (non-blocking)', { error: err.message });
      logger.flush();
    });

    // ── Stage 5: Threading ────────────────────────────────────────────────────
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

    // ── Stage 6: Glyphing ─────────────────────────────────────────────────────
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

    // Mark pipeline complete BEFORE image generation
    logger.info('pipeline', 'Phase 2 complete — bootstrap pipeline finished');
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

    // Image gen was already launched after world_context — no need to await it here,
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

// ─── Selective Re-run Support ─────────────────────────────────────────────────

export type RerunStage = 'extract' | 'enrich' | 'points' | 'world' | 'threads' | 'glyphs' | 'images' | 'all';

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
 * Selective Re-run — re-executes specific pipeline stages without full bootstrap.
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
    .set({ status: 'running', progress: 0, updatedAt: new Date() })
    .where(eq(jobs.id, jobId));

  const stageList: RerunStage[] = runAll
    ? ['extract', 'enrich', 'points', 'world', 'threads', 'glyphs', 'images']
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
    all: 'ingest',
  };

  try {
    let scenes: SceneFrame[] | null = null;
    let rawText: string | null = null;
    let cachedBehaviorHints: Map<string, BehaviorHints> | null = null;

    async function ensureIngest() {
      if (!scenes) {
        const result = await stageIngest(sourceId, logger);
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
            const { scenes: s, rawText: rt, behaviorHints: bh } = await ensureIngest();
            const [src] = await db.select({ projectId: sources.projectId }).from(sources).where(eq(sources.id, sourceId)).limit(1);
            const [proj] = await db.select({ name: projects.name }).from(projects).where(eq(projects.id, src.projectId)).limit(1);
            await stageExtractEntities(sourceId, s, rt, proj?.name, logger, bh);
            break;
          }
          case 'enrich':
          case 'world': {
            const { scenes: s, rawText: rt } = await ensureIngest();
            const entityRecords = await loadEntitiesForSource(sourceId);
            await stageWorldContext(sourceId, s, rt, entityRecords, logger);
            break;
          }
          case 'points': {
            // Wipe all existing points and related records for this source
            const existingPoints = await db
              .select({ id: points.id })
              .from(points)
              .where(eq(points.sourceId, sourceId));
            if (existingPoints.length > 0) {
              const pointIds = existingPoints.map((p) => p.id);
              await db.delete(pointCharacters).where(inArray(pointCharacters.pointId, pointIds));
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
            break;
          }
          case 'threads': {
            const { scenes: s } = await ensureIngest();
            const entityRecords = await loadEntitiesForSource(sourceId);
            const pointRecords = await loadPointsForSource(sourceId);
            await stageThreading(sourceId, s, entityRecords, pointRecords, logger);
            break;
          }
          case 'glyphs': {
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
