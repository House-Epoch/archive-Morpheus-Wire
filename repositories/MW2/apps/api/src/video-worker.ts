import {createHash} from 'node:crypto';
import {mkdtemp,writeFile,readFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import type postgres from 'postgres';
import {DomainError} from './core.js';
import {ExecutionError} from './provider.js';
import {assertCreativeJobFence} from './creative-job-fence.js';
import {assertVideoInputs} from './video-plans.js';
import {mediaProcess,probeFile,removeMediaScratch} from './media-process.js';
import {ensureArtifactBucket,downloadArtifactBytes,uploadArtifactBytes,inspectStillImage} from './media-storage.js';
import {buildXaiReferenceRequest,xaiVideoRequest,xaiReportedCost,downloadXaiVideo,uploadReplicateFile,replicateRequest,downloadReplicateOutput,buildSeedanceSegmentRequest} from './video-provider.js';
import {SEEDANCE_MODEL,machineValidateClip} from '@morpheus-wire/contracts';
type Job={id:string;account_id:string;operation_id:string;lease_token:string;kind:string};
const json=(v:unknown)=>v as postgres.JSONValue;
export class VideoJobRunner{
 constructor(private db:postgres.Sql,private log:(event:object)=>void=console.log){}
 async run(job:Job){
  const heartbeat=setInterval(()=>void this.db`update mw2_private.jobs set lease_until=clock_timestamp()+interval '60 seconds' where id=${job.id} and lease_token=${job.lease_token} and status='running' and lease_until>clock_timestamp()`.catch(()=>{}),15000);
  let scratch:string|undefined;
  try{
   const [op]=await this.db`select input_snapshot,created_at from operations where id=${job.operation_id} and account_id=${job.account_id}`;if(!op)throw new DomainError(409,'video_operation_missing');const s=op.input_snapshot;
   const fence=async(tx:postgres.TransactionSql)=>{await assertCreativeJobFence(tx,job,job.kind);await assertVideoInputs(tx,job.account_id,s.plan_id??s.original_plan_id);};
   if(job.kind==='video.segment.prepare'){
    await this.db.begin(async tx=>{await fence(tx);await tx`update operations set status='running',updated_at=now() where id=${job.operation_id}`;});
    const master=await downloadArtifactBytes(s.master_storage_path);if(createHash('sha256').update(master).digest('hex')!==s.master.content_hash)throw new DomainError(422,'master_hash_mismatch');
    scratch=await mkdtemp(join(tmpdir(),'mw2-media-segments-'));const source=join(scratch,'master.mp4');await writeFile(source,master);await ensureArtifactBucket();
    const artifacts:Array<{segment:Record<string,any>;stored:Awaited<ReturnType<typeof uploadArtifactBytes>>;measured:Awaited<ReturnType<typeof probeFile>>}>=[];
    for(const segment of s.segments){
     await this.db.begin(fence);const target=join(scratch,`${segment.index}.mp4`);
     await mediaProcess(process.env.FFMPEG_PATH??'ffmpeg',['-v','error','-xerror','-protocol_whitelist','file,pipe','-i',source,'-ss',String(segment.start_tick/24000),'-t',String(segment.duration_ticks/24000),'-map','0:v:0','-an','-c:v','libx264','-preset','veryfast','-crf','18','-pix_fmt','yuv420p','-movflags','+faststart','-y',target]);
     const measured=await probeFile(target);if(measured.kind!=='video'||measured.has_audio||Math.abs(measured.duration_ticks-segment.duration_ticks)>1000)throw new DomainError(422,'segment_duration_or_stream_invalid');
     const bytes=await readFile(target),stored=await uploadArtifactBytes(job.account_id,segment.artifact_id,segment.artifact_revision_id,'animatic_segment',bytes,'video/mp4','mp4');
     artifacts.push({segment,stored,measured});
    }
    await this.db.begin(async tx=>{
     await fence(tx);
     for(const {segment,stored,measured} of artifacts){
      await tx`insert into media_artifacts(id,revision_id,account_id,project_id,production_id,media_kind,media_type,storage_path,content_hash,byte_length,width,height,metadata,provenance,operation_id) values(${segment.artifact_id},${segment.artifact_revision_id},${job.account_id},${s.project_id},${s.production_id},'animatic_segment','video/mp4',${stored.storage_path},${stored.content_hash},${stored.byte_length},${measured.width},${measured.height},${tx.json(json({...measured,clean:true,source_start_tick:segment.start_tick,source_end_tick:segment.end_tick}))},${tx.json({master_artifact_id:s.master.id,master_artifact_revision_id:s.master.revision_id,video_plan_id:s.plan_id,storyboard_revision_id:s.storyboard_revision_id})},${job.operation_id})`;
      const {components,prompt,readiness_issues,...manifest}=segment;
      await tx`insert into video_segments(id,revision_id,account_id,project_id,production_id,plan_id,segment_index,artifact_id,artifact_revision_id,manifest,prompt_components,prompt,readiness_issues) values(${segment.id},${segment.revision_id},${job.account_id},${s.project_id},${s.production_id},${s.plan_id},${segment.index},${segment.artifact_id},${segment.artifact_revision_id},${tx.json(json(manifest))},${tx.json(json(components))},${prompt},${tx.json(readiness_issues)})`;
     }
     const result={plan_id:s.plan_id,segment_count:artifacts.length,paid_generation_dispatched:false,sequential_dispatch:artifacts.every(({segment})=>segment.route==='seedance')?'available_per_segment_with_explicit_allowance':'blocked_provider_contract_for_non_seedance_segments'};
     await tx`update operations set status='succeeded',result=${tx.json(result)},updated_at=now() where id=${job.operation_id}`;await tx`update mw2_private.jobs set status='succeeded',lease_until=null where id=${job.id}`;
    });
    this.log({event:'video_segments_prepared',operation_id:job.operation_id,plan_id:s.plan_id,segment_count:artifacts.length});return;
   }
   if(job.kind==='video.generate_segment'){await this.generateSegment(job,s,op.created_at,fence,directory=>{scratch=directory;});return;}
   if(job.kind!=='video.reference_preview'||s.mode!=='reference_only_preview'||s.acknowledge_no_animatic_or_continuation!==true)throw new DomainError(409,'video_mode_not_supported');
   let [call]=await this.db`select * from mw2_private.provider_calls where operation_id=${job.operation_id} and stage='xai_reference_preview'`;
   if(!call){
    const images=[];let inputBytes=0;
    for(const reference of s.reference_refs){
     const [artifact]=await this.db`select a.storage_path,a.content_hash from reference_images r join media_artifacts a on a.id=r.artifact_id where r.id=${reference.id} and r.revision_id=${reference.revision_id} and r.account_id=${job.account_id}`;
     if(!artifact)throw new DomainError(409,'video_reference_unavailable');const bytes=await downloadArtifactBytes(artifact.storage_path);inputBytes+=bytes.length;if(inputBytes>30_000_000)throw new DomainError(422,'video_reference_bytes_limit');
     if(createHash('sha256').update(bytes).digest('hex')!==artifact.content_hash)throw new DomainError(422,'video_reference_hash_mismatch');const image=await inspectStillImage(bytes);images.push({url:`data:${image.media_type};base64,${bytes.toString('base64')}`});
    }
    const request=buildXaiReferenceRequest({model:s.model,prompt:s.prompt,reference_images:images,duration:s.duration_seconds,resolution:s.resolution,aspect_ratio:s.aspect_ratio});
    call=await this.db.begin(async tx=>{await fence(tx);const [row]=await tx`insert into mw2_private.provider_calls(account_id,operation_id,stage,provider,model,request_hash,status,pricing_evidence) values(${job.account_id},${job.operation_id},'xai_reference_preview','xai',${s.model},${createHash('sha256').update(JSON.stringify(request)).digest('hex')},'dispatching',${tx.json({output_per_second_usd:0.14,image_input_usd:0.01,source:'https://docs.x.ai/developers/models/grok-imagine-video-1.5',checked_at:'2026-09-19'})}) returning *`;await tx`update operations set status='running',updated_at=now() where id=${job.operation_id}`;return row!;});
    let response:Record<string,any>;
    try{response=await xaiVideoRequest('generations','POST',request);}catch(error){const rejected=error instanceof ExecutionError&&error.code==='xai_request_rejected';await this.db`update mw2_private.provider_calls set status=${rejected?'failed':'submission_unknown'} where id=${call.id}`;throw error;}
    if(typeof response.request_id!=='string'||!response.request_id)throw new ExecutionError('submission_unknown');
    await this.db`update mw2_private.provider_calls set provider_response_id=${response.request_id},response=${this.db.json({request_id:response.request_id})} where id=${call.id}`;call={...call,provider_response_id:response.request_id};
   }
   if(!call.provider_response_id)throw new ExecutionError(call.status==='failed'?'xai_request_rejected':'submission_unknown');
   let task:Record<string,any>;
   try{task=await xaiVideoRequest(encodeURIComponent(call.provider_response_id));}catch(error){if(Date.now()-new Date(op.created_at).getTime()<3600000){await this.requeue(job,fence);return;}throw error;}
   const cost=xaiReportedCost(task.usage),terminal=['done','failed','expired'].includes(task.status);
   await this.db`update mw2_private.provider_calls set response=${this.db.json(json(task))},usage=${task.usage?this.db.json(json(task.usage)):null},status=${terminal?'completed':'dispatching'},estimated_cost_usd=${cost},actual_cost_usd=${cost} where id=${call.id}`;
   if(!terminal){if(Date.now()-new Date(op.created_at).getTime()>3600000)throw new DomainError(409,'xai_poll_window_exceeded');await this.requeue(job,fence);return;}
   if(task.status!=='done'||!task.video?.url)throw new DomainError(409,'xai_video_output_failed');
   if(task.model!==s.model)throw new DomainError(409,'xai_output_model_identity_mismatch');
   if(task.video.respect_moderation!==true)throw new DomainError(409,'xai_output_not_approved');
   const bytes=await downloadXaiVideo(task.video.url);scratch=await mkdtemp(join(tmpdir(),'mw2-media-video-'));const file=join(scratch,'result.mp4');await writeFile(file,bytes);
   const measured=await probeFile(file);await mediaProcess(process.env.FFMPEG_PATH??'ffmpeg',['-v','error','-xerror','-protocol_whitelist','file,pipe','-i',file,'-f','null','-']);
   if(measured.kind!=='video'||!measured.has_audio||Math.abs(measured.duration_ticks-s.duration_seconds*24000)>1000)throw new DomainError(422,'video_output_duration_or_audio_invalid');
   await ensureArtifactBucket();const stored=await uploadArtifactBytes(job.account_id,s.artifact_id,s.artifact_revision_id,'video_preview',bytes,'video/mp4','mp4');
   if(cost===null)throw new DomainError(409,'xai_reported_usage_missing');
   await this.db.begin(async tx=>{
    await fence(tx);const validation={full_decode:true,expected_duration:true,native_audio_present:true,semantic_review:'pending',dialogue_correctness:'unverified',music_absence:'unverified',continuation_eligible:false};
    await tx`insert into media_artifacts(id,revision_id,account_id,project_id,production_id,media_kind,media_type,storage_path,content_hash,byte_length,width,height,metadata,provenance,operation_id) values(${s.artifact_id},${s.artifact_revision_id},${job.account_id},${s.project_id},${s.production_id},'video_preview','video/mp4',${stored.storage_path},${stored.content_hash},${stored.byte_length},${measured.width},${measured.height},${tx.json(json({...measured,name:'Reference-only video preview',validation}))},${tx.json({provider:'xai',model:s.model,request_id:call.provider_response_id,mode:'reference_only_preview',segment_id:s.segment_id,animatic_conditioned:false,continuation_conditioned:false})},${job.operation_id})`;
    await tx`insert into video_outputs(id,revision_id,account_id,project_id,production_id,segment_id,artifact_id,artifact_revision_id,mode,validation,operation_id) values(${s.output_id},${s.output_revision_id},${job.account_id},${s.project_id},${s.production_id},${s.segment_id},${s.artifact_id},${s.artifact_revision_id},'reference_only_preview',${tx.json(validation)},${job.operation_id})`;
    await tx`update operations set status='succeeded',result=${tx.json({output_id:s.output_id,artifact_id:s.artifact_id,mode:'reference_only_preview',semantic_review_required:true,actual_provider_reported_cost_usd:cost})},updated_at=now() where id=${job.operation_id}`;await tx`update mw2_private.jobs set status='succeeded',lease_until=null where id=${job.id}`;
   });this.log({event:'video_preview_published',operation_id:job.operation_id,artifact_id:s.artifact_id,continuation_eligible:false});
  }catch(error){
   const code=error instanceof DomainError||error instanceof ExecutionError?error.code:'video_execution_failed';
   await this.db.begin(async tx=>{await tx`select id from accounts where id=${job.account_id} for update`;const [lease]=await tx`select id,cancelled_at from mw2_private.jobs where id=${job.id} and lease_token=${job.lease_token} and status='running' and lease_until>clock_timestamp() for update`;if(!lease)return;const [op]=await tx`select status from operations where id=${job.operation_id} for update`;const status=lease.cancelled_at||op?.status==='cancelled'?'cancelled':'blocked';await tx`update operations set status=${status},error_code=${code},updated_at=now() where id=${job.operation_id}`;await tx`update mw2_private.jobs set status=${status},last_error_code=${code},lease_until=null where id=${job.id}`;});this.log({event:'video_job_stopped',operation_id:job.operation_id,error_code:code,detail:error instanceof ExecutionError?error.detail??null:error instanceof DomainError?null:String(error)});
  }finally{clearInterval(heartbeat);if(scratch)await removeMediaScratch(scratch);}
 }
 /**
  * Sequential segment generation on the pinned Seedance 2.0 Fast version.
  * Order: verify and upload inputs → journal the dispatch → POST once → poll only the journaled prediction id → download → full decode/probe → validate against the segment packet → publish as a clip awaiting review.
  * A rejected POST is final; an unknown submission is never replayed.
  */
 private async generateSegment(job:Job,s:Record<string,any>,createdAt:string|Date,fence:(tx:postgres.TransactionSql)=>Promise<void>,setScratch:(directory:string)=>void){
  const stage='replicate_seedance_segment';
  await this.db.begin(async tx=>{await fence(tx);await this.assertPredecessorAccepted(tx,job.account_id,s);await tx`update operations set status='running',updated_at=now() where id=${job.operation_id}`;});
  let [call]=await this.db`select * from mw2_private.provider_calls where operation_id=${job.operation_id} and stage=${stage}`;
  const rate=Number(s.pricing.usd_per_output_second);
  if(!call){
   if(s.model.slug!==SEEDANCE_MODEL.slug||s.model.version!==SEEDANCE_MODEL.version)throw new DomainError(409,'video_model_pin_mismatch');
   const uploads:Array<{role:string;field:string;id:string;sha256:string|undefined;size:number|undefined;content_hash:string}>=[];
   const fetchVerified=async(storagePath:string,contentHash:string,code:string)=>{const bytes=await downloadArtifactBytes(storagePath);if(createHash('sha256').update(bytes).digest('hex')!==contentHash)throw new DomainError(422,code);return bytes;};
   const animatic=await fetchVerified(s.animatic.storage_path,s.animatic.content_hash,'animatic_segment_hash_mismatch');
   const animaticFile=await uploadReplicateFile(animatic,'video/mp4',`animatic-segment-${s.segment_index}.mp4`);uploads.push({role:'animatic_segment',field:'reference_videos[0]',id:animaticFile.id,sha256:animaticFile.sha256,size:animaticFile.size,content_hash:s.animatic.content_hash});
   const videos=[animaticFile.url];
   if(s.predecessor){const bytes=await fetchVerified(s.predecessor.storage_path,s.predecessor.content_hash,'predecessor_clip_hash_mismatch');const file=await uploadReplicateFile(bytes,'video/mp4',`predecessor-segment-${s.segment_index-1}.mp4`);uploads.push({role:'predecessor_clip',field:'reference_videos[1]',id:file.id,sha256:file.sha256,size:file.size,content_hash:s.predecessor.content_hash});videos.push(file.url);}
   const images:string[]=[];let inputBytes=animatic.length;
   for(const [index,reference] of (s.reference_refs as Record<string,any>[]).entries()){
    const [artifact]=await this.db`select a.storage_path,a.content_hash from reference_images r join media_artifacts a on a.id=r.artifact_id where r.id=${reference.id} and r.revision_id=${reference.revision_id} and r.account_id=${job.account_id}`;
    if(!artifact)throw new DomainError(409,'video_reference_unavailable');
    const bytes=await fetchVerified(artifact.storage_path,artifact.content_hash,'video_reference_hash_mismatch');inputBytes+=bytes.length;if(inputBytes>60_000_000)throw new DomainError(422,'video_reference_bytes_limit');
    const image=await inspectStillImage(bytes);const file=await uploadReplicateFile(bytes,image.media_type,`reference-${index+1}.${image.media_type.split('/')[1]}`);
    uploads.push({role:'identity_reference',field:`reference_images[${index}]`,id:file.id,sha256:file.sha256,size:file.size,content_hash:artifact.content_hash});images.push(file.url);
   }
   const request=buildSeedanceSegmentRequest({version:SEEDANCE_MODEL.version,input:{prompt:s.prompt,reference_videos:videos,reference_images:images,duration:s.duration_seconds,resolution:s.resolution,aspect_ratio:s.aspect_ratio,generate_audio:true}});
   const requestHash=createHash('sha256').update(JSON.stringify(request)).digest('hex');
   call=await this.db.begin(async tx=>{
    await fence(tx);
    const [row]=await tx`insert into mw2_private.provider_calls(account_id,operation_id,stage,provider,model,request_hash,status,pricing_evidence,response) values(${job.account_id},${job.operation_id},${stage},'replicate',${`${SEEDANCE_MODEL.slug}:${SEEDANCE_MODEL.version}`},${requestHash},'dispatching',${tx.json(json({usd_per_output_second:rate,tier:s.pricing.tier,source:SEEDANCE_MODEL.pricing.source,checked_at:SEEDANCE_MODEL.probed_at,estimate_basis:'requested_seconds_times_tier'}))},${tx.json(json({uploads,request_input_summary:{prompt_chars:s.prompt.length,reference_videos:videos.length,reference_images:images.length,duration:s.duration_seconds,resolution:s.resolution,aspect_ratio:s.aspect_ratio,generate_audio:true}}))}) returning *`;
    return row!;
   });
   let prediction:Record<string,any>;
   try{prediction=await replicateRequest('predictions','POST',request);}
   catch(error){
    const rejected=error instanceof ExecutionError&&error.code==='replicate_request_rejected';
    await this.db`update mw2_private.provider_calls set status=${rejected?'failed':'submission_unknown'},estimated_cost_usd=${rejected?0:null},response=${this.db.json(json({...call.response,rejection:rejected?(error as ExecutionError).detail??null:null}))} where id=${call.id}`;
    throw error;
   }
   if(typeof prediction.id!=='string'||!prediction.id)throw new ExecutionError('submission_unknown');
   await this.db`update mw2_private.provider_calls set provider_response_id=${prediction.id},response=${this.db.json(json({...call.response,prediction:{id:prediction.id,status:prediction.status,version:prediction.version,created_at:prediction.created_at}}))} where id=${call.id}`;
   call={...call,provider_response_id:prediction.id,response:{...call.response,prediction:{id:prediction.id}}};
  }
  if(!call.provider_response_id)throw new ExecutionError(call.status==='failed'?'replicate_request_rejected':'submission_unknown');
  let task:Record<string,any>;
  try{task=await replicateRequest(`predictions/${encodeURIComponent(call.provider_response_id)}`);}
  catch(error){if(Date.now()-new Date(createdAt).getTime()<3600000){await this.requeue(job,fence);return;}throw error;}
  const terminal=['succeeded','failed','canceled'].includes(task.status);
  const retained={...call.response,prediction:{id:task.id,status:task.status,model:task.model,version:task.version,created_at:task.created_at,started_at:task.started_at,completed_at:task.completed_at,metrics:task.metrics,error:task.error,logs_tail:typeof task.logs==='string'?task.logs.slice(-2000):null,output:task.output}};
  if(!terminal){await this.db`update mw2_private.provider_calls set response=${this.db.json(json(retained))} where id=${call.id}`;if(Date.now()-new Date(createdAt).getTime()>3600000)throw new DomainError(409,'replicate_poll_window_exceeded');await this.requeue(job,fence);return;}
  if(task.status!=='succeeded'){await this.db`update mw2_private.provider_calls set response=${this.db.json(json(retained))},usage=${task.metrics?this.db.json(json(task.metrics)):null},status='completed',estimated_cost_usd=0,actual_cost_usd=0 where id=${call.id}`;throw new DomainError(409,task.status==='canceled'?'replicate_prediction_cancelled':'replicate_prediction_failed');}
  // Official models report version "hidden" on predictions; the model slug is still reported and must match. A visible version must be the pinned one.
  if(typeof task.model==='string'&&task.model!==SEEDANCE_MODEL.slug)throw new DomainError(409,'replicate_output_model_identity_mismatch');
  if(typeof task.version==='string'&&task.version!=='hidden'&&task.version!==SEEDANCE_MODEL.version)throw new DomainError(409,'replicate_output_version_mismatch');
  const outputUrl=typeof task.output==='string'?task.output:Array.isArray(task.output)?task.output[0]:null;if(typeof outputUrl!=='string')throw new DomainError(409,'replicate_output_missing');
  // Provider evidence is final; account the requested duration now so settlement never waits on the download.
  const requestedCost=Math.round(s.duration_seconds*rate*1e6)/1e6;
  await this.db`update mw2_private.provider_calls set response=${this.db.json(json(retained))},usage=${task.metrics?this.db.json(json(task.metrics)):null},status='completed',estimated_cost_usd=${requestedCost} where id=${call.id}`;
  const bytes=await downloadReplicateOutput(outputUrl);const directory=await mkdtemp(join(tmpdir(),'mw2-media-video-'));setScratch(directory);const file=join(directory,'clip.mp4');await writeFile(file,bytes);
  const measured=await probeFile(file);await mediaProcess(process.env.FFMPEG_PATH??'ffmpeg',['-v','error','-xerror','-protocol_whitelist','file,pipe','-i',file,'-f','null','-']);
  // Duration is judged on the video stream (the container may carry audio priming); billing follows the provider's reported output seconds when present, else the measured video stream.
  const videoTicks=measured.video_duration_ticks??measured.duration_ticks,durationDelta=videoTicks-s.duration_seconds*24000;
  const billedSeconds=typeof task.metrics?.video_output_duration_seconds==='number'&&task.metrics.video_output_duration_seconds>0?task.metrics.video_output_duration_seconds:videoTicks/24000;
  const measuredCost=Math.round(billedSeconds*rate*1e6)/1e6;
  await this.db`update mw2_private.provider_calls set estimated_cost_usd=${Math.max(requestedCost,measuredCost)},actual_cost_usd=${measuredCost},pricing_evidence=coalesce(pricing_evidence,'{}'::jsonb)||${this.db.json(json({billed_output_seconds:billedSeconds,billing_basis:typeof task.metrics?.video_output_duration_seconds==='number'?'provider_reported_video_output_duration_seconds':'measured_video_stream_seconds',measured_container_seconds:measured.duration_ticks/24000,measured_video_stream_seconds:videoTicks/24000,estimate_basis:'max(requested, billed) output seconds times tier'}))}::jsonb where id=${call.id}`;
  if(measured.kind!=='video')throw new DomainError(422,'video_output_stream_invalid');
  if(!measured.has_audio)throw new DomainError(422,'video_output_native_audio_missing');
  if(Math.abs(durationDelta)>12000)throw new DomainError(422,'video_output_duration_outside_segment');
  await ensureArtifactBucket();const stored=await uploadArtifactBytes(job.account_id,s.artifact_id,s.artifact_revision_id,'video_clip',bytes,'video/mp4','mp4');
  await this.db.begin(async tx=>{
   await fence(tx);
   const checks=machineValidateClip({
    full_decode:true,native_audio:measured.has_audio,duration_delta_ticks:durationDelta,generate_audio:true,
    prompt_forbids_music:String(s.prompt??'').includes('no background music'),
    dialogue_cue_count:Array.isArray(s.input_mapping?.sent)?(s.prompt?.match(/:\s+"/g)?.length??0):0,
    predecessor_required:s.segment_index>0,predecessor_present:!!s.predecessor,
   });
   if(!checks.continuation_eligible)throw new DomainError(422,checks.machine_reasons[0]??'clip_machine_validation_failed');
   const validation={...checks,duration_delta_ticks:durationDelta,video_stream_seconds:videoTicks/24000,billed_output_seconds:billedSeconds,semantic_review:'machine'};
   const provenance={provider:'replicate',model:SEEDANCE_MODEL.slug,version:SEEDANCE_MODEL.version,prediction_id:call.provider_response_id,mode:'sequential_segment',segment_id:s.segment_id,segment_revision_id:s.segment_revision_id,segment_index:s.segment_index,plan_id:s.plan_id,animatic_conditioned:true,continuation_conditioned:!!s.predecessor,predecessor_output_id:s.predecessor?.output_id??null,input_mapping:s.input_mapping,inputs_sent:s.input_mapping.sent.map((row:any)=>row.input),inputs_not_sent:s.input_mapping.not_sent,resolution:s.resolution};
   await tx`insert into media_artifacts(id,revision_id,account_id,project_id,production_id,media_kind,media_type,storage_path,content_hash,byte_length,width,height,metadata,provenance,operation_id) values(${s.artifact_id},${s.artifact_revision_id},${job.account_id},${s.project_id},${s.production_id},'video_clip','video/mp4',${stored.storage_path},${stored.content_hash},${stored.byte_length},${measured.width},${measured.height},${tx.json(json({...measured,name:`Segment ${s.segment_index+1} clip`,validation}))},${tx.json(json(provenance))},${job.operation_id})`;
   await tx`insert into video_outputs(id,revision_id,account_id,project_id,production_id,segment_id,artifact_id,artifact_revision_id,mode,validation,operation_id) values(${s.output_id},${s.output_revision_id},${job.account_id},${s.project_id},${s.production_id},${s.segment_id},${s.artifact_id},${s.artifact_revision_id},'sequential_segment',${tx.json(json(validation))},${job.operation_id})`;
   await tx`update operations set status='succeeded',result=${tx.json(json({output_id:s.output_id,artifact_id:s.artifact_id,mode:'sequential_segment',prediction_id:call.provider_response_id,measured_seconds:videoTicks/24000,billed_output_seconds:billedSeconds,usd_per_output_second:rate,provider_cost_usd:measuredCost,review_required:false,validated_clip:true}))},updated_at=now() where id=${job.operation_id}`;
   await tx`update mw2_private.jobs set status='succeeded',lease_until=null where id=${job.id}`;
  });
  this.log({event:'video_clip_published',operation_id:job.operation_id,output_id:s.output_id,prediction_id:call.provider_response_id,seconds:videoTicks/24000,billed_seconds:billedSeconds,cost_usd:measuredCost});
 }
 /** A chained segment may only run once the previous clip is machine-validated. */
 private async assertPredecessorAccepted(tx:postgres.TransactionSql,accountId:string,s:Record<string,any>){
  if(s.segment_index===0)return;
  if(!s.predecessor)throw new DomainError(409,'predecessor_clip_required');
  const [row]=await tx`select validation from video_outputs where account_id=${accountId} and id=${s.predecessor.output_id}`;
  if(row?.validation?.continuation_eligible!==true)throw new DomainError(409,'predecessor_clip_not_validated');
 }
 private async requeue(job:Job,fence:(tx:postgres.TransactionSql)=>Promise<void>){await this.db.begin(async tx=>{await fence(tx);await tx`update mw2_private.jobs set status='queued',available_at=clock_timestamp()+interval '10 seconds',lease_until=null,lease_token=null,attempts=greatest(0,attempts-1) where id=${job.id}`;});}
}
