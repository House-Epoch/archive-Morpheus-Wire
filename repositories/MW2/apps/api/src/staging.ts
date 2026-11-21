import {randomUUID} from 'node:crypto';
import type {FastifyInstance} from 'fastify';
import type postgres from 'postgres';
import {z} from 'zod';
import {StagingOpsEmitSchema,StagingReviewEmitSchema,anchorsFromBlockout,compileStagingOps,validateStagingOps,validateStagingReview,SceneDraftSchema,type SceneDraft,type StagingAnchor,type StagingSubject,type StagingOpsEmit} from '@morpheus-wire/spatial';
import {DomainError,assertExecutionAuthority,type ApiContext} from './core.js';
import {ExecutionError,textCall,type ProviderContext} from './provider.js';
import {downloadArtifactBytes,signedArtifactUrl} from './media-storage.js';
import {behaviorV4,parseStoredDossier} from './story-understanding.js';
import {knowledgeHash} from './knowledge-v3-plan.js';

const json=(value:unknown)=>value as postgres.JSONValue;
const idOf=(params:unknown)=>z.object({id:z.string().uuid()}).parse(params).id;
export const StageEventSchema=z.object({event_id:z.string().uuid(),expected_scene_revision_id:z.string().uuid().nullable(),guidance:z.string().trim().max(2000),max_cost_usd:z.number().positive().max(5)}).strict();

/**
 * The resolver: an event hydrated from committed canon into what staging needs. It reports readiness
 * per identity (validated model or blockout only) instead of guessing. Chronology owns the facts.
 */
export async function resolveEventPacket(sql:postgres.Sql|postgres.TransactionSql,accountId:string,projectId:string,eventId:string){
 const [event]=await sql`select * from events where id=${eventId} and account_id=${accountId} and project_id=${projectId}`;
 if(!event)throw new DomainError(404,'event_not_found');
 // Locations present in an event are anchors, not things to place.
 const participants=await sql`select e.* from event_participants p join entities e on e.id=p.entity_id where p.event_id=${eventId} and p.account_id=${accountId} and e.entity_kind<>'location' order by e.entity_kind,e.display_name`;
 const location=event.location_entity_id?(await sql`select * from entities where id=${event.location_entity_id} and account_id=${accountId}`)[0]:null;
 const [blockout]=location?await sql`select * from location_blockouts where account_id=${accountId} and project_id=${projectId} and entity_id=${location.id}`:[];
 const ids=participants.map(p=>p.id);
 const representations=ids.length?await sql`select r.* from representations r where r.account_id=${accountId} and r.project_id=${projectId} and r.entity_id in ${sql(ids)} and r.readiness->>'mesh_valid'='true' and r.readiness->>'static_inspection'='true' order by r.created_at desc`:[];
 const dialogues=await sql`select d.id,d.text,d.speaker_entity_id,e.display_name as speaker from dialogues d left join entities e on e.id=d.speaker_entity_id where d.account_id=${accountId} and d.project_id=${projectId} and d.event_id=${eventId} and not d.candidate order by d.id`;
 const stateChanges=(event.state_changes??[]) as {entity_id?:string;entity_key:string;aspect:string;to_state_key:string|null;description:string}[];
 const subjects:StagingSubject[]=participants.map(p=>{
  const dossier=parseStoredDossier(p.dossier,p.entity_kind);const rep=representations.find(r=>r.entity_id===p.id&&r.entity_revision_id===p.revision_id)??representations.find(r=>r.entity_id===p.id);
  const cast=p.entity_kind==='cast';
  const height=cast?1.7:dossier.kind==='prop'?Number.parseFloat(dossier.physical.size)||0.4:0.6;
  return {key:p.tag,entity_id:p.id,entity_revision_id:p.revision_id,display_name:p.display_name,kind:cast?'cast':'prop',height_m:height,model:rep?{representation_id:rep.id,representation_revision_id:rep.revision_id,artifact_id:rep.artifact_id,artifact_revision_id:rep.artifact_revision_id}:null};
 });
 const anchors:StagingAnchor[]=blockout?anchorsFromBlockout(SceneDraftSchema.parse(blockout.state)):[];
 return {event:{id:event.id,revision_id:event.revision_id,title:event.title,description:event.description,time_description:event.time_description,state_changes:stateChanges.map(c=>({entity:participants.find(p=>p.id===c.entity_id)?.display_name??c.entity_key,aspect:c.aspect,description:c.description}))},
  location:location?{id:location.id,revision_id:location.revision_id,display_name:location.display_name,summary:location.summary,dossier:parseStoredDossier(location.dossier,'location')}:null,
  blockout:blockout?{id:blockout.id,revision_id:blockout.revision_id,state:SceneDraftSchema.parse(blockout.state),recipe:blockout.recipe}:null,
  anchors,subjects,dialogues:dialogues.map(d=>({speaker:d.speaker??'unknown',text:d.text})),
  readiness:{location:location?blockout?'blockout_ready':'blockout_missing':'no_location_bound',subjects:subjects.map(s=>({key:s.key,display_name:s.display_name,kind:s.kind,status:s.model?'model':'blockout_only'})),blocked:!location||!blockout||!subjects.length}};
}

