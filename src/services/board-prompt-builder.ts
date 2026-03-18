/**
 * Board Prompt Builder — Composes image generation prompts from point context.
 *
 * Loads point records, entity fields, composition data, and media style
 * to produce structured BoardPrompt objects ready for image generation.
 *
 * Uses patterns from image-generator.ts (natural language assembly) and
 * auto-prompter.ts (media style presets, glyph suffix).
 */

import { eq, inArray } from 'drizzle-orm';
import { db } from '../db/index.js';
import {
  points,
  frameComponents,
  entities,
  entityFields,
  pointEntityPresence,
  sources,
  projects,
} from '../db/schema.js';
import { set_media_type } from '../context_engine/glyphs/auto-prompter.js';
import { PROMPT_SUFFIX } from '../context_engine/glyphs/library.js';

// ═══════════════════════════════════════════════════════════════════════
// PUBLIC INTERFACE
// ═══════════════════════════════════════════════════════════════════════

export interface BoardPrompt {
  /** The full generation prompt */
  prompt: string;
  /** What to avoid */
  negativePrompt: string;
  /** Entity tags present in scene */
  subjects: string[];
  /** Location tag or name */
  location: string | null;
  /** Composition data extracted from frame components */
  composition: {
    shotType: string;
    angle: string;
    movement: string;
  } | null;
  /** Media type style prefix (live_action, anime, etc.) */
  stylePrefix: string;
}

const DEFAULT_NEGATIVE = 'no text, no labels, no watermarks, no tags, no UI elements';

// ═══════════════════════════════════════════════════════════════════════
// INTERNAL HELPERS
// ═══════════════════════════════════════════════════════════════════════

/** Load field name→value map for an entity. */
async function loadEntityFieldMap(entityId: string): Promise<Record<string, string>> {
  const rows = await db
    .select({ fieldName: entityFields.fieldName, fieldValue: entityFields.fieldValue })
    .from(entityFields)
    .where(eq(entityFields.entityId, entityId));

  const map: Record<string, string> = {};
  for (const row of rows) {
    if (row.fieldValue) map[row.fieldName] = row.fieldValue;
  }
  return map;
}

/** Load project media style via point → source → project chain. */
async function loadMediaStyle(sourceId: string): Promise<string | null> {
  const [src] = await db
    .select({ projectId: sources.projectId })
    .from(sources)
    .where(eq(sources.id, sourceId))
    .limit(1);
  if (!src?.projectId) return null;

  const [proj] = await db
    .select({ mediaStyle: projects.mediaStyle })
    .from(projects)
    .where(eq(projects.id, src.projectId))
    .limit(1);
  return proj?.mediaStyle ?? null;
}

/** Parse INT/EXT and location from a scene heading string. */
function parseHeading(heading: string): { intExt: string; location: string; timeOfDay: string } {
  const intExt = /^INT\b/i.test(heading) ? 'INT' : 'EXT';
  const location = heading
    .replace(/^(INT|EXT|INT\/EXT)\s*[-./]?\s*/i, '')
    .split(/\s*-\s*/)[0]
    ?.trim() || '';

  const lower = heading.toLowerCase();
  const timeOfDay = lower.includes('night') ? 'night'
    : lower.includes('dawn') ? 'dawn'
    : lower.includes('dusk') || lower.includes('sunset') ? 'dusk'
    : lower.includes('morning') ? 'morning'
    : 'day';

  return { intExt, location, timeOfDay };
}

/** Infer mood from text content. */
function inferMood(text: string): string {
  const lower = text.toLowerCase();
  const MOOD_MAP: Array<[string, string]> = [
    ['joyful', 'joyful'], ['happy', 'joyful'], ['laugh', 'joyful'], ['celebrate', 'joyful'],
    ['tense', 'tense'], ['nervous', 'tense'], ['anxious', 'tense'],
    ['grim', 'grim'], ['dark', 'grim'], ['bleak', 'grim'],
    ['calm', 'calm'], ['quiet', 'calm'], ['peaceful', 'calm'],
    ['mysterious', 'mysterious'], ['eerie', 'mysterious'],
    ['melancholic', 'melancholic'], ['sad', 'melancholic'], ['grief', 'melancholic'],
    ['epic', 'epic'], ['grand', 'epic'],
  ];
  for (const [keyword, mood] of MOOD_MAP) {
    if (lower.includes(keyword)) return mood;
  }
  return 'dramatic';
}

