/**
 * Image Generation Forms — 4 distinct generation wrappers.
 *
 * Each form owns its model selection, aspect ratio, prompt strategy,
 * and request bundle. No mode branching — call the right form directly.
 *
 *   Form 1: genReference()    — PImage Edit, 3:4 vertical, entity portrait
 *   Form 2: genDraftFrame()   — PImage, 16:9, fast scene frame (no Grok)
 *   Form 3: genBuildFrame()   — Nano Banana Pro + refs + drafts + Grok prompt
 *   Form 4: genEditFrame()    — PImage Edit, 16:9, continuity edits (Grok-refined)
 */

import { eq, and, inArray, desc } from 'drizzle-orm';
import { db } from '../db/index.js';
import {
  entities,
  entityFields,
  entityImages,
  beatShots,
  points,
  pointEntityPresence,
  frameComponents,
  sources,
  projects,
} from '../db/schema.js';
import { set_media_type } from '../context_engine/glyphs/auto-prompter.js';
import { inferMood, inferShotType } from './prompt-utils.js';
import { callPImage, callPImageEdit, callNanoBanana2, type ReplicateResult } from './replicate.js';
import { loadImageAsDataUri } from './image-storage.js';
import { resolveReferencesForPoint } from './reference-resolver.js';
import { buildBoardPrompt } from './board-prompt-builder.js';
import { chatJSON } from '../api/grok.js';
import { logger } from '../lib/logger.js';
import type { ContinuityIssue } from './continuity-manager.js';

// ═══════════════════════════════════════════════════════════════════════
// SHARED TYPES
// ═══════════════════════════════════════════════════════════════════════

export interface GenFormResult {
  success: boolean;
  outputUrl: string | null;
  prompt: string;
  error: string | null;
  meta?: Record<string, unknown>;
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

/** Load up to `max` entity portrait URLs for entities present at a point. */
async function loadEntityRefUrls(pointId: string, max: number): Promise<{ urls: string[]; names: string[] }> {
  const presenceRows = await db
    .select({
      entityId: pointEntityPresence.entityId,
      entityName: entities.name,
    })
    .from(pointEntityPresence)
    .innerJoin(entities, eq(pointEntityPresence.entityId, entities.id))
    .where(and(
      eq(pointEntityPresence.pointId, pointId),
      eq(pointEntityPresence.entityType, 'character'),
    ));

  if (presenceRows.length === 0) return { urls: [], names: [] };

  const eIds = presenceRows.map(r => r.entityId);
  const nameMap = new Map(presenceRows.map(r => [r.entityId, r.entityName]));

  const imgRows = await db
    .select({ entityId: entityImages.entityId, imageUrl: entityImages.imageUrl })
    .from(entityImages)
    .where(inArray(entityImages.entityId, eIds))
    .orderBy(desc(entityImages.createdAt));

  const urls: string[] = [];
  const names: string[] = [];
  const seen = new Set<string>();
  for (const row of imgRows) {
    if (!seen.has(row.entityId) && urls.length < max) {
      seen.add(row.entityId);
      urls.push(row.imageUrl);
      names.push(nameMap.get(row.entityId) ?? 'character');
    }
  }
  return { urls, names };
}

// ═══════════════════════════════════════════════════════════════════════
// FORM 1 — REFERENCE IMAGE
// PImage (prunaai/p-image) · 3:4 vertical · entity portrait with NL prompt
// ═══════════════════════════════════════════════════════════════════════

export async function genReference(
  entityId: string,
  sourceId: string,
): Promise<GenFormResult> {
  const [entity] = await db
    .select()
    .from(entities)
    .where(eq(entities.id, entityId))
    .limit(1);
  if (!entity) return { success: false, outputUrl: null, prompt: '', error: `Entity not found: ${entityId}` };

  const mediaStyle = await loadMediaStyle(sourceId);
  const fields = await loadEntityFieldMap(entityId);

  // Build NL portrait prompt from entity fields
  const descParts: string[] = [set_media_type(mediaStyle)];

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
    for (const val of Object.values(fields)) {
      if (val) descParts.push(val);
    }
    descParts.push(entity.name);
  }

  // Filter leaked people words for non-character entities
  const PEOPLE_FILTER = /\b(he |she |his |her |they |their |him |man |woman |person |people |figure|character|wearing a |dressed in )/gi;
  const prompt = descParts.filter(Boolean).join(', ')
    .replace(entity.entityType !== 'character' ? PEOPLE_FILTER : /(?!)/g, '')
    .replace(/,\s*,/g, ',').replace(/\s{2,}/g, ' ').trim()
    + ', no text, no watermark, no words, no writing visible in image';

