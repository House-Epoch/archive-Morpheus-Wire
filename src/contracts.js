import { z } from 'zod';
export const scopes=['projects:read','projects:write','media:read','media:write'];
export const mime=z.enum(['image/jpeg','image/png','image/webp','video/mp4','video/webm','audio/mpeg','audio/wav','audio/ogg']);
export const path=z.string().min(1).max(240).refine(p=>/^[A-Za-z0-9_./ -]+$/.test(p)&&!/(^\/|\/$|\/\/|(^|\/)\.)/.test(p)&&
 (['project.json','story_context.json','graph/project_graph.json'].includes(p)||p.startsWith('story/')||p.startsWith('source_files/')),'Invalid logical path');
const id=z.uuid(), rev=z.number().int().nonnegative(), page={limit:z.number().int().min(1).max(100).default(30),offset:z.number().int().min(0).max(1000000).default(0)};
const project={project_id:id}, idem={idempotency_key:z.string().min(8).max(128)}, session={session_id:z.string().min(1).max(100).default('default')};
export const schemas={
 get_profile:z.object({}).strict(),
 list_projects:z.object(page).strict(),
 create_project:z.object({...idem,name:z.string().trim().min(1).max(120),scope:z.enum(['agnostic','film','short_story','comic','trailer','music_video']).default('agnostic'),
 mediaStyle:z.string().min(1).max(80).default('live_clear'),aspectRatio:z.string().max(30).regex(/^[1-9][0-9]{0,2}(?:\.[0-9]{1,2})?:[1-9][0-9]{0,2}(?:\.[0-9]{1,2})?$/).default('16:9'),
 creativeFreedom:z.enum(['strict','balanced','creative','unbounded']).default('balanced')}).strict(),
 open_project:z.object(project).strict(),list_documents:z.object({...project,...page}).strict(),
 read_document:z.object({...project,...page,path,revision:rev.optional()}).strict(),
 write_document:z.object({...project,...idem,path,expected_project_revision:rev,expected_document_revision:rev,content:z.string().max(1048576),
 mime_type:z.enum(['text/plain','text/markdown','application/json'])}).strict(),
 read_graph:z.object({...project,...page}).strict(),query_graph:z.object({...project,...page,kind:z.enum(['nodes','edges']).default('nodes'),prefix:z.string().max(160).optional(),from_cid:z.string().max(160).optional(),to_cid:z.string().max(160).optional()}).strict(),
 save_graph:z.object({...project,...idem,expected_project_revision:rev,expected_document_revision:rev,graph:z.record(z.string(),z.unknown())}).strict(),
 list_media:z.object({...project,...page,...session}).strict(),
 reserve_media_upload:z.object({...project,...idem,filename:z.string().regex(/^[A-Za-z0-9][A-Za-z0-9_.-]{0,99}$/).refine(s=>!s.includes('..')),mime_type:mime,size:z.number().int().min(1).max(52428800),metadata:z.record(z.string(),z.unknown()).default({})}).strict(),
 finalize_media_upload:z.object({...project,...idem,asset_id:id}).strict(),
 select_media:z.object({...project,...idem,...session,asset_id:id,expected_selection_revision:rev}).strict(),
 refresh_media_preview:z.object({...project,asset_id:id}).strict(),
 list_workflow_instructions:z.object({...page,prefix:z.string().max(240).default('')}).strict(),
 read_workflow_instruction:z.object({path:z.string().min(1).max(240),offset:z.number().int().min(0).max(1000000).default(0),length:z.number().int().min(1).max(20000).default(12000)}).strict()
};
export const mutations=new Set(['create_project','write_document','save_graph','reserve_media_upload','finalize_media_upload','select_media']);
export function origin(value){const u=new URL(value);if(u.protocol!=='https:'||u.username||u.password||u.search||u.hash||u.pathname!=='/')throw Error('Invalid application origin');return u.origin;}
export function callback(value){const u=new URL(value);if(u.protocol!=='https:'||u.username||u.password||u.hash)throw Error('Invalid callback');return u.href;}

export function applicationConfig(env){const issuer=origin(env.PLUGIN_ORIGIN||'https://chatgpt-plugin-cloud-service-production.up.railway.app');return {issuer,resource:issuer+'/mcp'};}
export const profileOutput=z.object({id:z.uuid()}).strict();
