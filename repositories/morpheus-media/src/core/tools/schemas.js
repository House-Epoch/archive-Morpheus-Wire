import { z } from 'zod';
import { linkId, mediaId, nodeId, projectId, slotId, timePoint, workspaceId } from '../ids.js';

export const mime = z.enum(['image/jpeg', 'image/png', 'image/webp', 'video/mp4', 'video/webm', 'audio/mpeg', 'audio/wav', 'audio/ogg']);
const page = { limit: z.number().int().min(1).max(100).default(30), offset: z.number().int().min(0).max(1000000).default(0) };
const project = { project_id: projectId };
const idem = { idempotency_key: z.string().min(8).max(100) };
const session = { session_id: z.string().min(1).max(100).default('default') };
const rev = z.number().int().nonnegative();
// Media roles on Story Atom nodes: references and their crops (icon, state, sheet), storyboard frames and the internal
// board, clips, comic pages, the project cover, the workspace style reference and audio.
export const role = z.enum(['reference', 'icon', 'state', 'sheet', 'frame', 'board', 'clip', 'comic_page', 'cover', 'style_ref', 'audio_track', 'voiceover', 'assembly']);
const associationMeta = z.record(z.string().max(60), z.union([z.string().max(2000), z.number(), z.boolean(), z.null()]));
const target = z.object({ node: nodeId, time_point: timePoint.optional(), association_meta: associationMeta.optional() }).strict();
// link_media {node, media_id, role, workspace_id, time_point, rebase} (01 §3); targets link one frame or clip to every time point
// it covers (snap-back). label is accepted but not used: a generation copy is named from its node (nameOf) at dispatch.
export const link = {
  node: nodeId.optional(), targets: z.array(target).min(1).max(30).optional(), media_id: mediaId, role, slot: slotId.optional(),
  workspace_id: workspaceId.optional(), time_point: timePoint.optional(), rebase: z.boolean().default(false),
  association_meta: associationMeta.optional(), label: z.string().trim().min(1).max(100).optional(),
};
export const oneTarget = v => Boolean(v.node) !== Boolean(v.targets);

export const schemas = {
  delete_project_media: z.object({...project, confirm_project_id: projectId, dry_run:z.boolean().default(false)}).strict(),
  service_status: z.object({}).strict(),
  get_profile: z.object({}).strict(),
  list_media: z.object({ ...project, ...page, ...session }).strict(),
  list_media_providers: z.object({}).strict(),
  reserve_media_upload: z.object({ ...project, ...idem, filename: z.string().regex(/^[A-Za-z0-9][A-Za-z0-9_.-]{0,99}$/).refine(s => !s.includes('..')), mime_type: mime, size: z.number().int().min(1).max(52428800), metadata: z.record(z.string(), z.unknown()).default({}) }).strict(),
  finalize_media_upload: z.object({ ...project, ...idem, media_id: mediaId }).strict(),
  select_media: z.object({ ...project, ...idem, ...session, media_id: mediaId, expected_selection_revision: rev }).strict(),
  refresh_media_preview: z.object({ ...project, media_id: mediaId.optional(), media_ids: z.array(mediaId).min(1).max(60).optional() }).strict()
    .refine(v => Boolean(v.media_id) !== Boolean(v.media_ids), 'Pass media_id or media_ids'),
  get_media_delivery: z.object({ ...project, media_id: mediaId }).strict(),
  link_node_media: z.object({ ...project, ...idem, ...link }).strict().refine(oneTarget, 'Pass node or targets, not both'),
  unlink_node_media: z.object({ ...project, ...idem, link_id: linkId }).strict(),
  list_node_media: z.object({ ...project, node: nodeId, role: role.optional(), history: z.boolean().default(false) }).strict(),
  run_link_media: z.object({ ...project, ...idem, links: z.array(z.object(link).strict().refine(oneTarget, 'Pass node or targets, not both')).min(1).max(40) }).strict(),
  get_workflow_contract: z.object({}).strict(),
  get_stage_doctrine: z.object({ stage: z.string().min(1).max(40), offset: z.number().int().min(0).max(10000).default(0), limit: z.number().int().min(1).max(10).default(3) }).strict(),
  list_workflow_instructions: z.object({ ...page, prefix: z.string().max(240).default('') }).strict(),
  read_workflow_instruction: z.object({ path: z.string().min(1).max(240), offset: z.number().int().min(0).max(1000000).default(0), length: z.number().int().min(1).max(20000).default(12000) }).strict(),
};