export function registerStagingRoutes(app:FastifyInstance,{db,actor,account}:ApiContext){
 async function production(sql:postgres.Sql|postgres.TransactionSql,productionId:string,accountId:string){
  const [p]=await sql`select p.id,p.project_id from productions p join projects story on story.id=p.project_id and story.account_id=p.account_id where p.id=${productionId} and p.account_id=${accountId} and story.status='active'`;
  if(!p)throw new DomainError(404,'production_not_found');return p;
 }
 app.get('/productions/:id/staging/events/:eventId/packet',async req=>{
  const {id,eventId}=z.object({id:z.string().uuid(),eventId:z.string().uuid()}).parse(req.params),a=await account(actor(req));const p=await production(db,id,a.id);
  const packet=await resolveEventPacket(db,a.id,p.project_id,eventId);
  return {...packet,blockout:packet.blockout?{id:packet.blockout.id,revision_id:packet.blockout.revision_id}:null};
 });
 app.get('/productions/:id/staging/plans',async req=>{
  const id=idOf(req.params),a=await account(actor(req));await production(db,id,a.id);
  const plans=await db`select o.id,o.status,o.error_code,o.result,o.created_at,o.input_snapshot->>'event_id' as event_id,(select sum(c.estimated_cost_usd)::text from mw2_private.provider_calls c where c.operation_id=o.id) as estimated_cost_usd,
   (select m.storage_path from media_artifacts m where m.id=(o.result->'observation'->>'artifact_id')::uuid and m.account_id=o.account_id and m.media_kind='staging_observation' limit 1) as observation_path,
   (select m.storage_path from media_artifacts m where m.id=(o.result->'observation'->>'final_artifact_id')::uuid and m.account_id=o.account_id and m.media_kind='staging_observation' limit 1) as final_path
   from operations o where o.account_id=${a.id} and o.operation_type='staging.propose' and o.input_snapshot->>'production_id'=${id} order by o.created_at desc limit 20`;
  return {plans:await Promise.all(plans.map(async plan=>{const {observation_path,final_path,...visible}=plan;return {...visible,observation_url:observation_path?await signedArtifactUrl(observation_path):null,final_frame_url:final_path?await signedArtifactUrl(final_path):null};}))};
 });
 app.post('/productions/:id/staging/propose',async req=>{
  const id=idOf(req.params),input=StageEventSchema.parse(req.body),userId=actor(req);
  const key=z.string().min(8).max(200).parse(req.headers['idempotency-key']);
  if(!process.env.OPENAI_API_KEY)throw new DomainError(409,'openai_not_configured');
  const model=process.env.OPENAI_REASONING_MODEL??'gpt-5.4';
  return db.begin(async tx=>{
   const [a]=await tx`select id from accounts where user_id=${userId} and status='active' for update`;if(!a)throw new DomainError(403,'account_unavailable');
   await assertExecutionAuthority(tx,a.id,'staging.propose');
   const fingerprint=knowledgeHash({id,...input});
   const [prior]=await tx`select id,request_hash,status from operations where account_id=${a.id} and operation_type='staging.propose' and idempotency_key=${key}`;
   if(prior){if(prior.request_hash!==fingerprint)throw new DomainError(409,'idempotency_conflict');return {operation:prior};}
   const p=await production(tx,id,a.id);
   const packet=await resolveEventPacket(tx,a.id,p.project_id,input.event_id);
   if(packet.readiness.blocked)throw new DomainError(409,packet.readiness.location==='no_location_bound'?'event_location_unbound':packet.readiness.location==='blockout_missing'?'location_blockout_required':'event_has_no_participants');
   const [scene]=await tx`select revision_id from staging_scenes where production_id=${id} and account_id=${a.id}`;
   if((scene?.revision_id??null)!==input.expected_scene_revision_id)throw new DomainError(409,'scene_revision_conflict');
   const [active]=await tx`select id from operations where account_id=${a.id} and operation_type='staging.propose' and input_snapshot->>'production_id'=${id} and status in ('queued','running','recovering') limit 1`;if(active)throw new DomainError(409,'staging_already_running');
   const [budget]=await tx`update mw2_private.provider_budgets set held_usd=held_usd+${input.max_cost_usd},updated_at=now() where account_id=${a.id} and authorized_usd-spent_usd-held_usd>=${input.max_cost_usd} returning account_id`;if(!budget)throw new DomainError(409,'provider_spend_authorization_required');
   const opId=randomUUID();
   const snapshot={production_id:id,project_id:p.project_id,event_id:input.event_id,event_revision_id:packet.event.revision_id,blockout_revision_id:packet.blockout!.revision_id,expected_scene_revision_id:input.expected_scene_revision_id,guidance:input.guidance,model,max_cost_usd:input.max_cost_usd,actor_user_id:userId};
   await tx`insert into operations(id,account_id,project_id,operation_type,idempotency_key,request_hash,status,request_id,input_snapshot) values(${opId},${a.id},${p.project_id},'staging.propose',${key},${fingerprint},'queued',${req.id},${tx.json(json(snapshot))})`;
   await tx`insert into mw2_private.provider_reservations(operation_id,account_id,held_usd) values(${opId},${a.id},${input.max_cost_usd})`;
   await tx`insert into mw2_private.jobs(account_id,operation_id,kind) values(${a.id},${opId},'staging.propose')`;
   await tx`insert into mw2_private.audit_events(account_id,actor_user_id,request_id,operation_id,action,target_id) values(${a.id},${userId},${req.id},${opId},'staging.propose',${input.event_id})`;
   return {operation:{id:opId,status:'queued'},readiness:packet.readiness};
  });
 });
}

