import { createHash } from 'node:crypto';
import sharp from 'sharp';
import { z } from 'zod';
import { projectId, workspaceId } from '../ids.js';
import { download, vetOutputUrl, verifyOutput, extensionOf } from './provider-output.js';
import { ensureTaggedCopy } from './links.js';

// The host uploads a cloud-workspace path before the MCP call. The server receives
// this capability object, never a local path. Signed URL query strings stay out of receipts.
export const hostFile = z.object({
  download_url: z.string().min(1).max(8192), file_id: z.string().trim().min(1).max(256),
  mime_type: z.string().max(128).optional(), file_name: z.string().max(1024).optional(),
}).strict();
export const importStyleInput = z.object({
  project_id: projectId, workspace_id: workspaceId, file: hostFile,
  selected_by_person: z.literal(true),
  idempotency_key: z.string().min(8).max(100),
}).strict();
export const MAX_STYLE_BYTES = 10 * 1024 * 1024;
export const MAX_STYLE_PIXELS = 20_000_000;
const fail = (message, status = 400) => Object.assign(Error(message), { status });
const hash = text => createHash('sha256').update(text).digest('hex');
const imageTypes = new Set(['image/png', 'image/jpeg', 'image/webp']);
const mime = text => String(text || '').split(';')[0].trim().toLowerCase();
// File capabilities emitted by OpenAI hosts, including their cloud blob delivery.
// This is not a general URL importer. DNS and the connection are independently vetted.
export function hostFileOriginAllowed(host) {
  return host === 'files.oaiusercontent.com' || host.endsWith('.oaiusercontent.com')
    || /^oais(?:dmnt|dsor)pr[a-z0-9-]+\.blob\.core\.windows\.net$/.test(host)
    || /^oaisdmntpr[a-z0-9-]+\.s3\.[a-z0-9-]+\.amazonaws\.com$/.test(host);
}
export async function fetchHostStyle(file, { lookup, request, downloadImpl = download } = {}) {
  let url;
  try { url = new URL(file.download_url); } catch { throw fail('style_file_origin_not_allowed'); }
  if (!hostFileOriginAllowed(url.hostname)) throw fail('style_file_origin_not_allowed');
  let timer, vetted;
  try {
    vetted = await Promise.race([
      vetOutputUrl(file.download_url, { hosts: [url.hostname], lookup }),
      new Promise((_, reject) => { timer = setTimeout(() => reject(fail('style_file_download_failed', 502)), 2000); }),
    ]);
  } catch { throw fail('style_file_download_failed', 502); }
  finally { clearTimeout(timer); }
  let fetched;
  try { fetched = await downloadImpl(vetted, { request, maxBytes: MAX_STYLE_BYTES, timeoutMs: 8000 }); }
  catch { throw fail('style_file_download_failed', 502); }
  const { bytes, contentType } = fetched;
  let verified;
  try { verified = verifyOutput(bytes, contentType, 'image', MAX_STYLE_BYTES); }
  catch { throw fail('invalid_style_image'); }
  if (!imageTypes.has(verified.mime)) throw fail('invalid_style_image');
  for (const declared of [file.mime_type, contentType]) {
    const type = mime(declared);
    if (type && type !== 'application/octet-stream' && type !== verified.mime) throw fail('style_file_type_mismatch');
  }
  try {
    const image = sharp(bytes, { failOn: 'error', limitInputPixels: MAX_STYLE_PIXELS });
    const info = await image.metadata();
    const [width, height] = [5, 6, 7, 8].includes(info.orientation) ? [info.height, info.width] : [info.width, info.height];
    if (!['png', 'jpeg', 'webp'].includes(info.format) || (info.pages || 1) !== 1
      || !width || !height || width < 160 || height < 120
      || width * height > MAX_STYLE_PIXELS) throw Error('invalid');
    // A valid header alone does not make a valid image; decode the bounded image fully.
    await image.raw().toBuffer();
    return { bytes, ...verified, width, height, source_host: vetted.url.hostname };
  } catch { throw fail('invalid_style_image'); }
}
export async function importStyleReference(ctx, input) {
  const p = importStyleInput.parse(input);
  // This existing handoff verifies both project ownership and workspace membership.
  // Fail before any network download or media reservation if Story Atom rejects it.
  await ctx.storyAtom.requiredMedia(ctx.owner, p.project_id, p.workspace_id);
  try { return await storeChosenStyle(ctx, p); }
  catch (error) {
    // Failure reporting stays in Story Atom. An unavailable flag handoff must not
    // replace the original error or turn a partial import into a success.
    try { await ctx.storyAtom.raiseFlag(ctx.owner, { project_id: p.project_id, node: p.workspace_id,
      kind: error.styleImportTagging ? 'tagging_failed' : 'style_import_failed',
      message: error.styleImportTagging
        ? 'The chosen style image was stored but its STYLE REFERENCE ONLY copy is not ready. Retry the same file and idempotency key after the error is resolved.'
        : 'The chosen style image could not be imported. No paid job ran. Retry the same file and idempotency key after the error is resolved.' }); } catch {}
    throw error;
  }
}
async function storeChosenStyle(ctx, p) {
  const file = await (ctx.fetchHostStyle || fetchHostStyle)(p.file);
  const key = hash(JSON.stringify([ctx.owner, p.project_id, p.workspace_id, p.idempotency_key]));
  const metadata = { kind: 'morpheus.host_style_reference/v1', workspace_id: p.workspace_id,
    source: 'host_file', source_sha256: file.sha256,
    selection_asserted_by: 'agent_after_person_pick' };
  const reservation = await ctx.repo.media(ctx.owner, 'reserve_media_upload', {
    project_id: p.project_id, idempotency_key: 'style-import-reserve-' + key,
    filename: 'style_reference.' + extensionOf(file.mime), mime_type: file.mime, size: file.size, metadata,
  });
  let media = await ctx.repo.media(ctx.owner, 'media_capability', { project_id: p.project_id, media_id: reservation.media_id });
  if (media.status === 'pending') {
    await ctx.repo.store(media.object_path, file.bytes, file.mime);
    await ctx.repo.media(ctx.owner, 'finalize_media_upload', {
      project_id: p.project_id, media_id: media.media_id, idempotency_key: 'style-import-finalize-' + key,
      sha256: file.sha256, width: file.width, height: file.height,
    });
    media = await ctx.repo.media(ctx.owner, 'media_capability', { project_id: p.project_id, media_id: reservation.media_id });
  }
  if (media.status !== 'ready' || media.variant !== 'clean' || media.sha256 !== file.sha256) throw fail('style_import_not_ready', 409);
  let tagged;
  try {
    tagged = await ensureTaggedCopy(ctx, p.project_id, media.media_id, { node: p.workspace_id, role: 'style_ref' });
    if (!tagged) throw fail('style_import_not_ready', 409);
  } catch (error) { error.styleImportTagging = true; throw error; }
  return {
    data: { project_id: p.project_id, workspace_id: p.workspace_id, media_id: media.media_id, tagged_media_id: tagged,
      status: 'ready', mime_type: media.mime_type, sha256: media.sha256, width: file.width, height: file.height,
      provenance: metadata, linked: false, paid: false,
      next_action: { kind: 'link_media', tool: 'link_node_media', arguments: {
        project_id: p.project_id, workspace_id: p.workspace_id, node: p.workspace_id,
        media_id: media.media_id, role: 'style_ref', slot: 'style_reference',
        idempotency_key: 'style-import-link-' + key,
      } } },
    summary: 'Stored the chosen style image and its tagged copy. Link it to this workspace, then record the workspace style in Story Atom. No paid job ran.',
  };
}
export const styleImportTool = {
  name: 'import_style_reference', title: 'Import chosen style reference', bucket: 'media_drive',
  scope: ['projects:write', 'media:write'], mutation: true, openWorld: true, render: 'json',
  fileParams: ['file'], input: importStyleInput,
  description: 'Import the style-trial image the person has already chosen. The file attachment is uploaded by the host from its cloud-workspace path. Stores a verified private clean image and STYLE REFERENCE ONLY tagged copy; returns media ids and the next link operation. Does not choose a style, write the graph, link automatically, approve spending or run a provider.',
  run: importStyleReference,
};