  // PImage (prunaai/p-image) — 3:4 vertical (840×1120, scaled 3× from 280×373 dossier card)
  const result = await callPImage({ prompt, width: 840, height: 1120 });

  if (!result.success || !result.outputUrl) {
    return { success: false, outputUrl: null, prompt, error: result.error ?? 'PImage reference generation failed' };
  }

  return {
    success: true,
    outputUrl: result.outputUrl,
    prompt,
    error: null,
    meta: { entityType: entity.entityType, entityName: entity.name },
  };
}

// ═══════════════════════════════════════════════════════════════════════
// FORM 2 — DRAFT FRAME
// PImage · 16:9 · scene data → NL prompt → PImage text-to-image
// ═══════════════════════════════════════════════════════════════════════

/** Load full scene context for the Grok Image Prompter frame package. */
async function buildFramePackage(pointId: string): Promise<{
  notation: string;
  shotType: string;
  cameraAngle: string;
  prose: string;
  summary: string;
  heading: string;
  characters: Array<{
    name: string;
    tag: string;
    entityType: string;
    fields: Record<string, string>;
  }>;
  actions: string[];
  dialogue: Array<{ speaker: string; text: string }>;
  signals: string[];
  mediaStyle: string;
}> {
  // Point record
  const [point] = await db
    .select()
    .from(points)
    .where(eq(points.id, pointId))
    .limit(1);
  if (!point) throw new Error(`Point not found: ${pointId}`);

  // Media style
  const mediaStyle = await loadMediaStyle(point.sourceId);

  // Heading — walk up to parent scene if beat lacks INT/EXT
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

  // Frame components
  const fcs = await db
    .select()
    .from(frameComponents)
    .where(eq(frameComponents.framePointId, pointId));

  const actions = fcs
    .filter(fc => fc.componentType === 'action')
    .sort((a, b) => (a.ordinal ?? 0) - (b.ordinal ?? 0))
    .map(fc => fc.content ?? '');

  const dialogue = fcs
    .filter(fc => fc.componentType === 'dialogue')
    .sort((a, b) => (a.ordinal ?? 0) - (b.ordinal ?? 0))
    .map(fc => ({ speaker: fc.speaker ?? 'UNKNOWN', text: fc.content ?? '' }));

  const signals = fcs
    .filter(fc => fc.componentType === 'signals')
    .sort((a, b) => (a.ordinal ?? 0) - (b.ordinal ?? 0))
    .map(fc => fc.content ?? '');

  // Infer shot type / camera angle from signals
  const signalsText = signals.join(' ').toLowerCase();
  const shotMatch = signalsText.match(/(?:wide shot|full shot|medium shot|medium close-up|close-up|extreme close-up|over-the-shoulder|two-shot|pov)/);
  const angleMatch = signalsText.match(/(?:eye level|low angle|high angle|dutch angle|bird's eye|worm's eye)/);

  // Entity presence with fields
  const presenceRows = await db
    .select({
      entityId: pointEntityPresence.entityId,
      entityType: pointEntityPresence.entityType,
      characterName: pointEntityPresence.characterName,
    })
    .from(pointEntityPresence)
    .where(eq(pointEntityPresence.pointId, pointId));

  const characters: Array<{ name: string; tag: string; entityType: string; fields: Record<string, string> }> = [];
  for (const row of presenceRows.filter(r => r.entityType === 'character').slice(0, 4)) {
    const [entity] = await db
      .select({ name: entities.name, tag: entities.tag, entityType: entities.entityType })
      .from(entities)
      .where(eq(entities.id, row.entityId))
      .limit(1);
    if (!entity) continue;
    const fields = await loadEntityFieldMap(row.entityId);
    characters.push({
      name: entity.name,
      tag: entity.tag ?? '',
      entityType: entity.entityType,
      fields,
    });
  }

  return {
    notation: point.breadcrumb ?? pointId,
    shotType: shotMatch?.[0] ?? 'medium shot',
    cameraAngle: angleMatch?.[0] ?? 'eye level',
    prose: point.prose?.slice(0, 800) ?? '',
    summary: point.summary?.slice(0, 400) ?? '',
    heading,
    characters,
    actions,
    dialogue,
    signals,
    mediaStyle: set_media_type(mediaStyle),
  };
}

