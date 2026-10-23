import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {withContinuation,withRejectedChange} from '../../service/sa/continuation.mjs';
import {TOOLS,CONTINUATION_OUTPUT_SCHEMA} from '../../service/sa/tools.mjs';
import {startStoryAtom} from '../helpers/sa_server.mjs';
import {settled} from '../../service/sa/runs.mjs';
import {nodeId,isId} from '../../service/sa/ids.mjs';
import {createMemoryStore} from '../../service/sa/store/memory.mjs';
import {createProject} from '../../service/sa/projects.mjs';
import {issueJob,submitJob} from '../../service/sa/pass.mjs';

const project_id='project_continuation';
test('accepted is not satisfied; nested next supplies exact submit and resume arguments',()=>{
 const r=withContinuation({accepted:true,job:'extract_time_point_0001',next:{project_id,done:false,stage:'extract',job:'extract_time_point_0002'}});
 assert.equal(r.done,false);
 assert.equal(r.loop_status,'NOT SATISFIED');
 assert.equal(Object.keys(r)[0],'loop_status');
 assert.deepEqual(r.next_action,{kind:'submit_forms',tool:'story_atom_submit',arguments:{project_id,job:'extract_time_point_0002'},requires:['filled_forms']});
 assert.deepEqual(r.resume,{project_id,stage:'extract',job:'extract_time_point_0002'});
 assert.match(r.continuation,/Do not restart ingestion/);
 assert.equal(r.completion_scope,'graph_workflow');
});
test('running ingest polls the same project after the server delay; missing source does not spin',()=>{
 const running=withContinuation({project_id,status:'running',run:'run_ingest',poll_after_ms:2000});
 assert.equal(running.done,false);
 assert.deepEqual(running.next_action,{kind:'poll',tool:'story_atom_next',arguments:{project_id},after_ms:2000});
 assert.equal(running.resume.run,'run_ingest');
 assert.equal(withContinuation({project_id,status:'running'}).next_action.after_ms,1500);
 const waiting=withContinuation({project_id,done:false,stage:'waiting_for_source'});
 assert.equal(waiting.blocked,true);
 assert.equal(waiting.next_action.kind,'provide_source');
 assert.deepEqual(waiting.next_action.requires,['user_approved_source']);
 assert.match(waiting.continuation,/do not poll an empty project forever/);
});
test('failed ingestion preserves recovery and cannot become a graph submission or completion',()=>{
 const recovery={retry_source:true,instructions:'Keep this project_id. Convert the complete original source.'};
 const r=withContinuation({project_id,stage:'ingest_failed',run:'run_failed',error:'PDF_PARSE_FAILED',done:false,recovery});
 assert.equal(r.blocked,true);
 assert.equal(r.done,false);
 assert.equal(r.next_action.kind,'recover_source');
 assert.equal(r.next_action.tool,'story_atom_add_source');
 assert.deepEqual(r.next_action.arguments,{project_id});
 assert.deepEqual(r.next_action.requires,['complete_original_source']);
 assert.equal(r.next_action.blocked_on,'complete_original_source');
 assert.equal(Object.hasOwn(r.next_action.arguments,'text'),false);
 assert.match(r.continuation,/Keep this project_id/);
 const storage=withContinuation({project_id,stage:'ingest_failed',run:'run_failed',recovery:{retry_source:false}});
 assert.equal(storage.next_action.tool,'story_atom_run');
 assert.deepEqual(storage.next_action.arguments,{run:'run_failed'});
 assert.equal(storage.next_action.retry_source,false);
 assert.deepEqual(storage.next_action.requires,['storage_or_processing_repair']);
});
test('rejected entries in a submit never turn the loop back (13f): the next job continues and done is not blocked',()=>{
 const r=withContinuation({accepted:true,rejected:[{kind:'characters',entry:2,problem:'invalid ref'}],next:{project_id,done:false,stage:'cleanup',job:'cleanup_time_point_0001'}});
 assert.equal(r.next_action.kind,'submit_forms');
 assert.equal(r.next_action.arguments.job,'cleanup_time_point_0001');
 assert.equal(r.resume.job,'cleanup_time_point_0001');
 const rejectedAtEnd=withContinuation({rejected_kinds:[{kind:'unknown'}],next:{project_id,done:true,stage:'satisfied',job:null}});
 assert.equal(rejectedAtEnd.graph_done,true);
 assert.equal(rejectedAtEnd.done,true);
 assert.equal(rejectedAtEnd.loop_status,'SATISFIED');
 assert.equal(rejectedAtEnd.next_action.kind,'complete');
});
test('a paused or nonactionable response cannot invent a submission',()=>{
 const pause=withContinuation({project_id,status:'paused',done:false,job:'extract_time_point_0002'});
 assert.equal(pause.blocked,true);
 assert.equal(pause.next_action.kind,'paused');
 assert.equal(pause.next_action.tool,null);
 const unknown=withContinuation({project_id,done:false});
 assert.equal(unknown.blocked,true);
 assert.equal(unknown.next_action.kind,'inspect_state');
 assert.equal(unknown.next_action.tool,'story_atom_next');
});
test('canonical nested state wins over stale outer completion/envelope fields',()=>{
 const r=withContinuation({done:true,loop_status:'SATISFIED',next_action:{kind:'complete'},resume:{job:'wrong'},next:{project_id,done:false,stage:'extract',job:'extract_time_point_0002'}});
 assert.equal(r.done,false);
 assert.equal(r.graph_done,false);
 assert.equal(r.loop_status,'NOT SATISFIED');
 assert.equal(r.next_action.kind,'submit_forms');
 assert.equal(r.resume.job,'extract_time_point_0002');
});
test('every graph stage returns the next executable action through final validation',async()=>{
 const store=createMemoryStore(),p=await createProject(store,{owner_id:'user_writer',name:'Stage continuation'});
 await store.insert('sa_time_points',{project_id:p.id,id:'time_point_0001',order:1,text:'A beginning.'});
 const stages=[];
 let r=await issueJob(store,p.id);
 while(!r.done){
  stages.push(r.stage);
  assert.equal(r.next_action.kind,'submit_forms');
  assert.equal(r.next_action.arguments.project_id,p.id);
  assert.equal(r.next_action.arguments.job,r.job);
  const submitted=await submitJob(store,{...r.next_action.arguments,forms:{}});
  assert.equal(submitted.accepted,true);
  r=submitted.next;
  assert.deepEqual(submitted.next_action,r.next_action);
  if(stages.length>5)assert.fail('stage loop did not finish');
 }
 assert.deepEqual(stages,['extract','cleanup','l5_pass','living_stage']);
 assert.equal(r.loop_status,'SATISFIED');
 assert.equal(r.next_action.kind,'complete');
 assert.equal(r.next_action.tool,null);
});
test('server completion, stale submissions and later invalidation have accurate status',async()=>{
 const store=createMemoryStore(),p=await createProject(store,{owner_id:'user_writer',name:'Continuation'});
 assert.match((await issueJob(store,p.id)).continuation,/source required/);
 await store.insert('sa_time_points',{project_id:p.id,id:'time_point_0001',order:1,text:'A beginning.'});
 await store.update('sa_projects',{id:p.id},{living_stage_completed_at:new Date().toISOString(),graph_pass:{extract_through:1,cleanup_through:1,l5_through:1}});
 const done=await issueJob(store,p.id);
 assert.equal(done.done,true);
 assert.equal(done.loop_status,'SATISFIED');
 assert.equal(done.graph_done,true);
 assert.equal(done.next_action.kind,'complete');
 assert.doesNotMatch(done.continuation,/NOT SATISFIED|call story_atom_submit/);
 const stale=await submitJob(store,{project_id:p.id,job:'living_stage',forms:{}});
 assert.equal(stale.accepted,false);
 assert.equal(stale.done,true);
 assert.equal(stale.next_action.kind,'complete');
 await store.insert('sa_nodes',{project_id:p.id,id:'time_opening',kind:'time',level:1,name:'Opening',fields:{},version:1,time_points:[]});
 const still=await issueJob(store,p.id);   // 13f: a node without a parent or time point link does not reopen a finished pass
 assert.equal(still.done,true);
 assert.equal(still.next_action.kind,'complete');
});
test('the highest-priority loop contract is inside the first 512 skill/agent characters',()=>{
 for(const path of ['../../AGENTS.md','../../skill/SKILL.md']){
  const first=readFileSync(new URL(path,import.meta.url),'utf8').slice(0,512);
  assert.match(first,/next_action/);
  assert.match(first,/progress report is not completion/i);
 }
});