type StagingJob={id:string;account_id:string;operation_id:string;lease_token:string;kind:string;checkpoint?:unknown};
export type StagingSnapshot={production_id:string;project_id:string;event_id:string;event_revision_id:string;blockout_revision_id:string;expected_scene_revision_id:string|null;guidance:string;model:string;max_cost_usd:number;actor_user_id:string};
/** Phase checkpoints for the observation pass; the job changes kind between workers, the operation stays one intent. */
export type StagingCheckpoint=
 |{phase:'observe';scene_revision_id:string;ops:StagingOpsEmit}
 |{phase:'review';scene_revision_id:string;ops:StagingOpsEmit;observation_artifact_id:string;observation_artifact_revision_id:string}
 |{phase:'observe_final';scene_revision_id:string;scene_id:string;result:Record<string,unknown>};
export const STAGING_INSTRUCTIONS=behaviorV4+' Stage this event on the location blockout as a filmmaker would, using only the supplied anchors and subjects: choose where each present cast member stands relative to a named area, landmark or another cast member (offsets in meters: right and forward relative to the anchor\'s facing), which way they face, and their posture; place present props on the ground beside a named area or landmark (anchor_key plus offsets; the runtime keeps them clear of the landmark\'s footprint), held by a placed cast member, or on top of a landmark; then choose one camera (wide, medium or close; eye, high or low angle; side angle in degrees around the subjects\' mean facing) that frames the event\'s meaning. Respect the event description and its state changes, the dialogue (speakers should be able to address each other), and any user guidance. You place known things; you do not invent geometry, extra people or props. Keep people at least 0.6 m apart and clear of landmark footprints. List anything the sources leave unclear in open_questions.';
export const STAGING_REVIEW_INSTRUCTIONS=behaviorV4+' You are looking at a clean render of the staging you proposed, taken from the production camera. Judge only what the frame shows: are the named camera subjects visible and framed at roughly the requested shot size, is anyone hidden behind geometry or clipped by the frame edge, are people facing whom they address? Cast without validated models appear as labeled tan cylinders with a small sphere marking the face; props without models appear as plain boxes; location landmarks are plain untextured shapes; all of that is expected and not a fault. Untextured geometry at the edge of the frame is normal for a blockout and is not an obstruction. Accept whenever every named subject is clearly visible and the shot size reads as requested; adjust only when a named subject is hidden, clipped or absent, or the frame plainly shows the wrong thing. If not, return one complete corrected set of ops (all placements, props and the camera) using the same anchors and subjects; do not add or remove subjects. An adjustment must change the frame: move the camera to a different side angle or shot size, or re-place a subject against a different anchor or offset; repeating the proposed ops with new wording is not an adjustment. The runtime already rotates the camera around the subjects to clear tall geometry from the line of sight, so if the frame still shows only geometry, the subjects themselves are enclosed and must be re-placed. This is a single bounded adjustment.';
export function stagingInput(packet:Awaited<ReturnType<typeof resolveEventPacket>>,guidance:string){
 return {event:packet.event,location:{display_name:packet.location!.display_name,summary:packet.location!.summary,spatial_structure:packet.location!.dossier.kind==='location'?packet.location!.dossier.spatial_structure:null},anchors:packet.anchors.map(a=>({key:a.key,kind:a.kind,label:a.label,size_m:a.size_m})),subjects:packet.subjects.map(su=>({key:su.key,display_name:su.display_name,kind:su.kind,has_validated_model:!!su.model})),dialogue:packet.dialogues,user_guidance:guidance};
}
/** Authority, lease, intent and the event's revision are all re-checked at every publication. */
export function stagingFence(job:StagingJob,s:StagingSnapshot){
 return async(tx:postgres.TransactionSql)=>{
  const [account]=await tx`select id from accounts where id=${job.account_id} and status='active' for update`;if(!account)throw new ExecutionError('account_unavailable');
  await assertExecutionAuthority(tx,job.account_id,'staging.propose');
  const [lease]=await tx`select j.id from mw2_private.jobs j join operations o on o.id=j.operation_id where j.id=${job.id} and j.lease_token=${job.lease_token} and j.status='running' and j.cancelled_at is null and j.lease_until>clock_timestamp() and o.operation_type='staging.propose' and o.status in ('queued','running','validating','recovering') for update of j,o`;if(!lease)throw new ExecutionError('lease_or_intent_lost');
  const [event]=await tx`select id from events where id=${s.event_id} and account_id=${job.account_id} and revision_id=${s.event_revision_id}`;if(!event)throw new ExecutionError('event_revision_changed');
 };
}
/** Compile is deterministic; publication pins model nodes to representation revisions that must still exist. */
export async function publishStagingScene(tx:postgres.TransactionSql,job:StagingJob,s:StagingSnapshot,expectedRevision:string|null,compiled:ReturnType<typeof compileStagingOps>){
 const [prior]=await tx`select id,revision_id from staging_scenes where production_id=${s.production_id} and account_id=${job.account_id} for update`;
 if((prior?.revision_id??null)!==expectedRevision)throw new ExecutionError('scene_revision_conflict');
 for(const node of compiled.scene.nodes)if(node.geometry.kind==='model'){const [rep]=await tx`select id from representations where account_id=${job.account_id} and id=${node.geometry.representation_id} and revision_id=${node.geometry.representation_revision_id} and artifact_id=${node.geometry.artifact_id} and artifact_revision_id=${node.geometry.artifact_revision_id}`;if(!rep)throw new ExecutionError('model_representation_revision_unavailable');}
 const revision=randomUUID();
 const [scene]=prior?await tx`update staging_scenes set state=${tx.json(json(compiled.scene))},revision_id=${revision},updated_at=now() where id=${prior.id} returning *`:await tx`insert into staging_scenes(account_id,project_id,production_id,revision_id,state) values(${job.account_id},${s.project_id},${s.production_id},${revision},${tx.json(json(compiled.scene))}) returning *`;
 await tx`insert into mw2_private.staging_revisions(revision_id,account_id,project_id,production_id,record_type,record_id,content) values(${revision},${job.account_id},${s.project_id},${s.production_id},'Scene',${scene!.id},${tx.json(json(compiled.scene))})`;
 return {scene_id:scene!.id as string,revision};
}
export function stagingResult(s:StagingSnapshot,ops:StagingOpsEmit,compiled:ReturnType<typeof compileStagingOps>,revision:string){
 return {scene_revision_id:revision,event_id:s.event_id,summary:ops.summary,camera:ops.camera,camera_resolution:compiled.camera_resolution,placements:compiled.resolved,readiness:compiled.readiness,open_questions:ops.open_questions,ops};
}
export async function finishStaging(tx:postgres.TransactionSql,job:StagingJob,s:StagingSnapshot,requestId:string,sceneId:string,result:object,checkpoint:object){
 await tx`update operations set status='succeeded',result=${tx.json(json(result))},error_code=null,updated_at=now() where id=${job.operation_id}`;
 await tx`update mw2_private.jobs set status='succeeded',lease_until=null,checkpoint=${tx.json(json(checkpoint))} where id=${job.id}`;
 await tx`select mw2_private.reconcile_operation_allowance(${job.operation_id})`;
 await tx`insert into mw2_private.audit_events(account_id,actor_user_id,request_id,operation_id,action,target_id) values(${job.account_id},${s.actor_user_id},${requestId},${job.operation_id},'staging.propose.publish',${sceneId})`;
}
/** Hand the same job to another worker kind. Attempts reset because a new phase begins; the operation keeps its intent. */
export async function advanceStagingJob(tx:postgres.TransactionSql,job:StagingJob,kind:'staging.observe'|'staging.review',checkpoint:StagingCheckpoint){
 if(kind==='staging.review'&&checkpoint.phase!=='review')throw new ExecutionError('staging_checkpoint_phase_mismatch');
 if(kind==='staging.observe'&&checkpoint.phase==='review')throw new ExecutionError('staging_checkpoint_phase_mismatch');
 const rows=await tx`update mw2_private.jobs set kind=${kind},status='queued',lease_token=null,lease_until=null,available_at=clock_timestamp(),attempts=0,checkpoint=${tx.json(json(checkpoint))} where id=${job.id} and lease_token=${job.lease_token} and status='running' returning id`;
 if(!rows.length)throw new ExecutionError('lease_or_intent_lost');
 await tx`update operations set status='validating',updated_at=now() where id=${job.operation_id}`;
}
/** The first staging already stands; an observation that cannot be produced is recorded, not turned into a failure of the staging. */
export async function settleStagingWithoutObservation(db:postgres.Sql,job:StagingJob,code:string,observationPatch?:Record<string,unknown>){
 await db.begin(async tx=>{
  const [lease]=await tx`select id from mw2_private.jobs where id=${job.id} and lease_token=${job.lease_token} and status='running' and lease_until>clock_timestamp() for update`;if(!lease)return;
  const [op]=await tx`select input_snapshot,request_id,result from operations where id=${job.operation_id} and status in ('validating','running') for update`;if(!op)return;
  const s=op.input_snapshot as StagingSnapshot;const [scene]=await tx`select id from staging_scenes where production_id=${s.production_id} and account_id=${job.account_id}`;
  const prior=(op.result??{}) as Record<string,unknown>;
  const observation=observationPatch?{...(prior.observation as object??{}),...observationPatch}:{status:'failed',reason:code};
  const result={...prior,observation};
  await tx`update operations set status='succeeded',result=${tx.json(json(result))},error_code=null,updated_at=now() where id=${job.operation_id}`;
  await tx`update mw2_private.jobs set status='succeeded',last_error_code=${code},lease_until=null,checkpoint=${tx.json({phase:'published',observation:observationPatch?'reviewed':'failed'})} where id=${job.id}`;
  await tx`select mw2_private.reconcile_operation_allowance(${job.operation_id})`;
  if(scene)await tx`insert into mw2_private.audit_events(account_id,actor_user_id,request_id,operation_id,action,target_id) values(${job.account_id},${s.actor_user_id},${op.request_id},${job.operation_id},'staging.propose.publish',${scene.id})`;
 });
}
export async function observerAvailable(db:postgres.Sql){
 const [row]=await db`select 1 from mw2_private.service_heartbeats where service_kind='render-worker' and status='ready' and 'staging.observe'=any(capabilities) and seen_at>now()-interval '2 minutes' limit 1`;return !!row;
}
const runnerFailure=(error:unknown)=>error instanceof ExecutionError||error instanceof DomainError?error.code:'worker_execution_failed';

