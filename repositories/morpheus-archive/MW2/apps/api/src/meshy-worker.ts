import {createHash} from 'node:crypto';
import type postgres from 'postgres';
import {ExecutionError} from './provider.js';
import {assertExecutionAuthority,DomainError} from './core.js';
import {MESHY_PROFILE,MESHY_RIG_PROFILE,meshyRequest,buildMeshyRequest,buildMeshyRigRequest,downloadMeshyGlb,type MeshyTask} from './meshy-provider.js';
import {mediaStorage,ensureArtifactBucket,downloadArtifactBytes,uploadArtifactBytes} from './media-storage.js';
import {normalizeGlb} from './glb.js';
import {normalizeRiggedGlb} from './rig-validation.js';
type Job={id:string;account_id:string;operation_id:string;lease_token:string};
type Snapshot={project_id:string;entity_id:string;entity_revision_id:string;reference_id:string;reference_revision_id:string;source_artifact_id:string;style_revision_id:string;model_plan_id:string;actor_user_id:string;model:string;entity_kind:string;height_meters:number;max_native_credits:number;representation_id:string;representation_revision_id:string;artifact_id:string;artifact_revision_id:string;original_artifact_id:string;original_artifact_revision_id:string;source_representation_id?:string;source_representation_revision_id?:string;source_provider_task_id?:string;rig_asset_id?:string;rig_asset_revision_id?:string};
const json=(value:unknown)=>value as postgres.JSONValue;
function textureIdentity(operationId:string,index:number,role:string){
 const digest=createHash('sha256').update(`${operationId}:texture:${index}:${role}`).digest();
 digest[6]=(digest[6]!&15)|80;digest[8]=(digest[8]!&63)|128;
 const hex=digest.subarray(0,16).toString('hex');return `${hex.slice(0,8)}-${hex.slice(8,12)}-${hex.slice(12,16)}-${hex.slice(16,20)}-${hex.slice(20)}`;
}
export class MeshyModelRunner{
 constructor(private db:postgres.Sql,private log:(event:object)=>void=console.log){}
 async run(job:Job){
  let stage='meshy_model';
  const heartbeat=setInterval(()=>{void this.db`update mw2_private.jobs set lease_until=clock_timestamp()+interval '60 seconds' where id=${job.id} and lease_token=${job.lease_token} and status='running' and lease_until>clock_timestamp()`.catch(()=>{});},15000);
  try{
   const [op]=await this.db`select * from operations where id=${job.operation_id} and account_id=${job.account_id}`;
   if(!op)throw new ExecutionError('operation_missing');
   const s=op.input_snapshot as Snapshot;
   const isRig=op.operation_type==='model.rig',endpoint=isRig?'rigging':'image-to-3d';stage=isRig?'meshy_rig':'meshy_model';
   if(!['model.generate','model.rig'].includes(op.operation_type))throw new ExecutionError('meshy_operation_not_supported');
   if(s.model!=='meshy-7')throw new ExecutionError('requested_meshy_model_not_supported');
   const fence=async(tx:postgres.TransactionSql,checkInputs=true)=>{
    const [account]=await tx`select id from accounts where id=${job.account_id} and status='active' for update`;
    if(!account)throw new ExecutionError('account_unavailable');
    await assertExecutionAuthority(tx,job.account_id,op.operation_type);
    const [project]=await tx`select id from projects where id=${s.project_id} and account_id=${job.account_id} and status='active' for update`;
    if(!project)throw new ExecutionError('project_unavailable');
    const [lease]=await tx`select j.id from mw2_private.jobs j join operations o on o.id=j.operation_id where j.id=${job.id} and j.lease_token=${job.lease_token} and j.status='running' and j.cancelled_at is null and j.lease_until>clock_timestamp() and o.status not in ('cancelled','failed','succeeded','superseded','paused') for update of j,o`;
    if(!lease)throw new ExecutionError('lease_or_intent_lost');
    if(checkInputs){
     const [reference]=await tx`select r.id from reference_images r join reference_selections selection on selection.reference_id=r.id join entities e on e.id=r.entity_id and e.revision_id=${s.entity_revision_id} join project_intents style on style.project_id=r.project_id and style.revision_id=${s.style_revision_id} where r.id=${s.reference_id} and r.revision_id=${s.reference_revision_id} and r.account_id=${job.account_id} and r.project_id=${s.project_id}`;
     if(!reference)throw new ExecutionError('model_inputs_changed');
     if(isRig){const [source]=await tx`select id from representations where id=${s.source_representation_id!} and revision_id=${s.source_representation_revision_id!} and account_id=${job.account_id}`;if(!source)throw new ExecutionError('rig_source_representation_changed');}
    }
   };
   let [call]=await this.db`select * from mw2_private.provider_calls where operation_id=${job.operation_id} and stage=${stage}`;
   if(!call){
    mediaStorage();await ensureArtifactBucket();
    const [artifact]=await this.db`select storage_path,content_hash from media_artifacts where id=${s.source_artifact_id} and account_id=${job.account_id} and project_id=${s.project_id}`;
    if(!artifact)throw new ExecutionError('model_input_image_missing');
    const bytes=await downloadArtifactBytes(artifact.storage_path);
    if(createHash('sha256').update(bytes).digest('hex')!==artifact.content_hash)throw new ExecutionError('model_input_hash_mismatch');
    const request=isRig?buildMeshyRigRequest(s.source_provider_task_id!,s.height_meters):buildMeshyRequest(`data:image/png;base64,${bytes.toString('base64')}`,s.entity_kind);
    const requestHash=createHash('sha256').update(JSON.stringify(request)).digest('hex');
    call=await this.db.begin(async tx=>{await fence(tx);const [row]=await tx`insert into mw2_private.provider_calls(account_id,operation_id,stage,provider,model,request_hash,status,pricing_evidence) values(${job.account_id},${job.operation_id},${stage},'meshy',${isRig?'meshy-rigging':'meshy-7'},${requestHash},'dispatching',${tx.json(isRig?MESHY_RIG_PROFILE:MESHY_PROFILE)}) returning *`;await tx`update operations set status='running',updated_at=now() where id=${job.operation_id}`;return row!;});
    let submitted:Record<string,any>;
    try{submitted=await meshyRequest(endpoint,'POST',request);}
    catch(error){
     const rejected=error instanceof ExecutionError&&['meshy_insufficient_provider_credits','meshy_request_rejected'].includes(error.code);
     await this.db`update mw2_private.provider_calls set status=${rejected?'failed':'submission_unknown'} where id=${call.id}`;
     if(rejected)await this.settle(job,0);
     throw error;
    }
    if(typeof submitted.result!=='string'||!submitted.result)throw new ExecutionError('submission_unknown');
    await this.db`update mw2_private.provider_calls set provider_response_id=${submitted.result},response=${this.db.json({task_id:submitted.result,status:'submitted',requested_model:'meshy-7'})} where id=${call.id}`;
    call={...call,provider_response_id:submitted.result};
    this.log({event:'meshy_task_submitted',operation_id:job.operation_id,provider_task_id:submitted.result});
   }
   if(!call.provider_response_id)throw new ExecutionError(call.status==='failed'?'meshy_request_rejected':'submission_unknown');
   let task:MeshyTask;
   try{task=await meshyRequest(`${endpoint}/${encodeURIComponent(call.provider_response_id)}`) as MeshyTask;}
   catch(error){if(Date.now()-new Date(op.created_at).getTime()<2*60*60*1000){await this.requeue(job,fence);return;}throw error;}
   if(task.id!==call.provider_response_id)throw new ExecutionError('meshy_task_identity_mismatch');
   const usage=Number.isInteger(task.consumed_credits)&&task.consumed_credits!>=0?{provider_credits:task.consumed_credits,currency:'meshy_credits',reported:true}:null;
   await this.db`update mw2_private.provider_calls set response=${this.db.json(json(task))},usage=${usage?this.db.json(usage):null} where id=${call.id}`;
   if(['PENDING','IN_PROGRESS'].includes(task.status)){
    if(Date.now()-new Date(op.created_at).getTime()>2*60*60*1000)throw new ExecutionError('meshy_poll_window_exceeded');
    await this.requeue(job,fence);return;
   }
   if(['FAILED','CANCELED'].includes(task.status)){
    await this.db`update mw2_private.provider_calls set status='failed' where id=${call.id}`;
    if(usage)await this.settle(job,Number(usage.provider_credits));
    throw new ExecutionError('meshy_task_failed');
   }
   const outputUrl=isRig?task.result?.rigged_character_glb_url:task.model_urls?.glb;
   if(task.status!=='SUCCEEDED'||!outputUrl)throw new ExecutionError('meshy_output_missing');
   await this.db`update mw2_private.provider_calls set status='completed' where id=${call.id}`;
   if(usage)await this.settle(job,Number(usage.provider_credits));
   else throw new ExecutionError('meshy_usage_missing');
   if(task.ai_model&&task.ai_model!=='meshy-7')throw new ExecutionError('meshy_model_identity_mismatch');
   const original=await downloadMeshyGlb(outputUrl),normalized=isRig?await normalizeRiggedGlb(original,s.height_meters):await normalizeGlb(original,s.height_meters);
   const skeleton='skeleton'in normalized?normalized.skeleton:null;
   await ensureArtifactBucket();
   const originalStored=await uploadArtifactBytes(job.account_id,s.original_artifact_id,s.original_artifact_revision_id,'model_original',original,'model/gltf-binary','glb');
   const normalizedStored=await uploadArtifactBytes(job.account_id,s.artifact_id,s.artifact_revision_id,'model_normalized',normalized.bytes,'model/gltf-binary','glb');
   const textureArtifacts:Array<{id:string;revision:string;storage_path:string;content_hash:string;byte_length:number;media_type:string;width:number;height:number}>=[];
   for(const [index,texture] of normalized.textures.entries()){
    const id=textureIdentity(job.operation_id,index,'id'),revision=textureIdentity(job.operation_id,index,'revision');
    const stored=await uploadArtifactBytes(job.account_id,id,revision,'texture',texture.bytes,texture.media_type,texture.extension);
    textureArtifacts.push({id,revision,...stored,width:texture.width,height:texture.height});
   }
   await this.db.begin(async tx=>{
    await fence(tx);
    for(const artifact of [{id:s.original_artifact_id,revision:s.original_artifact_revision_id,...originalStored,role:'provider_original'},{id:s.artifact_id,revision:s.artifact_revision_id,...normalizedStored,role:'normalized'}]){
     await tx`insert into media_artifacts(id,revision_id,account_id,project_id,media_kind,media_type,storage_path,content_hash,byte_length,metadata,provenance,operation_id) values(${artifact.id},${artifact.revision},${job.account_id},${s.project_id},'model',${artifact.media_type},${artifact.storage_path},${artifact.content_hash},${artifact.byte_length},${tx.json(json({role:artifact.role,validation:normalized.validation}))},${tx.json({origin:'generated',provider:'meshy',requested_model:'meshy-7',provider_task_id:task.id,reference_id:s.reference_id,reference_revision_id:s.reference_revision_id})},${job.operation_id})`;
    }
    for(const texture of textureArtifacts)await tx`insert into media_artifacts(id,revision_id,account_id,project_id,media_kind,media_type,storage_path,content_hash,byte_length,width,height,metadata,provenance,operation_id) values(${texture.id},${texture.revision},${job.account_id},${s.project_id},'image',${texture.media_type},${texture.storage_path},${texture.content_hash},${texture.byte_length},${texture.width},${texture.height},${tx.json({role:'embedded_model_texture'})},${tx.json({origin:'extracted',parent_artifact_id:s.original_artifact_id})},${job.operation_id})`;
    const readiness={reference_valid:true,mesh_valid:true,texture_complete:true,static_inspection:true,skeleton_valid:!!skeleton,pose_ready:false,motion_ready:false,rig_status:skeleton?'skeleton_valid_mapping_review_required':s.entity_kind==='cast'?'required_not_generated':'not_required'};
    await tx`insert into representations(id,revision_id,account_id,project_id,entity_id,entity_revision_id,reference_id,reference_revision_id,artifact_id,artifact_revision_id,original_artifact_id,texture_artifact_ids,provider,provider_model,provider_task_id,bounds,readiness,validation,operation_id) values(${s.representation_id},${s.representation_revision_id},${job.account_id},${s.project_id},${s.entity_id},${s.entity_revision_id},${s.reference_id},${s.reference_revision_id},${s.artifact_id},${s.artifact_revision_id},${s.original_artifact_id},${textureArtifacts.map(texture=>texture.id)},'meshy','meshy-7',${task.id},${tx.json(normalized.bounds)},${tx.json(readiness)},${tx.json(json(normalized.validation))},${job.operation_id})`;
    if(skeleton)await tx`insert into rig_assets(id,revision_id,account_id,project_id,source_representation_id,source_representation_revision_id,representation_id,representation_revision_id,artifact_id,artifact_revision_id,skeleton,provider_task_id,operation_id) values(${s.rig_asset_id!},${s.rig_asset_revision_id!},${job.account_id},${s.project_id},${s.source_representation_id!},${s.source_representation_revision_id!},${s.representation_id},${s.representation_revision_id},${s.artifact_id},${s.artifact_revision_id},${tx.json(json(skeleton))},${task.id},${job.operation_id})`;
    const result={representation_id:s.representation_id,artifact_id:s.artifact_id,readiness,reported_native_credits:task.consumed_credits,currency:'meshy_credits',usd_cost:null};
    await tx`update operations set status='succeeded',result=${tx.json(result)},updated_at=now() where id=${job.operation_id}`;
    await tx`update mw2_private.jobs set status='succeeded',lease_until=null,checkpoint=${tx.json(result)} where id=${job.id}`;
    await tx`insert into mw2_private.audit_events(account_id,actor_user_id,request_id,operation_id,action,target_id) values(${job.account_id},${s.actor_user_id},${op.request_id},${job.operation_id},'representation.publish',${s.representation_id})`;
   });
   this.log({event:'meshy_model_published',operation_id:job.operation_id,representation_id:s.representation_id,provider_task_id:task.id});
  }catch(error){
   const code=error instanceof ExecutionError||error instanceof DomainError?error.code:'meshy_execution_failed';
   // A missing dispatch journal proves no provider submission started. Unknown submissions retain their reservation.
   const [dispatched]=await this.db`select id from mw2_private.provider_calls where operation_id=${job.operation_id} and stage=${stage}`;
   if(!dispatched)await this.settle(job,0);
   await this.db.begin(async tx=>{
    await tx`select id from accounts where id=${job.account_id} for update`;
    const [lease]=await tx`select id,cancelled_at from mw2_private.jobs where id=${job.id} and lease_token=${job.lease_token} and status='running' and lease_until>clock_timestamp() for update`;
    if(!lease)return;
    const [operation]=await tx`select status from operations where id=${job.operation_id} for update`;
    const status=lease.cancelled_at||operation?.status==='cancelled'?'cancelled':'blocked';
    await tx`update operations set status=${status},error_code=${code},updated_at=now() where id=${job.operation_id}`;
    await tx`update mw2_private.jobs set status=${status},last_error_code=${code},lease_until=null where id=${job.id}`;
   });
   this.log({event:'meshy_job_blocked',operation_id:job.operation_id,error_code:code});
  }finally{clearInterval(heartbeat);}
 }
 private async requeue(job:Job,fence:(tx:postgres.TransactionSql,checkInputs?:boolean)=>Promise<void>){
  await this.db.begin(async tx=>{await fence(tx,false);await tx`update mw2_private.jobs set status='queued',available_at=clock_timestamp()+interval '10 seconds',lease_until=null,lease_token=null,attempts=greatest(0,attempts-1) where id=${job.id}`;});
 }
 private async settle(job:Job,credits:number){
  await this.db.begin(async tx=>{
   await tx`select id from accounts where id=${job.account_id} for update`;
   const [reservation]=await tx`select * from mw2_private.native_provider_reservations where operation_id=${job.operation_id} for update`;
   if(!reservation||reservation.settled_credits!==null)return;
   await tx`update mw2_private.native_provider_budgets set held_credits=held_credits-${reservation.reserved_credits},spent_credits=spent_credits+${credits},updated_at=now() where account_id=${job.account_id} and provider='meshy'`;
   await tx`update mw2_private.native_provider_reservations set settled_credits=${credits} where operation_id=${job.operation_id}`;
  });
 }
}
