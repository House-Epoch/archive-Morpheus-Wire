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

// Pipeline imports
import { parseScriptAuto } from '../pipeline/scene-parser.js';
import type { SceneFrame, ScriptFormat } from '../pipeline/scene-parser.js';
import { extractAllEntities } from '../pipeline/entity-extractor.js';
import { runResolve } from '../pipeline/resolve-pipeline.js';
import type { EntityCandidate } from '../pipeline/resolve-pipeline.js';
import { buildGraph } from '../pipeline/graph-builder.js';
import { EntityEnricher } from '../pipeline/entity-enricher.js';
import { CompositionEngine, getGlyphChainFromResult } from '../pipeline/composition-engine.js';
import {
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
} from '../pipeline/auto-prompter.js';

interface BootstrapData {
  sourceId: string;
  jobId: string;
  projectId: string;
}

const STAGES: { name: BootstrapStage; weight: number }[] = [
  { name: 'ingest', weight: 10 },
  { name: 'extract_entities', weight: 25 },
  { name: 'extract_points', weight: 25 },
  { name: 'world_context', weight: 15 },
  { name: 'threading', weight: 15 },
  { name: 'glyphing', weight: 10 },
];

// ─── Helpers ──────────────────────────────────────────────────────────────────

async function updateJobProgress(
  jobId: string,
  progress: number,
  stage: BootstrapStage,
): Promise<void> {
  await db
    .update(jobs)
    .set({
      progress,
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
): Promise<{ format: ScriptFormat; scenes: SceneFrame[]; rawText: string }> {
  console.log(`[Bootstrap:ingest] Reading source rawText...`);

  const [source] = await db
    .select({ rawText: sources.rawText })
    .from(sources)
    .where(eq(sources.id, sourceId))
    .limit(1);

  if (!source?.rawText) {
    throw new Error(`Source ${sourceId} has no rawText`);
  }

  const rawText = source.rawText;
  const [format, scenes] = parseScriptAuto(rawText);

  console.log(`[Bootstrap:ingest] Detected format="${format}", parsed ${scenes.length} scenes`);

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
): Promise<EntityDbRecord[]> {
  console.log(`[Bootstrap:extract_entities] Extracting entities...`);

  // Collect all characters and locations from parsed scenes
  const allChars = new Set<string>();
  const allLocations = new Set<string>();
  for (const scene of scenes) {
    for (const c of scene.characters_present) allChars.add(c);
    if (scene.location) allLocations.add(scene.location);
  }

  // Extract entity fields using keyword analysis
  const entityFieldsMap = extractAllEntities(
    rawText,
    [...allChars],
    [...allLocations],
  );

  // Build candidates for resolve pipeline
  const mentionCounts: Record<string, number> = {};
  const mentionContexts: Record<string, string[]> = {};
  for (const scene of scenes) {
    for (const c of scene.characters_present) {
      mentionCounts[c] = (mentionCounts[c] || 0) + 1;
      if (!mentionContexts[c]) mentionContexts[c] = [];
      mentionContexts[c].push(scene.action_description.slice(0, 200));
    }
    if (scene.location) {
      mentionCounts[scene.location] = (mentionCounts[scene.location] || 0) + 1;
      if (!mentionContexts[scene.location]) mentionContexts[scene.location] = [];
      mentionContexts[scene.location].push(scene.action_description.slice(0, 200));
    }
  }

  const candidates: EntityCandidate[] = Object.keys(entityFieldsMap).map((name) => ({
    name,
    mentionCount: mentionCounts[name] || 1,
    contexts: mentionContexts[name] || [],
    entityType: entityFieldsMap[name].entityType || 'unknown',
  }));

  // Run resolve pipeline: scoring, noise filtering, alias detection
  const resolveResult = runResolve(candidates, rawText);
  console.log(
    `[Bootstrap:extract_entities] Resolve: ${resolveResult.confirmed.length} confirmed, ` +
    `${resolveResult.noise.length} noise, ${resolveResult.aliases.length} alias groups`,
  );

  // Build entity graph for relationships
  const graph = buildGraph(scenes as any);

  // Persist confirmed entities
  const entityRecords: EntityDbRecord[] = [];
  const entityNameToId: Record<string, string> = {};

  for (const scored of resolveResult.confirmed) {
    const validTypes = ['character', 'location', 'faction', 'prop', 'world'] as const;
    const entityType = validTypes.includes(scored.deducedType as typeof validTypes[number])
      ? (scored.deducedType as typeof validTypes[number])
      : 'character';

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

    // Persist entity fields from extractor
    const fields = entityFieldsMap[scored.name];
    if (fields) {
      const fieldEntries = Object.entries(fields).filter(
        ([k, v]) =>
          v != null &&
          k !== 'name' &&
          k !== 'entityType' &&
          k !== 'rawDescription' &&
          (typeof v !== 'object' || (Array.isArray(v) && v.length > 0)),
      );

      for (const [fieldName, fieldValue] of fieldEntries) {
        const val = Array.isArray(fieldValue) ? fieldValue.join(', ') : String(fieldValue);
        if (val) {
          await db.insert(entityFields).values({
            entityId: inserted.id,
            fieldName,
            fieldValue: val,
          });
        }
      }
    }

    // Persist evidence (mentions per scene)
    for (const scene of scenes) {
      const isPresent =
        scene.characters_present.includes(scored.name) ||
        scene.location === scored.name;
      if (isPresent) {
        await db.insert(entityEvidence).values({
          entityId: inserted.id,
          sceneNumber: scene.scene_number,
          mentionText: scored.name,
          contextWindow: scene.action_description.slice(0, 300),
        });
      }
    }
  }

  // Persist aliases
  for (const group of resolveResult.aliases) {
    const canonicalId = entityNameToId[group.canonical];
    if (!canonicalId) continue;
    for (const alias of group.aliases) {
      await db.insert(entityAliases).values({
        entityId: canonicalId,
        aliasName: alias,
      });
    }
  }

  // Persist relationships from graph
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

  console.log(`[Bootstrap:extract_entities] Persisted ${entityRecords.length} entities`);
  return entityRecords;
}

// ─── Stage 3: Extract Points ─────────────────────────────────────────────────

interface PointDbRecord {
  id: string;
  pointClass: 'tier' | 'grain';
  pointType: string | null;
  title: string | null;
  ordinal: number | null;
}

async function stageExtractPoints(
  sourceId: string,
  scenes: SceneFrame[],
  entityRecords: EntityDbRecord[],
): Promise<PointDbRecord[]> {
  console.log(`[Bootstrap:extract_points] Building point hierarchy from ${scenes.length} scenes...`);

  const pointRecords: PointDbRecord[] = [];
  const entityNameToId: Record<string, string> = {};
  for (const e of entityRecords) entityNameToId[e.name] = e.id;

  // Create top-level T3 tier point for the project
  const [t3Point] = await db
    .insert(points)
    .values({
      sourceId,
      parentId: null,
      pointClass: 'tier',
      pointType: 'feature',
      tierLevel: 3,
      title: 'Project Root',
      ordinal: 0,
      breadcrumb: '/Project Root',
    })
    .returning();

  pointRecords.push({
    id: t3Point.id,
    pointClass: 'tier',
    pointType: 'feature',
    title: 'Project Root',
    ordinal: 0,
  });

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

    // Action component
    if (scene.action_description) {
      await db.insert(frameComponents).values({
        framePointId: framePoint.id,
        componentType: 'action',
        content: scene.action_description,
        ordinal: compOrdinal++,
      });
    }

    // Dialogue components
    for (const dl of scene.dialogue_lines) {
      await db.insert(frameComponents).values({
        framePointId: framePoint.id,
        componentType: 'dialogue',
        content: dl.text,
        speaker: dl.character,
        ordinal: compOrdinal++,
      });
    }

    // Visual component (mood + location context)
    const visualContext = [
      scene.int_ext,
      scene.location,
      scene.time_of_day,
      ...scene.mood_keywords,
    ]
      .filter(Boolean)
      .join(' | ');

    if (visualContext) {
      await db.insert(frameComponents).values({
        framePointId: framePoint.id,
        componentType: 'visual',
        content: visualContext,
        ordinal: compOrdinal++,
      });
    }
  }

  console.log(`[Bootstrap:extract_points] Persisted ${pointRecords.length} points`);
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
): Promise<void> {
  const apiKey = process.env.XAI_API_KEY;
  if (!apiKey) {
    console.log(`[Bootstrap:world_context] XAI_API_KEY not set — skipping enrichment`);
    return;
  }

  console.log(`[Bootstrap:world_context] Running entity enrichment via Grok...`);

  const enricher = new EntityEnricher(apiKey);

  // Map scenes to enricher's SceneFrame shape
  const enricherScenes = scenes.map((sf) => ({
    scene_number: sf.scene_number,
    scene_heading: sf.scene_heading,
    location: sf.location,
    time_of_day: sf.time_of_day,
    int_ext: sf.int_ext,
    characters_present: sf.characters_present,
    dialogue_lines: sf.dialogue_lines.map((dl) => ({
      speaker: dl.character,
      text: dl.text,
      offset: dl.offset,
    })),
    action_description: sf.action_description,
    mood_keywords: sf.mood_keywords,
    offset: sf.offset,
  }));

  // Run full enrichment pipeline (extract -> world context -> synthesize -> glyph)
  const enriched = await enricher.enrich(rawText, enricherScenes);

  // Extract world context from the first enriched entity's evidence or build separately
  // The enricher builds world context internally; we call buildWorldContext separately to persist
  const wc = await enricher.buildWorldContext(rawText);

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
    rawJson: wc as unknown as Record<string, unknown>,
  });

  console.log(`[Bootstrap:world_context] World context persisted`);

  // Update entity fields with structured fields from enrichment
  const entityNameToId: Record<string, string> = {};
  for (const e of entityRecords) entityNameToId[e.name] = e.id;

  for (const [name, enrichedEntity] of Object.entries(enriched)) {
    const entityId = entityNameToId[name];
    if (!entityId) continue;

    // Persist structured fields (body, head_face, clothing, posture, etc.)
    for (const [fieldName, fieldValue] of Object.entries(enrichedEntity.structuredFields)) {
      if (fieldValue) {
        await db.insert(entityFields).values({
          entityId,
          fieldName: `enriched_${fieldName}`,
          fieldValue: String(fieldValue),
        });
      }
    }
  }

  console.log(
    `[Bootstrap:world_context] Enriched ${Object.keys(enriched).length} entities with structured fields`,
  );
}