test('published loop output schemas match actual HTTP structured results, with errors separate',async()=>{
 const sa=await startStoryAtom(),nik=await sa.signIn('Schema writer');
 try{
  const init=await sa.mcp(null,'initialize',{protocolVersion:'2025-06-18'});
  assert.match(init.instructions.slice(0,512),/next_action/);
  assert.match(init.instructions.slice(0,512),/progress report is not completion/i);
  const list=await sa.mcp(null,'tools/list',{});
  const loopNames=['story_atom_start','story_atom_next','story_atom_submit','story_atom_add_source'];
  for(const name of loopNames){
   assert.deepEqual(list.tools.find(t=>t.name===name).outputSchema,CONTINUATION_OUTPUT_SCHEMA);
   assert.equal(TOOLS.find(t=>t.name===name).outputSchema,CONTINUATION_OUTPUT_SCHEMA);
  }
  assert.equal(list.tools.find(t=>t.name==='story_atom_run').outputSchema,undefined);
  const verify=r=>{
   assert.ok(!r.isError);
   const data=r.structuredContent;
   assert.deepEqual(data,JSON.parse(r.content[0].text));
   for(const key of CONTINUATION_OUTPUT_SCHEMA.required)assert.ok(Object.hasOwn(data,key),key);
   assert.equal(data.completion_scope,'graph_workflow');
   assert.equal(typeof data.done,'boolean');
   assert.equal(typeof data.graph_done,'boolean');
   assert.equal(typeof data.blocked,'boolean');
   assert.ok(CONTINUATION_OUTPUT_SCHEMA.properties.next_action.properties.kind.enum.includes(data.next_action.kind));
   return data;
  };
  const start=verify(await sa.tool(nik.token,'story_atom_start',{name:'Output schema',text:'A beginning.'}));
  assert.equal(start.next_action.kind,'poll');
  await settled(start.run);
  let current=verify(await sa.tool(nik.token,'story_atom_next',{project_id:start.project_id}));
  while(!current.done){
   const submitted=verify(await sa.tool(nik.token,'story_atom_submit',{...current.next_action.arguments,forms:{}}));
   current=submitted.next;
  }
  assert.equal(current.next_action.kind,'complete');
  const add=verify(await sa.tool(nik.token,'story_atom_add_source',{project_id:start.project_id,text:'Another beginning.'}));
  assert.equal(add.next_action.kind,'poll');
  await settled(add.run);
  const error=await sa.tool(nik.token,'story_atom_next',{project_id:'project_not_owned'});
  assert.equal(error.isError,true);
  assert.equal(error.structuredContent.code,'NO_SUCH_PROJECT');
  assert.equal(error.structuredContent.next_action,undefined);
 }finally{await sa.close();}
});