/** Build a short appearance description from entity field map. */
function buildEntityDescription(name: string, fields: Record<string, string>): string {
  const parts: string[] = [name];

  if (fields.hair_color) parts.push(`${fields.hair_color} hair`);
  if (fields.hair_length) parts.push(fields.hair_length);
  if (fields.hair_style) parts.push(`${fields.hair_style} style`);
  if (fields.build) parts.push(`${fields.build} build`);
  if (fields.skin) parts.push(`${fields.skin} skin`);

  const clothing = (fields.clothing ?? '').split(',').map(s => s.trim()).filter(Boolean);
  if (clothing.length > 0) parts.push(`wearing ${clothing.slice(0, 3).join(', ')}`);

  // Appearance or body as fallback descriptor
  const appearance = fields.appearance ?? fields.body;
  if (appearance) parts.push(appearance.slice(0, 120));

  return parts.join(', ');
}

/** Infer shot type from character count and dialogue presence. */
function inferShotType(numChars: number, hasDialogue: boolean): string {
  if (numChars === 0) return 'wide establishing shot';
  if (hasDialogue && numChars <= 2) return 'medium close-up shot';
  if (numChars > 3) return 'wide shot showing group';
  return 'medium shot';
}

/** Parse composition signals from frame components (signals type). */
function parseComposition(signalsContent: string): {
  shotType: string;
  angle: string;
  movement: string;
} | null {
  if (!signalsContent) return null;

  // Signals components may contain composition glyph chains or natural language
  const lower = signalsContent.toLowerCase();

  // Try to extract shot type
  const shotMatch = lower.match(/(?:wide shot|full shot|medium shot|medium close-up|close-up|extreme close-up|over-the-shoulder|pov)/);
  const shotType = shotMatch?.[0] ?? '';

  // Try to extract angle
  const angleMatch = lower.match(/(?:eye level|low angle|high angle|dutch angle|bird's eye|worm's eye)/);
  const angle = angleMatch?.[0] ?? '';

  // Try to extract movement
  const movementMatch = lower.match(/(?:static|pan|tilt|dolly|tracking|crane|steadicam|handheld|orbit|zoom)/);
  const movement = movementMatch?.[0] ?? '';

  if (!shotType && !angle && !movement) return null;
  return { shotType, angle, movement };
}

// ═══════════════════════════════════════════════════════════════════════
// buildBoardPrompt — Single point
// ═══════════════════════════════════════════════════════════════════════