// ─── Stage 5: Threading ──────────────────────────────────────────────────────

async function stageThreading(
  sourceId: string,
  scenes: SceneFrame[],
  entityRecords: EntityDbRecord[],
  pointRecords: PointDbRecord[],
): Promise<void> {
  console.log(`[Bootstrap:threading] Building narrative threads...`);

  // Identify main characters (those with enough scene appearances)
  const charSceneCounts: Record<string, number> = {};
  for (const scene of scenes) {
    for (const c of scene.characters_present) {
      charSceneCounts[c] = (charSceneCounts[c] || 0) + 1;
    }
  }

  // Main characters appear in at least 3 scenes or top 5 by appearances
  const sortedChars = Object.entries(charSceneCounts)
    .filter(([name]) => entityRecords.some((e) => e.name === name && e.entityType === 'character'))
    .sort((a, b) => b[1] - a[1]);

  const mainChars = sortedChars.slice(0, Math.min(sortedChars.length, 8));

  // Color palette for threads
  const threadColors = [
    '#E63946', '#457B9D', '#2A9D8F', '#E9C46A',
    '#F4A261', '#264653', '#A8DADC', '#6D6875',
  ];

  const entityNameToId: Record<string, string> = {};
  for (const e of entityRecords) entityNameToId[e.name] = e.id;

  // Get scene-level point records for linking
  const scenePoints = pointRecords.filter((p) => p.pointType === 'scene');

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

    // Link scene points where this character appears, with intensity based on importance
    for (let si = 0; si < scenes.length; si++) {
      const scene = scenes[si];
      if (!scene.characters_present.includes(charName)) continue;

      const scenePoint = scenePoints[si];
      if (!scenePoint) continue;

      // Intensity: fraction of dialogue lines spoken by this character in the scene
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
    }
  }

  console.log(`[Bootstrap:threading] Created ${mainChars.length} narrative threads`);
}

