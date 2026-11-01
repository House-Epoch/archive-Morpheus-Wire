import { createHash } from 'node:crypto';
import sharp from 'sharp';
import { z } from 'zod';
import { mediaId, projectId, workspaceId } from '../ids.js';
import { REPLICATE_NANO_MODEL, REPLICATE_ZIMAGE_MODEL, zImageUsd } from '../execution/replicate-images.js';
import { storeExplorationBytes } from '../execution/exploration-import.js';
import { MEDIA_LINK_TTL_SECONDS, linkWindow } from '../chat-preview.js';

// ONE connector call that makes ONE exploration picture, the way the web Studio does (cloud-studio studio/explore-images.mjs, same model rule):
// no input picture -> Z-Image Turbo (width and height, at most 1 MP); with input pictures -> Nano Banana 2.1 at 1K with Google web and image
// search grounding on (image_input, aspect ratio). Both run on Replicate through this service's own client (ctx.replicate). The picture is
// stored as a clean ready media item and its media id feeds import_exploration_image (cast or place base) or link_node_media; the person
// picks first. Nothing is linked here and no host file is needed. FREE to the person: the model run is Morpheus Wire's own cost.
export const EXPLORE_SIZES = Object.freeze(['1:1', '2:3', '3:2', '9:16', '16:9']);
const Z_SIZES = Object.freeze({ '1:1': [992, 992], '2:3': [800, 1200], '3:2': [1200, 800], '9:16': [752, 1328], '16:9': [1328, 752] });
export const NANO_1K_USD = 0.0336;
const REF_MAX_PX = 1024;
// No word that names a drawing medium: the medium comes from the look the prompt describes (Studio explore-images.mjs PREFIX).
const PREFIX = 'Visual frame from the story, faithful to the target medium (live action, animation, 3D/Unreal render, or stylistic art): ';

export const exploreImageInput = z.object({
  project_id: projectId, workspace_id: workspaceId.optional(),
  prompt: z.string().trim().min(3).max(4000).describe('What the picture shows, in words: subject, setting, medium, light, mood.'),
  size: z.enum(EXPLORE_SIZES).default('1:1'),
  reference_media_ids: z.array(mediaId).max(6).default([]).describe('Optional stored pictures to draw from (an edit or a reference): the picture is then made with Nano Banana 2.1.'),
  idempotency_key: z.string().min(8).max(100),
}).strict();

const fail = (message, status, details) => Object.assign(Error(message), { status, category: 'invalid_input', ...(details ? { details } : {}) });
const hash = text => createHash('sha256').update(text).digest('hex');
// A repeat of the same call returns the same picture instead of a second model run (process-local; one hour).
const MADE = new Map();

async function referenceUris(ctx, p) {
  const out = [];
  for (const id of p.reference_media_ids) {
    const media = await ctx.repo.media(ctx.owner, 'media_capability', { project_id: p.project_id, media_id: id });
    if (media.status !== 'ready') throw fail('media_not_ready', 409);
    if (media.variant !== 'clean' || !/^image\/(png|jpeg|webp)$/.test(media.mime_type)) throw fail('invalid_request', 400, { reason: 'reference_not_a_picture' });
    const small = await sharp(await ctx.repo.download(media.object_path)).rotate().resize(REF_MAX_PX, REF_MAX_PX, { fit: 'inside', withoutEnlargement: true }).jpeg({ quality: 88 }).toBuffer();
    out.push('data:image/jpeg;base64,' + small.toString('base64'));
  }
  return out;
}

