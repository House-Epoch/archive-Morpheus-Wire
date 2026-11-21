import test from 'node:test';
import assert from 'node:assert/strict';
import {startStoryAtom} from '../helpers/sa_server.mjs';
import {makeDocx} from '../helpers/documents.mjs';
import {getUploadedDocument} from '../../service/upload.mjs';
import {settled} from '../../service/sa/runs.mjs';

test('two owners ingest metadata-free DOCX, get independent source_0001, and cannot cross-read',async()=>{
 const sa=await startStoryAtom({deps:{getDocument:file=>getUploadedDocument(file,{downloadImpl:async()=>({data:makeDocx(['A complete story source.']),contentType:'application/octet-stream'})})}});
 try {
  const users=[await sa.signIn('First'),await sa.signIn('Second')];
  const projects=[];
  for(const [i,u] of users.entries()){
   const start=await sa.call(u.token,'story_atom_start',{name:'Upload '+i,file:{file_id:'file_'+i,download_url:'https://files.example.test/opaque'}});
   await settled(start.run);
   const run=await sa.call(u.token,'story_atom_run',{run:start.run});
   assert.equal(run.status,'done');assert.equal(run.result.source_id,'source_0001');
   assert.equal(run.result.format,'docx');assert.equal(run.result.time_points,1);
   assert.equal(run.completion_scope,'ingestion');assert.equal(run.graph_status,'not_checked');assert.equal(Object.hasOwn(run,'graph_done'),false);
   const job=await sa.call(u.token,'story_atom_next',{project_id:start.project_id});
   assert.equal(job.stage,'extract');assert.equal(job.done,false);
   assert.match(job.source,/A complete story source/);
   projects.push(start.project_id);
  }
  const denied=await sa.call(users[0].token,'story_atom_source',{project_id:projects[1],time_points:['time_point_0001']});
  assert.equal(denied.error.code,'NO_SUCH_PROJECT');
 } finally {await sa.close();}
});

test('failed upload is surfaced by next; full text fallback resumes the same project once',async()=>{
 const sa=await startStoryAtom({deps:{getDocument:async()=>{throw new Error('UNSUPPORTED_FILE_TYPE');}}});
 try {
  const u=await sa.signIn('Recovery');
  const start=await sa.call(u.token,'story_atom_start',{name:'Recover upload',file:{file_id:'file_1',download_url:'https://files.example.test/opaque'}});
  await settled(start.run);
  const failed=await sa.call(u.token,'story_atom_run',{run:start.run});
  assert.equal(failed.status,'failed');assert.equal(failed.done,true);assert.equal(failed.completion_scope,'ingestion');assert.equal(failed.graph_status,'not_checked');assert.equal(Object.hasOwn(failed,'graph_done'),false);
  assert.equal(failed.recovery.retry_source,true);
  const next=await sa.call(u.token,'story_atom_next',{project_id:start.project_id});
  assert.equal(next.done,false);assert.equal(next.stage,'ingest_failed');
  assert.match(next.continuation,/UTF-8 .txt/);
  assert.equal(next.blocked,true);
  assert.equal(next.next_action.tool,'story_atom_add_source');
  assert.deepEqual(next.next_action.arguments,{project_id:start.project_id});
  assert.deepEqual(next.next_action.requires,['complete_original_source']);
  assert.equal(next.next_action.blocked_on,'complete_original_source');
  const retry=await sa.call(u.token,next.next_action.tool,{...next.next_action.arguments,text:'The complete recovered source.'});
  await settled(retry.run);
  const recovered=await sa.call(u.token,'story_atom_next',{project_id:start.project_id});
  assert.equal(recovered.stage,'extract');assert.equal(recovered.done,false);
  assert.equal(recovered.next_action.tool,'story_atom_submit');
  assert.equal(recovered.next_action.kind,'submit_forms');
  const projects=await sa.call(u.token,'story_atom_projects',{action:'list'});
  assert.equal(projects.projects.length,1);
  assert.equal((await sa.store.list('sa_sources',{project_id:start.project_id})).length,1);
 } finally {await sa.close();}
});
