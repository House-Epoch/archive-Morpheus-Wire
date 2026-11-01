import sharp from 'sharp';

// INLINE MEDIA: a tool that creates, finishes or lists media also returns the pictures themselves as MCP image content blocks
// ({ type: 'image', data, mimeType: 'image/jpeg' }), so the agent and the person see them without opening a link. One helper,
// wired once where a tool result becomes MCP content (app.js), not per tool. A preview is a downscaled JPEG; a video gives its stored
// poster frame, or the link only (no ffmpeg here, no new dependency). A preview that cannot be made never fails the tool: the link
// stays and the text says why.
export const INLINE_MAX_PX = 1024, INLINE_QUALITY = 80, INLINE_MAX_IMAGES = 8, INLINE_FETCH = 4;

// Tools whose results name media the caller should see: the ones that create or finish media, read results, link or list.
export const INLINE_TOOLS = new Set([
  'generate_style_reference', 'explore_image', 'import_style_reference', 'import_exploration_image', 'finalize_media_upload',
  'compose_board_sheets', 'compose_director_board', 'prepare_style_transfer', 'assemble_workspace',
  'read_wave', 'review_results', 'read_provider_job', 'collect_provider_job', 'link_stored_result', 'get_execution_updates',
  'link_node_media', 'list_node_media', 'list_media', 'get_media_delivery',
]);
// Media ids a job read lists as INPUTS are not its results.
const SKIP_KEYS = new Set(['inputs_bound', 'inputs', 'upload']);
const IMAGE = /^image\/(png|jpeg|webp|gif|tiff|avif)$/;

// Every media id a result names, in order, without repeats.
export function mediaIdsIn(value, out = new Set(), depth = 0) {
  if (!value || typeof value !== 'object' || depth > 6 || out.size >= 500) return out;
  if (Array.isArray(value)) { for (const v of value) mediaIdsIn(v, out, depth + 1); return out; }
  for (const [k, v] of Object.entries(value)) {
    if (SKIP_KEYS.has(k)) continue;
    if (k === 'media_id' && typeof v === 'string') out.add(v);
    else mediaIdsIn(v, out, depth + 1);
  }
  return out;
}

// One downscaled JPEG preview (longest side <= 1024 px, quality 80) as an MCP image block. A transparent picture sits on white.
export async function previewBlock(bytes) {
  const jpeg = await sharp(bytes, { limitInputPixels: 80_000_000 }).rotate().resize({ width: INLINE_MAX_PX, height: INLINE_MAX_PX, fit: 'inside', withoutEnlargement: true })
    .flatten({ background: '#ffffff' }).jpeg({ quality: INLINE_QUALITY }).toBuffer();
  return { type: 'image', data: jpeg.toString('base64'), mimeType: 'image/jpeg' };
}

// Stored media never changes under its id, so a preview is kept (bounded) and polling tools do not download it again.
const KEPT = new Map(), KEPT_MAX = 64;
const keep = (key, block) => { KEPT.set(key, block); if (KEPT.size > KEPT_MAX) KEPT.delete(KEPT.keys().next().value); return block; };

// The preview of one media id: { block } or { link_only: 'video' } or { skip: true } or { error }.
async function previewOf(ctx, project_id, media_id) {
  const key = ctx.owner + '/' + project_id + '/' + media_id;
  if (KEPT.has(key)) return { block: KEPT.get(key) };
  try {
    const media = await ctx.repo.media(ctx.owner, 'media_capability', { project_id, media_id });
    if (media.status !== 'ready' || media.variant !== 'clean') return { skip: true };
    const mime = String(media.mime_type || '');
    // metadata is caller-supplied at upload: a poster counts only inside this media item's own storage folder.
    const folder = String(media.object_path || '').replace(/[^/]*$/, '');
    const named = media.metadata?.poster_path || media.metadata?.thumbnail_path;
    const base = typeof named === 'string' && named.startsWith(folder) ? named.slice(folder.length) : null;
    const poster = folder && base && /^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$/.test(base) && !base.includes('..') ? folder + base : null;
    if (IMAGE.test(mime) || (mime.startsWith('video/') && poster)) return { block: keep(key, await previewBlock(await ctx.repo.download(IMAGE.test(mime) ? media.object_path : poster))) };
    return mime.startsWith('video/') ? { link_only: media_id } : { skip: true };
  } catch (error) { return { error: media_id + ' (' + (error.message || 'unavailable') + ')' }; }
}

// The extra MCP content for one tool result: image blocks, then at most one text note. [] when the tool is out of scope.
export async function inlineMedia(ctx, tool, args, result) {
  if (!INLINE_TOOLS.has(tool.name)) return [];
  const project_id = result.data?.project_id ?? args?.project_id;
  const ids = [...mediaIdsIn(result.data)];
  if (!project_id || !ids.length) return [];
  const blocks = [], links = [], errors = [];
  let at = 0;
  while (at < ids.length && blocks.length < INLINE_MAX_IMAGES) {
    const batch = ids.slice(at, at + Math.min(INLINE_FETCH, INLINE_MAX_IMAGES - blocks.length));
    at += batch.length;
    for (const r of await Promise.all(batch.map(id => previewOf(ctx, project_id, id)))) {
      if (r.block) blocks.push(r.block); else if (r.link_only) links.push(r.link_only); else if (r.error) errors.push(r.error);
    }
  }
  const more = ids.length - at;
  const notes = [
    ...(blocks.length ? ['Inline previews: ' + blocks.length + ' (longest side up to ' + INLINE_MAX_PX + ' px).'] : []),
    ...(more > 0 ? [more + ' more media not previewed here; use list_media or get_media_delivery.'] : []),
    ...(links.length ? ['No poster frame is stored for ' + links.length + ' video(s) (' + links.join(', ') + '); use get_media_delivery for the link.'] : []),
    ...(errors.length ? ['Preview unavailable for ' + errors.join('; ') + '; the link is unchanged.'] : []),
  ];
  return [...blocks, ...(links.length || errors.length || more > 0 ? [{ type: 'text', text: notes.join(' ') }] : [])];
}