export async function genDraftFrame(
  sourceId: string,
  pointId: string,
): Promise<GenFormResult> {
  logger.info({ pointId }, '[DraftFrame] Building frame package');

  // 1. Build the frame package from scene graph data
  const fp = await buildFramePackage(pointId);

  // 2. Assemble NL prompt — original 8798474 formula:
  //    mediaPrefix, cinematic scene, location, lighting, mood,
  //    action/prose (primary visual), summary, characters, shot type, negative
  const nlParts: string[] = [fp.mediaStyle];

  // Parse INT/EXT and location from heading
  const headingStr = fp.heading || '';
  const intExt = /^INT\b/i.test(headingStr) ? 'INT' : 'EXT';
  const location = headingStr
    .replace(/^(INT|EXT|INT\/EXT)\s*[-./]?\s*/i, '')
    .split(/\s*-\s*/)[0]?.trim() || '';
  const headingLower = headingStr.toLowerCase();
  const timeOfDay = headingLower.includes('night') ? 'night'
    : headingLower.includes('dawn') ? 'dawn'
    : headingLower.includes('dusk') ? 'dusk'
    : headingLower.includes('sunset') ? 'dusk'
    : headingLower.includes('morning') ? 'morning'
    : 'day';

  // Scene setting — readable natural language
  nlParts.push(`cinematic ${intExt === 'INT' ? 'interior' : 'exterior'} scene`);
  if (location) nlParts.push(location);
  nlParts.push(`${timeOfDay} lighting`);

  // Infer mood from beat prose + dialogue text
  const actionText = fp.actions.join(' ').trim()
    || fp.prose?.slice(0, 600)
    || fp.summary?.slice(0, 400)
    || '';
  const dialogueText = fp.dialogue.map(dl => dl.text).join(' ');
  const inferredMood = inferMood(actionText + ' ' + dialogueText);
  nlParts.push(`${inferredMood} mood`);

  // Beat action / prose — the core visual description (early in prompt for weight)
  if (actionText) {
    nlParts.push(actionText.slice(0, 500));
  }
  // Add summary if different from action
  if (fp.summary && fp.summary !== actionText?.slice(0, fp.summary.length)) {
    nlParts.push(fp.summary.slice(0, 200));
  }

  // Character descriptions — structured, capped per char
  for (const c of fp.characters.slice(0, 3)) {
    const charDesc: string[] = [c.name];
    if (c.fields.hair_color) charDesc.push(`${c.fields.hair_color} hair`);
    if (c.fields.hair_length) charDesc.push(c.fields.hair_length);
    if (c.fields.hair_style) charDesc.push(`${c.fields.hair_style} style`);
    if (c.fields.build) charDesc.push(`${c.fields.build} build`);
    if (c.fields.skin) charDesc.push(`${c.fields.skin} skin`);
    const clothing = (c.fields.clothing ?? '').split(',').map(s => s.trim()).filter(Boolean);
    if (clothing.length > 0) charDesc.push(`wearing ${clothing.slice(0, 3).join(', ')}`);
    const rawDesc = c.fields.appearance ?? c.fields.body ?? '';
    if (rawDesc) charDesc.push(rawDesc.slice(0, 150));
    nlParts.push(charDesc.join(', '));
  }

  // Shot type heuristic
  const numChars = fp.characters.length;
  const hasDialogue = fp.dialogue.length > 0;
  nlParts.push(inferShotType(numChars, hasDialogue));

  nlParts.push('no text, no watermark, no words visible in image');

  const prompt = nlParts.filter(Boolean).join(', ')
    .replace(/,\s*,/g, ',').replace(/\s{2,}/g, ' ').trim();

  logger.info({ pointId, promptLen: prompt.length, charCount: fp.characters.length, mood: inferredMood }, '[DraftFrame] Prompt ready → PImage');

  // 3. Send to PImage — 1344×768 (16:9 landscape for storyboard)
  const result = await callPImage({ prompt, width: 1344, height: 768 });

  if (!result.success || !result.outputUrl) {
    return { success: false, outputUrl: null, prompt, error: result.error ?? 'PImage draft generation failed' };
  }

  return {
    success: true,
    outputUrl: result.outputUrl,
    prompt,
    error: null,
  };
}

