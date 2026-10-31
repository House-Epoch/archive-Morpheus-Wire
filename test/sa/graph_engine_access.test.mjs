import test from 'node:test';
import assert from 'node:assert/strict';
import { createMemoryStore } from '../../service/sa/store/memory.mjs';
import { createUser, createProject, publicProjectId } from '../../service/sa/projects.mjs';
import { addSource, segmentSource } from '../../service/sa/sources.mjs';
import { readBuildJob, submitBuildForms } from '../../service/sa/graph-engine-access.mjs';
import { engineClient } from '../../service/sa/pregraph_runs.mjs';
import { startBackgroundRun, settled } from '../../service/sa/runs.mjs';
import { TOOLS } from '../../service/sa/tools.mjs';

async function fixture() {
  const store=createMemoryStore(),user=await createUser(store,{name:'Engine owner'}),other=await createUser(store,{name:'Other'});
  const project=await createProject(store,{owner_id:user.id,name:'Internal graph access'});
  const source=await addSource(store,{project_id:project.id,text:'Mara opens the door.',file_name:'source.txt',created_by:user.id});
  await segmentSource(store,project.id,source.id);
  return {store,user,other,project};
}

test('engine cursor and form writes work without the legacy MCP descriptors',async()=>{
  const {store,user,project}=await fixture(),saved=[...TOOLS];
  const wanted=publicProjectId(project),client=engineClient(store,user.id,project.id,'engine_fixture');
  TOOLS.splice(0,TOOLS.length,...TOOLS.filter(t=>!['story_atom_next','story_atom_submit'].includes(t.name)));
  try {
    const job=(await client.call('story_atom_next',{project_id:wanted})).structuredContent;
    assert.equal(job.stage,'extract');assert.ok(job.job);assert.ok(job.forms);
    const points=await store.list('sa_time_points',{project_id:project.id});assert.equal(points.length,1);
    const reply=(await client.call('story_atom_submit',{project_id:wanted,job:job.job,all_windows:true,forms:{time_point:[{
      time_point:points[0].id,action:'Mara opens the door.',dialogue:[],cast:[],props:[],location:'',time_of_day:'',
    }]}})).structuredContent;
    assert.equal(reply.accepted,true);
    const after=(await client.call('story_atom_next',{project_id:wanted})).structuredContent;
    assert.notEqual(after.job,job.job);
  } finally { TOOLS.splice(0,TOOLS.length,...saved); }
});

test('private access retains owner checks and excludes only its own active run',async()=>{
  const {store,user,other,project}=await fixture();
  await assert.rejects(()=>readBuildJob({store},other.id,project.id),/NO_SUCH_PROJECT/);
  await assert.rejects(()=>submitBuildForms({store},other.id,{project_id:project.id,job:'forged',forms:{}}),/NO_SUCH_PROJECT/);
  let release;const wait=new Promise(resolve=>{release=resolve;});
  const run=await startBackgroundRun(store,{project_id:project.id,kind:'pregraph_build',work:async()=>{await wait;return {done:false};}});
  try {
    const blocked=await readBuildJob({store},user.id,project.id);assert.equal(blocked.status,'running');assert.equal(blocked.run,run.run);
    const own=await readBuildJob({store,pregraphRunId:run.run},user.id,project.id);assert.equal(own.stage,'extract');assert.ok(own.job);
  } finally { release();await settled(run.run); }
});
