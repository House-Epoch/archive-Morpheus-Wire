/**
 * Image Generation Service — Glyph-prompted Nano Banana 2
 *
 * Three generation modes matching the Python reference pipeline:
 *   1. Entity portrait — legend-only, 1:1 aspect (Phase 2 character refs)
 *   2. Scene frame    — legend + character/location refs stacked, 16:9 (Phase 3)
 *   3. Project cover  — cinematic establishing shot, 16:9
 */

import { readFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { dirname as _dirname, join as _join } from 'node:path';
import { eq, inArray, desc } from 'drizzle-orm';
import { db } from '../db/index.js';
import {
  entities,
  entityFields,
  entityImages,
  points,
  pointCharacters,
  pointEntityPresence,
  frameComponents,
  worldContext,
  projects,
  sources,
} from '../db/schema.js';
import { PROMPT_SUFFIX } from '../context_engine/glyphs/library.js';
import {
  set_media_type,
  type EntityFields,
} from '../context_engine/glyphs/auto-prompter.js';
import { callNanoBanana2, callReferenceModel, get_reference_model, type ReplicateResult } from './replicate.js';

import { uploadEntityImage, uploadProjectCover, uploadReferenceImage } from './image-storage.js';
import { referenceImages } from '../db/schema.js';

// ═══════════════════════════════════════════════════════════════════════
// LEGEND LOADING — Core Legend PNG as base64 data URI
// ═══════════════════════════════════════════════════════════════════════

const _imgGenDir = _dirname(fileURLToPath(import.meta.url));
const CORE_LEGEND_LOCAL = _join(_imgGenDir, '..', '..', 'Core Legend', 'master_glyph.png');

let cachedLegendUri: string | null = null;

/**
 * Load the Core Legend PNG as a base64 data URI.
 * Cached in memory after first load.
 */
export async function loadLegendDataUri(): Promise<string> {
  if (cachedLegendUri) return cachedLegendUri;

  // TODO: check Supabase storage first, fall back to local
  const buffer = await readFile(CORE_LEGEND_LOCAL);
  const b64 = buffer.toString('base64');
  cachedLegendUri = `data:image/png;base64,${b64}`;
  return cachedLegendUri;
}

/**
 * Download an image from a URL and convert to base64 data URI.
 */
export async function loadImageAsDataUri(url: string): Promise<string> {
  const resp = await fetch(url, { signal: AbortSignal.timeout(60_000) });
  if (!resp.ok) throw new Error(`Failed to download image: HTTP ${resp.status}`);
  const buffer = Buffer.from(await resp.arrayBuffer());
  const mime = resp.headers.get('content-type') ?? 'image/jpeg';
  const b64 = buffer.toString('base64');
  return `data:${mime};base64,${b64}`;
}

// ═══════════════════════════════════════════════════════════════════════
// ENTITY FIELD LOADING
// ═══════════════════════════════════════════════════════════════════════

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

// ═══════════════════════════════════════════════════════════════════════
// 1. ENTITY PORTRAIT — legend-only, 1:1
// ═══════════════════════════════════════════════════════════════════════

export interface GenerateResult {
  imageUrl: string;
  prompt: string;
  glyphCount: number;
}

/**
 * Generate a reference portrait for an entity.
 * Uses whichever model is active via set_reference_model().
 * Automatically adapts prompt style (glyph vs natural language) to the active model.
 * After generation, uploads to Supabase and creates an entity_images DB row.
 */
export async function generateEntityPortrait(
  entityId: string,
  _sourceId: string,
  _aspectRatio?: string,
): Promise<GenerateResult> {
  const refModel = get_reference_model();

  // Load entity and fields
  const [entity] = await db
    .select()
    .from(entities)
    .where(eq(entities.id, entityId))
    .limit(1);
  if (!entity) throw new Error(`Entity not found: ${entityId}`);

  // Load project mediaStyle via source → project
  let mediaStyle: string | null = null;
  const [src] = await db.select({ projectId: sources.projectId }).from(sources).where(eq(sources.id, entity.sourceId)).limit(1);
  if (src?.projectId) {
    const [proj] = await db.select({ mediaStyle: projects.mediaStyle }).from(projects).where(eq(projects.id, src.projectId)).limit(1);
    mediaStyle = proj?.mediaStyle ?? null;
  }

  const fields = await loadEntityFieldMap(entityId);
  let prompt: string;
  let glyphCount = 0;

  if (refModel.promptStyle === 'glyph') {
    // ── Glyph prompt path (for models that use legend image input) ──
    const glyphParts: string[] = [];
    const glyphKeyMap: Record<string, string[]> = {
      character: ['appearance', 'body', 'head_face', 'hair', 'clothing', 'build', 'skin', 'distinguishing_features'],
      location: ['atmosphere', 'architecture', 'props'],
      prop: ['appearance', 'material', 'function'],
    };
    const keys = glyphKeyMap[entity.entityType] ?? Object.keys(fields);
    for (const key of keys) {
      if (fields[key]) glyphParts.push(fields[key]);
    }
    const glyphFragment = glyphParts.join(', ');
    const entityLabel = entity.entityType === 'character' ? 'full body reference' : 'scene';
    const shotGlyph = entity.entityType === 'character' ? '◈KsFS' : '◈KsWS';

    prompt =
      `${set_media_type(mediaStyle)}\n` +
      `◉ ${entityLabel}:: ${glyphFragment} ` +
      `∧ ${shotGlyph} ∧ ◈KaEL ⇒ ◈Pi` + PROMPT_SUFFIX;
    glyphCount = glyphParts.length;

    // Glyph models need legend + image_input — use callNanoBanana2 directly
    const legendUri = await loadLegendDataUri();
    const result = await callNanoBanana2(prompt, [legendUri], '3:4');

    if (!result.success || !result.outputUrl) {
      throw new Error(`Reference image generation failed (${refModel.name}): ${result.error}`);
    }

    return await uploadAndSave(entityId, result.outputUrl, prompt, glyphCount);
  }

  // ── Natural language prompt path ──
  const descParts: string[] = [];
  descParts.push(set_media_type(mediaStyle));

  if (entity.entityType === 'character') {
    descParts.push('single subject photograph, full body head to feet visible, character reference sheet, neutral background, studio lighting, eye-level angle');
    if (fields.appearance) descParts.push(fields.appearance);
    if (fields.body) descParts.push(fields.body);
    if (fields.head_face) descParts.push(fields.head_face);
    if (fields.hair) descParts.push(fields.hair);
    if (fields.skin) descParts.push(fields.skin);
    if (fields.build) descParts.push(fields.build);
    if (fields.clothing) descParts.push(fields.clothing);
    if (fields.distinguishing_features) descParts.push(fields.distinguishing_features);
    descParts.push(`character named ${entity.name}`);
  } else if (entity.entityType === 'location') {
    descParts.push('cinematic establishing wide shot, location reference, empty scene with no people');
    if (fields.atmosphere) descParts.push(fields.atmosphere);
    if (fields.architecture) descParts.push(fields.architecture);
    if (fields.props) descParts.push(fields.props);
    descParts.push(`location: ${entity.name}`);
    descParts.push('no people, no figures, no characters, no humans visible');
  } else if (entity.entityType === 'prop') {
    descParts.push('product photography, isolated object on neutral background, studio lighting');
    if (fields.appearance) descParts.push(fields.appearance);
    if (fields.material) descParts.push(fields.material);
    if (fields.function) descParts.push(fields.function);
    descParts.push(`object: ${entity.name}`);
    descParts.push('no people, no hands, no figures, no characters visible');
  } else {
    descParts.push('reference image');
    // Generic fallback — pull any available fields
    for (const [, val] of Object.entries(fields)) {
      if (val) descParts.push(val);
    }
    descParts.push(entity.name);
  }

  // Strip people-related words that may have leaked from enrichment
  const PEOPLE_FILTER = /\b(he |she |his |her |they |their |him |man |woman |person |people |figure|character|wearing a |dressed in )/gi;

  prompt = descParts.filter(Boolean).join(', ')
    .replace(entity.entityType !== 'character' ? PEOPLE_FILTER : /(?!)/g, '')
    .replace(/,\s*,/g, ',').replace(/\s{2,}/g, ' ').trim()
    + ', no text, no watermark, no words, no writing visible in image';

  // 3:4 ratio matching the 280×373 dossier card (scaled 3× for quality: 840×1120)
  const result = await callReferenceModel(prompt, 840, 1120);

  if (!result.success || !result.outputUrl) {
    throw new Error(`Reference image generation failed (${refModel.name}): ${result.error}`);
  }

  return await uploadAndSave(entityId, result.outputUrl, prompt, 0);
}

/** Download generated image, upload to Supabase, save DB row */
async function uploadAndSave(
  entityId: string,
  outputUrl: string,
  prompt: string,
  glyphCount: number,
): Promise<GenerateResult> {
  const imgResp = await fetch(outputUrl, { signal: AbortSignal.timeout(60_000) });
  if (!imgResp.ok) throw new Error(`Failed to download generated image: HTTP ${imgResp.status}`);
  const imgBuffer = Buffer.from(await imgResp.arrayBuffer());
  const mimeType = imgResp.headers.get('content-type') ?? 'image/jpeg';

  const supabaseUrl = await uploadEntityImage(entityId, imgBuffer, mimeType);

  await db.insert(entityImages).values({
    entityId,
    imageUrl: supabaseUrl,
    imageType: 'profile',
  });

  return { imageUrl: supabaseUrl, prompt, glyphCount };
}

// ═══════════════════════════════════════════════════════════════════════
// 2. SCENE FRAME — legend + character/location refs stacked, 16:9
// ═══════════════════════════════════════════════════════════════════════

/**
 * Generate a scene frame image for a point (scene beat).
 * Uses Method 2: legend + character/location reference image stacking.
 */
export async function generateSceneFrame(
  sourceId: string,
  pointId: string,
  _sceneIndex: number,
  mode: 'draft' | 'build' = 'draft',
): Promise<GenerateResult> {
  // Load point data
  const [point] = await db
    .select()
    .from(points)
    .where(eq(points.id, pointId))
    .limit(1);
  if (!point) throw new Error(`Point not found: ${pointId}`);

  // Load project mediaStyle
  let mediaStyle: string | null = null;
  const [src] = await db.select({ projectId: sources.projectId }).from(sources).where(eq(sources.id, sourceId)).limit(1);
  if (src?.projectId) {
    const [proj] = await db.select({ mediaStyle: projects.mediaStyle }).from(projects).where(eq(projects.id, src.projectId)).limit(1);
    mediaStyle = proj?.mediaStyle ?? null;
  }

  // Load characters in this scene
  const chars = await db
    .select({
      entityId: pointCharacters.entityId,
      characterName: pointCharacters.characterName,
    })
    .from(pointCharacters)
    .where(eq(pointCharacters.pointId, pointId));

  // Load frame components (action, dialogue, etc.)
  const fcs = await db
    .select()
    .from(frameComponents)
    .where(eq(frameComponents.framePointId, pointId));

  // Build action text from frame components
  const actionParts = fcs
    .filter(fc => fc.componentType === 'action' || fc.componentType === 'signals')
    .sort((a, b) => (a.ordinal ?? 0) - (b.ordinal ?? 0))
    .map(fc => fc.content ?? '');

  const dialogueLines = fcs
    .filter(fc => fc.componentType === 'dialogue')
    .sort((a, b) => (a.ordinal ?? 0) - (b.ordinal ?? 0))
    .map(fc => ({
      character: fc.speaker ?? 'UNKNOWN',
      text: fc.content ?? '',
    }));

  // Load entity fields for each character
  const entityFieldsMap: Record<string, EntityFields> = {};
  for (const char of chars.slice(0, 2)) {
    const fields = await loadEntityFieldMap(char.entityId);
    entityFieldsMap[char.characterName ?? char.entityId] = {
      hairLength: fields.hair_length,
      hairStyle: fields.hair_style,
      hairColor: fields.hair_color,
      build: fields.build,
      skin: fields.skin,
      clothing: (fields.clothing ?? '').split(',').map(s => s.trim()).filter(Boolean),
      clothingStyle: fields.clothing_style,
      props: (fields.props ?? '').split(',').map(s => s.trim()).filter(Boolean),
      era: fields.era,
      rawDescription: fields.appearance ?? fields.body,
    };
  }

  // Parse scene heading — beats often lack INT/EXT, so walk up to parent scene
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

  const intExt = /^INT\b/i.test(heading) ? 'INT' : 'EXT';
  const location = heading.replace(/^(INT|EXT|INT\/EXT)\s*[-./]?\s*/i, '').split(/\s*-\s*/)[0]?.trim() || 'unknown';
  const headingLower = heading.toLowerCase();
  const timeOfDay = headingLower.includes('night') ? 'night'
    : headingLower.includes('dawn') ? 'dawn'
    : headingLower.includes('dusk') ? 'dusk'
    : headingLower.includes('sunset') ? 'dusk'
    : headingLower.includes('morning') ? 'morning'
    : 'day';

  // Use beat prose/summary as action text when frame components are empty
  const actionText = actionParts.join(' ').trim()
    || point.prose?.slice(0, 600)
    || point.summary?.slice(0, 400)
    || '';

  // Infer mood from beat text instead of hardcoding
  const beatText = (actionText + ' ' + dialogueLines.map(dl => dl.text).join(' ')).toLowerCase();
  const MOOD_KEYWORDS: Array<[string, string]> = [
    ['joyful', 'joyful'], ['happy', 'joyful'], ['laugh', 'joyful'], ['cheerful', 'joyful'],
    ['bustling', 'joyful'], ['lively', 'joyful'], ['fun', 'joyful'], ['celebrate', 'joyful'],
    ['tense', 'tense'], ['nervous', 'tense'], ['anxious', 'tense'],
    ['grim', 'grim'], ['dark', 'grim'], ['bleak', 'grim'],
    ['calm', 'calm'], ['quiet', 'calm'], ['peaceful', 'calm'], ['serene', 'calm'],
    ['mysterious', 'mysterious'], ['eerie', 'mysterious'], ['strange', 'mysterious'],
    ['melancholic', 'melancholic'], ['sad', 'melancholic'], ['grief', 'melancholic'],
    ['epic', 'epic'], ['grand', 'epic'], ['monumental', 'epic'],
  ];
  let inferredMood = 'dramatic';
  for (const [keyword, mood] of MOOD_KEYWORDS) {
    if (beatText.includes(keyword)) { inferredMood = mood; break; }
  }

  const charactersPresent = chars.map(c => c.characterName ?? '').filter(Boolean);

  // ── Build natural language prompt from beat's full context graph ──
  const mediaPrefix = set_media_type(mediaStyle);
  const nlParts: string[] = [mediaPrefix];

  // Scene setting
  nlParts.push(`cinematic ${intExt === 'INT' ? 'interior' : 'exterior'} scene`);
  if (location !== 'unknown') nlParts.push(location);
  nlParts.push(`${timeOfDay} lighting`);
  nlParts.push(`${inferredMood} mood`);

  // Beat action / prose — the core visual description
  if (actionText) {
    nlParts.push(actionText.slice(0, 500));
  }
  // Add summary if different from action (covers cases where prose is the action)
  if (point.summary && point.summary !== actionText?.slice(0, point.summary.length)) {
    nlParts.push(point.summary.slice(0, 200));
  }

  // Character descriptions pulled from entity fields
  for (const char of chars.slice(0, 3)) {
    const name = char.characterName ?? '';
    const ef = entityFieldsMap[name];
    if (!ef) continue;
    const charDesc: string[] = [name];
    if (ef.hairColor) charDesc.push(`${ef.hairColor} hair`);
    if (ef.hairLength) charDesc.push(ef.hairLength);
    if (ef.hairStyle) charDesc.push(`${ef.hairStyle} style`);
    if (ef.build) charDesc.push(`${ef.build} build`);
    if (ef.skin) charDesc.push(`${ef.skin} skin`);
    if (ef.clothing.length > 0) charDesc.push(`wearing ${ef.clothing.slice(0, 3).join(', ')}`);
    if (ef.rawDescription) charDesc.push(ef.rawDescription.slice(0, 150));
    nlParts.push(charDesc.join(', '));
  }

  // Shot type heuristic
  const numChars = charactersPresent.length;
  const hasDialogue = dialogueLines.length > 0;
  if (numChars === 0) nlParts.push('wide establishing shot');
  else if (hasDialogue && numChars <= 2) nlParts.push('medium close-up shot');
  else if (numChars > 3) nlParts.push('wide shot showing group');
  else nlParts.push('medium shot');

  nlParts.push('no text, no watermark, no words visible in image');

  const prompt = nlParts.filter(Boolean).join(', ');

  let result: ReplicateResult;

  if (mode === 'build') {
    // ── Build mode: load entity reference images + nano banana ──
    const presenceRows = await db
      .select({ entityId: pointEntityPresence.entityId })
      .from(pointEntityPresence)
      .where(eq(pointEntityPresence.pointId, pointId));

    const allEntityIds = [
      ...new Set([
        ...presenceRows.map(r => r.entityId),
        ...chars.map(c => c.entityId),
      ]),
    ];

    const imageInputs: string[] = [];
    if (allEntityIds.length > 0) {
      const imgRows = await db
        .select({ entityId: entityImages.entityId, imageUrl: entityImages.imageUrl })
        .from(entityImages)
        .where(inArray(entityImages.entityId, allEntityIds))
        .orderBy(desc(entityImages.createdAt));

      const seenEntities = new Set<string>();
      const entityImgUrls: string[] = [];
      for (const row of imgRows) {
        if (!seenEntities.has(row.entityId) && entityImgUrls.length < 5) {
          seenEntities.add(row.entityId);
          entityImgUrls.push(row.imageUrl);
        }
      }

      for (const url of entityImgUrls) {
        try {
          const uri = await loadImageAsDataUri(url);
          imageInputs.push(uri);
        } catch {
          // Skip unreachable images
        }
      }
    }

    if (imageInputs.length > 0) {
      result = await callNanoBanana2(prompt, imageInputs, '16:9');
    } else {
      result = await callReferenceModel(prompt, 768, 1280);
    }
  } else {
    // ── Draft mode: PImage only, fast NL generation ──
    result = await callReferenceModel(prompt, 768, 1280);
  }

  if (!result.success || !result.outputUrl) {
    throw new Error(`Scene frame generation failed: ${result.error}`);
  }

  return {
    imageUrl: result.outputUrl,
    prompt,
    glyphCount: 0,
  };
}

// ═══════════════════════════════════════════════════════════════════════
// 3. PROJECT COVER — cinematic title card, 9:13 (matches project card)
// ═══════════════════════════════════════════════════════════════════════

/**
 * Generate a cinematic project cover image.
 * Uses a natural-language prompt with the project title + world summary.
 * Aspect ratio matches the project card (9:13 / 564×804, 8px bleed over 180×260 display).
 */
export async function generateProjectCover(
  projectId: string,
): Promise<GenerateResult> {
  // Load project
  const [project] = await db
    .select()
    .from(projects)
    .where(eq(projects.id, projectId))
    .limit(1);
  if (!project) throw new Error(`Project not found: ${projectId}`);

  // Load first source's world context for the world summary
  const [source] = await db
    .select({ id: sources.id })
    .from(sources)
    .where(eq(sources.projectId, projectId))
    .limit(1);

  const worldParts: string[] = [];
  if (source) {
    const [wc] = await db
      .select()
      .from(worldContext)
      .where(eq(worldContext.sourceId, source.id))
      .limit(1);
    if (wc) {
      if (wc.era) worldParts.push(wc.era);
      if (wc.biome) worldParts.push(wc.biome);
      if (wc.mood) worldParts.push(wc.mood);
      if (wc.architectureStyle) worldParts.push(wc.architectureStyle);
      if (wc.lightingStyle) worldParts.push(wc.lightingStyle);
      if (wc.colorPalette) worldParts.push(wc.colorPalette);
      if (wc.climate) worldParts.push(wc.climate);
      if (wc.culture) worldParts.push(wc.culture);
    }
  }

  const worldSummary = worldParts.length > 0
    ? worldParts.join(', ')
    : project.description ?? project.name;

  // Natural-language cinematic title cover prompt — prefixed with media style
  const mediaPrefix = set_media_type(project.mediaStyle);
  const prompt =
    `${mediaPrefix}, ` +
    `cinematic movie title cover shot with title text centered on the lower third saying "${project.name}", ` +
    `make the image inspired, the show is about "${worldSummary}", ` +
    `dramatic lighting, film poster composition, no watermark`;

  // 9:13 ratio matching the 188×268 card viewport (180×260 + 8px bleed)
  // Scaled 3× for quality: 564×804
  const result = await callReferenceModel(prompt, 564, 804);

  if (!result.success || !result.outputUrl) {
    throw new Error(`Project cover generation failed: ${result.error}`);
  }

  // Download generated image and upload to Supabase
  const imgResp = await fetch(result.outputUrl, { signal: AbortSignal.timeout(60_000) });
  if (!imgResp.ok) throw new Error(`Failed to download cover image: HTTP ${imgResp.status}`);
  const imgBuffer = Buffer.from(await imgResp.arrayBuffer());
  const mimeType = imgResp.headers.get('content-type') ?? 'image/jpeg';

  const supabaseUrl = await uploadProjectCover(projectId, imgBuffer, mimeType);

  // Update projects table with cover image URL
  await db
    .update(projects)
    .set({ coverImageUrl: supabaseUrl, updatedAt: new Date() })
    .where(eq(projects.id, projectId));

  return {
    imageUrl: supabaseUrl,
    prompt,
    glyphCount: 0,
  };
}

// ═══════════════════════════════════════════════════════════════════════
// 4. REFERENCE IMAGE PIPELINE — unified entry point for ◈IMG
// ═══════════════════════════════════════════════════════════════════════

export type ReferenceImageContext = 'entity_portrait' | 'scene_frame' | 'standalone';

export interface ReferenceImage {
  id: string;
  sourceId: string;
  entityId: string | null;
  pointId: string | null;
  imageUrl: string;
  context: ReferenceImageContext;
  prompt: string | null;
  modelId: string | null;
  generationParams: Record<string, unknown> | null;
  isReady: boolean;
  createdAt: Date;
}

/**
 * Unified entry point for reference image production.
 * Wraps the existing per-type generators and adds referenceImages persistence on top.
 *
 * Strategy by context:
 *   entity_portrait → generateEntityPortrait() (already persists to entityImages), mirror URL to referenceImages
 *   scene_frame     → generateSceneFrame() (returns raw URL), download + upload + insert referenceImages
 *   standalone      → build prompt from customPrompt, call callReferenceModel(), upload, insert referenceImages
 */
export async function generateReferenceImage(params: {
  sourceId: string;
  context: ReferenceImageContext;
  entityId?: string;
  pointId?: string;
  customPrompt?: string;
  aspectRatio?: string;
}): Promise<ReferenceImage> {
  const { sourceId, context, entityId, pointId, customPrompt, aspectRatio } = params;
  const refModel = get_reference_model();

  let imageUrl: string;
  let prompt: string | null = null;

  if (context === 'entity_portrait') {
    if (!entityId) throw new Error('entity_portrait context requires entityId');
    const result = await generateEntityPortrait(entityId, sourceId, aspectRatio);
    imageUrl = result.imageUrl;
    prompt = result.prompt;
  } else if (context === 'scene_frame') {
    if (!pointId) throw new Error('scene_frame context requires pointId');
    const result = await generateSceneFrame(sourceId, pointId, 0);
    prompt = result.prompt;

    // generateSceneFrame returns the raw Replicate URL — download and persist to Supabase
    const imgResp = await fetch(result.imageUrl, { signal: AbortSignal.timeout(60_000) });
    if (!imgResp.ok) throw new Error(`Failed to download scene frame: HTTP ${imgResp.status}`);
    const imgBuffer = Buffer.from(await imgResp.arrayBuffer());
    const mimeType = imgResp.headers.get('content-type') ?? 'image/jpeg';
    imageUrl = await uploadReferenceImage(sourceId, pointId, imgBuffer, mimeType);
  } else {
    // standalone — build prompt from customPrompt and generate via reference model
    if (!customPrompt) throw new Error('standalone context requires customPrompt');
    prompt = customPrompt;
    const result = await callReferenceModel(prompt);
    if (!result.success || !result.outputUrl) {
      throw new Error(`Standalone reference image generation failed: ${result.error}`);
    }
    const imgResp = await fetch(result.outputUrl, { signal: AbortSignal.timeout(60_000) });
    if (!imgResp.ok) throw new Error(`Failed to download standalone image: HTTP ${imgResp.status}`);
    const imgBuffer = Buffer.from(await imgResp.arrayBuffer());
    const mimeType = imgResp.headers.get('content-type') ?? 'image/jpeg';
    const contextKey = entityId ?? pointId ?? 'standalone';
    imageUrl = await uploadReferenceImage(sourceId, contextKey, imgBuffer, mimeType);
  }

  const [inserted] = await db
    .insert(referenceImages)
    .values({
      sourceId,
      entityId: entityId ?? null,
      pointId: pointId ?? null,
      imageUrl,
      context,
      prompt,
      modelId: refModel.name ?? null,
      generationParams: aspectRatio ? { aspectRatio } : null,
      isReady: true,
    })
    .returning();

  return inserted as ReferenceImage;
}
