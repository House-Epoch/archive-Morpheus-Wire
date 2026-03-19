/**
 * Image Generation Service
 *
 * High-level orchestrators that delegate to the 4 generation forms
 * (image-gen-forms.ts) and handle DB persistence / Supabase uploads.
 *
 *   1. Entity portrait  — Form 1 (genReference) + entityImages persistence
 *   2. Scene frame      — Form 2 (genDraftFrame) or Form 3 (genBuildFrame)
 *   3. Project cover    — callReferenceModel (unchanged, not a board form)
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
  referenceImages,
} from '../db/schema.js';
import {
  set_media_type,
  type EntityFields,
} from '../context_engine/glyphs/auto-prompter.js';
import { callNanoBanana2, callReferenceModel, get_reference_model, type ReplicateResult } from './replicate.js';

import { uploadEntityImage, uploadProjectCover, uploadReferenceImage } from './image-storage.js';

// ── Form delegates ──
import { genReference, genBuildFrame } from './image-gen-forms.js';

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
// 1. ENTITY PORTRAIT — Form 1 (genReference)
// ═══════════════════════════════════════════════════════════════════════

export interface GenerateResult {
  imageUrl: string;
  prompt: string;
  glyphCount: number;
}

/**
 * Generate a reference portrait for an entity.
 * Delegates to Form 1 (genReference) — PImage Edit, 3:4 vertical.
 * After generation, uploads to Supabase and creates an entity_images DB row.
 */
export async function generateEntityPortrait(
  entityId: string,
  sourceId: string,
  _aspectRatio?: string,
): Promise<GenerateResult> {
  const formResult = await genReference(entityId, sourceId);

  if (!formResult.success || !formResult.outputUrl) {
    throw new Error(`Reference image generation failed: ${formResult.error}`);
  }

  return await uploadAndSave(entityId, formResult.outputUrl, formResult.prompt, 0);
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
// SHARED HELPERS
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
// 2. SCENE FRAME — NL prompt → PImage (draft) or Nano Banana (build)
// ═══════════════════════════════════════════════════════════════════════

export async function generateSceneFrame(
  sourceId: string,
  pointId: string,
  _sceneIndex: number,
  mode: 'draft' | 'build' = 'draft',
): Promise<GenerateResult> {
  if (mode === 'build') {
    const formResult = await genBuildFrame(sourceId, pointId);
    if (!formResult.success || !formResult.outputUrl) {
      throw new Error(`Scene frame generation failed: ${formResult.error}`);
    }
    return { imageUrl: formResult.outputUrl, prompt: formResult.prompt, glyphCount: 0 };
  }

  // ── Draft mode: inline NL prompt → PImage text-to-image ──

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

  // Parse scene heading
  let heading = point.title ?? '';
  if (!/^(INT|EXT|INT\/EXT)\b/i.test(heading) && point.parentId) {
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

  const actionText = actionParts.join(' ').trim()
    || point.prose?.slice(0, 600)
    || point.summary?.slice(0, 400)
    || '';

  // Infer mood from beat text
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

  // Build natural language prompt
  const mediaPrefix = set_media_type(mediaStyle);
  const nlParts: string[] = [mediaPrefix];

  nlParts.push(`cinematic ${intExt === 'INT' ? 'interior' : 'exterior'} scene`);
  if (location !== 'unknown') nlParts.push(location);
  nlParts.push(`${timeOfDay} lighting`);
  nlParts.push(`${inferredMood} mood`);

  if (actionText) nlParts.push(actionText.slice(0, 500));
  if (point.summary && point.summary !== actionText?.slice(0, point.summary.length)) {
    nlParts.push(point.summary.slice(0, 200));
  }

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

  const numChars = charactersPresent.length;
  const hasDialogue = dialogueLines.length > 0;
  if (numChars === 0) nlParts.push('wide establishing shot');
  else if (hasDialogue && numChars <= 2) nlParts.push('medium close-up shot');
  else if (numChars > 3) nlParts.push('wide shot showing group');
  else nlParts.push('medium shot');

  nlParts.push('no text, no watermark, no words visible in image');

  const prompt = nlParts.filter(Boolean).join(', ');

  // Draft mode: PImage only, fast NL generation
  const result = await callReferenceModel(prompt, 768, 1280);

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
 * Wraps the form-based generators and adds referenceImages persistence on top.
 *
 * Strategy by context:
 *   entity_portrait → Form 1 (genReference / PImage Edit), mirror URL to referenceImages
 *   scene_frame     → Form 2 (genDraftFrame / PImage Edit), download + upload + insert
 *   standalone      → callReferenceModel (swappable), upload, insert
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

  let imageUrl: string;
  let prompt: string | null = null;
  let modelId: string;

  if (context === 'entity_portrait') {
    if (!entityId) throw new Error('entity_portrait context requires entityId');
    const result = await generateEntityPortrait(entityId, sourceId, aspectRatio);
    imageUrl = result.imageUrl;
    prompt = result.prompt;
    modelId = 'pimage';
  } else if (context === 'scene_frame') {
    if (!pointId) throw new Error('scene_frame context requires pointId');
    const result = await generateSceneFrame(sourceId, pointId, 0);
    prompt = result.prompt;
    modelId = 'pimage';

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
    modelId = get_reference_model().name;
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
      modelId,
      generationParams: aspectRatio ? { aspectRatio } : null,
      isReady: true,
    })
    .returning();

  return inserted as ReferenceImage;
}
