import { z } from 'zod';
import { CID } from '../graph.js';

export const mime = z.enum(['image/jpeg', 'image/png', 'image/webp', 'video/mp4', 'video/webm', 'audio/mpeg', 'audio/wav', 'audio/ogg']);
export const path = z.string().min(1).max(240).refine(p => /^[A-Za-z0-9_./ -]+$/.test(p) && !/(^\/|\/$|\/\/|(^|\/)\.)/.test(p) &&
  (['project.json', 'story_context.json', 'graph/project_graph.json'].includes(p) || p.startsWith('story/') || p.startsWith('source_files/')), 'Invalid logical path');

const id = z.uuid();
const storyAtomProjectId = z.string().max(180).regex(/^project_[a-z0-9]+(?:_[a-z0-9]+)*$/, 'Invalid project id');
const rev = z.number().int().nonnegative();
const page = { limit: z.number().int().min(1).max(100).default(30), offset: z.number().int().min(0).max(1000000).default(0) };
const project = { project_id: id };
// Kept under 100 characters: graph saves append the project revision to it.
const idem = { idempotency_key: z.string().min(8).max(100) };
const session = { session_id: z.string().min(1).max(100).default('default') };
const cid = z.string().regex(CID, 'Invalid cid');
const fields = z.record(z.string().max(80), z.unknown());
// Story Atom scope (docs/contracts/node-identity.md): null is shared; full-feature, feature-length, short-film, comic,
// trailer, or the app names film, short_story, music_video, agnostic. The SQL gateway validates it.
const scope = z.string().min(1).max(40).nullable();
const expected = z.number().int().nonnegative();
const approval = { override_locks: z.boolean().optional(), approved_by_user: z.boolean().optional() };
const edge = z.object({ to_cid: cid, to_scope: scope.optional(), type: z.string().min(1).max(40).default('related_to') }).strict();
const node = z.object({
  cid, scope: scope.optional(), type: z.string().min(1).max(40).optional(), fields: fields.default({}), body: z.string().max(20000).optional(),
  edges: z.array(edge).max(40).default([]), expected_version: expected.optional(),
  lock: z.array(z.string().min(1).max(80)).max(40).optional(), unlock: z.array(z.string().min(1).max(80)).max(40).optional(),
}).strict();
// The vault note envelope (docs/contracts/vault-skeleton.md §2). Kind and level are checked against the skeleton by the service.
const ids = z.array(cid).max(200);
const envelopeShape = {
  id: cid, level: z.number().int().min(1).max(6), kind: z.string().min(1).max(40), title: z.string().trim().min(1).max(300), body: z.string().max(20000),
  at: ids.optional(), during: ids.optional(), depends_on: ids.optional(), relates_to: ids.optional(), fields: fields.optional(), expected_version: expected.optional(),
};
export const envelope = z.object(envelopeShape).strict();
// graph_node: the envelope, or the older { cid, type, fields, body, edges } shape.
const nodeOrNote = z.object({
  ...node.shape, cid: cid.optional(), id: cid.optional(), kind: z.string().min(1).max(40).optional(), level: envelopeShape.level.optional(),
  title: envelopeShape.title.optional(), at: ids.optional(), during: ids.optional(), depends_on: ids.optional(), relates_to: ids.optional(), fields: fields.optional(),
});
const oneId = v => Boolean(v.cid) !== Boolean(v.id);
const role = z.enum(['reference', 'thumbnail', 'shot_render', 'style_guide', 'audio_track', 'director_board', 'board_cell']);
const associationMeta = z.object({
  board_id: z.string().max(40), cell_label: z.string().max(20), clip_start_ms: z.number().int().nonnegative(), clip_duration_ms: z.number().int().nonnegative(),
  end_state_observation: z.string().max(2000), inspection_passed: z.boolean(),
  // Vault plates (§1.3): which plate of the note this reference is, and which age / place / mode / condition.
  plate: z.enum(['base', 'age', 'place', 'mode', 'condition', 'tour']), slug: z.string().regex(/^[A-Za-z0-9_-]{1,80}$/), track: z.enum(['A1', 'VO']),
}).partial().strict();
const target = z.object({ cid, scope: scope.optional(), sort_order: z.number().int().optional(), association_meta: associationMeta.optional() }).strict();
const stage = z.enum(['brief', 'story', 'moodboard', 'references', 'cut', 'frames', 'video', 'assembly']);
const link = {
  cid: cid.optional(), scope: scope.optional(), asset_id: id.nullable(), role: role.default('thumbnail'), is_primary_thumbnail: z.boolean().optional(),
  sort_order: z.number().int().optional(), association_meta: associationMeta.optional(), targets: z.array(target).min(1).max(30).optional(),
};
const oneTarget = v => Boolean(v.cid) !== Boolean(v.targets);