// ─── Stage 6: Glyphing ──────────────────────────────────────────────────────

async function stageGlyphing(
  sourceId: string,
  scenes: SceneFrame[],
  entityRecords: EntityDbRecord[],
  pointRecords: PointDbRecord[],
): Promise<void> {
  console.log(`[Bootstrap:glyphing] Mapping entities and scenes to glyphs...`);

  const entityNameToId: Record<string, string> = {};
  for (const e of entityRecords) entityNameToId[e.name] = e.id;

  // Build glyph tables map for entity field -> glyph lookups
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

  // Map entity fields to glyphs
  for (const entityRec of entityRecords) {
    // Read the entity's fields from DB
    const fields = await db
      .select()
      .from(entityFields)
      .where(eq(entityFields.entityId, entityRec.id));

    for (const field of fields) {
      const table = glyphTables[field.fieldName];
      if (!table || !field.fieldValue) continue;

      // Look up each value in the glyph table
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
        }
      }
    }

    // Also check props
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
        }
      }
    }
  }

  console.log(`[Bootstrap:glyphing] Entity glyphs mapped`);

  // Run composition engine on each scene and persist point glyphs
  const compositionEngine = new CompositionEngine();
  const scenePoints = pointRecords.filter((p) => p.pointType === 'scene');
  const framePoints = pointRecords.filter((p) => p.pointType === 'frame');

  // Map scenes for composition engine (uses its own SceneFrame shape)
  const compScenes = scenes.map((sf) => ({
    scene_number: sf.scene_number,
    scene_heading: sf.scene_heading,
    location: sf.location,
    time_of_day: sf.time_of_day,
    int_ext: sf.int_ext,
    characters_present: sf.characters_present,
    dialogue_lines: sf.dialogue_lines.map((dl) => ({
      speaker: dl.character,
      text: dl.text,
      offset: dl.offset,
    })),
    action_description: sf.action_description,
    mood_keywords: sf.mood_keywords,
    offset: sf.offset,
  }));

  for (let i = 0; i < scenes.length; i++) {
    const compResult = compositionEngine.inferComposition(
      compScenes[i] as any,
      compScenes as any[],
      i,
    );
    const glyphChain = getGlyphChainFromResult(compResult);

    // Persist composition glyphs to the frame point
    const framePoint = framePoints[i];
    if (framePoint && glyphChain) {
      // Store individual composition glyphs
      for (const [field, value] of Object.entries(compResult)) {
        if (value) {
          await db.insert(pointGlyphs).values({
            pointId: framePoint.id,
            glyphId: value,
            glyphDomain: 'composition',
            sourceField: field,
          });
        }
      }
    }

    // Also add environment/mood/time glyphs to the scene point
    const scenePoint = scenePoints[i];
    if (scenePoint) {
      const scene = scenes[i];

      // Environment glyph
      const locLower = scene.location.toLowerCase();
      for (const [keyword, glyph] of Object.entries(ENV_GLYPH)) {
        if (locLower.includes(keyword)) {
          await db.insert(pointGlyphs).values({
            pointId: scenePoint.id,
            glyphId: glyph,
            glyphDomain: 'environment',
            sourceField: 'location',
          });
          break;
        }
      }

      // Time glyph
      const timeGlyph = TIME_GLYPH[scene.time_of_day];
      if (timeGlyph) {
        await db.insert(pointGlyphs).values({
          pointId: scenePoint.id,
          glyphId: timeGlyph,
          glyphDomain: 'time',
          sourceField: 'time_of_day',
        });
      }

      // Mood glyph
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
        }
      }

      // Action glyphs
      const actionLower = scene.action_description.toLowerCase();
      for (const [keyword, glyph] of Object.entries(ACTION_KEYWORDS)) {
        if (actionLower.includes(keyword)) {
          await db.insert(pointGlyphs).values({
            pointId: scenePoint.id,
            glyphId: glyph,
            glyphDomain: 'action',
            sourceField: 'action_description',
          });
          break; // one action glyph per scene
        }
      }
    }
  }

  console.log(`[Bootstrap:glyphing] Point glyphs persisted for ${scenes.length} scenes`);
}

