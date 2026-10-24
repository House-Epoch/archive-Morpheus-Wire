import { createHash } from 'node:crypto';
import { readFile } from 'node:fs/promises';
import sharp from 'sharp';

// The cast turnaround template (Story House frame 168:2247, exported at 1x). It is a static asset of this service, shipped
// with the code and never redrawn: image 1 of every cast_turnaround generation. The bytes are pinned by sha256 and checked
// before every use, so a changed file cannot reach the provider unnoticed.
export const CAST_TEMPLATE = Object.freeze({
  path: 'assets/templates/cast-template-2048x1152.png', mime_type: 'image/png', width: 2048, height: 1152, bytes: 39835,
  sha256: 'c8db84d3c297b8d693202cd5d80c62f8e623dbc07254a01040e059de7f5946ba',
});
const fail = (message, status = 409) => Object.assign(Error(message), { status });
const hash = bytes => createHash('sha256').update(bytes).digest('hex');
const PNG_SIGNATURE = Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]);

// The template's bytes, verified: exact size and hash, a real PNG of 2048×1152 that decodes fully.
export async function castTemplateBytes() {
  const bytes = await readFile(new URL('../../../' + CAST_TEMPLATE.path, import.meta.url));
  if (bytes.length !== CAST_TEMPLATE.bytes || hash(bytes) !== CAST_TEMPLATE.sha256 || !bytes.subarray(0, 8).equals(PNG_SIGNATURE)) throw fail('cast_template_changed', 500);
  const meta = await sharp(bytes, { failOn: 'error', limitInputPixels: 80_000_000 }).metadata();
  if (meta.format !== 'png' || meta.width !== CAST_TEMPLATE.width || meta.height !== CAST_TEMPLATE.height) throw fail('cast_template_changed', 500);
  await sharp(bytes).raw().toBuffer();
  return bytes;
}

// The template as a Morpheus media item of the project, imported by the service (never by the caller). Stored once per
// project: the reservation's idempotency key is derived from the owner, the project and the pinned hash. Hidden from the
// person's media list (metadata.internal); never linked to a node, so it is never tagged and goes to the provider as it is.
export async function castTemplateMediaId(ctx, project_id) {
  const bytes = await castTemplateBytes();
  const key = hash(Buffer.from(JSON.stringify([ctx.owner, project_id, CAST_TEMPLATE.sha256, 'cast-template/v1']))).slice(0, 40);
  const reservation = await ctx.repo.media(ctx.owner, 'reserve_media_upload', { project_id, idempotency_key: 'cast-template-' + key,
    filename: 'cast_template.png', mime_type: CAST_TEMPLATE.mime_type, size: bytes.length,
    metadata: { kind: 'morpheus.service_asset/v1', asset: 'cast_template', sha256: CAST_TEMPLATE.sha256, internal: true } });
  let media = await ctx.repo.media(ctx.owner, 'media_capability', { project_id, media_id: reservation.media_id });
  if (media.status === 'pending') {
    await ctx.repo.store(media.object_path, bytes, CAST_TEMPLATE.mime_type);
    await ctx.repo.media(ctx.owner, 'finalize_media_upload', { project_id, media_id: media.media_id, idempotency_key: 'cast-template-fin-' + key,
      sha256: CAST_TEMPLATE.sha256, width: CAST_TEMPLATE.width, height: CAST_TEMPLATE.height });
    media = await ctx.repo.media(ctx.owner, 'media_capability', { project_id, media_id: reservation.media_id });
  }
  if (media.status !== 'ready' || media.sha256 !== CAST_TEMPLATE.sha256) throw fail('cast_template_not_ready');
  return media.media_id;
}