export async function buildBoardPrompt(pointId: string): Promise<BoardPrompt> {
  // 1. Load point record
  const [point] = await db
    .select()
    .from(points)
    .where(eq(points.id, pointId))
    .limit(1);
  if (!point) throw new Error(`Point not found: ${pointId}`);

  // 2. Load frame components
  const fcs = await db
    .select()
    .from(frameComponents)
    .where(eq(frameComponents.framePointId, pointId));

  // 3. Load entities present via pointEntityPresence
  const presenceRows = await db
    .select({
      entityId: pointEntityPresence.entityId,
      entityType: pointEntityPresence.entityType,
      characterName: pointEntityPresence.characterName,
    })
    .from(pointEntityPresence)
    .where(eq(pointEntityPresence.pointId, pointId));

  // 4. Load entity details and fields
  const entityIds = presenceRows.map(r => r.entityId);
  const entityRows = entityIds.length > 0
    ? await db
        .select({ id: entities.id, name: entities.name, tag: entities.tag, entityType: entities.entityType })
        .from(entities)
        .where(inArray(entities.id, entityIds))
    : [];

  const entityMap = new Map(entityRows.map(e => [e.id, e]));

  // Load fields for character entities (limit to 3 for prompt length)
  const characterIds = entityRows
    .filter(e => e.entityType === 'character')
    .slice(0, 3)
    .map(e => e.id);

  const entityFieldsMaps: Record<string, Record<string, string>> = {};
  for (const eid of characterIds) {
    entityFieldsMaps[eid] = await loadEntityFieldMap(eid);
  }

  // 5. Load media style
  const mediaStyle = await loadMediaStyle(point.sourceId);
  const stylePrefix = set_media_type(mediaStyle);

  // 6. Extract action/signals text from frame components
  const actionParts = fcs
    .filter(fc => fc.componentType === 'action' || fc.componentType === 'signals')
    .sort((a, b) => (a.ordinal ?? 0) - (b.ordinal ?? 0))
    .map(fc => fc.content ?? '');

  const dialogueLines = fcs
    .filter(fc => fc.componentType === 'dialogue')
    .map(fc => fc.content ?? '');

  // 7. Parse composition from signals components
  const signalsText = fcs
    .filter(fc => fc.componentType === 'signals')
    .map(fc => fc.content ?? '')
    .join(' ');
  const composition = parseComposition(signalsText);

  // 8. Resolve scene heading — walk up to parent if needed
  let heading = point.title ?? '';
  const hasSceneHeading = /^(INT|EXT|INT\/EXT)\b/i.test(heading);

  if (!hasSceneHeading && point.parentId) {
    const [parent] = await db
      .select({ title: points.title })
      .from(points)
      .where(eq(points.id, point.parentId))
      .limit(1);
    if (parent?.title && /^(INT|EXT|INT\/EXT)\b/i.test(parent.title)) {
      heading = parent.title;
    }
  }

  const { intExt, location, timeOfDay } = parseHeading(heading);

  // 9. Build action text (frame components → prose → summary fallback)
  const actionText = actionParts.join(' ').trim()
    || point.prose?.slice(0, 600)
    || point.summary?.slice(0, 400)
    || '';

  const allText = actionText + ' ' + dialogueLines.join(' ');
  const mood = inferMood(allText);

  // 10. Identify subjects and location
  const subjects = entityRows
    .filter(e => e.entityType === 'character')
    .map(e => e.tag ?? e.name);

  const locationEntity = entityRows.find(e => e.entityType === 'location');
  const resolvedLocation = locationEntity?.name ?? (location || null);

  const numChars = subjects.length;
  const hasDialogue = dialogueLines.length > 0;

  // ── Assemble prompt parts ──
  const promptParts: string[] = [stylePrefix];

  // Scene setting
  promptParts.push(`cinematic ${intExt === 'INT' ? 'interior' : 'exterior'} scene`);
  if (resolvedLocation) promptParts.push(resolvedLocation);
  promptParts.push(`${timeOfDay} lighting`);
  promptParts.push(`${mood} mood`);

  // Composition if available
  if (composition) {
    const compParts = [composition.shotType, composition.angle, composition.movement]
      .filter(Boolean);
    if (compParts.length > 0) promptParts.push(compParts.join(', '));
  } else {
    // Fallback shot type heuristic
    promptParts.push(inferShotType(numChars, hasDialogue));
  }

  // Scene description
  if (actionText) {
    promptParts.push(actionText.slice(0, 500));
  }
  if (point.summary && point.summary !== actionText.slice(0, point.summary.length)) {
    promptParts.push(point.summary.slice(0, 200));
  }

  // Entity descriptions
  for (const eid of characterIds) {
    const entity = entityMap.get(eid);
    if (!entity) continue;
    const fields = entityFieldsMaps[eid];
    if (!fields) continue;
    promptParts.push(buildEntityDescription(entity.name, fields));
  }

  // Location description from entity fields
  if (locationEntity) {
    const locFields = await loadEntityFieldMap(locationEntity.id);
    const locParts: string[] = [];
    if (locFields.atmosphere) locParts.push(locFields.atmosphere);
    if (locFields.architecture) locParts.push(locFields.architecture);
    if (locParts.length > 0) promptParts.push(locParts.join(', '));
  }

  // Glyph suffix (quality anchor)
  promptParts.push(PROMPT_SUFFIX.replace(/^\n--/, '').trim());

  const prompt = promptParts.filter(Boolean).join(', ');

  return {
    prompt,
    negativePrompt: DEFAULT_NEGATIVE,
    subjects,
    location: resolvedLocation,
    composition,
    stylePrefix,
  };
}