test('actual stale node submission returns an exact refresh read before corrected writing',async()=>{
 const store=createMemoryStore(),p=await createProject(store,{owner_id:'user_writer',name:'Conflict refresh'});
 await store.insert('sa_time_points',{project_id:p.id,id:'time_point_0001',order:1,text:'Ren waits.'});
 await store.insert('sa_nodes',{project_id:p.id,id:'character_ren',kind:'characters',level:4,name:'Ren',description:'Already recorded.',fields:{},version:2,time_points:['time_point_0001']});
 const reply=await submitJob(store,{project_id:p.id,job:'extract_time_point_0001',forms:{
  characters:[{node:'character_ren',expected_version:1,description:'A stale edit.'}],
 }});
 assert.equal(reply.rejected[0].node,'character_ren');
 assert.equal(reply.rejected[0].problems[0].kind,'write_conflict');
 assert.equal(reply.next_action.kind,'submit_forms');   // 13f: the rejection is reported, the loop continues
 assert.equal(Object.hasOwn(reply.next_action,'read_before_write'),false);
 const direct=withRejectedChange({project_id:p.id,rejected:reply.rejected});   // the exact refresh read is for a later story_atom_change
 assert.deepEqual(direct.next_action.read_before_write,[{tool:'story_atom_node',arguments:{project_id:p.id,node:'character_ren'}}]);
 assert.match(direct.continuation,/Before any corrected write/);
 assert.match(direct.continuation,/never increment a stale version/);
 assert.equal((await store.get('sa_nodes',{project_id:p.id,id:'character_ren'})).version,2);
 assert.equal(Object.hasOwn(direct.next_action.read_before_write[0].arguments,'expected_version'),false);
});
test('refresh reads are conflict-only, deduplicated and never inferred from messages or targets',()=>{
 const conflict=node=>({node,problems:[{kind:'write_conflict',message:'Current version changed.'}]});
 const r=withRejectedChange({project_id,rejected:[
  conflict('character_ren'),conflict('character_ren'),conflict('character_ivo'),
  {node:'prop_lantern',problems:[{kind:'invalid_form',message:'Wrong reference.'}]},
  {node:null,problems:[{kind:'write_conflict',message:'character_guessed should not be read'}]},
 ],next:{project_id,done:false,stage:'cleanup',job:'cleanup_time_point_0001'}});
 assert.deepEqual(r.next_action.read_before_write,[
  {tool:'story_atom_node',arguments:{project_id,node:'character_ren'}},
  {tool:'story_atom_node',arguments:{project_id,node:'character_ivo'}},
 ]);
 const plain=withRejectedChange({project_id,rejected:[{node:'prop_lantern',problems:[{kind:'invalid_form'}]}],next:{project_id,done:false,job:'cleanup_time_point_0001'}});
 assert.equal(Object.hasOwn(plain.next_action,'read_before_write'),false);
 assert.doesNotMatch(plain.continuation,/Before any corrected write/);
});
test('conflict refresh list is bounded and reports remaining unique returned nodes',()=>{
 const rejected=Array.from({length:16},(_,i)=>({node:'character_test_'+i,problems:[{kind:'write_conflict'}]}));
 const r=withRejectedChange({project_id,rejected,next:{project_id,done:false,stage:'cleanup',job:'cleanup_time_point_0001'}});
 assert.equal(r.next_action.read_before_write.length,12);
 assert.equal(r.next_action.read_before_write_more,4);
 assert.deepEqual(r.next_action.read_before_write[11],{tool:'story_atom_node',arguments:{project_id,node:'character_test_11'}});
 assert.match(r.continuation,/4 additional unique conflict nodes/);
});
test('missing project context or malformed rejected node never produces a guessed refresh action',()=>{
 const rejected=[{node:'character_ren',problems:[{kind:'write_conflict'}]}];
 const missing=withRejectedChange({rejected,next:{done:false,job:'cleanup_time_point_0001'}});
 assert.equal(Object.hasOwn(missing.next_action,'read_before_write'),false);
 const malformed=withRejectedChange({project_id,rejected:[{node:'character_ren; guessed-command',problems:[{kind:'write_conflict'}]}],next:{project_id,done:false,job:'cleanup_time_point_0001'}});
 assert.equal(Object.hasOwn(malformed.next_action,'read_before_write'),false);
});

