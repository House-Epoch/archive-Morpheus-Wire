import { createHash } from 'node:crypto';
import sharp from 'sharp';
import { z } from 'zod';
import { mediaId, projectId, workspaceId } from '../ids.js';
import { fetchHostStyle, hostFile } from '../execution/host-style-import.js';
import { verifyOutput } from '../execution/provider-output.js';
import { MEDIA_LINK_TTL_SECONDS, linkWindow } from '../chat-preview.js';

// THE STYLE REFERENCE SHEET (EJ Q5, 2026-10-26: style-sheet compositing moves to Morpheus Wire). The Studio sends the pictures the
// person chose (the first is the chosen one) and gets back the finished sheet: one look across up to six cells of a 16:9 sheet,
// (ONE picture is kept whole: no crop, no border) each picture cropped to its cell around what draws the eye. Ported from the behaviour of cloud-studio studio/style-sheet.mjs
// (read, not imported). One difference, by Morpheus Wire's own rule (tagged and clean copies): the sheet stored and shown is the
// CLEAN sheet; the STYLE REFERENCE ONLY band goes on its stored tagged copy, stamped when the sheet is linked as the workspace's
// style_ref (links.js), and only generation reads that copy. Code job, free: nothing is generated or paid here.
export const SHEET_SIZE = Object.freeze({ width: 1920, height: 1080 });
const COLS = 3, ROWS = 2, CELLS = COLS * ROWS, GAP = 8, BACKGROUND = '#0b0b0b';
// ONE picture is kept whole (client spec): no crop, no gap, no sheet grid; its own aspect ratio, shrunk only when its long side exceeds this.
const SINGLE_MAX_SIDE = 2048;
export const MAX_PICTURE_BYTES = 10 * 1024 * 1024;
const MAX_PIXELS = 20_000_000;
// The grid for the pictures there are, so none is repeated: 1 full, 2 side by side, 3 in a row, 4 as 2x2, 5 or 6 as 3x2
// (the sixth cell repeats the first only when there are five).
export const gridFor = n => (n <= 1 ? [1, 1] : n === 2 ? [2, 1] : n === 3 ? [3, 1] : n === 4 ? [2, 2] : [COLS, ROWS]);

export async function composeStyleSheet(pictures, { width = SHEET_SIZE.width, height = SHEET_SIZE.height } = {}) {
  const given = (pictures ?? []).filter(b => b && b.length).slice(0, CELLS);
  if (!given.length) throw Object.assign(Error('invalid_request'), { status: 400, details: { reason: 'no_pictures' } });
  if (given.length === 1) {
    const { data, info } = await sharp(given[0]).rotate().resize({ width: SINGLE_MAX_SIDE, height: SINGLE_MAX_SIDE, fit: 'inside', withoutEnlargement: true })
      .png().toBuffer({ resolveWithObject: true });
    return { bytes: data, grid: { cols: 1, rows: 1, cell: { width: info.width, height: info.height }, gap: 0 }, width: info.width, height: info.height };
  }
  const [cols, rows] = gridFor(given.length);
  const cw = Math.floor((width - GAP * (cols + 1)) / cols), ch = Math.floor((height - GAP * (rows + 1)) / rows);
  const cells = await Promise.all(Array.from({ length: cols * rows }, async (_, i) => ({
    input: await sharp(given[i % given.length]).rotate().resize(cw, ch, { fit: 'cover', position: sharp.strategy.attention }).png().toBuffer(),
    left: GAP + (i % cols) * (cw + GAP),
    top: GAP + Math.floor(i / cols) * (ch + GAP),
  })));
  const bytes = await sharp({ create: { width, height, channels: 3, background: BACKGROUND } }).composite(cells).png().toBuffer();
  return { bytes, grid: { cols, rows, cell: { width: cw, height: ch }, gap: GAP }, width, height };
}

// One chosen picture: a media item stored here (a clean, ready picture the person can see), the host's file capability (as
// import_style_reference takes it), or the bytes themselves (base64, from the Studio's server).
const picture = z.union([
  z.object({ media_id: mediaId }).strict(),
  z.object({ file: hostFile }).strict(),
  z.object({ data_base64: z.string().min(16).max(Math.ceil(MAX_PICTURE_BYTES * 4 / 3) + 8), mime_type: z.enum(['image/png', 'image/jpeg', 'image/webp']) }).strict(),
]);
export const styleSheetInput = z.object({
  project_id: projectId, workspace_id: workspaceId.optional(), pictures: z.array(picture).min(1).max(CELLS),
  selected_by_person: z.literal(true), idempotency_key: z.string().min(8).max(100),
}).strict();

const fail = (message, status = 400, details) => Object.assign(Error(message), { status, category: 'invalid_input', ...(details ? { details } : {}) });
const hash = text => createHash('sha256').update(text).digest('hex');

async function decoded(bytes, declared) {
  let verified;
  try { verified = verifyOutput(bytes, declared, 'image', MAX_PICTURE_BYTES); } catch { throw fail('invalid_style_image'); }
  if (!['image/png', 'image/jpeg', 'image/webp'].includes(verified.mime)) throw fail('invalid_style_image');
  try { await sharp(bytes, { failOn: 'error', limitInputPixels: MAX_PIXELS }).raw().toBuffer(); } catch { throw fail('invalid_style_image'); }
  return { bytes, sha256: verified.sha256 };
}

