import type postgres from 'postgres';
import {DomainError} from './core.js';
import {meshyRequest,type MeshyTask} from './meshy-provider.js';
/** Refresh one already-known provider task. This path never submits or regenerates work. */
export async function reconcileMeshyOperation(db:postgres.Sql,operationId:string,accountId:string){
 const [operation]=await db`select id,status,operation_type from operations where id=${operationId} and account_id=${accountId} and operation_type in('model.generate','model.rig') and status in('blocked','cancelled','failed','succeeded')`;
 if(!operation)throw new DomainError(409,'model_operation_not_ready_for_reconciliation');
 const [lease]=await db`select id from mw2_private.jobs where operation_id=${operationId} and status='running' and lease_until>clock_timestamp()`;
 if(lease)throw new DomainError(409,'model_evidence_collection_in_progress');
 const stage=operation.operation_type==='model.rig'?'meshy_rig':'meshy_model',endpoint=operation.operation_type==='model.rig'?'rigging':'image-to-3d';
 const [call]=await db`select id,provider_response_id,status from mw2_private.provider_calls where operation_id=${operationId} and account_id=${accountId} and stage=${stage}`;
 if(!call?.provider_response_id)return {provider_refreshed:false,reason:call?'submission_identity_unknown':'not_dispatched'};
 const task=await meshyRequest(`${endpoint}/${encodeURIComponent(call.provider_response_id)}`) as MeshyTask;
 if(task.id!==call.provider_response_id)throw new DomainError(502,'meshy_task_identity_mismatch');
 const terminal=['SUCCEEDED','FAILED','CANCELED'].includes(task.status);
 const usage=Number.isInteger(task.consumed_credits)&&task.consumed_credits!>=0?{provider_credits:task.consumed_credits,currency:'meshy_credits',reported:true}:null;
 await db.begin(async tx=>{
  await tx`select id from accounts where id=${accountId} for update`;
  await tx`update mw2_private.provider_calls set response=${tx.json(task as unknown as postgres.JSONValue)},usage=${usage?tx.json(usage):null},status=${terminal?(task.status==='SUCCEEDED'?'completed':'failed'):call.status} where id=${call.id}`;
 });
 return {provider_refreshed:true,provider_task_status:task.status,terminal,reported_native_credits:usage?.provider_credits??null};
}
