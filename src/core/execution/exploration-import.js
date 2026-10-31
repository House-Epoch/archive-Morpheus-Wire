import { createHash } from 'node:crypto';
import { z } from 'zod';
import { mediaId, nodeId, projectId, workspaceId } from '../ids.js';
import { extensionOf } from './provider-output.js';
import { fetchHostStyle, hostFile } from './host-style-import.js';
import { linkMedia } from './links.js';
import { SHEET_ROUTES, boardInternal, isInternalMedia } from '../board-policy.js';

// IMAGE-FIRST INPUTS (EJ Q1 and Q7, 2026-10-26). The Studio makes the exploration pictures (gpt-image-2, low) and owns them
// (Rule-Clear-Authority detail 9). The one the person picks for a cast member or a place becomes that node's base picture here:
// stored as a clean original and linked to the node as its reference with rebase true, so the cast routes take it as their
// person picture (cast_cells image 2 and cast_turnaround image 3, jobs.js approvedPortrait) instead of drawing from words alone.
// The link is handed to Story Atom like every link. Nothing is generated or paid here, and the graph is never written.
export const EXPLORATION_SLOT = 'exploration_base';
const baseShape = {
  project_id: projectId, workspace_id: workspaceId.optional(), node: nodeId, kind: z.enum(['cast', 'location']),
  // The picture: the host's file capability (as import_style_reference takes it), or a media item already stored here.
  file: hostFile.optional(), media_id: mediaId.optional(),
  selected_by_person: z.literal(true),
  idempotency_key: z.string().min(8).max(100),
};
const oneOfFileOrMedia = [p => Boolean(p.file) !== Boolean(p.media_id), { message: 'send exactly one of file or media_id', path: ['file'] }];
// What the Studio sends: its own safety look of the picture. A cast member who may be under eighteen takes the picture only when it is 'clean'.
export const importExplorationInput = z.object({ ...baseShape, safety: z.enum(['clean']).optional() }).strict().refine(...oneOfFileOrMedia);
// What every other caller (Claude, ChatGPT, the native catalog) is shown: the same input without safety. A call that still sends it is refused in the handler.
export const importExplorationHostInput = z.object(baseShape).strict().refine(...oneOfFileOrMedia);
export const isStudio = ctx => ctx.profile?.host === 'studio';

const fail = (message, status = 400, details) => Object.assign(Error(message), { status, category: 'invalid_input', ...(details ? { details } : {}) });
// The same rule on every other door that writes a link's association_meta (link_node_media, run_link_media, prepare_provider_job's association):
// approvedPortrait reads association_meta.safety, so a caller-supplied mark there would be the same bypass.
export const refuseSafetyMark = (ctx, ...metas) => {
  if (!isStudio(ctx) && metas.some(m => m && Object.hasOwn(m, 'safety'))) throw fail('safety_studio_only', 400);
};
const hash = text => createHash('sha256').update(text).digest('hex');

// Store picture bytes as a clean ready media item (reserve, upload, finalize), idempotent on key. Shared by import (a host file) and explore_image (a generated picture).
export async function storeExplorationBytes(ctx, p, key, file, metadata, filename = 'exploration_' + (p.kind ?? 'image') + '.' + extensionOf(file.mime)) {
  const reservation = await ctx.repo.media(ctx.owner, 'reserve_media_upload', { project_id: p.project_id, idempotency_key: 'explore-reserve-' + key,
    filename, mime_type: file.mime, size: file.size ?? file.bytes.length, metadata });
  let media = await ctx.repo.media(ctx.owner, 'media_capability', { project_id: p.project_id, media_id: reservation.media_id });
  if (media.status === 'pending') {
    await ctx.repo.store(media.object_path, file.bytes, file.mime);
    await ctx.repo.media(ctx.owner, 'finalize_media_upload', { project_id: p.project_id, media_id: media.media_id, idempotency_key: 'explore-finalize-' + key,
      sha256: file.sha256, width: file.width, height: file.height });
    media = await ctx.repo.media(ctx.owner, 'media_capability', { project_id: p.project_id, media_id: reservation.media_id });
  }
  return media;
}
async function storeFile(ctx, p, key) {
  const file = await (ctx.fetchHostStyle || fetchHostStyle)(p.file);
  const metadata = { kind: 'morpheus.exploration_image/v1', source: 'exploration', node: p.node, subject: p.kind, source_sha256: file.sha256,
    selection_asserted_by: 'agent_after_person_pick' };
  return storeExplorationBytes(ctx, p, key, file, metadata);
}

export async function importExplorationImage(ctx, p) {
  // The safety look is the Studio's own check. A mark from any other caller would let an unchecked picture stand for a minor, so it is refused, not ignored.
  if (p.safety !== undefined && !isStudio(ctx)) throw fail('safety_studio_only', 400);
  const key = hash(JSON.stringify([ctx.owner, p.project_id, p.node, p.idempotency_key]));
  const media = p.file ? await storeFile(ctx, p, key) : await ctx.repo.media(ctx.owner, 'media_capability', { project_id: p.project_id, media_id: p.media_id });
  // The internal board, a working sheet or a whole cast sheet is never a person's pick (the same refusal as link_node_media).
  if (isInternalMedia(media)) throw boardInternal();
  if (media.job_id) {
    const job = await ctx.repo.execution(ctx.owner, 'read', { project_id: p.project_id, job_id: media.job_id }).catch(() => null);
    if (SHEET_ROUTES.has(job?.spec?.route)) throw boardInternal();
  }
  if (media.status !== 'ready') throw fail('media_not_ready', 409);
  if (media.variant !== 'clean' || !/^image\/(png|jpeg|webp)$/.test(media.mime_type)) throw fail('invalid_request', 400, { reason: 'exploration_image_not_a_picture' });
  const association_meta = { source: 'exploration', subject: p.kind, selected_by_person: true, ...(p.safety ? { safety: p.safety } : {}) };
  const linked = await linkMedia(ctx, p.project_id, { node: p.node, media_id: media.media_id, role: 'reference', slot: EXPLORATION_SLOT,
    workspace_id: p.workspace_id ?? null, rebase: true, association_meta }, { idempotency_key: 'explore-link-' + key });
  const uses = p.kind === 'cast'
    ? 'The cast sheet takes it as the person picture (cast_cells image 2, cast_turnaround image 3).'
    : 'Linked as the place\'s base picture; the first location draft (step 1) takes it as image 1.';
  return {
    data: { project_id: p.project_id, workspace_id: p.workspace_id ?? null, node: p.node, kind: p.kind, media_id: media.media_id, role: 'reference',
      slot: EXPLORATION_SLOT, rebase: true, links: linked.links, held: linked.held, paid: false, uses },
    summary: 'Linked the chosen exploration picture to ' + p.node + ' as its base. ' + uses + ' No paid job ran.',
  };
}

export const explorationImportTool = {
  name: 'import_exploration_image', title: 'Use a chosen exploration picture as a base', bucket: 'media_drive',
  scope: ['projects:write', 'media:write'], mutation: true, openWorld: true, render: 'json', fileParams: ['file'], input: importExplorationInput, inputFor: profile => (profile?.host === 'studio' ? importExplorationInput : importExplorationHostInput),
  description: 'Take the exploration picture the person picked for one cast member or place (a host file, or a media_id already stored) and make it that node\'s base: ' +
    'a stored clean original linked as its reference with rebase true, handed to Story Atom. A cast member\'s sheet is then drawn from that picture. ' +
    'Does not generate, approve spending or write the graph.',
  run: importExplorationImage,
};
