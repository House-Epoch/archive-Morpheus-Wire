import { createHash } from 'node:crypto';
import { z } from 'zod';
import { projectId, mediaId, workspaceId } from '../ids.js';
import { REPLICATE_ZIMAGE_MODEL, zImageUsd } from '../execution/replicate-images.js';
import { ZIMAGE } from '../execution/routes.js';
import { makeStyleSheet } from './style-sheet.js';
import { higgsfieldPicture, pictureRoute } from './higgsfield-picture.js';
import { MEDIA_LINK_TTL_SECONDS, linkWindow } from '../chat-preview.js';

// ONE connector call that makes ONE style picture from words (Nik D-20261031-122: Z-Image is the native route for a style reference, the
// way the web Studio explores a look with no input image). The picture goes through compose_style_sheet's own code (makeStyleSheet: one
// picture kept whole, stored clean); its STYLE REFERENCE ONLY band is stamped on the generation copy when it is linked as the workspace's
// style_ref (links.js), exactly as for an imported or composed style. No host file is needed.
// PRICE: on the Wallet (hosted Replicate) free to the person, Morpheus Wire's own cost; on the person's Higgsfield (owner ruling 2026-11-11)
// Higgsfield charges its own credits (personPrice). No wave and no APPROVE either way.
export const STYLE_SIZE = Object.freeze([1328, 752]); // 16:9, under 1 MP
const PRICE = Object.freeze({ credits: 0, unit: 'credits', charged_to_person: false, requires_approval: false,
  model: REPLICATE_ZIMAGE_MODEL, our_cost_usd_estimate: zImageUsd(STYLE_SIZE), note: 'Free for the person: Morpheus Wire pays for this picture.' });
export const STYLE_ASPECT = '16:9';
// On the person's Higgsfield the picture is theirs to pay for, at Higgsfield's own price (no amount is tracked here; none blocks).
export const personPrice = model => ({ credits: null, unit: 'credits', charged_to_person: true, requires_approval: false, model, provider: 'higgsfield',
  note: 'Made on the person\'s Higgsfield account, which charges its own credits for it.' });
// provider: as for a job (left out, the account's selection, else the Wallet). Higgsfield runs Z-Image there; the Wallet runs it on Replicate.
export const pictureProvider = z.enum(['higgsfield', 'runway', 'morpheus_wallet']).optional()
  .describe('Optional. Left out: the provider selected in the person\'s account, else the Morpheus Wallet. higgsfield makes the picture on their connected Higgsfield account.');

export const styleGenerateInput = z.object({
  project_id: projectId, workspace_id: workspaceId,
  look: z.string().trim().min(3).max(2000).describe('The look in words: medium, palette, light, texture, mood.'),
  context: z.string().trim().max(2000).optional().describe('Optional workspace context: what the story is about, its place and period.'),
  note: z.string().trim().max(500).optional().describe('Regenerate: what to change about the previous picture.'),
  regenerate_of: mediaId.optional().describe('Regenerate: the media id of the picture this replaces.'),
  provider: pictureProvider,
  idempotency_key: z.string().min(8).max(100),
}).strict();

const oneLine = text => text.replace(/\s+/g, ' ').replace(/[.\s]+$/, '');
export const stylePrompt = ({ look, context, note }) => [
  'A single picture that establishes the visual look of a film: ' + oneLine(look),
  context ? 'Story context: ' + oneLine(context) : '',
  note ? 'Change requested by the person: ' + oneLine(note) : '',
  'One whole image, no text, no captions, no watermark, no border, no collage',
].filter(Boolean).join('. ') + '.';

const fail = (message, status, details) => Object.assign(Error(message), { status, category: 'invalid_input', ...(details ? { details } : {}) });
// A repeat of the same call returns the same picture instead of a second model run (process-local; one hour).
const MADE = new Map();

