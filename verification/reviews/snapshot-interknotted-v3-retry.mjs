import {readFile,writeFile,mkdir} from 'node:fs/promises';
import {join,resolve} from 'node:path';
import postgres from 'postgres';

// Only SELECTs inside an explicitly read-only transaction. Never runs providers.
const operationId='7be388b1-989c-4246-9a80-09f9e31c69fc',projectId='ccf774b0-b0f1-4fc2-9a8a-2d07de9943da';
const directory=resolve('verification/reviews'),path=join(directory,'interknotted-v3-retry-live-snapshot.json');
let previous;try{previous=JSON.parse(await readFile(path,'utf8'));}catch{}
if(previous&&Date.now()-Date.parse(previous.read_at)<55_000){console.log(JSON.stringify({not_polled:true,reason:'bounded_read_interval',last_read_at:previous.read_at,status:previous.operation.status}));process.exit(0);}
const sql=postgres(process.env.DATABASE_URL,{max:1,prepare:false,ssl:'require'});let snapshot;
try{
 snapshot=await sql.begin(async tx=>{
  await tx`set transaction read only`;
  const [operation]=await tx`select id,account_id,project_id,request_id,operation_type,status,error_code,created_at,updated_at,result,input_snapshot from operations where id=${operationId} and project_id=${projectId} and operation_type='knowledge.analyze'`;
  if(!operation)throw new Error('Expected owned analysis operation missing.');
  const a=operation.account_id;
  const [run]=await tx`select * from knowledge_runs where operation_id=${operationId} and project_id=${projectId} and account_id=${a}`;
  if(!run)throw new Error('Expected analysis run missing.');
  const checkpoints=await tx`select stage_key,phase,content_hash,payload,created_at from knowledge_checkpoints where account_id=${a} and project_id=${projectId} and knowledge_run_id=${run.id} and stage_key<>'v3_manifest' order by created_at,stage_key`;
  const [manifest]=previous?.manifest?[{payload:previous.manifest}]:await tx`select payload from knowledge_checkpoints where account_id=${a} and project_id=${projectId} and knowledge_run_id=${run.id} and stage_key='v3_manifest'`;
  const provider_calls=await tx`select stage,status,provider,model,provider_request_id,provider_response_id,response->>'status' as response_status,estimated_cost_usd,usage,created_at from mw2_private.provider_calls where account_id=${a} and operation_id=${operationId} order by created_at,stage`;
  const entities=await tx`select * from entities where account_id=${a} and project_id=${projectId} and knowledge_run_id=${run.id} order by created_at,id`;
  const events=await tx`select * from events where account_id=${a} and project_id=${projectId} and knowledge_run_id=${run.id} order by sequence_index,id`;
  const claims=await tx`select c.* from claims c join entities e on e.id=c.entity_id and e.account_id=c.account_id and e.project_id=c.project_id where c.account_id=${a} and c.project_id=${projectId} and e.knowledge_run_id=${run.id} order by c.id`;
  const relationships=await tx`select r.* from relationships r join entities e on e.id=r.from_entity_id and e.account_id=r.account_id and e.project_id=r.project_id where r.account_id=${a} and r.project_id=${projectId} and e.knowledge_run_id=${run.id} order by r.id`;
  const conflicts=await tx`select * from conflicts where account_id=${a} and project_id=${projectId} and knowledge_run_id=${run.id} order by id`;
  const dialogues=await tx`select * from dialogues where account_id=${a} and project_id=${projectId} and knowledge_run_id=${run.id} order by id`;
  const coverage=await tx`select * from knowledge_dialogue_coverage where account_id=${a} and project_id=${projectId} and knowledge_run_id=${run.id} order by (source_anchor->>'start')::int,id`;
  return {read_at:new Date().toISOString(),read_only:true,providers_called_by_auditor:false,operation,run,manifest:manifest?.payload??null,checkpoints,provider_calls,canon:{entities,events,claims,relationships,conflicts,dialogues,coverage}};
 });
}catch{console.error('Read-only analysis snapshot failed. No credentials or connection details logged.');process.exitCode=1;}finally{await sql.end();}
if(snapshot){
 await mkdir(directory,{recursive:true});await writeFile(path,JSON.stringify(snapshot,null,2)+'\n');
 const priorKeys=new Set(previous?.checkpoints?.map(c=>c.stage_key)??[]);
 console.log(JSON.stringify({read_at:snapshot.read_at,operation_id:operationId,status:snapshot.operation.status,error_code:snapshot.operation.error_code,run_id:snapshot.run.id,progress:snapshot.run.progress,checkpoints:snapshot.checkpoints.map(c=>({stage:c.stage_key,hash:c.content_hash})),new_checkpoints:snapshot.checkpoints.filter(c=>!priorKeys.has(c.stage_key)&&c.phase!=='notes'),provider_calls:snapshot.provider_calls.map(c=>({stage:c.stage,status:c.status,response_status:c.response_status})),canon_counts:Object.fromEntries(Object.entries(snapshot.canon).map(([k,v])=>[k,v.length])),snapshot_file:path}));
}