// ═══════════════════════════════════════════════════════════════════════
// FORM 3 — BUILD FRAME
// Nano Banana Pro · 16:9 · reference imgs + draft img + Grok prompt
// ═══════════════════════════════════════════════════════════════════════

export async function genBuildFrame(
  sourceId: string,
  pointId: string,
): Promise<GenFormResult> {
  logger.info({ pointId }, '[BuildFrame] Nano Banana Pro + Grok prompt');

  // 1. Load existing draft image
  const [existingShot] = await db
    .select({ id: beatShots.id, imageUrl: beatShots.imageUrl })
    .from(beatShots)
    .where(and(eq(beatShots.pointId, pointId), eq(beatShots.sourceId, sourceId)))
    .orderBy(desc(beatShots.createdAt))
    .limit(1);

  // 2. Resolve entity reference images
  const refs = await resolveReferencesForPoint(pointId);
  const refUrls = refs
    .filter(r => r.source !== 'none' && r.imageUrl)
    .map(r => r.imageUrl);

  // 3. Load all images as data URIs — draft first, then entity refs
  const imageInputs: string[] = [];

  if (existingShot?.imageUrl) {
    try {
      const draftUri = await loadImageAsDataUri(existingShot.imageUrl);
      imageInputs.push(draftUri);
      logger.info('[BuildFrame] Draft image loaded as img[0]');
    } catch (err) {
      logger.warn({ error: err instanceof Error ? err.message : String(err) }, '[BuildFrame] Failed to load draft image');
    }
  }

  for (const url of refUrls.slice(0, 5)) {
    try {
      const uri = await loadImageAsDataUri(url);
      imageInputs.push(uri);
    } catch (err) {
      logger.warn({ url, error: err instanceof Error ? err.message : String(err) }, '[BuildFrame] Failed to load ref image');
    }
  }

  // 4. Build scene context for Grok prompt generation
  const boardPrompt = await buildBoardPrompt(pointId);

  // 5. Ask Grok to write the generation prompt + edit list
  const grokResult = await chatJSON<{ generationPrompt: string; editList: string[] }>(
    `You are a cinematic image generation prompt engineer for a storyboard pipeline.
You receive a scene description and must produce a precise Nano Banana Pro image generation prompt.
Rules:
- Describe the visual scene in concrete, physical terms — no abstract concepts
- Include character appearances, positions, lighting, camera angle, and composition
- Reference the input images: img[0] is the draft composition guide, img[1+] are character reference portraits
- Tell the model to match the likeness and wardrobe from the reference images
- Keep the prompt under 250 words
- Output JSON: { "generationPrompt": "...", "editList": ["visual directive 1", "visual directive 2", ...] }`,
    `Scene context:\n${boardPrompt.prompt}\n\nLocation: ${boardPrompt.location ?? 'unspecified'}\nSubjects: ${boardPrompt.subjects.join(', ') || 'none'}\nStyle: ${boardPrompt.stylePrefix}\nHas draft image: ${!!existingShot?.imageUrl}\nEntity reference count: ${refUrls.length}`,
    { temperature: 0.3, maxTokens: 2048 },
  );

  const prompt = grokResult.data.generationPrompt;
  const editList = grokResult.data.editList;

  // Persist editList to the beat shot's generationParams
  if (existingShot?.id) {
    await db
      .update(beatShots)
      .set({ generationParams: { editList } })
      .where(eq(beatShots.id, existingShot.id));
  }

  logger.info({ editListCount: editList.length, imageInputCount: imageInputs.length }, '[BuildFrame] Grok prompt ready');

  // 6. Call Nano Banana Pro with the Grok-made prompt
  let result: ReplicateResult;

  if (imageInputs.length > 0) {
    result = await callNanoBanana2(prompt, imageInputs, '16:9');
  } else {
    // No images available — still call with empty inputs
    logger.warn('[BuildFrame] No reference images — generating without image inputs');
    result = await callNanoBanana2(prompt, [], '16:9');
  }

  if (!result.success || !result.outputUrl) {
    return { success: false, outputUrl: null, prompt, error: result.error ?? 'Nano Banana Pro build generation failed' };
  }

  return {
    success: true,
    outputUrl: result.outputUrl,
    prompt,
    error: null,
    meta: {
      editList,
      hasDraft: !!existingShot?.imageUrl,
      entityRefCount: refUrls.length,
      imageInputCount: imageInputs.length,
    },
  };
}

