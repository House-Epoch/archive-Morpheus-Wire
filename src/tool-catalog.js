import {z} from 'zod';
import {cloudDefinitions} from './cloud-workflows.js';
import {schemas,mutations,profileOutput} from './contracts.js';
export const resourceUri='ui://morpheus/workspace.html';
const descriptions={
 get_profile:'Get the authenticated account opaque owner ID. No display identity is inferred.',
 list_projects:'List your project library, bounded and paginated.',create_project:'Create a durable private project and source onboarding config. Idempotency key required.',
 open_project:'Open the canonical project manifest.',list_documents:'List logical document metadata without loading content.',read_document:'Read a bounded document range; project.json projects the canonical manifest.',
 write_document:'Write a logical document with project and document revision checks; keeps immutable history.',read_graph:'Read bounded canonical graph JSON.',
 query_graph:'Query derived cid nodes/edges with pagination. Preserves nested source data.',save_graph:'Save canonical cid graph with revision checks; rejects duplicates and dangling edges.',
 list_media:'List private project media and persisted session selection/revision.',reserve_media_upload:'Reserve an immutable private asset; signed upload capability is widget-only.',
 finalize_media_upload:'Finalize only when actual Storage object size and MIME match reservation.',select_media:'Persist a ready project asset using expected_selection_revision (0=create) and an idempotency key.',
 refresh_media_preview:'Refresh a two-minute private playback URL in widget metadata.',list_workflow_instructions:'List authenticated exact pinned workflow document paths and SHA256.',
 read_workflow_instruction:'Read a bounded exact workflow source range with role/emit/thinking ownership and transport adaptation.'
};
export const definitions=[
 {name:'service_status',description:'Public service status; no account data.',inputSchema:z.object({}).strict(),
  annotations:{readOnlyHint:true,destructiveHint:false,idempotentHint:true,openWorldHint:false},securitySchemes:[{type:'noauth'}]},
 ...cloudDefinitions,
 ...Object.entries(schemas).map(([name,inputSchema])=>({
  name,description:descriptions[name],inputSchema,...(name==='get_profile'?{outputSchema:profileOutput}:{}),
  annotations:{readOnlyHint:!mutations.has(name),destructiveHint:['write_document','save_graph'].includes(name),idempotentHint:name!=='reserve_media_upload',openWorldHint:name==='reserve_media_upload'},
  securitySchemes:[{type:'oauth2',scopes:name==='get_profile'?[]:[(name.includes('media')?'media:':'projects:')+(mutations.has(name)?'write':'read')]}],
  _meta:name==='get_profile'?{'openai/profile':true}:{ui:{resourceUri},'ui/resourceUri':resourceUri}
 }))
].map(def=>({...def,_meta:{...def._meta,securitySchemes:def.securitySchemes}}));
// Both registration and wire descriptors originate here. No SDK private registry access.
export function descriptorCatalog(){
 return definitions.map(({inputSchema,outputSchema,...def})=>({...def,
  inputSchema:z.toJSONSchema(inputSchema,{target:'draft-7',io:'input'}),
  ...(outputSchema?{outputSchema:z.toJSONSchema(outputSchema,{target:'draft-7',io:'output'})}:{})}));
}
