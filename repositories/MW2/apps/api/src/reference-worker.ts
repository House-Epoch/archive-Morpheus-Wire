import {randomUUID} from 'node:crypto';
import type postgres from 'postgres';
import {ExecutionError} from './provider.js';
import {assertExecutionAuthority} from './core.js';
import {generateReference,type ReferenceSnapshot} from './reference-provider.js';
import {ensureArtifactBucket} from './media-storage.js';
type Job={id:string;account_id:string;operation_id:string;lease_token:string};
export class ReferenceImageRunner{
 constructor(private db:postgres.Sql,private log:(event:object)=>void=console.log){}
 async run(job:Job){
  const heartbeat=setInterval(()=>{void this.db`update mw2_private.jobs set lease_until=clock_timestamp()+interval '60 seconds' where id=${job.id} and lease_token=${job.lease_token} and status='running' and lease_until>clock_timestamp()`.catch(()=>{});},15_000);
  this.log({event:'reference_job_started',job_id:job.id,operation_id:job.operation_id});
  try{
   const [operation]=await this.db`select * from operations where id=${job.operation_id} and account_id=${job.account_id}`;
   if(!operation)throw new ExecutionError('operation_missing');
   const snapshot=operation.input_snapshot as ReferenceSnapshot;
   const fence=async(tx:postgres.TransactionSql)=>{
    const [account]=await tx`select id from accounts where id=${job.account_id} and status='active' for update`;
    if(!account)throw new ExecutionError('account_unavailable');
    await assertExecutionAuthority(tx,job.account_id,'reference.image');
    const [project]=await tx`select id from projects where id=${snapshot.project_id} and account_id=${job.account_id} and status='active' for update`;
    if(!project)throw new ExecutionError('project_unavailable');
    const [entity]=await tx`select id from entities where id=${snapshot.entity_id} and account_id=${job.account_id} and revision_id=${snapshot.entity_revision_id} and identity_status='established'`;
    const [style]=await tx`select id from project_intents where account_id=${job.account_id} and project_id=${snapshot.project_id} and revision_id=${snapshot.style_revision_id}`;
    if(!entity||!style)throw new ExecutionError('reference_inputs_changed');
    if(snapshot.parent_reference_id){
     const [parent]=await tx`select r.id from reference_images r join reference_selections s on s.reference_id=r.id where r.id=${snapshot.parent_reference_id} and r.revision_id=${snapshot.parent_revision_id} and r.account_id=${job.account_id} and r.project_id=${snapshot.project_id} and r.entity_id=${snapshot.entity_id}`;
     if(!parent)throw new ExecutionError('reference_parent_changed');
    }
    const [lease]=await tx`select j.id from mw2_private.jobs j join operations o on o.id=j.operation_id where j.id=${job.id} and j.lease_token=${job.lease_token} and j.status='running' and j.cancelled_at is null and j.lease_until>clock_timestamp() and o.status not in ('cancelled','failed','succeeded','superseded','paused') for update of j,o`;
    if(!lease)throw new ExecutionError('lease_or_intent_lost');
   };
   await this.db.begin(async tx=>{await fence(tx);await tx`update operations set status='running',updated_at=now() where id=${job.operation_id}`;});
   await ensureArtifactBucket();
   const output=await generateReference({db:this.db,accountId:job.account_id,operationId:job.operation_id,snapshot,fence});
   await this.db.begin(async tx=>{
    await fence(tx);
    const artifact=output.artifact;
    await tx`insert into media_artifacts(id,revision_id,account_id,project_id,media_kind,media_type,storage_path,content_hash,byte_length,width,height,metadata,provenance,operation_id)
     values(${snapshot.artifact_id},${snapshot.artifact_revision_id},${job.account_id},${snapshot.project_id},'image',${artifact.media_type},${artifact.storage_path},${artifact.content_hash},${artifact.byte_length},${artifact.width},${artifact.height},${tx.json({role:'reference',validation:output.validation} as postgres.JSONValue)},${tx.json({origin:'generated',provider:'openai',model:snapshot.model,entity_revision_id:snapshot.entity_revision_id,style_revision_id:snapshot.style_revision_id,parent_reference_id:snapshot.parent_reference_id})},${job.operation_id})`;
    const referenceRevision=randomUUID();
    await tx`insert into reference_images(id,revision_id,account_id,project_id,entity_id,entity_revision_id,style_revision_id,kind,branch_label,artifact_id,root_reference_id,parent_reference_id,operation_id,plan_id,validation)
     values(${snapshot.reference_image_id},${referenceRevision},${job.account_id},${snapshot.project_id},${snapshot.entity_id},${snapshot.entity_revision_id},${snapshot.style_revision_id},${snapshot.kind},${snapshot.branch_label},${snapshot.artifact_id},${snapshot.root_reference_id??snapshot.reference_image_id},${snapshot.parent_reference_id},${job.operation_id},${snapshot.reference_plan_id},${tx.json(output.validation as postgres.JSONValue)})`;
    const result={reference_id:snapshot.reference_image_id,artifact_id:snapshot.artifact_id,reference_revision_id:referenceRevision,status:'generated',selection_required:true};
    await tx`update operations set status='succeeded',result=${tx.json(result)},updated_at=now() where id=${job.operation_id}`;
    await tx`update mw2_private.jobs set status='succeeded',lease_until=null,checkpoint=${tx.json(result)} where id=${job.id}`;
    await this.settle(tx,job);
    await tx`insert into mw2_private.audit_events(account_id,actor_user_id,request_id,operation_id,action,target_id) values(${job.account_id},${snapshot.actor_user_id},${operation.request_id},${job.operation_id},'reference.publish',${snapshot.reference_image_id})`;
   });
   this.log({event:'reference_job_completed',job_id:job.id,operation_id:job.operation_id,reference_id:snapshot.reference_image_id});
  }catch(error){
   const code=error instanceof ExecutionError?error.code:error&&typeof error==='object'&&'code' in error&&typeof error.code==='string'?error.code:'reference_generation_failed';
   await this.db.begin(async tx=>{
    await tx`select id from accounts where id=${job.account_id} for update`;
    const [lease]=await tx`select id,cancelled_at from mw2_private.jobs where id=${job.id} and lease_token=${job.lease_token} and status='running' and lease_until>clock_timestamp() for update`;
    if(!lease)return;
    const [operation]=await tx`select status from operations where id=${job.operation_id} for update`;
    const status=lease.cancelled_at||operation?.status==='cancelled'?'cancelled':'blocked';
    await tx`update operations set status=${status},error_code=${code},updated_at=now() where id=${job.operation_id}`;
    await tx`update mw2_private.jobs set status=${status},last_error_code=${code},lease_until=null where id=${job.id}`;
    await this.settle(tx,job);
   });
   this.log({event:'reference_job_stopped',job_id:job.id,operation_id:job.operation_id,error_code:code});
  }finally{clearInterval(heartbeat);}
 }
 private async settle(tx:postgres.TransactionSql,job:Job){
  const [evidence]=await tx`select coalesce(sum(estimated_cost_usd),0)::float8 as estimate,count(*) filter(where status in ('dispatching','submission_unknown') or(status='completed' and estimated_cost_usd is null))::int as unknown from mw2_private.provider_calls where operation_id=${job.operation_id}`;
  if(evidence!.unknown>0)return;
  const [reservation]=await tx`select * from mw2_private.provider_reservations where operation_id=${job.operation_id} for update`;
  if(!reservation)throw new ExecutionError('provider_reservation_missing');
  const increment=Math.max(0,Number(evidence!.estimate)-Number(reservation.accounted_estimate_usd));
  await tx`update mw2_private.provider_budgets set held_usd=held_usd-${reservation.held_usd},spent_usd=spent_usd+${increment},updated_at=now() where account_id=${job.account_id}`;
  await tx`update mw2_private.provider_reservations set held_usd=0,accounted_estimate_usd=${evidence!.estimate},updated_at=now() where operation_id=${job.operation_id}`;
 }
}
