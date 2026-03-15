import type { Job as BullJob } from 'bullmq';
import { eq } from 'drizzle-orm';
import { db } from '../db/index.js';
import {
  jobs,
  sources,
  entities,
  entityFields,
  entityEvidence,
  entityAliases,
  entityRelationships,
  entityFactions,
  entityGlyphs,
  points,
  pointCharacters,
  frameComponents,
  pointGlyphs,
  worldContext,
  narrativeThreads,
  threadPoints,
} from '../db/schema.js';
import type { BootstrapStage } from '../types/index.js';
import { PipelineLogger } from '../lib/pipeline-logger.js';

// Context engine imports
import {
  parseScriptAuto,
  buildGraph,
  EntityEnricher,
  CompositionEngine,
  getGlyphChainFromResult,
  buildFramePrompt,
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
  PROP_GLYPH,
  ERA_GLYPH,
  ACTION_KEYWORDS,
} from '../context_engine/index.js';
import type { SceneFrame, ScriptFormat } from '../context_engine/index.js';
import { fastExtractEntities } from '../context_engine/extraction/fast-extract.js';

interface BootstrapData {
  sourceId: string;
  jobId: string;
  projectId: string;
  projectTitle?: string;
}

interface BootstrapPhase2Data extends BootstrapData {
  /** Entity IDs confirmed by the user (already in DB). */
  entityIds: string[];
}

const STAGES: { name: BootstrapStage; weight: number }[] = [
  { name: 'ingest', weight: 10 },
  { name: 'extract_entities', weight: 25 },
  { name: 'extract_points', weight: 25 },
  { name: 'world_context', weight: 15 },
  { name: 'threading', weight: 15 },
  { name: 'glyphing', weight: 10 },
];

const PHASE1_STAGES: { name: BootstrapStage; weight: number }[] = [
  { name: 'ingest', weight: 30 },
  { name: 'extract_entities', weight: 70 },
];