async function bytesOf(ctx, project_id, pic) {
  if (pic.media_id) {
    const media = await ctx.repo.media(ctx.owner, 'media_capability', { project_id, media_id: pic.media_id });
    // Only a clean picture, never a tagged copy.
    if (media.status !== 'ready') throw fail('media_not_ready', 409);
    if (media.variant !== 'clean' || !/^image\/(png|jpeg|webp)$/.test(media.mime_type)) throw fail('invalid_style_image');
    return { bytes: await ctx.repo.download(media.object_path), sha256: media.sha256 ?? null, media_id: media.media_id };
  }
  if (pic.file) { const f = await (ctx.fetchHostStyle || fetchHostStyle)(pic.file); return { bytes: f.bytes, sha256: f.sha256 }; }
  return decoded(Buffer.from(pic.data_base64, 'base64'), pic.mime_type);
}

// provenance: merged over the stored provenance (generate_style_reference stores a picture the person has not chosen yet).
export async function makeStyleSheet(ctx, p, { provenance = null } = {}) {
  // Story Atom confirms the person owns the project and the workspace before anything is read or stored (as the style import does).
  if (p.workspace_id) await ctx.storyAtom.requiredMedia(ctx.owner, p.project_id, p.workspace_id);
  else if (ctx.storyAtom?.graphFields) await ctx.storyAtom.graphFields(ctx.owner, { project_id: p.project_id });
  const sources = [];
  for (const pic of p.pictures) sources.push(await bytesOf(ctx, p.project_id, pic));
  const sheet = await composeStyleSheet(sources.map(s => s.bytes));
  const wsId = p.workspace_id ?? null;
  const key = hash(JSON.stringify([ctx.owner, p.project_id, wsId, p.idempotency_key]));
  const metadata = { kind: 'morpheus.style_sheet/v1', workspace_id: wsId, source: 'style_sheet', grid: sheet.grid,
    pictures: sources.map(s => ({ media_id: s.media_id ?? null, sha256: s.sha256 ?? null })), selection_asserted_by: 'agent_after_person_pick', ...(provenance ?? {}) };
  const reservation = await ctx.repo.media(ctx.owner, 'reserve_media_upload', { project_id: p.project_id, idempotency_key: 'style-sheet-reserve-' + key,
    filename: 'style_reference_sheet.png', mime_type: 'image/png', size: sheet.bytes.length, metadata });
  let media = await ctx.repo.media(ctx.owner, 'media_capability', { project_id: p.project_id, media_id: reservation.media_id });
  if (media.status === 'pending') {
    await ctx.repo.store(media.object_path, sheet.bytes, 'image/png');
    await ctx.repo.media(ctx.owner, 'finalize_media_upload', { project_id: p.project_id, media_id: media.media_id, idempotency_key: 'style-sheet-finalize-' + key,
      sha256: hash(sheet.bytes), width: sheet.width, height: sheet.height });
    media = await ctx.repo.media(ctx.owner, 'media_capability', { project_id: p.project_id, media_id: reservation.media_id });
  }
  if (media.status !== 'ready' || media.variant !== 'clean') throw fail('style_import_not_ready', 409);
  return {
    data: { project_id: p.project_id, workspace_id: wsId, media_id: media.media_id, status: 'ready', mime_type: 'image/png',
      width: sheet.width, height: sheet.height, grid: sheet.grid, pictures: p.pictures.length, url: await ctx.repo.preview(media.object_path), expires_in: MEDIA_LINK_TTL_SECONDS,
      linked: false, paid: false,
      next_action: { kind: 'link_media', tool: 'link_node_media', arguments: { project_id: p.project_id, ...(wsId ? { workspace_id: wsId } : {}), node: wsId ?? 'media_style_the_story_look',
        media_id: media.media_id, role: 'style_ref', slot: 'style_reference', idempotency_key: 'style-sheet-link-' + key } } },
    summary: 'The STYLE REFERENCE ' + (p.pictures.length === 1 ? 'picture is ready (kept whole)' : 'sheet is ready (' + p.pictures.length + ' pictures)') + '. Link it to the workspace, then record the workspace style in Story Atom. No paid job ran.',
  };
}

export const styleSheetTool = {
  name: 'compose_style_sheet', title: 'Compose the STYLE REFERENCE sheet', bucket: 'media_drive', scope: ['projects:write', 'media:write'], mutation: true, openWorld: true,
  render: 'json', input: styleSheetInput,
  description: 'Optional: compose the STYLE REFERENCE from one to six pictures the person chose (the normal path is generate_style_reference with ONE picture; the chosen one first; each a stored media_id, a host file, or base64 bytes): ' +
    'ONE picture is kept whole (no crop, no border, its own aspect ratio, shrunk only if its long side exceeds 2048 px); 2 to 6 make a 1920x1080 sheet, one picture per cell (2 side by side, 3 in a row, 4 as 2x2, 5-6 as 3x2), each cropped around what draws the eye. ' +
    'Stores the clean sheet and returns its media id, a ' + linkWindow(MEDIA_LINK_TTL_SECONDS) + ' link and the link step; its STYLE REFERENCE ONLY copy for generation is stamped when it is linked. Free; does not generate or approve spending.',
  run: makeStyleSheet,
};