/** Astra performs the event: semantic placements against the resolved packet; the runtime compiles and saves the production scene, then hands the frame to observation. */
export class StagingProposalRunner{
 constructor(private db:postgres.Sql,private log:(event:object)=>void,private fail:(job:StagingJob,code:string)=>Promise<void>){}
 async run(job:StagingJob){
  const heartbeat=setInterval(()=>{void this.db`update mw2_private.jobs set lease_until=clock_timestamp()+interval '60 seconds' where id=${job.id} and lease_token=${job.lease_token} and status='running' and lease_until>clock_timestamp()`.catch(()=>{});},15_000);
  try{
   const [op]=await this.db`select * from operations where id=${job.operation_id} and account_id=${job.account_id}`;if(!op)throw new ExecutionError('operation_missing');
   const s=op.input_snapshot as StagingSnapshot;const fence=stagingFence(job,s);
   await this.db.begin(async tx=>{await fence(tx);await tx`update operations set status='running',updated_at=now() where id=${job.operation_id}`;});
   const packet=await resolveEventPacket(this.db,job.account_id,s.project_id,s.event_id);
   if(!packet.blockout||packet.blockout.revision_id!==s.blockout_revision_id)throw new ExecutionError('location_blockout_changed');
   const ctx:ProviderContext={db:this.db,accountId:job.account_id,operationId:job.operation_id,model:s.model,maxCost:Number(s.max_cost_usd),fence};
   const input=stagingInput(packet,s.guidance);
   const check=(text:string)=>{const ops=StagingOpsEmitSchema.parse(JSON.parse(text));const errors=validateStagingOps(ops,packet.anchors,packet.subjects);if(errors.length)throw new ExecutionError(`staging_ops_invalid:${errors.join(',')}`);return ops;};
   let ops:StagingOpsEmit;const raw=await textCall(ctx,'staging_ops',STAGING_INSTRUCTIONS,JSON.stringify(input),6000,StagingOpsEmitSchema);
   try{ops=check(raw);}catch(error){ops=check(await textCall(ctx,'staging_ops_repair',STAGING_INSTRUCTIONS+' This is the only bounded repair: correct the listed validation failures, keeping all other decisions.',JSON.stringify({...input,invalid_output:raw,validation_errors:error instanceof Error?error.message:'schema_invalid'}),6000,StagingOpsEmitSchema));}
   const compiled=compileStagingOps(ops,packet.blockout.state,packet.anchors,packet.subjects,`${s.production_id}:${s.event_id}`);
   const observe=await observerAvailable(this.db);
   await this.db.begin(async tx=>{
    await fence(tx);
    const {scene_id,revision}=await publishStagingScene(tx,job,s,s.expected_scene_revision_id,compiled);
    const result={...stagingResult(s,ops,compiled,revision),observation:observe?{status:'pending'}:{status:'unavailable',reason:'render_worker_offline'}};
    if(observe){await tx`update operations set result=${tx.json(json(result))},updated_at=now() where id=${job.operation_id}`;await advanceStagingJob(tx,job,'staging.observe',{phase:'observe',scene_revision_id:revision,ops});}
    else await finishStaging(tx,job,s,op.request_id,scene_id,result,{phase:'published',observation:'unavailable'});
   });
   this.log({event:observe?'job_advanced':'job_completed',operation_id:job.operation_id,job_id:job.id,kind:job.kind,next:observe?'staging.observe':undefined});
  }catch(error){
   const code=runnerFailure(error);
   await this.fail(job,code);this.log({event:'job_stopped',operation_id:job.operation_id,job_id:job.id,error_code:code,detail:code==='worker_execution_failed'&&error instanceof Error?error.message.slice(0,300):undefined});
  }finally{clearInterval(heartbeat);}
 }
}