test('rejected direct changes receive exact conflict reads without asserting unchecked graph state',async()=>{
 const sa=await startStoryAtom(),nik=await sa.signIn('Direct conflict');
 try{
  const start=await sa.call(nik.token,'story_atom_start',{name:'Direct repair',text:'Ren waits.'});
  await settled(start.run);
  await sa.store.insert('sa_nodes',{project_id:start.project_id,id:'character_ren',kind:'characters',level:4,name:'Ren',description:'Already recorded.',fields:{},version:2,time_points:['time_point_0001']});
  const failed=await sa.call(nik.token,'story_atom_change',{project_id:start.project_id,forms:{
   characters:[{node:'character_ren',expected_version:1,description:'A stale direct edit.'}],
  }});
  assert.equal(failed.written,0);
  assert.equal(failed.rejected[0].problems[0].kind,'write_conflict');
  assert.equal(failed.next_action.kind,'repair_forms');
  assert.deepEqual(failed.next_action.read_before_write,[{tool:'story_atom_node',arguments:{project_id:start.project_id,node:'character_ren'}}]);
  assert.match(failed.continuation,/never increment a stale version/);
  for(const key of ['done','graph_done','completion_scope'])assert.equal(Object.hasOwn(failed,key),false,key);
  const current=await sa.call(nik.token,'story_atom_node',{project_id:start.project_id,node:'character_ren'});
  assert.equal(current.node.version,2);
  const changed=await sa.call(nik.token,'story_atom_change',{project_id:start.project_id,forms:{
   characters:[{node:'character_ren',expected_version:current.node.version,description:'A reconciled edit.'}],
  }});
  assert.equal(changed.written,1);
  assert.deepEqual(changed.rejected,[]);
  assert.equal(Object.hasOwn(changed,'next_action'),false);
  assert.equal(Object.hasOwn(changed,'continuation'),false);
 }finally{await sa.close();}
});

