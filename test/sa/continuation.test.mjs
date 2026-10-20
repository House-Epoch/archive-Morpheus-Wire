import test from 'node:test';
import assert from 'node:assert/strict';
import {withContinuation} from '../../service/sa/continuation.mjs';
import {createMemoryStore} from '../../service/sa/store/memory.mjs';
import {createProject} from '../../service/sa/projects.mjs';
import {issueJob,submitJob} from '../../service/sa/pass.mjs';

test('accepted does not mean satisfied; nested next drives continuation',()=>{
 const r=withContinuation({accepted:true,next:{done:false,job:'extract_time_point_0002'}});
 assert.equal(r.done,false);
 assert.equal(r.loop_status,'NOT SATISFIED');
 assert.equal(Object.keys(r)[0],'loop_status');
 assert.match(r.continuation,/story_atom_submit/);
 assert.match(r.continuation,/Do not restart ingestion/);
});
test('source wait and ingestion give distinct actionable instructions',()=>{
 assert.match(withContinuation({status:'running'}).continuation,/poll_after_ms/);
 const r=withContinuation({done:false,stage:'waiting_for_source'});
 assert.match(r.continuation,/source required/);
 assert.match(r.continuation,/do not poll an empty project forever/);
});
test('server completion, stale submissions and later invalidation have accurate status',async()=>{
 const store=createMemoryStore(),p=await createProject(store,{owner_id:'user_writer',name:'Continuation'});
 assert.match((await issueJob(store,p.id)).continuation,/source required/);
 await store.insert('sa_time_points',{project_id:p.id,id:'time_point_0001',order:1,text:'A beginning.'});
 await store.update('sa_projects',{id:p.id},{living_stage_completed_at:new Date().toISOString(),graph_pass:{extract_through:1,cleanup_through:1,l5_through:1}});
 const done=await issueJob(store,p.id);
 assert.equal(done.done,true);
 assert.equal(done.loop_status,'SATISFIED');
 assert.doesNotMatch(done.continuation,/NOT SATISFIED|call story_atom_submit/);
 const stale=await submitJob(store,{project_id:p.id,job:'living_stage',forms:{}});
 assert.equal(stale.accepted,false);
 assert.equal(stale.done,true);
 assert.equal(stale.loop_status,'SATISFIED');
 await store.insert('sa_nodes',{project_id:p.id,id:'time_opening',kind:'time',level:1,name:'Opening',fields:{},version:1,time_points:[]});
 const repair=await issueJob(store,p.id);
 assert.equal(repair.done,false);
 assert.equal(repair.loop_status,'NOT SATISFIED');
 assert.match(repair.continuation,/story_atom_change/);
});
