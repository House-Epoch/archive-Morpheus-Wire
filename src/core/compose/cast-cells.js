import { createHash } from 'node:crypto';
import sharp from 'sharp';
import { bytesOf, dissectAfterIngest, storeDerived } from './service.js';
import { CAST_CELLS, guideBytes } from './guides.js';
import { approvedPortrait } from '../execution/jobs.js';
import { linkMedia } from '../execution/links.js';
import { checkImage } from '../execution/provider-output.js';
import { sizeFor } from '../execution/openai-images.js';
import { castCellPrompt } from '../prompts/presets.js';

// CAST SHEET BY CELLS (EJ 2026-10-26): a person's sheet is seven single pictures, low-quality GPT Image 2.5 on the OpenAI API, one per
// cell of the cast guide. Step 1: the front and the portrait, from the style reference (image 1) and the person's approved portrait
// (image 2, when there is one). Step 2: the back, the eyes and the three head views, from the style reference and the step 1 front and
// portrait (images 2 and 3), so every cell is the same person in the same clothes. Code then fits each picture to its cell, places
// them into the guide and cuts those same cells (dissect.js): every piece is exact, the portrait is the node's thumbnail, and the whole
// sheet stays an internal link (board-policy.js). Pictures and sheet are internal working files, never listed or delivered.
export const CAST_CELL_PIECES = Object.freeze(['front', 'portrait', 'back', 'eyes', 'profile_left', 'profile_right', 'back_head']);
const BOX = { front: CAST_CELLS.front, back: CAST_CELLS.back, portrait: CAST_CELLS.icon, eyes: CAST_CELLS.eyes,
  profile_left: CAST_CELLS.profile_left, profile_right: CAST_CELLS.profile_right, back_head: CAST_CELLS.back_head };
const REQUIRED = ['name', 'appearance', 'age', 'wardrobe', 'style_line'];
const coded = (message, status, details) => Object.assign(Error(message), { status, ...(details ? { details } : {}) });
const isSet = v => v !== undefined && v !== null && String(v).trim() !== '';

// The key of one run (an approved wave item): the sheet link carries it, so a repeat of the same item never makes a second sheet.
export const castCellsRunKey = (wave_id, item_key) => createHash('sha256').update(wave_id + '|' + item_key).digest('hex').slice(0, 24);

// The graph fields and the reference pictures one sheet is made from. Refused before anything is made when a field or the style is missing.
async function castInputs(ctx, { project_id, workspace_id, node }) {
  const answer = await ctx.storyAtom.graphFields(ctx.owner, { project_id, workspace_id, node });
  const who = answer?.identity;
  if (!who) throw coded('cast_identity_unknown', 409, { node });
  if (!answer.style_ref) throw coded('style_not_confirmed', 409, { node });
  const portrait = await approvedPortrait(ctx, { project_id, workspace_id, node }, who);
  const fields = { name: who.character_name, appearance: who.appearance, age: who.age == null ? null : String(who.age), wardrobe: who.wardrobe,
    mark: who.notable_mark, style_line: answer.style_line };
  if (portrait) {
    for (const k of ['appearance', 'age', 'wardrobe']) {
      if (!isSet(fields[k])) fields[k] = 'as shown in the reference portrait';
    }
  }
  const missing = REQUIRED.filter(k => !isSet(fields[k]));
  if (missing.length) throw coded('preset_field_missing', 409, { route: 'cast_cells', missing });
  // References go in as their name-tagged copies, as every generation input does (the style reference with its band).
  const style = await bytesOf(ctx, project_id, answer.style_ref, { node: answer.media_style ?? null, also: workspace_id ? [workspace_id] : [] });
  return { fields, style, photo: portrait ? await bytesOf(ctx, project_id, portrait, { node }) : null, portrait_media_id: portrait };
}

// Fit a picture to its cell (cover, centered) and place every cell into the guide: a 2048×1152 sheet whose cells are exactly the cut's.
export async function composeCastSheet(cells) {
  const layers = [];
  for (const c of cells) {
    const b = BOX[c.piece];
    layers.push({ input: await sharp(c.bytes).resize(b.w, b.h, { fit: 'cover', position: 'centre' }).png().toBuffer(), left: b.x, top: b.y });
  }
  return sharp(await guideBytes('cast_turnaround')).composite(layers).png().toBuffer();
}

export async function makeCastCells(ctx, { project_id, workspace_id = null, node, run_key }) {
  if (!ctx.images) throw coded('openai_images_not_configured', 503);
  const { fields, style, photo, portrait_media_id } = await castInputs(ctx, { project_id, workspace_id, node });
  const made = [];
  const make = async (piece, references) => {
    const out = await ctx.images({ prompt: castCellPrompt(piece, { ...fields, photo: Boolean(photo) }), size: sizeFor(BOX[piece].w / BOX[piece].h), references });
    const { problems } = await checkImage(out.bytes, {});
    if (problems.length) throw coded('cast_cell_failed_check', 422, { piece, problems });
    const media_id = await storeDerived(ctx, project_id, { bytes: out.bytes, filename: 'cast_cell_' + piece + '.png', kind: 'morpheus.cast_cell/v1', internal: true,
      details: { node, piece, run_key, model: out.model, size: out.size } });
    const cell = { piece, bytes: out.bytes, media_id, usage: out.usage };
    made.push(cell);
    return cell;
  };
  const first = [style, ...(photo ? [photo] : [])];
  const [front, portrait] = await Promise.all([make('front', first), make('portrait', first)]);
  await Promise.all(['back', 'eyes', 'profile_left', 'profile_right', 'back_head'].map(piece => make(piece, [style, front.bytes, portrait.bytes])));
  const cells = CAST_CELL_PIECES.map(piece => made.find(c => c.piece === piece));
  const bytes = await composeCastSheet(cells);
  const sheet = await storeDerived(ctx, project_id, { bytes, filename: 'cast_turnaround.png', kind: 'morpheus.cast_turnaround/v1', internal: true,
    details: { node, run_key, cells: cells.map(c => ({ piece: c.piece, media_id: c.media_id })), portrait: portrait_media_id } });
  const association = { node, role: 'sheet', slot: 'cast_turnaround', workspace_id };
  await linkMedia(ctx, project_id, { ...association, media_id: sheet, association_meta: { run_key, made_by: 'cast_cells' } }, { idempotency_key: 'cells-sheet-' + run_key });
  const dissected = await dissectAfterIngest(ctx, { job_id: 'cells_' + run_key, project_id, workspace_id, spec: { route: 'cast_turnaround', dissect: { kind: 'turnaround' }, association } },
    { media_id: sheet, bytes, mime: 'image/png' });
  return { sheet, cells: cells.map(c => ({ piece: c.piece, media_id: c.media_id })), pieces: dissected?.media ?? [], usage: cells.map(c => c.usage) };
}