export async function generateStyleReference(ctx, p) {
  const key = createHash('sha256').update(JSON.stringify([ctx.owner, p.project_id, p.workspace_id, p.idempotency_key])).digest('hex');
  const hit = MADE.get(key);
  if (hit && Date.now() - hit.at < 3600_000) return hit.result;
  // Z-Image on the person's Higgsfield when that is the provider (owner ruling 2026-11-11), else on the Wallet's Replicate key.
  const route = await pictureRoute(ctx, { provider: p.provider, model: ZIMAGE, aspect_ratio: STYLE_ASPECT });
  if (route.engine === 'replicate' && !ctx.replicate) throw fail('replicate_not_configured', 503);
  // Story Atom confirms the person owns the project and workspace before anything is made.
  await ctx.storyAtom.requiredMedia(ctx.owner, p.project_id, p.workspace_id);
  const [width, height] = STYLE_SIZE;
  const prompt = stylePrompt(p);
  let made, model, input;
  if (route.engine === 'higgsfield') {
    const h = await higgsfieldPicture(ctx, { model: ZIMAGE, prompt, aspect_ratio: STYLE_ASPECT });
    made = { url: h.url, provider_job_id: h.job_id }; model = h.model; input = { prompt, aspect_ratio: STYLE_ASPECT };
  } else {
    input = { prompt, width, height, output_format: 'png' };
    made = await ctx.replicate.generate(REPLICATE_ZIMAGE_MODEL, input); model = REPLICATE_ZIMAGE_MODEL;
  }
  const hosted = route.engine === 'replicate';
  const file = await ctx.outputs('higgsfield', made.url, { expectedKind: 'image' });
  if (file.problems?.length) throw fail('style_generation_failed', 502, { problems: file.problems.map(x => x?.code ?? x) });
  const sheet = await makeStyleSheet(ctx, { project_id: p.project_id, workspace_id: p.workspace_id, idempotency_key: p.idempotency_key,
    pictures: [{ data_base64: Buffer.from(file.bytes).toString('base64'), mime_type: file.mime }] },
  { provenance: { kind: 'morpheus.generated_style_reference/v1', source: 'generated', model, engine: route.engine, ...(hosted ? { prediction_id: made.prediction_id } : { higgsfield_job_id: made.provider_job_id }),
    selection_asserted_by: 'pending_person_confirmation', ...(p.regenerate_of ? { regenerate_of: p.regenerate_of } : {}) } });
  const d = sheet.data;
  const result = { data: { project_id: d.project_id, workspace_id: d.workspace_id, media_id: d.media_id, status: 'ready', mime_type: d.mime_type, width: d.width, height: d.height,
    url: d.url, expires_in: d.expires_in, linked: false, paid: !hosted, price: hosted ? PRICE : personPrice(model), model, final_prompt: input.prompt, ...(p.regenerate_of ? { regenerate_of: p.regenerate_of } : {}),
    dispatched_on: { engine: route.engine, model, account: hosted ? 'morpheus_wallet' : 'person' }, warnings: route.warnings,
    usage: hosted ? { owner: ctx.owner, route: 'style_reference', model, native: true, prediction_id: made.prediction_id, estimate_usd: PRICE.our_cost_usd_estimate }
      : { owner: ctx.owner, route: 'style_reference', model, native: false, higgsfield_job_id: made.provider_job_id },
    next_action: { kind: 'show_then_confirm',
      instruction: 'Show this picture to the person (the url) and ask whether it is the look they want. If it is not, call generate_style_reference again with a note and a new idempotency_key. When they confirm, call link_node_media with link.',
      link: d.next_action } },
  summary: 'Made one style reference picture (Z-Image, ' + (hosted ? 'hosted: free, nothing is charged' : 'on the person\'s Higgsfield account, which charges its own credits') + '; no approval is needed). Show it to the person and ask them to confirm, then link it as the workspace style_ref.' };
  MADE.set(key, { at: Date.now(), result });
  return result;
}

export const generateStyleReferenceTool = {
  name: 'generate_style_reference', title: 'Generate a style reference picture', bucket: 'media_drive', scope: ['projects:write', 'media:write'], mutation: true, openWorld: true,
  render: 'json', input: styleGenerateInput,
  description: "Make ONE style reference picture (Z-Image) from a text description of the look (and optional workspace context); no host file upload. " +
    "With Higgsfield as the provider (named, or selected in the account) it is made on the person's Higgsfield account (they pay its credits); otherwise on the Morpheus Wallet, free (price.credits 0). dispatched_on says which. " +
    'Stores the clean picture (the STYLE REFERENCE ONLY banner runs diagonally across the middle and is stamped when it is linked) and returns its media id, a ' + linkWindow(MEDIA_LINK_TTL_SECONDS) + ' link, the price and the next step: show it to the person, ask them to confirm, then link it ' +
    '(link_node_media role style_ref, slot style_reference, node = the workspace id). To change it pass note (and regenerate_of) with a new idempotency_key. No approval is needed.',
  run: generateStyleReference,
};
