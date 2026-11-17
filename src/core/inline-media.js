import { mkdtemp, writeFile, readFile, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { chatThumbnailWebp, chatThumbnailPath } from './chat-preview.js';

// INLINE MEDIA: a tool that creates, finishes or lists media also returns the media itself as MCP content, so the agent and the
// host can render a preview and import a media attachment; image blocks alone may be visible only to the agent. One helper, wired once where a tool result becomes MCP content (app.js,
// native-media.js), not per tool.
//  - image: the cached lightweight WebP as both an image block and an embedded image resource for host display/import.
//  - video: a WebP poster frame (the stored poster, else one frame cut by FFmpeg, cached the same way), then the full clip as a
//    resource_link (owner link, MEDIA_LINK_TTL_SECONDS) and, when small enough, an embedded resource (base64 blob).
//  - audio: the resource_link and, when small enough, the embedded resource. No poster.
// Anything that cannot be made never fails the tool: the link stays and one text note says why.
export const INLINE_MAX_IMAGES = 8, INLINE_FETCH = 4;
// Story Atom's bridge cap is 16 MB per reply; base64 adds a third, so one file and the whole reply are held to 8 MB of raw bytes.
export const INLINE_EMBED_MAX_BYTES = 8 * 1024 * 1024, INLINE_EMBED_REPLY_BYTES = 8 * 1024 * 1024;

// Tools whose results name media the caller should see: the ones that create or finish media, read results, link or list.
export const INLINE_TOOLS = new Set([
  'generate_style_reference', 'explore_image', 'import_style_reference', 'import_exploration_image', 'finalize_media_upload',
  'compose_board_sheets', 'compose_director_board', 'prepare_style_transfer', 'assemble_workspace', 'read_assembly',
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

const mb = bytes => Math.round(bytes / 1048576) + ' MB';

// One frame of a video as WebP bytes (the chat thumbnail size): FFmpeg (ctx.runFfmpeg) on a private temporary copy.
// The demuxer is pinned to the declared container and only the local file protocol is allowed, so an uploaded playlist or
// concat file cannot make FFmpeg open other files or the network.
const CONTAINER = { 'video/mp4': 'mov,mp4,m4a,3gp,3g2,mj2', 'video/quicktime': 'mov,mp4,m4a,3gp,3g2,mj2', 'video/webm': 'matroska,webm' };
async function posterFrame(ctx, bytes, mime) {
  if (typeof ctx.runFfmpeg !== 'function') throw new Error('no ffmpeg');
  if (!CONTAINER[mime]) throw new Error('unsupported video type');
  const dir = await mkdtemp(join(tmpdir(), 'mw-poster-'));
  try {
    await writeFile(join(dir, 'in'), bytes);
    const cut = at => ctx.runFfmpeg(['-hide_banner', '-loglevel', 'error', '-nostdin', ...at, '-protocol_whitelist', 'file', '-f', CONTAINER[mime], '-i', join(dir, 'in'), '-frames:v', '1', '-y', join(dir, 'frame.png')]);
    await cut(['-ss', '0.5']).catch(() => cut([]));
    return await chatThumbnailWebp(await readFile(join(dir, 'frame.png')));
  } finally { await rm(dir, { recursive: true, force: true }); }
}

// The poster path stored with a video counts only inside this media item's own storage folder (metadata is caller-supplied).
function storedPoster(media) {
  const folder = String(media.object_path || '').replace(/[^/]*$/, '');
  const named = media.metadata?.poster_path || media.metadata?.thumbnail_path;
  const base = typeof named === 'string' && named.startsWith(folder) ? named.slice(folder.length) : null;
  return folder && base && /^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$/.test(base) && !base.includes('..') ? folder + base : null;
}

const imageBlock = webp => ({ type: 'image', data: webp.toString('base64'), mimeType: 'image/webp' });

// The content of one media id: { blocks, notes } or { skip: true } or { error }. budget.left is the reply's remaining embed bytes.
async function contentOf(ctx, project_id, media_id, budget) {
  try {
    const media = await ctx.repo.media(ctx.owner, 'media_capability', { project_id, media_id });
    if (media.status !== 'ready' || media.variant !== 'clean') return { skip: true };
    const mime = String(media.mime_type || '');
    const image = IMAGE.test(mime), video = mime.startsWith('video/');
    if (!image && !video && !mime.startsWith('audio/')) return { skip: true };
    const blocks = [], notes = [];
    let imagePreview;
    if (image) {
      try { imagePreview = await ctx.repo.derivative(media.object_path); blocks.push(imageBlock(imagePreview)); }
      catch (error) { notes.push('Preview unavailable for ' + media_id + ' (' + (error.message || 'unavailable') + '); use the original attachment.'); }
    }
    if (video) {
      const poster = storedPoster(media);
      try {
        // A stored poster becomes its own derivative; otherwise the frame is cut from the clip once and kept beside it.
        blocks.push(imageBlock(poster ? await ctx.repo.derivative(poster) : await ctx.repo.derivative(media.object_path, bytes => posterFrame(ctx, bytes, mime))));
      } catch (error) { notes.push('No poster frame for ' + media_id + ' (' + (error.message || 'unavailable') + ').'); }
    }
    // Images deliver the cached WebP, not the multi-megabyte original. The tool's data retains the original URL.
    const deliveryPath = imagePreview ? chatThumbnailPath(media.object_path) : media.object_path;
    const deliveryMime = imagePreview ? 'image/webp' : mime;
    const size = imagePreview ? imagePreview.length : Number(media.size) || 0;
    let uri;
    try { uri = await ctx.repo.preview(deliveryPath); }
    catch (error) {
      if (!blocks.length) throw error;
      return { blocks, notes: [...notes, 'Media attachment unavailable for ' + media_id + ' (' + (error.message || 'unavailable') + ').'] };
    }
    const name = String(deliveryPath || '').split('/').pop() || media_id;
    blocks.push({ type: 'resource_link', uri, name, mimeType: deliveryMime, ...(size ? { size } : {}) });
    if (size && size <= INLINE_EMBED_MAX_BYTES && size <= budget.left) {
      budget.left -= size;
      try {
        const bytes = imagePreview || await ctx.repo.download(deliveryPath, INLINE_EMBED_MAX_BYTES);
        // The reservation is made before awaiting: parallel downloads cannot overrun the reply budget.
        if (bytes.length > size || bytes.length > INLINE_EMBED_MAX_BYTES) throw new Error('attachment_exceeds_reserved_bytes');
        blocks.push({ type: 'resource', resource: { uri, mimeType: deliveryMime, blob: bytes.toString('base64') } });
      } catch (error) { budget.left += size; notes.push(media_id + ' is not embedded (' + (error.message || 'unavailable') + '); use the link.'); }
    } else notes.push(media_id + ' (' + (size ? mb(size) : 'unknown size') + ') is not embedded: ' + (size && size <= INLINE_EMBED_MAX_BYTES ? 'this reply is full' : 'over the ' + mb(INLINE_EMBED_MAX_BYTES) + ' inline limit') + '; use the link.');
    return { blocks, notes };
  } catch (error) { return { error: media_id + ' (' + (error.message || 'unavailable') + ')' }; }
}

// The extra MCP content for one tool result: media blocks, then at most one text note. [] when the tool is out of scope.
export async function inlineMedia(ctx, tool, args, result) {
  // Pictures a tool made for this reply and did not store.
  if (Array.isArray(result.blocks)) return result.blocks;
  if (!INLINE_TOOLS.has(tool.name)) return [];
  const project_id = result.data?.project_id ?? args?.project_id;
  const ids = [...mediaIdsIn(result.data)];
  if (!project_id || !ids.length) return [];
  const blocks = [], notes = [], errors = [], budget = { left: INLINE_EMBED_REPLY_BYTES };
  let at = 0, shown = 0;
  while (at < ids.length && shown < INLINE_MAX_IMAGES) {
    const batch = ids.slice(at, at + Math.min(INLINE_FETCH, INLINE_MAX_IMAGES - shown));
    at += batch.length;
    for (const r of await Promise.all(batch.map(id => contentOf(ctx, project_id, id, budget)))) {
      if (r.blocks) { blocks.push(...r.blocks); notes.push(...r.notes); shown++; } else if (r.error) errors.push(r.error);
    }
  }
  const more = ids.length - at;
  const text = [
    ...(more > 0 ? [more + ' more media not shown here; use list_media or get_media_delivery.'] : []),
    ...notes,
    ...(errors.length ? ['Preview unavailable for ' + errors.join('; ') + '; the link is unchanged.'] : []),
  ];
  return [...blocks, ...(text.length ? [{ type: 'text', text: text.join(' ') }] : [])];
}

// Signed 7-day delivery URLs and MIME types for each inline media item returned to Story Atom's SDK bridge.
export async function inlineDeliveries(ctx, tool, args, result) {
  if (!INLINE_TOOLS.has(tool.name)) return [];
  const project_id = result.data?.project_id ?? args?.project_id;
  const ids = [...mediaIdsIn(result.data)].slice(0, INLINE_MAX_IMAGES);
  if (!project_id || !ids.length) return [];
  const out = [];
  for (const media_id of ids) {
    try {
      const media = await ctx.repo.media(ctx.owner, 'media_capability', { project_id, media_id });
      if (media.status !== 'ready' || media.variant !== 'clean') continue;
      const mime_type = String(media.mime_type || '');
      if (!IMAGE.test(mime_type) && !mime_type.startsWith('video/') && !mime_type.startsWith('audio/')) continue;
      const url = await Promise.resolve(ctx.repo.preview?.(media.object_path)).catch(() => null);
      const name = String(media.object_path || '').split('/').pop() || media_id;
      out.push({
        media_id,
        mime_type,
        label: media.metadata?.label || media.metadata?.details?.crop || name,
        ...(typeof url === 'string' && url.startsWith('http') ? { url } : {}),
      });
    } catch { /* skip unavailable item */ }
  }
  return out;
}
