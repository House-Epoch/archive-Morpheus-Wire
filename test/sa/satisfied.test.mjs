import test from 'node:test';
import assert from 'node:assert/strict';
import {createMemoryStore} from '../../service/sa/store/memory.mjs';
import {createProject} from '../../service/sa/projects.mjs';
import {currentJob,issueJob} from '../../service/sa/pass.mjs';
test('completion requires a valid current graph; reads do not create flags',async()=>{
 const store=createMemoryStore(),project=await createProject(store,{owner_id:'user_writer',name:'Generic'});
 await store.insert('sa_time_points',{project_id:project.id,id:'time_point_0001',order:1,text:'A beginning.'});
 await store.update('sa_projects',{id:project.id},{living_stage_completed_at:new Date().toISOString(),graph_pass:{extract_through:1,cleanup_through:1,l5_through:1}});
 await store.insert('sa_nodes',{project_id:project.id,id:'time_opening',kind:'time',level:1,name:'Opening',fields:{},version:1,time_points:[]});
 const bad=await currentJob(store,project.id);assert.equal(bad.done,false);assert.equal(bad.stage,'repair');
 const job=await issueJob(store,project.id);assert.ok(job.forms.time);assert.match(job.instructions,/story_atom_change/);
 assert.deepEqual(await store.list('sa_flags',{project_id:project.id}),[]);
 await store.update('sa_nodes',{project_id:project.id,id:'time_opening'},{time_points:['time_point_0001'],version:2});
 assert.equal((await currentJob(store,project.id)).done,true);
 // A later invalidation must not reuse an earlier successful completion.
 await store.update('sa_nodes',{project_id:project.id,id:'time_opening'},{time_points:[],version:3});
 assert.equal((await currentJob(store,project.id)).done,false);
});