export async function exploreImage(ctx, p) {
  if (!ctx.replicate) throw fail('replicate_not_configured', 503);
  const key = hash(JSON.stringify([ctx.owner, p.project_id, p.idempotency_key]));
  const hit = MADE.get(key);
  if (hit && Date.now() - hit.at < 3600_000) return hit.result;
  // Story Atom confirms the person owns the project (and workspace) before anything is made.
  if (p.workspace_id) await ctx.storyAtom.requiredMedia(ctx.owner, p.project_id, p.workspace_id);
  else if (ctx.storyAtom?.graphFields) await ctx.storyAtom.graphFields(ctx.owner, { project_id: p.project_id });
  const prompt = PREFIX + p.prompt;
  const refs = await referenceUris(ctx, p);
  let model, usd, input;
  if (refs.length) {
    model = REPLICATE_NANO_MODEL; usd = NANO_1K_USD;
    input = { prompt, image_input: refs, aspect_ratio: p.size, resolution: '1K', google_search: true, image_search: true, output_format: 'png' };
  } else {
    const [width, height] = Z_SIZES[p.size];
    model = REPLICATE_ZIMAGE_MODEL; usd = zImageUsd([width, height]);
    input = { prompt, width, height, output_format: 'png' };
  }
  const made = await ctx.replicate.generate(model, input);
  const file = await ctx.outputs('higgsfield', made.url, { expectedKind: 'image' });
  if (file.problems?.length) throw fail('exploration_failed', 502, { problems: file.problems.map(x => x?.code ?? x) });
  const info = await sharp(file.bytes).metadata();
  const stored = { bytes: file.bytes, mime: file.mime, size: file.bytes.length, sha256: hash(file.bytes), width: info.width, height: info.height };
  const metadata = { kind: 'morpheus.exploration_image/v1', source: 'exploration', generated: true, model, prediction_id: made.prediction_id,
    references: p.reference_media_ids, selection_asserted_by: 'pending_person_pick' };
  const media = await storeExplorationBytes(ctx, p, key, stored, metadata, 'exploration_picture.' + (file.mime === 'image/jpeg' ? 'jpg' : 'png'));
  if (media.status !== 'ready' || media.variant !== 'clean') throw fail('exploration_failed', 409);
  const result = { data: { project_id: p.project_id, workspace_id: p.workspace_id ?? null, media_id: media.media_id, status: 'ready', mime_type: media.mime_type,
    width: info.width, height: info.height, url: await ctx.repo.preview(media.object_path), expires_in: MEDIA_LINK_TTL_SECONDS, linked: false, paid: false,
    price: { credits: 0, unit: 'credits', charged_to_person: false, requires_approval: false, model, our_cost_usd_estimate: usd, note: 'Free for the person: Morpheus Wire pays for this picture.' },
    model, final_prompt: input.prompt, ...(refs.length ? { references: refs.length } : {}),
    usage: { owner: ctx.owner, route: 'exploration', model, native: true, prediction_id: made.prediction_id, estimate_usd: usd },
    next_action: { kind: 'show_then_pick',
      instruction: 'Show this picture to the person (the url). When they pick it for a cast member or a place, call import_exploration_image with this media_id (selected_by_person true); to use it elsewhere, call link_node_media.' } },
  summary: 'Made one exploration picture (' + (refs.length ? 'Nano Banana 2.1' : 'Z-Image') + '). Free: nothing is charged and no approval is needed. Show it to the person; nothing is linked yet.' };
  MADE.set(key, { at: Date.now(), result });
  return result;
}

export const exploreImageTool = {
  name: 'explore_image', title: 'Make an exploration picture', bucket: 'media_drive', scope: ['projects:write', 'media:write'], mutation: true, openWorld: true,
  render: 'json', input: exploreImageInput,
  description: 'Make ONE exploration picture from a text description on Morpheus Wire\'s own image routes, with no host upload: Z-Image Turbo when no reference is given, Nano Banana 2.1 (1K, web and image search grounding) when reference_media_ids are given. ' +
    'Stores the clean picture and returns its media id, a ' + linkWindow(MEDIA_LINK_TTL_SECONDS) + ' link and the next step: show it to the person; the one they pick is taken with import_exploration_image (cast or place base) or link_node_media. Exploration pictures are for exploring: the style reference, cast images, storyboards and clips are made by their own tools. ' +
    'Repeat the same idempotency_key to read the same picture back. FREE to the person: price.credits is 0 and no approval is needed.',
  run: exploreImage,
};