export const schemas = {
  service_status: z.object({}).strict(),
  get_profile: z.object({}).strict(),
  list_projects: z.object(page).strict(),
  create_project: z.object({
    ...idem,
    name: z.string().trim().min(1).max(120),
    scope: z.enum(['agnostic', 'film', 'short_story', 'comic', 'trailer', 'music_video']).default('agnostic'),
    mediaStyle: z.string().min(1).max(80).default('live_clear'),
    aspectRatio: z.string().max(30).regex(/^[1-9][0-9]{0,2}(?:\.[0-9]{1,2})?:[1-9][0-9]{0,2}(?:\.[0-9]{1,2})?$/).default('16:9'),
    creativeFreedom: z.enum(['strict', 'balanced', 'creative', 'unbounded']).default('balanced'),
  }).strict(),
  open_project: z.object(project).strict(),
  // The inspector's views; world and documents are older names that open on the graph.
  open_workspace: z.object({ project_id: z.union([id, storyAtomProjectId]).optional(), tab: z.enum(['project', 'graph', 'media', 'timeline', 'video', 'world', 'documents']).default('graph'), ...session }).strict(),
  list_documents: z.object({ ...project, ...page }).strict(),
  read_document: z.object({ ...project, ...page, path, revision: rev.optional() }).strict(),
  write_document: z.object({ ...project, ...idem, path, expected_project_revision: rev, expected_document_revision: rev, content: z.string().max(1048576), mime_type: z.enum(['text/plain', 'text/markdown', 'application/json']) }).strict(),
  read_graph: z.object({ ...project, ...page }).strict(),
  query_graph: z.object({ ...project, ...page, kind: z.enum(['nodes', 'edges']).default('nodes'), prefix: z.string().max(160).optional(), scope: scope.optional(), from_cid: z.string().max(160).optional(), to_cid: z.string().max(160).optional() }).strict(),
  save_graph: z.object({ ...project, ...idem, expected_project_revision: rev, expected_document_revision: rev, graph: z.record(z.string(), z.unknown()) }).strict(),
  get_project_context: z.object(project).strict(),
  graph_node: z.object({ ...project, ...idem, ...nodeOrNote.shape, ...approval }).strict().refine(oneId, 'Pass id (a vault note) or cid, not both'),
  complete_level: z.object({ ...project, ...idem, level: z.number().int().min(1).max(6), approved_by_user: z.boolean().optional(), expected_version: expected.optional() }).strict(),
  update_story_node: z.object({ ...project, ...idem, cid, scope: scope.optional(), expected_version: expected.optional(), fields, reason: z.string().max(500).optional(), ...approval }).strict(),
  get_story_node: z.object({ ...project, cid, scope: scope.optional(), version: z.number().int().positive().optional() }).strict(),
  get_chr_window_graph: z.object({
    ...project, start_chr_index: z.number().int().min(0).max(100000).default(0), limit: z.number().int().min(1).max(10).default(10), scope: scope.optional(),
    anchor_cid: cid.optional(), include_media: z.boolean().default(true), known_revision: z.number().int().nonnegative().optional(),
  }).strict(),
  get_project_state: z.object({ ...project, known_revision: z.number().int().nonnegative().optional() }).strict(),
  complete_stage: z.object({ ...project, ...idem, stage, expected_stage_version: expected, approved_by_user: z.boolean(), evidence: z.object({ asset_id: id }).partial().strict().optional() }).strict(),
  reopen_stage: z.object({ ...project, ...idem, stage, expected_stage_version: expected }).strict(),
  set_cut: z.object({ ...project, ...idem, moments: z.array(cid).min(1).max(500), duration_seconds: z.number().positive().max(7200).optional(), expected_cut_revision: rev.optional() }).strict(),
  generate_story_bible: z.object({ ...project, ...idem }).strict(),
  questionnaire: z.object({
    ...project, idempotency_key: idem.idempotency_key.optional(),
    premise: z.string().max(4000).optional(), media_scope: z.string().max(80).optional(), visual_style: z.string().max(200).optional(),
    aspect_ratio: z.string().max(30).optional(), approved_by_user: z.boolean().optional(),
  }).strict(),
  verify_workspace: z.object({ ...project, ...session }).strict(),
  list_media: z.object({ ...project, ...page, ...session }).strict(),
  list_media_providers: z.object({}).strict(),
  reserve_media_upload: z.object({ ...project, ...idem, filename: z.string().regex(/^[A-Za-z0-9][A-Za-z0-9_.-]{0,99}$/).refine(s => !s.includes('..')), mime_type: mime, size: z.number().int().min(1).max(52428800), metadata: z.record(z.string(), z.unknown()).default({}) }).strict(),
  finalize_media_upload: z.object({ ...project, ...idem, asset_id: id }).strict(),
  select_media: z.object({ ...project, ...idem, ...session, asset_id: id, expected_selection_revision: rev }).strict(),
  refresh_media_preview: z.object({ ...project, asset_id: id.optional(), asset_ids: z.array(id).min(1).max(60).optional() }).strict()
    .refine(v => Boolean(v.asset_id) !== Boolean(v.asset_ids), 'Pass asset_id or asset_ids'),
  get_media_delivery: z.object({ ...project, asset_id: id }).strict(),
  link_node_media: z.object({ ...project, ...idem, ...link }).strict().refine(oneTarget, 'Pass cid or targets, not both'),
  unlink_node_media: z.object({ ...project, ...idem, association_id: id }).strict(),
  list_node_media: z.object({ ...project, cid, scope: scope.optional(), role: role.optional() }).strict(),
  get_workflow_contract: z.object({}).strict(),
  get_stage_doctrine: z.object({ stage: z.string().min(1).max(40), offset: z.number().int().min(0).max(10000).default(0), limit: z.number().int().min(1).max(10).default(3) }).strict(),
  list_workflow_instructions: z.object({ ...page, prefix: z.string().max(240).default('') }).strict(),
  read_workflow_instruction: z.object({ path: z.string().min(1).max(240), offset: z.number().int().min(0).max(1000000).default(0), length: z.number().int().min(1).max(20000).default(12000) }).strict(),
  create_workflow_plan: z.object({ ...project, ...idem, expected_project_revision: z.number().int().positive(), goal: z.string().trim().min(1).max(4000) }).strict(),
  read_workflow_plan: z.object(project).strict(),
  run_workspace_snapshot: z.object({ ...project, ...session }).strict(),
  run_graph_batch: z.object({
    ...project, ...idem, notes: z.array(envelope).max(100).default([]), nodes: z.array(node).max(100).default([]), remove_cids: z.array(cid).max(100).default([]),
    remove: z.array(z.object({ cid, scope }).strict()).max(100).default([]), ...approval,
  }).strict(),
  run_link_media: z.object({ ...project, ...idem, links: z.array(z.object(link).strict().refine(oneTarget, 'Pass cid or targets, not both')).min(1).max(40) }).strict(),
  run_story_bible: z.object({ ...project, ...idem }).strict(),
};
