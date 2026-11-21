import {randomUUID} from 'node:crypto';
import type postgres from 'postgres';
import {SceneDraftSchema} from '@morpheus-wire/spatial';
import {renderStill} from '../../render-worker/src/renderer.js';
import {DomainError} from './core.js';
import {assertCreativeJobFence} from './creative-job-fence.js';
import {authorizedRigProfiles} from './spatial-rigs.js';
import {loadSceneModelAssets} from './animatic.js';
import {ensureArtifactBucket,uploadArtifactBytes,inspectStillImage} from './media-storage.js';
import {advanceStagingJob,finishStaging,settleStagingWithoutObservation,type StagingCheckpoint,type StagingSnapshot} from './staging.js';
const json=(v:unknown)=>v as postgres.JSONValue;

/**
 * The observation pass runs where the renderer lives. It renders the just-published staging scene from
 * the production camera with the same evaluator the animatic uses, stores the frame as evidence, and hands
 * the job back to the reasoning worker for Astra's review. No provider spend happens here.
 */
export class StagingObservationWorker{
 private timer:ReturnType<typeof setTimeout>|undefined;private running=false;private stopped=false;
 constructor(private db:postgres.Sql,private log:(event:object)=>void){}
 start(){this.schedule(0);}private schedule(ms:number){if(!this.stopped)this.timer=setTimeout(()=>void this.tick(),ms);}
 async stop(){this.stopped=true;clearTimeout(this.timer);while(this.running)await new Promise(r=>setTimeout(r,100));}
 private async tick(){if(this.stopped)return;this.running=true;try{const [job]=await this.db`select * from mw2_private.claim_job(ARRAY['staging.observe']::text[])`;if(job)await this.run(job);}catch{this.log({event:'staging_observe_tick_failed'});}finally{this.running=false;this.schedule(2000);}}
 async run(job:Record<string,any>){
  this.log({event:'staging_observe_started',operation_id:job.operation_id,job_id:job.id});
  const heartbeat=setInterval(()=>void this.db`update mw2_private.jobs set lease_until=clock_timestamp()+interval '60 seconds' where id=${job.id} and lease_token=${job.lease_token} and status='running' and lease_until>clock_timestamp()`.catch(()=>{}),15_000);
  try{
   const [op]=await this.db`select input_snapshot from operations where id=${job.operation_id} and account_id=${job.account_id}`;if(!op)throw new DomainError(409,'operation_missing');
   const s=op.input_snapshot as StagingSnapshot;const checkpoint=job.checkpoint as StagingCheckpoint|undefined;
   if(!checkpoint||(checkpoint.phase!=='observe'&&checkpoint.phase!=='observe_final'))throw new DomainError(409,'staging_observe_checkpoint_missing');
   const finalFrame=checkpoint.phase==='observe_final';
   await this.db.begin(async tx=>{await assertCreativeJobFence(tx,job as any,'staging.propose');});
   const [row]=await this.db`select state,revision_id from staging_scenes where production_id=${s.production_id} and account_id=${job.account_id}`;
   if(!row||row.revision_id!==checkpoint.scene_revision_id)throw new DomainError(409,'scene_revision_conflict');
   const scene=SceneDraftSchema.parse(row.state);
   const rigProfiles=await authorizedRigProfiles(this.db,job.account_id,s.project_id,scene);
   const assets=await loadSceneModelAssets(this.db,job.account_id,s.project_id,[scene]);
   const rendered=await renderStill(scene,assets,[...rigProfiles.values()]);
   const info=await inspectStillImage(rendered.bytes);
   if(info.width!==rendered.width||info.height!==rendered.height)throw new DomainError(422,'observation_frame_invalid');
   const artifactId=randomUUID(),revisionId=randomUUID();
   await ensureArtifactBucket();const stored=await uploadArtifactBytes(job.account_id,artifactId,revisionId,'staging_observation',rendered.bytes,'image/png','png');
   await this.db.begin(async tx=>{
    await assertCreativeJobFence(tx,job as any,'staging.propose');
    await tx`insert into media_artifacts(id,revision_id,account_id,project_id,production_id,media_kind,media_type,storage_path,content_hash,byte_length,width,height,metadata,provenance,operation_id) values(${artifactId},${revisionId},${job.account_id},${s.project_id},${s.production_id},'staging_observation','image/png',${stored.storage_path},${stored.content_hash},${stored.byte_length},${rendered.width},${rendered.height},${tx.json(json({profile:rendered.profile,camera:scene.camera.name}))},${tx.json(json({scene_revision_id:checkpoint.scene_revision_id,event_id:s.event_id,purpose:finalFrame?'staged_frame':'astra_observation'}))},${job.operation_id})`;
    if(checkpoint.phase==='observe_final'){
     const observation={...(checkpoint.result.observation as object),final_artifact_id:artifactId};
     const [opRow]=await tx`select request_id from operations where id=${job.operation_id}`;
     await finishStaging(tx,job as any,s,opRow!.request_id,checkpoint.scene_id,{...checkpoint.result,observation},{phase:'published',observation:'reviewed'});
    }else await advanceStagingJob(tx,job as any,'staging.review',{phase:'review',scene_revision_id:checkpoint.scene_revision_id,ops:checkpoint.ops,observation_artifact_id:artifactId,observation_artifact_revision_id:revisionId});
   });
   this.log({event:finalFrame?'staging_final_frame_published':'staging_observed',operation_id:job.operation_id,artifact_id:artifactId,content_hash:stored.content_hash});
  }catch(error){
   const code=error instanceof DomainError?error.code:error instanceof Error&&/^[a-z0-9_]+$/.test(error.message)?error.message:'staging_observe_failed';
   const finalPhase=(job.checkpoint as StagingCheckpoint|undefined)?.phase==='observe_final';
   // A missing final frame does not undo the reviewed staging; a missing observation frame is recorded as such.
   await settleStagingWithoutObservation(this.db,job as any,code,finalPhase?{final_artifact_id:null,final_frame:'failed',final_frame_reason:code}:undefined);
   this.log({event:'staging_observe_failed',operation_id:job.operation_id,error_code:code,detail:code==='staging_observe_failed'&&error instanceof Error?error.message.slice(0,300):undefined});
  }finally{clearInterval(heartbeat);}
 }
}