// ═══════════════════════════════════════════════════════════════════════
// buildBatchBoardPrompts — Multiple points with shared entity pre-load
// ═══════════════════════════════════════════════════════════════════════

export async function buildBatchBoardPrompts(
  pointIds: string[],
): Promise<Map<string, BoardPrompt>> {
  if (pointIds.length === 0) return new Map();

  // 1. Batch-load all points
  const allPoints = await db
    .select()
    .from(points)
    .where(inArray(points.id, pointIds));

  const pointMap = new Map(allPoints.map(p => [p.id, p]));

  // 2. Batch-load all frame components
  const allFcs = await db
    .select()
    .from(frameComponents)
    .where(inArray(frameComponents.framePointId, pointIds));

  const fcsByPoint = new Map<string, typeof allFcs>();
  for (const fc of allFcs) {
    const list = fcsByPoint.get(fc.framePointId) ?? [];
    list.push(fc);
    fcsByPoint.set(fc.framePointId, list);
  }

  // 3. Batch-load all entity presence
  const allPresence = await db
    .select({
      pointId: pointEntityPresence.pointId,
      entityId: pointEntityPresence.entityId,
      entityType: pointEntityPresence.entityType,
      characterName: pointEntityPresence.characterName,
    })
    .from(pointEntityPresence)
    .where(inArray(pointEntityPresence.pointId, pointIds));

  const presenceByPoint = new Map<string, typeof allPresence>();
  for (const row of allPresence) {
    const list = presenceByPoint.get(row.pointId) ?? [];
    list.push(row);
    presenceByPoint.set(row.pointId, list);
  }

  // 4. Collect all unique entity IDs and batch-load entity records
  const allEntityIds = Array.from(new Set(allPresence.map(r => r.entityId)));
  const allEntities = allEntityIds.length > 0
    ? await db
        .select({ id: entities.id, name: entities.name, tag: entities.tag, entityType: entities.entityType })
        .from(entities)
        .where(inArray(entities.id, allEntityIds))
    : [];

  const entityLookup = new Map(allEntities.map(e => [e.id, e]));

  // 5. Batch-load entity fields for all character entities
  const characterEntityIds = allEntities
    .filter(e => e.entityType === 'character')
    .map(e => e.id);

  const allFields = characterEntityIds.length > 0
    ? await db
        .select({
          entityId: entityFields.entityId,
          fieldName: entityFields.fieldName,
          fieldValue: entityFields.fieldValue,
        })
        .from(entityFields)
        .where(inArray(entityFields.entityId, characterEntityIds))
    : [];

  const fieldsByEntity = new Map<string, Record<string, string>>();
  for (const row of allFields) {
    if (!row.fieldValue) continue;
    const map = fieldsByEntity.get(row.entityId) ?? {};
    map[row.fieldName] = row.fieldValue;
    fieldsByEntity.set(row.entityId, map);
  }

  // 6. Batch-load location entity fields
  const locationEntityIds = allEntities
    .filter(e => e.entityType === 'location')
    .map(e => e.id);

  const allLocFields = locationEntityIds.length > 0
    ? await db
        .select({
          entityId: entityFields.entityId,
          fieldName: entityFields.fieldName,
          fieldValue: entityFields.fieldValue,
        })
        .from(entityFields)
        .where(inArray(entityFields.entityId, locationEntityIds))
    : [];

  const locFieldsByEntity = new Map<string, Record<string, string>>();
  for (const row of allLocFields) {
    if (!row.fieldValue) continue;
    const map = locFieldsByEntity.get(row.entityId) ?? {};
    map[row.fieldName] = row.fieldValue;
    locFieldsByEntity.set(row.entityId, map);
  }

  // 7. Resolve media style (assume all points share a source; load once)
  let stylePrefix = set_media_type(null);
  if (allPoints.length > 0) {
    const mediaStyle = await loadMediaStyle(allPoints[0].sourceId);
    stylePrefix = set_media_type(mediaStyle);
  }

  // 8. Batch-load parent titles for heading resolution
  const parentIds = Array.from(new Set(
    allPoints.map(p => p.parentId).filter((id): id is string => !!id),
  ));
  const parentRows = parentIds.length > 0
    ? await db
        .select({ id: points.id, title: points.title })
        .from(points)
        .where(inArray(points.id, parentIds))
    : [];

  const parentTitles = new Map(parentRows.map(p => [p.id, p.title]));

  // 9. Build each prompt from pre-loaded data
  const results = new Map<string, BoardPrompt>();

  for (const pid of pointIds) {
    const point = pointMap.get(pid);
    if (!point) continue;

    const fcs = fcsByPoint.get(pid) ?? [];
    const presence = presenceByPoint.get(pid) ?? [];

    // Action / signals / dialogue
    const actionParts = fcs
      .filter(fc => fc.componentType === 'action' || fc.componentType === 'signals')
      .sort((a, b) => (a.ordinal ?? 0) - (b.ordinal ?? 0))
      .map(fc => fc.content ?? '');

    const dialogueLines = fcs
      .filter(fc => fc.componentType === 'dialogue')
      .map(fc => fc.content ?? '');

    // Composition from signals
    const signalsText = fcs
      .filter(fc => fc.componentType === 'signals')
      .map(fc => fc.content ?? '')
      .join(' ');
    const composition = parseComposition(signalsText);

    // Heading resolution
    let heading = point.title ?? '';
    if (!/^(INT|EXT|INT\/EXT)\b/i.test(heading) && point.parentId) {
      const parentTitle = parentTitles.get(point.parentId);
      if (parentTitle && /^(INT|EXT|INT\/EXT)\b/i.test(parentTitle)) {
        heading = parentTitle;
      }
    }

    const { intExt, location, timeOfDay } = parseHeading(heading);

    const actionText = actionParts.join(' ').trim()
      || point.prose?.slice(0, 600)
      || point.summary?.slice(0, 400)
      || '';

    const allText = actionText + ' ' + dialogueLines.join(' ');
    const mood = inferMood(allText);

    // Subjects and location
    const pointEntities = presence.map(r => entityLookup.get(r.entityId)).filter(Boolean);
    const subjects = pointEntities
      .filter(e => e!.entityType === 'character')
      .map(e => e!.tag ?? e!.name);

    const locationEntity = pointEntities.find(e => e!.entityType === 'location');
    const resolvedLocation = locationEntity?.name ?? (location || null);

    const numChars = subjects.length;
    const hasDialogue = dialogueLines.length > 0;

    // ── Assemble ──
    const promptParts: string[] = [stylePrefix];

    promptParts.push(`cinematic ${intExt === 'INT' ? 'interior' : 'exterior'} scene`);
    if (resolvedLocation) promptParts.push(resolvedLocation);
    promptParts.push(`${timeOfDay} lighting`);
    promptParts.push(`${mood} mood`);

    if (composition) {
      const compParts = [composition.shotType, composition.angle, composition.movement]
        .filter(Boolean);
      if (compParts.length > 0) promptParts.push(compParts.join(', '));
    } else {
      promptParts.push(inferShotType(numChars, hasDialogue));
    }

    if (actionText) promptParts.push(actionText.slice(0, 500));
    if (point.summary && point.summary !== actionText.slice(0, point.summary.length)) {
      promptParts.push(point.summary.slice(0, 200));
    }

    // Character descriptions (limit 3)
    const charEntities = pointEntities
      .filter(e => e!.entityType === 'character')
      .slice(0, 3);

    for (const entity of charEntities) {
      if (!entity) continue;
      const fields = fieldsByEntity.get(entity.id);
      if (!fields) continue;
      promptParts.push(buildEntityDescription(entity.name, fields));
    }

    // Location description
    if (locationEntity) {
      const locFields = locFieldsByEntity.get(locationEntity.id);
      if (locFields) {
        const locParts: string[] = [];
        if (locFields.atmosphere) locParts.push(locFields.atmosphere);
        if (locFields.architecture) locParts.push(locFields.architecture);
        if (locParts.length > 0) promptParts.push(locParts.join(', '));
      }
    }

    promptParts.push(PROMPT_SUFFIX.replace(/^\n--/, '').trim());

    results.set(pid, {
      prompt: promptParts.filter(Boolean).join(', '),
      negativePrompt: DEFAULT_NEGATIVE,
      subjects,
      location: resolvedLocation,
      composition,
      stylePrefix,
    });
  }

  return results;
}