/** Astra looks at the rendered frame of its own staging and either accepts it or issues one corrected set of ops. */
export class StagingReviewRunner{
 constructor(private db:postgres.Sql,private log:(event:object)=>void,private fail:(job:StagingJob,code:string)=>Promise<void>){}
 async run(job:StagingJob){
  const heartbeat=setInterval(()=>{void this.db`update mw2_private.jobs set lease_until=clock_timestamp()+interval '60 seconds' where id=${job.id} and lease_token=${job.lease_token} and status='running' and lease_until>clock_timestamp()`.catch(()=>{});},15_000);
  try{
   const [op]=await this.db`select * from operations where id=${job.operation_id} and account_id=${job.account_id}`;if(!op)throw new ExecutionError('operation_missing');
   const s=op.input_snapshot as StagingSnapshot;const fence=stagingFence(job,s);
   const checkpoint=job.checkpoint as StagingCheckpoint|undefined;if(!checkpoint||checkpoint.phase!=='review')throw new ExecutionError('staging_review_checkpoint_missing');
   await this.db.begin(async tx=>{await fence(tx);});
   const packet=await resolveEventPacket(this.db,job.account_id,s.project_id,s.event_id);
   if(!packet.blockout||packet.blockout.revision_id!==s.blockout_revision_id)throw new ExecutionError('location_blockout_changed');
   const [observation]=await this.db`select storage_path,media_type from media_artifacts where id=${checkpoint.observation_artifact_id} and revision_id=${checkpoint.observation_artifact_revision_id} and account_id=${job.account_id} and media_kind='staging_observation'`;if(!observation)throw new ExecutionError('staging_observation_missing');
   const frame=await downloadArtifactBytes(observation.storage_path);
   const ctx:ProviderContext={db:this.db,accountId:job.account_id,operationId:job.operation_id,model:s.model,maxCost:Number(s.max_cost_usd),fence};
   const input={...stagingInput(packet,s.guidance),proposed_ops:checkpoint.ops};
   const raw=await textCall(ctx,'staging_review',STAGING_REVIEW_INSTRUCTIONS,JSON.stringify(input),6000,StagingReviewEmitSchema,[{media_type:'image/png',base64:frame.toString('base64')}]);
   const review=StagingReviewEmitSchema.parse(JSON.parse(raw));
   const errors=validateStagingReview(review,packet.anchors,packet.subjects,checkpoint.ops);
   // An invalid adjustment does not undo the accepted first pass; it is recorded and the first staging stands.
   const adjust=review.verdict==='adjust'&&!errors.length&&review.adjustments;
   const ops=adjust?review.adjustments!:checkpoint.ops;
   const compiled=compileStagingOps(ops,packet.blockout.state,packet.anchors,packet.subjects,`${s.production_id}:${s.event_id}`);
   await this.db.begin(async tx=>{
    await fence(tx);
    let revision=checkpoint.scene_revision_id;
    const [current]=await tx`select id,revision_id from staging_scenes where production_id=${s.production_id} and account_id=${job.account_id}`;if(!current||current.revision_id!==checkpoint.scene_revision_id)throw new ExecutionError('scene_revision_conflict');
    let sceneId=current.id as string;
    if(adjust){const published=await publishStagingScene(tx,job,s,checkpoint.scene_revision_id,compiled);revision=published.revision;sceneId=published.scene_id;}
    const result={...stagingResult(s,ops,compiled,revision),observation:{status:'reviewed',artifact_id:checkpoint.observation_artifact_id,verdict:review.verdict,findings:review.findings,adjusted:!!adjust,adjustment_rejected:review.verdict==='adjust'&&!adjust?errors:[],first_scene_revision_id:checkpoint.scene_revision_id,final_artifact_id:adjust?null:checkpoint.observation_artifact_id}};
    // An adjusted staging goes back to the renderer once more so the user sees the frame that actually stands. No further review.
    if(adjust){await tx`update operations set result=${tx.json(json(result))},updated_at=now() where id=${job.operation_id}`;await advanceStagingJob(tx,job,'staging.observe',{phase:'observe_final',scene_revision_id:revision,scene_id:sceneId,result});}
    else await finishStaging(tx,job,s,op.request_id,sceneId,result,{phase:'published',observation:'reviewed'});
   });
   this.log({event:adjust?'job_advanced':'job_completed',operation_id:job.operation_id,job_id:job.id,kind:job.kind,verdict:review.verdict,adjusted:!!adjust});
  }catch(error){
   const code=runnerFailure(error);
   await this.fail(job,code);this.log({event:'job_stopped',operation_id:job.operation_id,job_id:job.id,error_code:code,detail:code==='worker_execution_failed'&&error instanceof Error?error.message.slice(0,300):undefined});
  }finally{clearInterval(heartbeat);}
 }
}
export type {SceneDraft};
