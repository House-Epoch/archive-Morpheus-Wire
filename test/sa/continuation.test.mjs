import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {withContinuation} from '../../service/sa/continuation.mjs';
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
 assert.equal(r.next_action.tool,'story_atom_run');
 assert.deepEqual(r.next_action.arguments,{run:'run_failed'});
 assert.equal(r.next_action.recovery_tool,'story_atom_add_source');
 assert.deepEqual(r.next_action.recovery_arguments,{project_id});
 assert.match(r.continuation,/Keep this project_id/);
 const storage=withContinuation({project_id,stage:'ingest_failed',run:'run_failed',recovery:{retry_source:false}});
 assert.equal(storage.next_action.recovery_tool,null);
 assert.deepEqual(storage.next_action.requires,['storage_or_processing_repair']);
});
test('rejected entries require change without replaying accepted entries, including after validation',()=>{
 const r=withContinuation({accepted:true,rejected:[{kind:'characters',entry:2,problem:'invalid ref'}],next:{project_id,done:false,stage:'cleanup',job:'cleanup_time_point_0001'}});
 assert.equal(r.next_action.kind,'repair_forms');
 assert.equal(r.next_action.only_rejected_entries,true);
 assert.equal(r.next_action.tool,'story_atom_change');
 assert.deepEqual(r.next_action.after,{tool:'story_atom_next',arguments:{project_id}});
 assert.equal(r.resume.job,'cleanup_time_point_0001');
 const rejectedAtEnd=withContinuation({rejected_kinds:[{kind:'unknown'}],next:{project_id,done:true,stage:'satisfied',job:null}});
 assert.equal(rejectedAtEnd.graph_done,true);
 assert.equal(rejectedAtEnd.done,false);
 assert.equal(rejectedAtEnd.loop_status,'NOT SATISFIED');
 assert.equal(rejectedAtEnd.next_action.kind,'repair_forms');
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
 const repair=await issueJob(store,p.id);
 assert.equal(repair.done,false);
 assert.equal(repair.next_action.kind,'repair_forms');
 assert.equal(repair.next_action.only_rejected_entries,false);
 assert.match(repair.continuation,/story_atom_change/);
});
test('the highest-priority loop contract is inside the first 512 skill/agent characters',()=>{
 for(const path of ['../../AGENTS.md','../../skill/SKILL.md']){
  const first=readFileSync(new URL(path,import.meta.url),'utf8').slice(0,512);
  assert.match(first,/next_action/);
  assert.match(first,/progress report is not completion/i);
 }
});
