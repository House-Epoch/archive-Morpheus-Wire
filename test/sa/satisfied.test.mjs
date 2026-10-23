import test from 'node:test';
import assert from 'node:assert/strict';
import {createMemoryStore} from '../../service/sa/store/memory.mjs';
import {createProject} from '../../service/sa/projects.mjs';
import {currentJob,issueJob} from '../../service/sa/pass.mjs';
test('completion is the last stage windows complete (13f): a node without a parent or time point link does not block done and no repair stage exists',async()=>{
 const store=createMemoryStore(),project=await createProject(store,{owner_id:'user_writer',name:'Generic'});
 await store.insert('sa_time_points',{project_id:project.id,id:'time_point_0001',order:1,text:'A beginning.'});
 await store.update('sa_projects',{id:project.id},{living_stage_completed_at:new Date().toISOString(),graph_pass:{extract_through:1,cleanup_through:1,l5_through:1}});
 await store.insert('sa_nodes',{project_id:project.id,id:'time_opening',kind:'time',level:1,name:'Opening',fields:{},version:1,time_points:[]});
 const now=await currentJob(store,project.id);assert.equal(now.done,true);assert.equal(now.stage,'satisfied');
 const job=await issueJob(store,project.id);assert.equal(job.done,true);assert.doesNotMatch(job.instructions,/repair|validator rejection/i);
 assert.deepEqual(await store.list('sa_flags',{project_id:project.id}),[]);
});