test('conflict refresh accepts long generated node IDs using the shared identifier contract',()=>{
 const node=nodeId('characters','A'.repeat(260));
 assert.ok(node.length>200);
 assert.equal(isId(node),true);
 const reply=withRejectedChange({project_id,rejected:[{node,problems:[{kind:'write_conflict'}]}],next:{project_id,done:false,stage:'cleanup',job:'cleanup_time_point_0001'}});
 assert.deepEqual(reply.next_action.read_before_write,[{tool:'story_atom_node',arguments:{project_id,node}}]);
 const malformed=withRejectedChange({project_id,rejected:[{node:'character__empty_segment',problems:[{kind:'write_conflict'}]}],next:{project_id,done:false,job:'cleanup_time_point_0001'}});
 assert.equal(isId('character__empty_segment'),false);
 assert.equal(Object.hasOwn(malformed.next_action,'read_before_write'),false);
});

test('semantic sequencing code requires a source read; other invalid forms and message text do not',()=>{
 const sequencing={node:'action_lights_lantern',problems:[{kind:'invalid_form',code:'semantic_source_update_requires_reread'}]};
 const reply=withRejectedChange({project_id,rejected:[
  sequencing,sequencing,
  {node:'prop_lantern',problems:[{kind:'invalid_form',message:'semantic_source_update_requires_reread'}]},
  {node:'character_ren',problems:[{kind:'invalid_form',code:'unknown_code'}]},
 ],next:{project_id,done:false,stage:'cleanup',job:'cleanup_time_point_0001'}});
 assert.deepEqual(reply.next_action.read_before_write,[{tool:'story_atom_node',arguments:{project_id,node:'action_lights_lantern'}}]);
 assert.match(reply.continuation,/Before any corrected write/);
 assert.equal(Object.hasOwn(reply.next_action.read_before_write[0].arguments,'expected_version'),false);
});
test('actual mixed-source change emits a fresh read before semantic retry and preserves successful receipt shape',async()=>{
 const sa=await startStoryAtom(),nik=await sa.signIn('Semantic sequence');
 try{
  const start=await sa.call(nik.token,'story_atom_start',{name:'Semantic sequencing',text:'Ren lights the lantern.'});
  await settled(start.run);
  for(const [id,kind,level,name] of [
   ['character_ren','characters',4,'Ren'],['action_lights_lantern','action',6,'Lights lantern'],
  ])await sa.store.insert('sa_nodes',{project_id:start.project_id,id,kind,level,name,description:'Already recorded.',fields:{},version:1,time_points:['time_point_0001']});
  const fact={node:'action_lights_lantern',expected_version:1,relation:'done_by',target:'character_ren',time_points:['time_point_0001']};
  const envelope=await sa.tool(nik.token,'story_atom_change',{project_id:start.project_id,forms:{
   action:[{node:fact.node,expected_version:1,description:'Ren lights the lantern.'}],semantic_relation:[fact],
  }});
  assert.ok(!envelope.isError);
  const failed=envelope.structuredContent;
  assert.deepEqual(failed,JSON.parse(envelope.content[0].text));
  assert.equal(failed.written,1);
  assert.equal(failed.rejected[0].problems[0].code,'semantic_source_update_requires_reread');
  assert.equal(failed.rejected[0].current_version,2);
  assert.equal(failed.next_action.kind,'repair_forms');
  assert.deepEqual(failed.next_action.read_before_write,[{tool:'story_atom_node',arguments:{project_id:start.project_id,node:fact.node}}]);
  assert.deepEqual(failed.rejected[0].recovery.arguments,failed.next_action.read_before_write[0].arguments);
  for(const key of ['done','graph_done','completion_scope'])assert.equal(Object.hasOwn(failed,key),false,key);
  const read=failed.next_action.read_before_write[0];
  const current=await sa.call(nik.token,read.tool,read.arguments);
  assert.equal(current.node.version,2);
  assert.equal(current.node.description,'Ren lights the lantern.');
  assert.deepEqual(current.semantic_relations,[]);
  const changed=await sa.call(nik.token,'story_atom_change',{project_id:start.project_id,forms:{semantic_relation:[{...fact,expected_version:current.node.version}]}});
  assert.equal(changed.written,1);assert.deepEqual(changed.rejected,[]);
  assert.equal(Object.hasOwn(changed,'next_action'),false);
  assert.equal(Object.hasOwn(changed,'continuation'),false);
  const stored=await sa.call(nik.token,'story_atom_node',{project_id:start.project_id,node:fact.node});
  assert.equal(stored.node.version,3);
  assert.equal(stored.semantic_relations[0].target,'character_ren');
 }finally{await sa.close();}
});