// ─── Main Handler ────────────────────────────────────────────────────────────

export async function handleBootstrap(bullJob: BullJob<BootstrapData>): Promise<void> {
  const { sourceId, jobId, projectId } = bullJob.data;

  console.log(`[Bootstrap] Starting pipeline for source=${sourceId}, job=${jobId}`);

  await db
    .update(jobs)
    .set({ status: 'running', updatedAt: new Date() })
    .where(eq(jobs.id, jobId));

  let cumulativeProgress = 0;

  // Shared state across stages
  let scenes: SceneFrame[] = [];
  let rawText = '';
  let entityRecords: EntityDbRecord[] = [];
  let pointRecords: PointDbRecord[] = [];

  try {
    for (const stage of STAGES) {
      await updateJobProgress(jobId, cumulativeProgress, stage.name);
      await bullJob.updateProgress(cumulativeProgress);

      switch (stage.name) {
        case 'ingest': {
          const result = await stageIngest(sourceId);
          scenes = result.scenes;
          rawText = result.rawText;
          break;
        }
        case 'extract_entities': {
          entityRecords = await stageExtractEntities(sourceId, scenes, rawText);
          break;
        }
        case 'extract_points': {
          pointRecords = await stageExtractPoints(sourceId, scenes, entityRecords);
          break;
        }
        case 'world_context': {
          await stageWorldContext(sourceId, scenes, rawText, entityRecords);
          break;
        }
        case 'threading': {
          await stageThreading(sourceId, scenes, entityRecords, pointRecords);
          break;
        }
        case 'glyphing': {
          await stageGlyphing(sourceId, scenes, entityRecords, pointRecords);
          break;
        }
      }

      console.log(`[Bootstrap] Stage "${stage.name}" complete for source=${sourceId}`);
      cumulativeProgress += stage.weight;
    }

    // Mark complete
    await db
      .update(jobs)
      .set({
        status: 'completed',
        progress: 100,
        result: { stage: 'complete', message: 'Bootstrap pipeline finished' },
        updatedAt: new Date(),
      })
      .where(eq(jobs.id, jobId));

    await bullJob.updateProgress(100);
    console.log(`[Bootstrap] Pipeline complete for source=${sourceId}`);
  } catch (err) {
    const errorMessage = err instanceof Error ? err.message : String(err);

    await db
      .update(jobs)
      .set({
        status: 'failed',
        error: errorMessage,
        updatedAt: new Date(),
      })
      .where(eq(jobs.id, jobId));

    throw err;
  }
}