const PHASE2_STAGES: { name: BootstrapStage; weight: number }[] = [
  { name: 'extract_points', weight: 30 },
  { name: 'world_context', weight: 25 },
  { name: 'threading', weight: 25 },
  { name: 'glyphing', weight: 20 },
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

/** Map scene-parser SceneFrame fields to auto-prompter SceneFrame shape. */
function toAutoPrompterScene(sf: SceneFrame) {
  return {
    sceneNumber: sf.scene_number,
    sceneHeading: sf.scene_heading,
    intExt: sf.int_ext,
    location: sf.location,
    timeOfDay: sf.time_of_day,
    actionDescription: sf.action_description,
    charactersPresent: sf.characters_present,
    dialogueLines: sf.dialogue_lines.map((dl) => ({
      character: dl.character,
      text: dl.text,
    })),
    moodKeywords: sf.mood_keywords,
  };
}

// ─── Stage 1: Ingest ─────────────────────────────────────────────────────────

async function stageIngest(
  sourceId: string,
  logger: PipelineLogger,
): Promise<{ format: ScriptFormat; scenes: SceneFrame[]; rawText: string }> {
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

  const [format, scenes] = parseScriptAuto(rawText);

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

  return { format, scenes, rawText };
}

// ─── Stage 2: Extract Entities ───────────────────────────────────────────────

interface EntityDbRecord {
  id: string;
  name: string;
  entityType: string;
}

async function stageExtractEntities(
  sourceId: string,
  scenes: SceneFrame[],
  rawText: string,
  projectTitle: string | undefined,
  logger: PipelineLogger,
): Promise<EntityDbRecord[]> {
  logger.info('extract_entities', 'Starting fast extraction (SP1 path)', {
    sceneCount: scenes.length,
    projectTitle,
  });
  logger.startTimer('extract_entities');

  const fastEntities = fastExtractEntities(scenes, rawText, projectTitle);
  logger.info('extract_entities', 'Fast extract complete', {
    candidateCount: fastEntities.length,
    candidates: fastEntities.map((e) => ({ name: e.name, type: e.suggestedType, mentions: e.mentionCount })),
  });

  const entityRecords: EntityDbRecord[] = [];
  const entityNameToId: Record<string, string> = {};

  for (const fe of fastEntities) {
    const validTypes = ['character', 'location', 'faction', 'prop', 'world'] as const;
    const entityType = validTypes.includes(fe.suggestedType as typeof validTypes[number])
      ? (fe.suggestedType as typeof validTypes[number])
      : 'character';

    const [inserted] = await db
      .insert(entities)
      .values({
        sourceId,
        name: fe.name,
        entityType,
        mentionCount: fe.mentionCount,
        confidence: fe.confidence,
        isNoise: false,
      })
      .returning({ id: entities.id });

    entityNameToId[fe.name] = inserted.id;
    entityRecords.push({ id: inserted.id, name: fe.name, entityType });

    // Persist evidence per scene
    for (const sceneNum of fe.scenes) {
      const scene = scenes.find((s) => s.scene_number === sceneNum);
      if (scene) {
        await db.insert(entityEvidence).values({
          entityId: inserted.id,
          sceneNumber: sceneNum,
          mentionText: fe.name,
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

  // Persist co-occurrence relationships from graph
  const graph = buildGraph(scenes);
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

interface PointDbRecord {
  id: string;
  pointClass: 'coarse' | 'grain';
  pointType: string | null;
  title: string | null;
  ordinal: number | null;
}

async function stageExtractPoints(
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

    // Create beat-level grain points (G2) — one per significant dialogue exchange
    const dialogueChunks = chunkDialogue(scene.dialogue_lines, 5);
    beatCount += dialogueChunks.length;
    for (let b = 0; b < dialogueChunks.length; b++) {
      const chunk = dialogueChunks[b];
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
          summary: chunk.map((dl) => `${dl.character}: ${dl.text.slice(0, 60)}`).join(' | '),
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
      });
    }

    // Create frame-level grain points (G3) — one per scene for visual composition
    const frameTitle = `Frame ${i + 1}`;
    const frameBreadcrumb = `${breadcrumb}/${frameTitle}`;

    const [framePoint] = await db
      .insert(points)
      .values({
        sourceId,
        parentId: scenePoint.id,
        pointClass: 'grain',
        pointType: 'frame',
        grainLevel: 3,
        title: frameTitle,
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

// ─── Stage 4: World Context ──────────────────────────────────────────────────

async function stageWorldContext(
  sourceId: string,
  scenes: SceneFrame[],
  rawText: string,
  entityRecords: EntityDbRecord[],
  logger: PipelineLogger,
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
  const entityProfiles = enricher.extractEntities(rawText, scenes);
  logger.debug('world_context', 'Entity profiles extracted', {
    profileCount: Object.keys(entityProfiles).length,
  });

  // Step 2: Build world context — single LLM call
  logger.info('world_context', 'Calling Grok: buildWorldContext');
  const t0 = Date.now();
  const wc = await enricher.buildWorldContext(rawText);
  logger.debug('world_context', 'Grok buildWorldContext returned', {
    responseTimeMs: Date.now() - t0,
    fields: Object.keys(wc as unknown as Record<string, unknown>).filter((k) => (wc as unknown as Record<string, unknown>)[k]),
  });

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

async function stageThreading(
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

    for (let si = 0; si < scenes.length; si++) {
      const scene = scenes[si];
      if (!scene.characters_present.includes(charName)) continue;

      const scenePoint = scenePoints[si];
      if (!scenePoint) continue;

      const totalLines = scene.dialogue_lines.length || 1;
      const charLines = scene.dialogue_lines.filter(
        (dl) => dl.character.toUpperCase() === charName.toUpperCase(),
      ).length;
      const intensity = Math.max(0.1, charLines / totalLines);

      await db.insert(threadPoints).values({
        threadId: thread.id,
        pointId: scenePoint.id,
        intensity,
        position: si,
      });
      totalThreadPoints++;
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

  for (const entityRec of entityRecords) {
    const fields = await db
      .select()
      .from(entityFields)
      .where(eq(entityFields.entityId, entityRec.id));

    for (const field of fields) {
      const table = glyphTables[field.fieldName];
      if (!table || !field.fieldValue) continue;

      const values = field.fieldValue.split(', ');
      for (const val of values) {
        const lowerVal = val.toLowerCase().trim();
        const glyph = table[lowerVal];
        if (glyph) {
          await db.insert(entityGlyphs).values({
            entityId: entityRec.id,
            glyphId: glyph,
            glyphDomain: field.fieldName,
            sourceField: field.fieldName,
          });
          entityGlyphCount++;
        }
      }
    }

    const propFields = fields.filter((f) => f.fieldName === 'props' && f.fieldValue);
    for (const pf of propFields) {
      const propValues = pf.fieldValue!.split(', ');
      for (const prop of propValues) {
        const glyph = PROP_GLYPH[prop.toLowerCase().trim()];
        if (glyph) {
          await db.insert(entityGlyphs).values({
            entityId: entityRec.id,
            glyphId: glyph,
            glyphDomain: 'prop',
            sourceField: 'props',
          });
          entityGlyphCount++;
        }
      }
    }
  }

  logger.debug('glyphing', 'Entity field glyphs mapped', { entityGlyphCount });

  // Run composition engine on each scene and persist point glyphs
  const compositionEngine = new CompositionEngine();
  const scenePoints = pointRecords.filter((p) => p.pointType === 'scene');
  const framePoints = pointRecords.filter((p) => p.pointType === 'frame');
  let pointGlyphCount = 0;

  for (let i = 0; i < scenes.length; i++) {
    const compResult = compositionEngine.inferComposition(scenes[i], scenes, i);
    const glyphChain = getGlyphChainFromResult(compResult);

    const framePoint = framePoints[i];
    if (framePoint && glyphChain) {
      for (const [field, value] of Object.entries(compResult)) {
        if (value) {
          await db.insert(pointGlyphs).values({
            pointId: framePoint.id,
            glyphId: value,
            glyphDomain: 'composition',
            sourceField: field,
          });
          pointGlyphCount++;
        }
      }
    }

    const scenePoint = scenePoints[i];
    if (scenePoint) {
      const scene = scenes[i];

      const locLower = scene.location.toLowerCase();
      for (const [keyword, glyph] of Object.entries(ENV_GLYPH)) {
        if (locLower.includes(keyword)) {
          await db.insert(pointGlyphs).values({
            pointId: scenePoint.id,
            glyphId: glyph,
            glyphDomain: 'environment',
            sourceField: 'location',
          });
          pointGlyphCount++;
          break;
        }
      }

      const timeGlyph = TIME_GLYPH[scene.time_of_day];
      if (timeGlyph) {
        await db.insert(pointGlyphs).values({
          pointId: scenePoint.id,
          glyphId: timeGlyph,
          glyphDomain: 'time',
          sourceField: 'time_of_day',
        });
        pointGlyphCount++;
      }

      const primaryMood = scene.mood_keywords[0];
      if (primaryMood) {
        const moodGlyph = MOOD_GLYPH[primaryMood];
        if (moodGlyph) {
          await db.insert(pointGlyphs).values({
            pointId: scenePoint.id,
            glyphId: moodGlyph,
            glyphDomain: 'mood',
            sourceField: 'mood_keywords',
          });
          pointGlyphCount++;
        }
      }

      const actionLower = scene.action_description.toLowerCase();
      for (const [keyword, glyph] of Object.entries(ACTION_KEYWORDS)) {
        if (actionLower.includes(keyword)) {
          await db.insert(pointGlyphs).values({
            pointId: scenePoint.id,
            glyphId: glyph,
            glyphDomain: 'action',
            sourceField: 'action_description',
          });
          pointGlyphCount++;
          break;
        }
      }
    }
  }

  const durationMs = logger.endTimer('glyphing');
  logger.info('glyphing', 'Glyphing stage complete', {
    entityGlyphCount,
    pointGlyphCount,
    sceneCount: scenes.length,
    durationMs,
  });
}

// ─── Main Handler (legacy — single phase) ────────────────────────────────────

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
            break;
          }
          case 'extract_entities': {
            entityRecords = await stageExtractEntities(sourceId, scenes, rawText, projectTitle, logger);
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

// ─── Phase 1 Handler (Ingest + Extract Entities → Pause) ─────────────────────

export async function handleBootstrapPhase1(bullJob: BullJob<BootstrapData>): Promise<void> {
  const { sourceId, jobId, projectId, projectTitle } = bullJob.data;
  const logger = new PipelineLogger(jobId);

  logger.info('pipeline', 'Starting Phase 1 (ingest + extract_entities)', {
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

    try {
      const result = await stageIngest(sourceId, logger);
      scenes = result.scenes;
      rawText = result.rawText;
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
      entityRecords = await stageExtractEntities(sourceId, scenes, rawText, projectTitle, logger);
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

// ─── Phase 2 Handler (Points + World Context + Threading + Glyphing) ─────────

export async function handleBootstrapPhase2(bullJob: BullJob<BootstrapPhase2Data>): Promise<void> {
  const { sourceId, jobId, projectId, entityIds } = bullJob.data;
  const logger = new PipelineLogger(jobId);

  logger.info('pipeline', 'Starting Phase 2 (points + world + threading + glyphing)', {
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

    // ── Stage 3: Extract Points ───────────────────────────────────────────────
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
      await stageWorldContext(sourceId, scenes, rawText, entityRecords, logger);
      await logger.flush();
    } catch (stageErr) {
      const err = stageErr instanceof Error ? stageErr : new Error(String(stageErr));
      logger.error('world_context', 'World context stage FAILED', err, { sourceId });
      await logger.flush();
      throw stageErr;
    }
    cumulativeProgress += PHASE2_STAGES[1].weight;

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

    // Mark complete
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
