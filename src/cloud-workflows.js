import {readFile} from 'node:fs/promises';
import {z} from 'zod';
const reference=JSON.parse(await readFile(new URL('../build-data/reference.json',import.meta.url),'utf8'));
export const stages=[
 {id:'brief',name:'Conversation, source and live graph',prefixes:['skills/AGENT.md','skills/graph_cast/'],outputs:['source_files/pitch.md','graph/project_graph.json']},
 {id:'story',name:'Story authoring',prefixes:['skills/story_atom/'],outputs:['graph/project_graph.json'],limitation:'Native Story Atom execution is not ported. These are reference instructions for a host-assisted authoring plan, not an engine execution receipt.'},
 {id:'moodboard',name:'Style moodboard',prefixes:['skills/media_style_moodboard/'],outputs:['nine style samples and the approved STYLE REFERENCE board']},
 {id:'references',name:'Reference plates',prefixes:['skills/generate_references/','skills/swap_reference_plate/'],outputs:['approved character, location, prop and applicable state plates']},
 {id:'cut',name:'Select the cut',prefixes:['skills/AGENT.md','docs/DIRECTOR_RUNTIME.md'],outputs:['ordered selected story moments and agreed duration']},
 {id:'frames',name:'Director Boards',prefixes:['skills/frame_director/'],outputs:['six-cell boards, coverage, inspections and continuity end states']},
 {id:'video',name:'Video direction and clip inspection',prefixes:['skills/video_director/'],outputs:['approved clips with current board and reference provenance']},
 {id:'assembly',name:'Optional voiceover and final assembly',prefixes:['skills/AGENT.md','docs/DIRECTOR_RUNTIME.md'],outputs:['ordered current clips assembled with approved A1 audio and optional voiceover']}
];
const stage=z.enum(stages.map(s=>s.id));
const project={project_id:z.uuid()};
export const cloudSchemas={
 get_workflow_contract:z.object({}).strict(),
 get_stage_doctrine:z.object({stage,offset:z.number().int().min(0).max(10000).default(0),limit:z.number().int().min(1).max(10).default(3)}).strict(),
 create_workflow_plan:z.object({...project,expected_project_revision:z.number().int().positive(),idempotency_key:z.string().min(8).max(128),goal:z.string().trim().min(1).max(4000)}).strict(),
 read_workflow_plan:z.object(project).strict(),
 get_media_delivery:z.object({...project,asset_id:z.uuid()}).strict()
};
const descriptions={
 get_workflow_contract:'Read the pinned Morpheus production sequence and ownership contract. This release is a host-assisted planning workspace, not an executing media orchestrator.',
 get_stage_doctrine:'Read complete, unabridged files for a production stage, in file-based pages. Read every page before applying the doctrine. These instructions do not launch native engines or spend provider credits.',
 create_workflow_plan:'Persist a private, revision-checked production plan in the canonical project document store. Does not authorize or dispatch generation, launch Story Atom, or claim stages have run.',
 read_workflow_plan:'Read the persisted production planning document. This host-editable plan is not an approval ledger or an execution receipt.',
 get_media_delivery:'Return a two-minute private media URL for an already finalized project asset, including for MCP hosts without embedded UI. Does not generate or import provider media.'
};
export const cloudDefinitions=Object.entries(cloudSchemas).map(([name,inputSchema])=>({name,inputSchema,description:descriptions[name],
 annotations:{readOnlyHint:name!=='create_workflow_plan',destructiveHint:false,idempotentHint:true,openWorldHint:false},
 securitySchemes:[{type:'oauth2',scopes:[name==='get_media_delivery'?'media:read':name==='create_workflow_plan'?'projects:write':'projects:read']}],
 _meta:{securitySchemes:[{type:'oauth2',scopes:[name==='get_media_delivery'?'media:read':name==='create_workflow_plan'?'projects:write':'projects:read']}]}}));
export function workflowContract(){return {version:'0.3.0',source_commit:reference.source_commit,execution_mode:'host_assisted_planning',
 native_engine_execution:false,provider_dispatch:false,paid_approval_ledger:false,output_quality_parity:'not_verified',stages,
 invariants:['The source and graph own story facts; a plan never replaces them.','The connected MCP host supplies reasoning. Connecting a host does not grant autonomous access to its inference API.','Every paid stage requires creator approval in an executing implementation. No paid stages execute in this release.','Existing reference plates are reused unless a redo is explicitly approved.','Director Boards preserve six cells, ordered story coverage, dialogue, applicable references and continuous timing.','Stale media is retained for review, not silently promoted to the current cut.'],
 transport_note:'Local CLI commands in pinned doctrine are reference instructions only. Do not claim they ran in this cloud service. Use the cloud project/document/graph tools for persistence.'};}
export async function cloudRunTool(repo,token,name,input,resource){
 const p=cloudSchemas[name].parse(input);const scope=name==='get_media_delivery'?'media:read':name==='create_workflow_plan'?'projects:write':'projects:read';
 await repo.owner(token,scope,resource);
 if(name==='get_workflow_contract')return {data:workflowContract()};
 if(name==='get_stage_doctrine'){
  const contract=stages.find(s=>s.id===p.stage);
  const files=reference.files.filter(f=>contract.prefixes.some(prefix=>f.path===prefix||f.path.startsWith(prefix.endsWith('/')?prefix:prefix+'/')));
  const selected=files.slice(p.offset,p.offset+p.limit);return {data:{stage:p.stage,source_commit:reference.source_commit,total_files:files.length,offset:p.offset,
   next_offset:p.offset+selected.length<files.length?p.offset+selected.length:null,files:selected,
   limitation:contract.limitation||'Exact doctrine supplied for host planning. Provider execution and native validation parity are not implemented.'}};
 }
 if(name==='create_workflow_plan'){
  const plan={kind:'host_assisted_production_plan',version:1,goal:p.goal,source_commit:reference.source_commit,
   source_project_revision:p.expected_project_revision,execution:'not_dispatched',stages:stages.map(s=>({id:s.id,name:s.name,state:'planned',expected_outputs:s.outputs})),
   warning:'This document is editable by authorized project writers. It is not a trusted approval ledger, a provider receipt, or evidence of completed execution.'};
  const data=await repo.gateway(token,'write_document',{project_id:p.project_id,path:'story/cloud_workflow.json',content:JSON.stringify(plan),mime_type:'application/json',
   expected_project_revision:p.expected_project_revision,expected_document_revision:0,idempotency_key:p.idempotency_key},resource);
  return {data:{...data,plan}};
 }
 if(name==='read_workflow_plan')return {data:await repo.gateway(token,'read_document',{project_id:p.project_id,path:'story/cloud_workflow.json',limit:100,offset:0},resource)};
 const media=await repo.gateway(token,'media_capability',p,resource);
 if(media.status!=='ready')throw Object.assign(Error('media_not_ready'),{status:409});
 return {data:{project_id:p.project_id,asset_id:p.asset_id,mime_type:media.mime_type,url:await repo.preview(media.object_path),expires_in:120},meta:{view:{project_id:p.project_id,tab:'media'}}};
}
