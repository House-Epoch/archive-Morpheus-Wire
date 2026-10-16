import {test} from 'node:test';
import assert from 'node:assert/strict';
import {fixture,gateway,createPayload,resource} from './helpers.js';

const request=async(db,action,p,token='token0')=>(await db.query(
 'select public.mwcp_agent_task_gateway($1,$2,$3,$4::jsonb) result',[token,resource,action,JSON.stringify(p)])).rows[0].result;
test('durable task lifecycle, owner isolation, leases, prerequisites, cancellation',async()=>{
 const db=await fixture();
 try{
  const project=await gateway(db,'create_project',createPayload('create-agents'));
  const a=await request(db,'start',{project_id:project.id,skill:'morpheus_story_atom',input:{source:'vault'}});
  assert.equal(a.state,'queued');
  assert.equal((await request(db,'read',{project_id:project.id,task_id:a.id})).id,a.id);
  assert.equal((await request(db,'list',{project_id:project.id})).tasks.length,1);
  await assert.rejects(request(db,'read',{project_id:project.id,task_id:a.id},'token1'),/not_found/);
  const b=await request(db,'start',{project_id:project.id,skill:'morpheus_director_boards',input:{board:'one'},dependency_ids:[a.id]});
  const claim=async()=> (await db.query('select public.mwcp_agent_task_claim($1,$2) result',['worker-agent-1',120])).rows[0].result;
  const first=await claim();assert.equal(first.id,a.id);assert.equal(first.state,'running');
  const noReady=await claim();assert.deepEqual(noReady,{});
  const report=async(id,state,progress,output={})=>(await db.query(
   'select public.mwcp_agent_task_report($1,$2,$3,$4,$5::jsonb,$6) result',
   ['worker-agent-1',id,state,progress,JSON.stringify(output),null])).rows[0].result;
  const finished=await report(a.id,'completed',100,{verified:true});
  assert.equal(finished.output.verified,true);
  const second=await claim();assert.equal(second.id,b.id);
  await assert.rejects(report(a.id,'completed',100),/task_lease_lost/);
  const cancelled=await request(db,'cancel',{project_id:project.id,task_id:b.id});
  assert.equal(cancelled.state,'cancelled');
  await assert.rejects(report(b.id,'completed',100),/task_lease_lost/);
  const queued=await request(db,'start',{project_id:project.id,skill:'morpheus_video',input:{},dependency_ids:[b.id]});
  assert.equal(queued.state,'queued');
  assert.deepEqual(await claim(),{});
 }finally{await db.close();}
});
test('cannot create task depending on another owner or nonexistent task',async()=>{
 const db=await fixture();
 try {
  const a=await gateway(db,'create_project',createPayload('create-owner-a'));
  const b=await gateway(db,'create_project',createPayload('create-owner-b'),'token1');
  const dep=await request(db,'start',{project_id:a.id,skill:'morpheus_story_atom',input:{}});
  await assert.rejects(request(db,'start',{project_id:b.id,skill:'morpheus_video',input:{},dependency_ids:[dep.id]},'token1'),/invalid_request/);
  await assert.rejects(request(db,'start',{project_id:a.id,skill:'morpheus_video',input:{},dependency_ids:['aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa']}),/invalid_request/);
  await assert.rejects(request(db,'start',{project_id:a.id,skill:'bad',input:{}}),/invalid_request/);
 }finally{await db.close();}
});
