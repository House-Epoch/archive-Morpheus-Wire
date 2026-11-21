import { randomUUID,createHash } from 'node:crypto';
import type { FastifyInstance } from 'fastify';
import type postgres from 'postgres';
import { z } from 'zod';
import { MotionPlanSchema,StoryboardSchema,resolveStoryboard,SceneDraftSchema,type MotionPlan,type RuntimeRigProfile } from '@morpheus-wire/spatial';
import { renderAnimatic,chromiumPath,type RenderEntry } from '../../render-worker/src/renderer.js';
import { DomainError,assertExecutionAuthority,type ApiContext } from './core.js';
import { assertCreativeJobFence } from './creative-job-fence.js';
import { authorizedRigProfiles } from './spatial-rigs.js';
import { ensureArtifactBucket,uploadArtifactBytes,signedArtifactUrl,downloadArtifactBytes } from './media-storage.js';
const json=(v:unknown)=>v as postgres.JSONValue;
const routeId=(v:unknown)=>z.object({id:z.string().uuid()}).parse(v).id;
const inputSchema=z.object({expected_revision_id:z.string().uuid().nullable(),plan:MotionPlanSchema}).strict();
const startSchema=z.object({motion_revision_id:z.string().uuid(),expected_storyboard_revision_id:z.string().uuid(),approve_motion:z.literal(true)}).strict();
function renderAvailable(){try{chromiumPath();return true;}catch{return false;}}
type Snapshot={project_id:string;production_id:string;motion_revision_id:string;storyboard_revision_id:string;entries:RenderEntry[];artifact_id:string;artifact_revision_id:string;approved_by:string;request_id:string;profile:'720p-24fps-msr-motion-v1'};
/** Validated model bytes for every model node in the given scenes, pinned by artifact revision and content hash. */
export async function loadSceneModelAssets(db:postgres.Sql,accountId:string,projectId:string,scenes:{nodes:{geometry:{kind:string;artifact_id?:string;artifact_revision_id?:string}}[]}[]){
 const assets:{revision_id:string;base64:string}[]=[];let assetBytes=0;
 for(const scene of scenes)for(const node of scene.nodes){
  if(node.geometry.kind!=='model')continue;const geometry=node.geometry as {artifact_id:string;artifact_revision_id:string};if(assets.some(a=>a.revision_id===geometry.artifact_revision_id))continue;
  const [artifact]=await db`select storage_path,content_hash from media_artifacts where id=${geometry.artifact_id} and revision_id=${geometry.artifact_revision_id} and account_id=${accountId} and project_id=${projectId}`;
  if(!artifact)throw new DomainError(409,'model_artifact_unavailable');const bytes=await downloadArtifactBytes(artifact.storage_path);assetBytes+=bytes.length;
  if(assetBytes>80_000_000)throw new DomainError(422,'render_model_memory_limit');if(createHash('sha256').update(bytes).digest('hex')!==artifact.content_hash)throw new DomainError(422,'render_model_hash_mismatch');assets.push({revision_id:geometry.artifact_revision_id,base64:bytes.toString('base64')});
 }
 return assets;
}
export function registerAnimaticRoutes(app:FastifyInstance,context:ApiContext){
 const {db,actor,account,mutate}=context;
 app.get('/productions/:id/motion',async req=>{
  const productionId=routeId(req.params),a=await account(actor(req));
  const [p]=await db`select id from productions where id=${productionId} and account_id=${a.id}`;if(!p)throw new DomainError(404,'production_not_found');
  const [plan]=await db`select * from motion_plans where account_id=${a.id} and production_id=${productionId} order by created_at desc limit 1`;
  const operations=await db`select o.id,o.status,o.error_code,j.checkpoint from operations o left join mw2_private.jobs j on j.operation_id=o.id where o.account_id=${a.id} and o.operation_type='animatic.render' and o.input_snapshot->>'production_id'=${productionId} order by o.created_at desc limit 10`;
  const rows=await db`select id,revision_id,storage_path,metadata from media_artifacts where account_id=${a.id} and production_id=${productionId} and media_kind='animatic' order by created_at desc limit 10`;
  const artifacts=await Promise.all(rows.map(async row=>{const {storage_path,...visible}=row;return {...visible,url:await signedArtifactUrl(storage_path)};}));
  return {plan:plan??null,operations,artifacts,renderer_configured:renderAvailable(),capabilities:{camera_motion:true,rigid_instance_motion:true,skeletal_actions:false,max_duration_seconds:60,frame_rate:24}};
 });
 app.put('/productions/:id/motion',async req=>{
  const productionId=routeId(req.params),input=inputSchema.parse(req.body);
  return mutate(actor(req),req.id,'motion.save',req.headers['idempotency-key'],{productionId,...input},async(tx,a)=>{
   const [p]=await tx`select p.id,p.project_id from productions p join projects s on s.id=p.project_id and s.account_id=p.account_id where p.id=${productionId} and p.account_id=${a} and s.status='active'`;if(!p)throw new DomainError(404,'production_not_found');
   const [board]=await tx`select state,revision_id from storyboards where account_id=${a} and production_id=${productionId} and revision_id=${input.plan.storyboard_revision_id}`;if(!board)throw new DomainError(409,'storyboard_revision_conflict');
   const [prior]=await tx`select id,revision_id from motion_plans where account_id=${a} and production_id=${productionId} order by created_at desc limit 1`;
   if((prior?.revision_id??null)!==input.expected_revision_id)throw new DomainError(409,'motion_revision_conflict');
   const timeline=resolveStoryboard(StoryboardSchema.parse(board.state));const revisions=timeline.entries.map(entry=>entry.moment_revision_id);
   const moments=revisions.length?await tx`select revision_id,scene_state from moments where account_id=${a} and production_id=${productionId} and revision_id in ${tx(revisions)}`:[];
   for(const track of input.plan.tracks){
    const entry=timeline.entries.find(e=>e.id===track.entry_id),moment=entry&&moments.find(m=>m.revision_id===entry.moment_revision_id);if(!entry||!moment)throw new DomainError(409,'motion_entry_unavailable');
    if(track.keys.at(-1)!.tick!==entry.duration_ticks)throw new DomainError(422,'motion_keys_must_cover_entry_duration');
    const state=SceneDraftSchema.parse(moment.scene_state);const source=track.target==='camera'?state.camera:state.nodes.find(n=>n.id===track.instance_id)?.transform;
    if(!source)throw new DomainError(422,'motion_target_unavailable');
    const first=track.keys[0]!;
    if(first.position.some((v,i)=>Math.abs(v-source.position[i]!)>0.001)||first.quaternion.some((v,i)=>Math.abs(v-source.quaternion[i]!)>0.000001))throw new DomainError(422,'motion_must_begin_at_saved_moment');
   }
   const [plan]=await tx`insert into motion_plans(id,revision_id,account_id,project_id,production_id,storyboard_revision_id,state,actor_user_id) values(${prior?.id??randomUUID()},${randomUUID()},${a},${p.project_id},${productionId},${board.revision_id},${tx.json(json(input.plan))},${actor(req)}) returning *`;
   return {targetId:plan!.id,result:{plan}};
  });
 });
 app.post('/productions/:id/animatics',async req=>{
  const productionId=routeId(req.params),input=startSchema.parse(req.body),key=z.string().min(8).max(200).parse(req.headers['idempotency-key']);
  if(!renderAvailable())throw new DomainError(409,'render_worker_chromium_not_configured');
  return db.begin(async tx=>{
   const [a]=await tx`select id from accounts where user_id=${actor(req)} and status='active' for update`;if(!a)throw new DomainError(403,'account_unavailable');
   await assertExecutionAuthority(tx,a.id,'animatic.render');
   const hash=createHash('sha256').update(JSON.stringify({productionId,...input})).digest('hex');const [prior]=await tx`select id,status,request_hash from operations where account_id=${a.id} and operation_type='animatic.render' and idempotency_key=${key}`;
   if(prior){if(prior.request_hash!==hash)throw new DomainError(409,'idempotency_conflict');return {operation:{id:prior.id,status:prior.status}};}
   const [p]=await tx`select p.id,p.project_id from productions p join projects s on s.id=p.project_id and s.account_id=p.account_id where p.id=${productionId} and p.account_id=${a.id} and s.status='active'`;if(!p)throw new DomainError(404,'production_not_found');
   const [planRow]=await tx`select state from motion_plans where revision_id=${input.motion_revision_id} and account_id=${a.id} and production_id=${productionId}`;if(!planRow)throw new DomainError(409,'motion_revision_unavailable');
   const plan=MotionPlanSchema.parse(planRow.state);if(plan.storyboard_revision_id!==input.expected_storyboard_revision_id)throw new DomainError(409,'motion_storyboard_changed');
   const [board]=await tx`select state from storyboards where account_id=${a.id} and production_id=${productionId} and revision_id=${input.expected_storyboard_revision_id}`;if(!board)throw new DomainError(409,'storyboard_revision_conflict');
   const [g3]=await tx`select id from public.storyboard_approvals where account_id=${a.id} and production_id=${productionId} and storyboard_revision_id=${input.expected_storyboard_revision_id} limit 1`;
   if(!g3)throw new DomainError(409,'storyboard_g3_pin_required');
   const timing=resolveStoryboard(StoryboardSchema.parse(board.state));if(timing.conflicts.length)throw new DomainError(409,'dialogue_timing_conflicts');
   if(timing.entries.length===0||timing.duration_ticks>60*24000||timing.entries.some(e=>e.duration_ticks%1000!==0))throw new DomainError(422,'animatic_requires_24fps_timing_max_60_seconds');
   if(plan.tracks.length===0)throw new DomainError(422,'animatic_requires_explicit_motion_tracks');
   const moments=await tx`select revision_id,scene_state from moments where account_id=${a.id} and production_id=${productionId} and revision_id in ${tx(timing.entries.map(e=>e.moment_revision_id))}`;
   const entries=timing.entries.map(entry=>{const moment=moments.find(m=>m.revision_id===entry.moment_revision_id);if(!moment)throw new DomainError(409,'moment_revision_unavailable');return {entry_id:entry.id,duration_ticks:entry.duration_ticks,scene:SceneDraftSchema.parse(moment.scene_state),tracks:plan.tracks.filter(track=>track.entry_id===entry.id)};});
   const snapshot:Snapshot={project_id:p.project_id,production_id:productionId,motion_revision_id:input.motion_revision_id,storyboard_revision_id:input.expected_storyboard_revision_id,entries,artifact_id:randomUUID(),artifact_revision_id:randomUUID(),approved_by:actor(req),request_id:req.id,profile:'720p-24fps-msr-motion-v1'},opId=randomUUID();
   await tx`insert into operations(id,account_id,project_id,operation_type,idempotency_key,request_hash,status,request_id,input_snapshot) values(${opId},${a.id},${p.project_id},'animatic.render',${key},${hash},'queued',${req.id},${tx.json(json(snapshot))})`;
   await tx`insert into mw2_private.jobs(account_id,operation_id,kind) values(${a.id},${opId},'animatic.render')`;
   await tx`insert into mw2_private.audit_events(account_id,actor_user_id,request_id,operation_id,action,target_id) values(${a.id},${actor(req)},${req.id},${opId},'animatic.approve_and_render',${input.motion_revision_id})`;
   return {operation:{id:opId,status:'queued'}};
  });
 });
}
export class AnimaticWorker{
 private timer:ReturnType<typeof setTimeout>|undefined;private running=false;private stopped=false;
 constructor(private db:postgres.Sql,private log:(event:object)=>void){}
 start(){this.schedule(0);}private schedule(ms:number){if(!this.stopped)this.timer=setTimeout(()=>void this.tick(),ms);}
 async stop(){this.stopped=true;clearTimeout(this.timer);while(this.running)await new Promise(r=>setTimeout(r,100));}
 private async tick(){if(this.stopped)return;this.running=true;try{const [job]=await this.db`select * from mw2_private.claim_job(ARRAY['animatic.render']::text[])`;if(job)await this.run(job);}catch{this.log({event:'animatic_worker_tick_failed'});}finally{this.running=false;this.schedule(2000);}}
 async run(job:Record<string,any>){
  this.log({event:'animatic_started',operation_id:job.operation_id,job_id:job.id});
  const heartbeat=setInterval(()=>void this.db`update mw2_private.jobs set lease_until=clock_timestamp()+interval '60 seconds' where id=${job.id} and lease_token=${job.lease_token} and status='running' and lease_until>clock_timestamp()`.catch(()=>{}),15_000);
  try{
   const [op]=await this.db`select input_snapshot from operations where id=${job.operation_id} and account_id=${job.account_id}`;if(!op)throw new DomainError(409,'animatic_operation_missing');const snapshot=op.input_snapshot as Snapshot;
   await this.db.begin(async tx=>{await assertCreativeJobFence(tx,job as any,'animatic.render');await tx`update operations set status='running',updated_at=now() where id=${job.operation_id}`;});
   const rigProfiles=new Map<string,RuntimeRigProfile>();for(const entry of snapshot.entries)for(const [id,profile] of await authorizedRigProfiles(this.db,job.account_id,snapshot.project_id,entry.scene))rigProfiles.set(id,profile);
   const assets=await loadSceneModelAssets(this.db,job.account_id,snapshot.project_id,snapshot.entries.map(entry=>entry.scene));
   const rendered=await renderAnimatic(snapshot.entries,async(completed,total)=>{const rows=await this.db`update mw2_private.jobs set checkpoint=${this.db.json({completed,total,phase:'rendering_frames'})} where id=${job.id} and lease_token=${job.lease_token} and status='running' and lease_until>clock_timestamp() and cancelled_at is null returning id`;if(!rows.length)throw new DomainError(409,'animatic_lease_lost');},assets,[...rigProfiles.values()]);
   await ensureArtifactBucket();const stored=await uploadArtifactBytes(job.account_id,snapshot.artifact_id,snapshot.artifact_revision_id,'animatic',rendered.bytes,'video/mp4','mp4');
   const {bytes,...measurements}=rendered;
   await this.db.begin(async tx=>{
    await assertCreativeJobFence(tx,job as any,'animatic.render');
    await tx`insert into media_artifacts(id,revision_id,account_id,project_id,production_id,media_kind,media_type,storage_path,content_hash,byte_length,width,height,metadata,provenance,operation_id) values(${snapshot.artifact_id},${snapshot.artifact_revision_id},${job.account_id},${snapshot.project_id},${snapshot.production_id},'animatic','video/mp4',${stored.storage_path},${stored.content_hash},${stored.byte_length},${rendered.width},${rendered.height},${tx.json(json(measurements))},${tx.json({motion_revision_id:snapshot.motion_revision_id,storyboard_revision_id:snapshot.storyboard_revision_id,approved_by:snapshot.approved_by,request_id:snapshot.request_id})},${job.operation_id}) on conflict(id) do nothing`;
    await tx`update operations set status='succeeded',result=${tx.json({artifact_id:snapshot.artifact_id,frame_count:rendered.frame_count,duration_ticks:rendered.duration_ticks,content_hash:stored.content_hash})},error_code=null,updated_at=now() where id=${job.operation_id} and status in ('queued','running','collecting','validating','publishing','recovering')`;
    await tx`update mw2_private.jobs set status='succeeded',lease_until=null,checkpoint=${tx.json({completed:rendered.frame_count,total:rendered.frame_count,phase:'published'})} where id=${job.id}`;
   });this.log({event:'animatic_published',operation_id:job.operation_id,artifact_id:snapshot.artifact_id,content_hash:stored.content_hash,frame_count:rendered.frame_count});
  }catch(error){const code=error instanceof DomainError?error.code:error instanceof Error&&/^[a-z0-9_]+$/.test(error.message)?error.message:'animatic_render_failed';await this.db.begin(async tx=>{const [lease]=await tx`select id from mw2_private.jobs where id=${job.id} and lease_token=${job.lease_token} and status='running' and lease_until>clock_timestamp() for update`;if(!lease)return;await tx`update mw2_private.jobs set status='failed',last_error_code=${code},lease_until=null where id=${job.id}`;await tx`update operations set status='failed',error_code=${code},updated_at=now() where id=${job.operation_id} and status in ('queued','running','collecting','validating','publishing','recovering')`;});this.log({event:'animatic_failed',operation_id:job.operation_id,error_code:code});}finally{clearInterval(heartbeat);}
 }
}
