import test from 'node:test';
import assert from 'node:assert/strict';
import {createMemoryStore} from '../../service/sa/store/memory.mjs';
import {createProject} from '../../service/sa/projects.mjs';
import {currentJob,issueJob,submitJob,PROMPTS} from '../../service/sa/pass.mjs';
test('completion follows the living stage; validator findings are information and reads do not create flags',async()=>{
 const store=createMemoryStore(),project=await createProject(store,{owner_id:'user_writer',name:'Generic'});
 await store.insert('sa_time_points',{project_id:project.id,id:'time_point_0001',order:1,text:'A beginning.'});
 await store.update('sa_projects',{id:project.id},{living_stage_completed_at:new Date().toISOString(),graph_pass:{extract_through:1,cleanup_through:1,l5_through:1}});
 await store.insert('sa_nodes',{project_id:project.id,id:'time_opening',kind:'time',level:1,name:'Opening',fields:{},version:1,time_points:[]});
 const bad=await currentJob(store,project.id);assert.equal(bad.done,true);assert.equal(bad.stage,'satisfied');assert.equal(bad.job,null);
 assert.ok(bad.validation.problems.length>0&&bad.validation.rejects===bad.validation.problems.length&&bad.validation.checked===1);
 const job=await issueJob(store,project.id);assert.equal(job.done,true);assert.equal(job.stage,'satisfied');assert.equal(job.loop_status,'SATISFIED');
 assert.deepEqual(await store.list('sa_flags',{project_id:project.id}),[]);
 await store.update('sa_nodes',{project_id:project.id,id:'time_opening'},{time_points:['time_point_0001'],version:2});
 assert.equal((await currentJob(store,project.id)).done,true);

});
test('after the living stage, nodes without born_from do not gate: next is done/satisfied with validation as information',async()=>{
 const store=createMemoryStore(),project=await createProject(store,{owner_id:'user_writer',name:'No parents'});
 await store.insert('sa_time_points',{project_id:project.id,id:'time_point_0001',order:1,text:'A beginning.'});
 await store.update('sa_projects',{id:project.id},{graph_pass:{extract_through:1,cleanup_through:1,l5_through:1}});
 await store.insert('sa_nodes',{project_id:project.id,id:'goal_escape',kind:'goals',level:5,name:'Escape',fields:{},version:1,time_points:['time_point_0001']});
 const r=await submitJob(store,{project_id:project.id,job:'living_stage',forms:{}});
 assert.equal(r.accepted,true);
 assert.equal(r.next.done,true);assert.equal(r.next.stage,'satisfied');
 assert.equal(r.done,true);assert.equal(r.loop_status,'SATISFIED');
 // an empty born_from is a readiness count, not a finding (live run 2026-11-11, item 9)
 assert.ok(!r.next.validation.problems.some(p=>p.node==='goal_escape'),'not listed as a failure');
 assert.ok(r.next.validation.readiness.born_from_pending>=1,'kept as a readiness count');
 const again=await currentJob(store,project.id);
 assert.deepEqual([again.done,again.stage,again.job],[true,'satisfied',null]);
 assert.ok(again.validation.readiness.born_from_pending>=1);
 assert.doesNotMatch(JSON.stringify(r),/"repair"|NOT SATISFIED until zero/);
});
test('extract prompt carries the full-names line',()=>{
 assert.match(PROMPTS.extract,/Full names only: write every name in its fullest form as written; never abbreviate or truncate\./);
});
