import {z} from 'zod';
import {randomUUID} from 'node:crypto';
import {LEVELS} from './graph.js';
import {inspectIncrement} from './increment.js';
import {vaultManifest} from './vault.js';
const uuid=z.string().uuid();
const envelope=(result)=>({content:[{type:'text',text:JSON.stringify(result)}]});
const changeSchema=z.object({time_refs:z.array(z.record(z.unknown())).max(50).optional(),nodes:z.array(z.record(z.unknown())).max(100).optional(),edges:z.array(z.record(z.unknown())).max(200).optional()});
const guidance={incremental_loop:['Ground in time, genre and theme','Inspect L2–L3 foundations and existing signposts','Identify evidence-backed details, existing matches and unresolved questions','Preview proposed graph increment against current revision','Commit accepted proposal atomically, then pack the new revision and repeat'],version:'storyatom.reasoning/v1',root_questions:{time:'What span or moment does this fact occupy? What is known versus unresolved?',genre:'What conventions and expectations govern the story?',theme:'What underlying meaning does this express?'},levels:LEVELS,method:['Resolve existing L1 roots before creating new roots','Resolve L2 governing setting, era, principles and tone','Identify L3 world, culture, existence, advancement, events and ambience','Find L4 entities and narratives by temporal signposts','Trace L5 goals, conflicts, arcs, plots, viewer perspective, wardrobe and relationships','Deliver L6 expression without silently promoting inferred facts to canon'],rules:['Only genre and theme may be timeless','Link only evidenced influences and dependencies','Unknown facts stay unresolved','Canonical and proposed content must remain distinct','The agent reasons; Story Atom validates and persists']};
export function registerFourTools(server,{storage,profile=async()=>({mode:'core'})}){
 const call=async(action,input)=>storage.call(action,input);
 const safe=fn=>async input=>{try{return envelope({ok:true,...await fn(input)})}catch(e){return {isError:true,...envelope({ok:false,error:/^[A-Z_]+$/.test(e?.message??'')?e.message:'OPERATION_FAILED'})}}};
 server.tool('storyatom_contract','Discover six-level Socratic instructions, root context and L4 signposts; Core mode never requires JEV.',{story_id:uuid.optional(),create_story_name:z.string().min(1).max(200).optional(),idempotency_key:z.string().min(1).max(128).optional()},safe(async({story_id,create_story_name,idempotency_key})=>{
  if(create_story_name){if(story_id||!idempotency_key)throw new Error('INVALID_CREATE_REQUEST');const created=await call('create_project',{name:create_story_name,request_key:idempotency_key});return {contract:guidance,entitlement:{mode:'core',profiler:false},created};}
  const projects=await call('list_projects',{});
  if(!story_id)return {contract:guidance,entitlement:{mode:'core',profiler:false},projects:projects.projects??[]};
  const graph=await call('snapshot',{project_id:story_id});
  return {contract:guidance,entitlement:{mode:'core',profiler:false},story_id,revision:graph.graph_revision,vault:vaultManifest(graph),roots:graph.nodes.filter(n=>n.level<=3),signposts:graph.nodes.filter(n=>n.level===4).map(n=>({id:n.id,type:n.type,label:n.label,time_ref:n.time_ref})),completeness:'bounded_snapshot'};
 }));
 server.tool('storyatom_pack','Deterministic time-grounded context retrieval with provenance and explicit completeness.',{story_id:uuid,time_ref:z.string().min(1),task_intent:z.string().min(1).max(3000),viewer_mode:z.enum(['background','unknowing','knowing','subjective']).default('background'),revision:z.number().int().min(0).optional()},safe(async input=>{
  const graph=await call('snapshot',{project_id:input.story_id,revision:input.revision});
  const roots=graph.nodes.filter(n=>n.level<=3);
  const active=graph.nodes.filter(n=>n.level>3 && (n.time_ref===input.time_ref||n.time_status==='unresolved'));
  const ids=new Set([...roots,...active].map(n=>n.id));
  const edges=graph.edges.filter(e=>ids.has(e.source_id)&&ids.has(e.target_id));
  return {mode:'core',story_id:input.story_id,revision:graph.graph_revision,time_ref:input.time_ref,task_intent:input.task_intent,viewer_mode:input.viewer_mode,canonical:{roots,active,edges},vault:vaultManifest(graph),missing_context:active.length?[]:['NO_MATCHING_TEMPORAL_NODES'],completeness:'bounded_snapshot',advisory:[]};
 }));
 server.tool('storyatom_unpack_commit','Two-stage canonical mutation proposal or authorized commit; no probabilistic decision can commit.',{story_id:uuid,time_ref:z.string().min(1),mode:z.enum(['propose','commit']),expected_revision:z.number().int().min(0),idempotency_key:z.string().min(1).max(128),mutations:changeSchema.optional(),preview_only:z.boolean().optional(),proposal_id:uuid.optional(),evidence_ref:z.string().max(2000).optional(),review_note:z.string().max(4000).optional()},safe(async input=>{
  if(input.mode==='propose'){
   if(!input.mutations||!input.evidence_ref)throw new Error('EVIDENCE_REQUIRED');
   const graph=await call('snapshot',{project_id:input.story_id,revision:input.expected_revision});
   const inspection=inspectIncrement(graph,{time_ref:input.time_ref,mutations:input.mutations});
   if(input.preview_only)return {phase:'preview',inspection};
   if(!inspection.ready_to_propose)return {phase:'blocked',inspection};
   return {phase:'proposed',...(await call('propose',{project_id:input.story_id,base_revision:input.expected_revision,request_key:input.idempotency_key,evidence:{reference:input.evidence_ref,kind:'user'},changes:input.mutations}))};
  }
  if(!input.proposal_id)throw new Error('PROPOSAL_ID_REQUIRED');
  return {phase:'committed',...(await call('commit',{project_id:input.story_id,proposal_id:input.proposal_id,expected_revision:input.expected_revision,review_note:input.review_note??''}))};
 }));
 server.tool('storyatom_advance_time','Prepare a non-destructive temporal rollup; no cursor advances until supported by canonical transactional storage.',{story_id:uuid,completed_time_ref:z.string().min(1),next_time_ref:z.string().min(1),l3_event_rollup_summary:z.string().min(1).max(10000),expected_revision:z.number().int().min(0),idempotency_key:z.string().min(1).max(128)},safe(async input=>{
  const graph=await call('snapshot',{project_id:input.story_id,revision:input.expected_revision});
  const refs=new Set(graph.time_refs.map(t=>t.id));
  if(!refs.has(input.completed_time_ref)||!refs.has(input.next_time_ref))throw new Error('TIME_REFERENCE_NOT_FOUND');
  return {status:'not_committed',reason:'ATOMIC_CURSOR_AND_ARCHIVE_CONTRACT_NOT_IMPLEMENTED',story_id:input.story_id,graph_revision:graph.graph_revision,completed_time_ref:input.completed_time_ref,next_time_ref:input.next_time_ref,summary:input.l3_event_rollup_summary};
 }));
}
