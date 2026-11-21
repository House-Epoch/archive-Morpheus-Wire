import type postgres from 'postgres';
import {knowledgeHash,type V3Manifest,type V3NotesReuse} from './knowledge-v3-plan.js';

const sourceStructure=(manifest:V3Manifest)=>({sources:manifest.sources,sections:manifest.sections,chunks:manifest.chunks,candidates:manifest.candidates,dialogue_batches:manifest.dialogue_batches});
/** Read-only eligibility for a distinct approved operation; never resets or copies an identity attempt. */
export async function inspectKnowledgeNotesReuse(sql:postgres.Sql|postgres.TransactionSql,accountId:string,projectId:string,manifest:V3Manifest,operationId:string):Promise<{selection:V3NotesReuse;notes:{stage_key:string;payload:postgres.JSONValue}[]}|null>{
 const [prior]=await sql`select o.id,o.status,o.error_code,o.input_snapshot,r.id as run_id,r.source_refs,r.contract_version from operations o join knowledge_runs r on r.operation_id=o.id and r.account_id=o.account_id and r.project_id=o.project_id where o.id=${operationId} and o.account_id=${accountId} and o.project_id=${projectId} and o.operation_type='knowledge.analyze'`;
 // Versions 3 and 4 share the same section-notes stage; only a settled identity-stage failure qualifies.
 const identityStage=prior?.contract_version==='4'?'v4_identities':'v3_identities';
 if(!prior||!['blocked','failed'].includes(prior.status)||!['3','4'].includes(prior.contract_version)||!String(prior.error_code).startsWith(`v3_validation_failed:${identityStage}:`))return null;
 const [canon]=await sql`select id from entities where account_id=${accountId} and knowledge_run_id=${prior.run_id} union all select id from events where account_id=${accountId} and knowledge_run_id=${prior.run_id} union all select id from dialogues where account_id=${accountId} and knowledge_run_id=${prior.run_id} union all select id from knowledge_checkpoints where account_id=${accountId} and knowledge_run_id=${prior.run_id} and phase='canon' limit 1`;
 if(canon)return null;
 const calls=await sql`select id,stage,status,response,usage,estimated_cost_usd,request_hash from mw2_private.provider_calls where account_id=${accountId} and operation_id=${operationId}`;
 if(calls.some(c=>!['completed','failed'].includes(c.status)||(c.status==='completed'&&(c.estimated_cost_usd===null||c.usage===null))))return null;
 if(![identityStage,`${identityStage}_repair`].every(stage=>calls.some(c=>c.stage===stage&&c.status==='completed'&&c.response?.status==='completed'&&c.estimated_cost_usd!==null&&c.usage)))return null;
 const [reservation]=await sql`select held_usd,accounted_estimate_usd from mw2_private.provider_reservations where operation_id=${operationId} and account_id=${accountId}`;
 if(!reservation||Number(reservation.held_usd)!==0||Number(reservation.accounted_estimate_usd)+1e-9<calls.reduce((n,c)=>n+Number(c.estimated_cost_usd??0),0))return null;
 const checkpoints=await sql`select id,stage_key,phase,content_hash,payload from knowledge_checkpoints where account_id=${accountId} and project_id=${projectId} and knowledge_run_id=${prior.run_id}`;
 const oldManifest=checkpoints.find(c=>c.stage_key==='v3_manifest'&&c.phase==='manifest');
 if(!oldManifest||knowledgeHash(oldManifest.payload)!==oldManifest.content_hash||oldManifest.content_hash!==prior.input_snapshot.pipeline_manifest_hash||knowledgeHash(sourceStructure(oldManifest.payload as V3Manifest))!==knowledgeHash(sourceStructure(manifest)))return null;
 if(knowledgeHash(prior.source_refs)!==knowledgeHash(manifest.sources.map(s=>({id:s.source_id,revision_id:s.source_revision_id}))))return null;
 const selection:V3NotesReuse={from_operation_id:operationId,knowledge_run_id:prior.run_id,source_manifest_hash:oldManifest.content_hash,checkpoints:[]},notes:{stage_key:string;payload:postgres.JSONValue}[]=[];
 for(const chunk of manifest.chunks){
  const stage=`v3_notes_${chunk.id}`,checkpoint=checkpoints.find(c=>c.stage_key===stage&&c.phase==='notes');
  if(!checkpoint||knowledgeHash(checkpoint.payload)!==checkpoint.content_hash||checkpoint.payload.anchor_id!==chunk.id||knowledgeHash(checkpoint.payload.section_ids)!==knowledgeHash(chunk.section_ids)||typeof checkpoint.payload.notes!=='string'||!checkpoint.payload.notes.trim()||checkpoint.payload.reuse_provenance)return null;
  const call=calls.find(c=>[stage,`${stage}_repair`].includes(c.stage)&&c.status==='completed'&&c.response?.status==='completed'&&c.response?.text===checkpoint.payload.notes&&c.usage&&c.estimated_cost_usd!==null);
  if(!call)return null;
  selection.checkpoints.push({stage_key:stage,checkpoint_id:checkpoint.id,content_hash:checkpoint.content_hash,provider_call_id:call.id,provider_request_hash:call.request_hash});
  notes.push({stage_key:stage,payload:checkpoint.payload});
 }
 return {selection,notes};
}