// ═══════════════════════════════════════════════════════════════════════
// FORM 4 — EDIT FRAME
// PImage Edit · 16:9 · source frame + entity refs + Grok-refined edits
// ═══════════════════════════════════════════════════════════════════════

export interface EditFrameParams {
  beatShotId: string;
  userInput?: string;
  editList?: ContinuityIssue[];
  skipRefinement?: boolean;
}

export async function genEditFrame(params: EditFrameParams): Promise<GenFormResult> {
  const { beatShotId, userInput, editList: providedEditList, skipRefinement } = params;

  // Load the beat shot
  const [shot] = await db
    .select()
    .from(beatShots)
    .where(eq(beatShots.id, beatShotId))
    .limit(1);

  if (!shot) return { success: false, outputUrl: null, prompt: '', error: 'Beat shot not found' };
  if (!shot.imageUrl) return { success: false, outputUrl: null, prompt: '', error: 'Beat shot has no image to edit' };

  // Gather edit list
  let rawEditList: ContinuityIssue[] = providedEditList ?? [];

  // Grok refinement of edit list → structured edit prompt
  let refinedEditPrompt = '';
  if (rawEditList.length > 0 && !skipRefinement) {
    const issuesSummary = rawEditList.map(issue =>
      `[${issue.type}/${issue.severity}] ${issue.description}${issue.entity ? ` (entity: ${issue.entity})` : ''}`
    ).join('\n');

    const grokResult = await chatJSON<{ editPrompt: string; edits: string[] }>(
      `You are an image editing prompt engineer. You receive continuity issues found by a vision model comparing a generated storyboard frame against its script beat.
Your job: convert these issues into a single, precise image-editing prompt that a diffusion model (PImage-Edit) can execute.
Rules:
- Be specific about what to change, add, or remove
- Reference visual elements, not narrative concepts
- Keep the prompt under 200 words
- Output JSON: { "editPrompt": "...", "edits": ["edit1", "edit2", ...] }`,
      `Original generation prompt: ${shot.prompt ?? '(none)'}\n\nContinuity issues:\n${issuesSummary}`,
      { temperature: 0.2, maxTokens: 1024 },
    );

    refinedEditPrompt = grokResult.data.editPrompt;
    logger.info({ edits: grokResult.data.edits }, '[EditFrame] Grok refined edit list');
  } else if (rawEditList.length > 0) {
    refinedEditPrompt = rawEditList
      .map(i => {
        if (i.type === 'remove') return `Remove: ${i.description}`;
        if (i.type === 'missing') return `Add: ${i.description}`;
        if (i.type === 'alter') return `Change: ${i.description}`;
        return i.description;
      })
      .join('. ');
  }

  // Load entity reference images
  const entityRefs = shot.pointId
    ? await loadEntityRefUrls(shot.pointId, 4)
    : { urls: [], names: [] };

  // Assemble 4-part structured prompt
  const promptParts: string[] = [];
  promptParts.push('Edit image: maintain original image structure and composition');

  if (userInput?.trim()) {
    promptParts.push(`User direction: ${userInput.trim()}`);
  }

  if (refinedEditPrompt) {
    promptParts.push(`Edit list: ${refinedEditPrompt}`);
  }

  if (entityRefs.urls.length > 0) {
    const refLabels = entityRefs.names.map((name, i) => `img${i + 2} (${name})`).join(', ');
    promptParts.push(`Reference image handling: replace the main actors with these subjects — ${refLabels}. Maintain their likeness, clothing, and features from the reference images`);
  }

  promptParts.push('Maintain cinematic quality, no text, no watermark');

  const prompt = promptParts.join('. ');

  // images[0] = source frame, images[1..N] = entity reference portraits
  const images = [shot.imageUrl, ...entityRefs.urls].slice(0, 5);

  logger.info({ imageCount: images.length, hasEditList: rawEditList.length > 0, hasUserInput: !!userInput }, '[EditFrame] Calling PImage Edit');

  const result = await callPImageEdit({
    prompt,
    images,
    aspect_ratio: '16:9',
  });

  if (!result.success || !result.outputUrl) {
    return { success: false, outputUrl: null, prompt, error: result.error ?? 'PImage Edit frame edit failed' };
  }

  return {
    success: true,
    outputUrl: result.outputUrl,
    prompt,
    error: null,
    meta: {
      editList: rawEditList,
      entityRefsUsed: entityRefs.urls.length,
      refinedByGrok: !skipRefinement && rawEditList.length > 0,
    },
  };
}
