import { z } from 'zod';
import { CID } from '../graph.js';

export const mime = z.enum(['image/jpeg', 'image/png', 'image/webp', 'video/mp4', 'video/webm', 'audio/mpeg', 'audio/wav', 'audio/ogg']);
export const path = z.string().min(1).max(240).refine(p => /^[A-Za-z0-9_./ -]+$/.test(p) && !/(^\/|\/$|\/\/|(^|\/)\.)/.test(p) &&
  (['project.json', 'story_context.json', 'graph/project_graph.json'].includes(p) || p.startsWith('story/') || p.startsWith('source_files/')), 'Invalid logical path');

const id = z.uuid();
const rev = z.number().int().nonnegative();
const page = { limit: z.number().int().min(1).max(100).default(30), offset: z.number().int().min(0).max(1000000).default(0) };
const project = { project_id: id };
// Kept under 100 characters: graph saves append the project revision to it.
const idem = { idempotency_key: z.string().min(8).max(100) };
const session = { session_id: z.string().min(1).max(100).default('default') };
const cid = z.string().regex(CID, 'Invalid cid');
const fields = z.record(z.string().max(80), z.unknown());
const edge = z.object({ to_cid: cid, type: z.string().min(1).max(40).default('related_to') }).strict();
const node = z.object({ cid, type: z.string().min(1).max(40).optional(), fields: fields.default({}), body: z.string().max(20000).optional(), edges: z.array(edge).max(40).default([]) }).strict();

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
  open_workspace: z.object({ project_id: id.optional(), tab: z.enum(['graph', 'media', 'timeline', 'video', 'world', 'documents']).default('graph'), ...session }).strict(),
  list_documents: z.object({ ...project, ...page }).strict(),
  read_document: z.object({ ...project, ...page, path, revision: rev.optional() }).strict(),
  write_document: z.object({ ...project, ...idem, path, expected_project_revision: rev, expected_document_revision: rev, content: z.string().max(1048576), mime_type: z.enum(['text/plain', 'text/markdown', 'application/json']) }).strict(),
  read_graph: z.object({ ...project, ...page }).strict(),
  query_graph: z.object({ ...project, ...page, kind: z.enum(['nodes', 'edges']).default('nodes'), prefix: z.string().max(160).optional(), from_cid: z.string().max(160).optional(), to_cid: z.string().max(160).optional() }).strict(),
  save_graph: z.object({ ...project, ...idem, expected_project_revision: rev, expected_document_revision: rev, graph: z.record(z.string(), z.unknown()) }).strict(),
  get_project_context: z.object(project).strict(),
  graph_node: z.object({ ...project, ...idem, ...node.shape }).strict(),
  update_story_node: z.object({ ...project, ...idem, cid, fields, reason: z.string().max(500).optional() }).strict(),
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
  refresh_media_preview: z.object({ ...project, asset_id: id }).strict(),
  get_media_delivery: z.object({ ...project, asset_id: id }).strict(),
  link_node_media: z.object({ ...project, ...idem, cid, asset_id: id.nullable() }).strict(),
  get_workflow_contract: z.object({}).strict(),
  get_stage_doctrine: z.object({ stage: z.string().min(1).max(40), offset: z.number().int().min(0).max(10000).default(0), limit: z.number().int().min(1).max(10).default(3) }).strict(),
  list_workflow_instructions: z.object({ ...page, prefix: z.string().max(240).default('') }).strict(),
  read_workflow_instruction: z.object({ path: z.string().min(1).max(240), offset: z.number().int().min(0).max(1000000).default(0), length: z.number().int().min(1).max(20000).default(12000) }).strict(),
  create_workflow_plan: z.object({ ...project, ...idem, expected_project_revision: z.number().int().positive(), goal: z.string().trim().min(1).max(4000) }).strict(),
  read_workflow_plan: z.object(project).strict(),
  run_workspace_snapshot: z.object({ ...project, ...session }).strict(),
  run_graph_batch: z.object({ ...project, ...idem, nodes: z.array(node).max(40).default([]), remove_cids: z.array(cid).max(40).default([]) }).strict(),
  run_link_media: z.object({ ...project, ...idem, links: z.array(z.object({ cid, asset_id: id.nullable() }).strict()).min(1).max(40) }).strict(),
  run_story_bible: z.object({ ...project, ...idem }).strict(),
};
