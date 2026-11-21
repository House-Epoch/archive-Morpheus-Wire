import {createHash,randomUUID} from 'node:crypto';
import type {FastifyInstance} from 'fastify';
import type postgres from 'postgres';
import {z} from 'zod';
import {DomainError,assertExecutionAuthority,type ApiContext} from './core.js';
import {ExecutionError} from './provider.js';
import {generateReference,imagePricing,referenceEstimate,type ImageGenerationSnapshot} from './reference-provider.js';
import {ensureArtifactBucket,inspectStillImage,mediaStorage,signedArtifactUrl,uploadArtifactBytes} from './media-storage.js';
import {parseStoredDossier} from './story-understanding.js';
import {bibleApprovalStatus} from './bible.js';

/**
 * The story cover on the shelf. Generated from the approved Bible (typed slots: visual direction, title, logline,
 * principal cast identities, key location) or uploaded by the owner. Every cover is a new immutable row; the latest is current.
 */
const json=(v:unknown)=>v as postgres.JSONValue;
const idOf=(params:unknown)=>z.object({id:z.string().uuid()}).parse(params).id;
export const COVER_SIZE='1024x1536' as const;
export const CoverGenerateSchema=z.object({quality:z.enum(['low','medium','high']).default('medium'),max_cost_usd:z.number().positive().max(5),expected_approval_id:z.string().uuid()}).strict();
export type CoverSnapshot=ImageGenerationSnapshot&{kind:'cover';cover_id:string;bible_approval_id:string;style_revision_id:string;actor_user_id:string;max_cost_usd:number;parent_artifact_id:null};

/** Assemble the cover prompt from Bible slots. Deterministic for a given approval + style, so the same request hashes the same. */
export async function coverPrompt(sql:postgres.Sql|postgres.TransactionSql,accountId:string,projectId:string){
 const [project]=await sql`select id,name,description from projects where id=${projectId} and account_id=${accountId}`;if(!project)throw new DomainError(404,'project_not_found');
 const [style]=await sql`select revision_id,resolved_style_prefix from project_intents where account_id=${accountId} and project_id=${projectId}`;if(!style)throw new DomainError(409,'project_style_required');
 // Gate G1, and current: a cover drawn from a Bible that has changed since approval would not be the approved story.
 const status=await bibleApprovalStatus(sql,accountId,projectId);
 if(status.status==='none'||!status.latest)throw new DomainError(409,'bible_approval_required');
 if(status.status==='stale')throw new DomainError(409,'bible_approval_stale');
 const approval=status.latest;
 const entities=await sql`select e.id,e.entity_kind,e.display_name,e.summary,e.appearance,e.dossier,(select count(*)::int from event_participants p where p.entity_id=e.id and p.account_id=e.account_id) as appearances from entities e where e.account_id=${accountId} and e.project_id=${projectId} and e.identity_status='established' order by appearances desc,e.display_name`;
 const cast=entities.filter(e=>e.entity_kind==='cast').slice(0,3).map(e=>{const d=parseStoredDossier(e.dossier,e.entity_kind);const identity=d.kind==='cast'?[d.core_identity.species,d.core_identity.gender,d.core_identity.physical_baseline].filter(Boolean).join('; '):'';return `${e.display_name}: ${identity||e.appearance||e.summary}`;});
 const location=entities.find(e=>e.entity_kind==='location');
 const place=location?`${location.display_name}: ${(()=>{const d=parseStoredDossier(location.dossier,'location');return d.kind==='location'?[d.identity.setting,d.appearance.description,d.appearance.lighting,d.appearance.atmosphere].filter(Boolean).join('; ')||location.summary:location.summary;})()}`:'';
 const prompt=[style.resolved_style_prefix,
  'Create one story cover image in a vertical 2:3 poster composition: a single evocative scene that carries the story\'s mood. No lettering, titles, captions, logos, borders or watermarks of any kind; the title is typeset separately.',
  `Story title (for mood only, do not render it): ${project.name}.${project.description?` Logline: ${project.description}`:''}`,
  cast.length?`Principal cast, as established in the Bible (depict at most the first one or two, faithfully): ${cast.join(' | ')}`:'No established cast; compose the cover around the place and mood.',
  place?`Key location: ${place}`:'',
 ].filter(Boolean).join('\n\n');
 return {prompt,style_revision_id:String(style.revision_id),approval_id:String(approval.id),project_name:String(project.name)};
}
export async function currentCover(sql:postgres.Sql|postgres.TransactionSql,accountId:string,projectId:string){
 const [cover]=await sql`select c.*,m.storage_path,m.width,m.height from project_covers c join media_artifacts m on m.id=c.artifact_id and m.account_id=c.account_id where c.account_id=${accountId} and c.project_id=${projectId} order by c.created_at desc limit 1`;
 if(!cover)return null;const {storage_path,...visible}=cover;return {...visible,url:await signedArtifactUrl(storage_path).catch(()=>null)};
}

export function registerCoverRoutes(app:FastifyInstance,{db,actor,account,mutate}:ApiContext){
 app.get('/projects/:id/cover',async req=>{
  const id=idOf(req.params),a=await account(actor(req));
  const [project]=await db`select id from projects where id=${id} and account_id=${a.id}`;if(!project)throw new DomainError(404,'project_not_found');
  const cover=await currentCover(db,a.id,id);
  const operations=await db`select o.id,o.status,o.error_code,o.created_at,(select sum(c.estimated_cost_usd)::text from mw2_private.provider_calls c where c.operation_id=o.id) as estimated_cost_usd from operations o where o.account_id=${a.id} and o.project_id=${id} and o.operation_type='cover.generate' order by o.created_at desc limit 5`;
  let plan:null|{prompt:string;estimate:ReturnType<typeof referenceEstimate>;approval_id:string;blocker:null}|{blocker:string}=null;
  try{const p=await coverPrompt(db,a.id,id);plan={prompt:p.prompt,estimate:referenceEstimate(p.prompt,'medium',false,COVER_SIZE),approval_id:p.approval_id,blocker:null};}
  catch(error){plan={blocker:error instanceof DomainError?error.code:'cover_plan_unavailable'};}
  return {cover,operations,plan,capability:{configured:!!process.env.OPENAI_API_KEY,model:imagePricing.model,size:COVER_SIZE}};
 });
 app.post('/projects/:id/cover/generate',async req=>{
  const id=idOf(req.params),input=CoverGenerateSchema.parse(req.body);
  if(!process.env.OPENAI_API_KEY)throw new DomainError(409,'openai_not_configured');mediaStorage();
  return mutate(actor(req),req.id,'cover.request',req.headers['idempotency-key'],{id,...input},async(tx,a)=>{
   const [project]=await tx`select id from projects where id=${id} and account_id=${a} and status='active' for update`;if(!project)throw new DomainError(404,'project_not_found');
   const built=await coverPrompt(tx,a,id);
   // Gate G1: the cover is derived from an approved Bible; the caller names the approval it looked at.
   if(built.approval_id!==input.expected_approval_id)throw new DomainError(409,'bible_approval_changed');
   const [active]=await tx`select id from operations where account_id=${a} and project_id=${id} and operation_type='cover.generate' and status in ('queued','running','recovering') limit 1`;if(active)throw new DomainError(409,'cover_generation_already_running');
   const estimate=referenceEstimate(built.prompt,input.quality,false,COVER_SIZE);
   if(estimate.reserve_recommended_usd>input.max_cost_usd)throw new DomainError(422,'cover_budget_below_estimate');
   const [budget]=await tx`update mw2_private.provider_budgets set held_usd=held_usd+${input.max_cost_usd},updated_at=now() where account_id=${a} and authorized_usd-spent_usd-held_usd>=${input.max_cost_usd} returning account_id`;
   if(!budget)throw new DomainError(409,'provider_spend_authorization_required');
   const operationId=randomUUID(),coverId=randomUUID(),artifactId=randomUUID(),artifactRevision=randomUUID();
   const request_hash=createHash('sha256').update(JSON.stringify({prompt:built.prompt,quality:input.quality,size:COVER_SIZE,approval:built.approval_id,style:built.style_revision_id})).digest('hex');
   const snapshot:CoverSnapshot={project_id:id,model:'gpt-image-2',size:COVER_SIZE,quality:input.quality,prompt:built.prompt,request_hash,kind:'cover',parent_artifact_id:null,artifact_id:artifactId,artifact_revision_id:artifactRevision,cover_id:coverId,bible_approval_id:built.approval_id,style_revision_id:built.style_revision_id,actor_user_id:actor(req),max_cost_usd:input.max_cost_usd};
   const [operation]=await tx`insert into operations(id,account_id,project_id,operation_type,idempotency_key,request_hash,status,request_id,input_snapshot) values(${operationId},${a},${id},'cover.generate',${coverId},${request_hash},'queued',${req.id},${tx.json(json(snapshot))}) returning id,status`;
   await tx`insert into mw2_private.provider_reservations(operation_id,account_id,held_usd) values(${operationId},${a},${input.max_cost_usd})`;
   await tx`insert into mw2_private.jobs(account_id,operation_id,kind) values(${a},${operationId},'cover.generate')`;
   return {targetId:coverId,result:{operation,estimate,prompt:built.prompt}};
  });
 });
 app.post('/projects/:id/cover/upload',{bodyLimit:20_000_000},async req=>{
  const id=idOf(req.params),a=await account(actor(req));
  const bytes=req.body;if(!Buffer.isBuffer(bytes)||bytes.length===0)throw new DomainError(400,'cover_bytes_required');
  const mediaType=z.enum(['image/png','image/jpeg','image/webp']).parse(req.headers['x-media-type']);
  const info=await inspectStillImage(bytes);if(info.media_type!==mediaType)throw new DomainError(422,'cover_mime_mismatch');
  if(info.width<512||info.height<512)throw new DomainError(422,'cover_too_small');
  return mutate(actor(req),req.id,'cover.upload',req.headers['idempotency-key'],{id,content_hash:info.content_hash},async(tx,accountId)=>{
   if(accountId!==a.id)throw new DomainError(403,'account_unavailable');
   const [project]=await tx`select id from projects where id=${id} and account_id=${accountId} and status='active' for update`;if(!project)throw new DomainError(404,'project_not_found');
   const artifactId=randomUUID(),artifactRevision=randomUUID(),coverId=randomUUID();
   await ensureArtifactBucket();const stored=await uploadArtifactBytes(accountId,artifactId,artifactRevision,'cover',bytes,mediaType,info.extension);
   await tx`insert into media_artifacts(id,revision_id,account_id,project_id,media_kind,media_type,storage_path,content_hash,byte_length,width,height,metadata,provenance) values(${artifactId},${artifactRevision},${accountId},${id},'cover',${mediaType},${stored.storage_path},${stored.content_hash},${bytes.length},${info.width},${info.height},${tx.json({role:'cover'})},${tx.json({origin:'user_upload',actor_user_id:actor(req)})})`;
   const [cover]=await tx`insert into project_covers(id,account_id,project_id,artifact_id,artifact_revision_id,source,actor_user_id) values(${coverId},${accountId},${id},${artifactId},${artifactRevision},'uploaded',${actor(req)}) returning *`;
   await tx`update projects set updated_at=now() where id=${id} and account_id=${accountId}`;
   return {targetId:coverId,result:{cover}};
  });
 });
}

type Job={id:string;account_id:string;operation_id:string;lease_token:string};
/** Generates the cover image and publishes it as the current cover. Same fences and settlement as reference plates. */
export class CoverImageRunner{
 constructor(private db:postgres.Sql,private log:(event:object)=>void=console.log){}
 async run(job:Job){
  const heartbeat=setInterval(()=>{void this.db`update mw2_private.jobs set lease_until=clock_timestamp()+interval '60 seconds' where id=${job.id} and lease_token=${job.lease_token} and status='running' and lease_until>clock_timestamp()`.catch(()=>{});},15_000);
  try{
   const [operation]=await this.db`select * from operations where id=${job.operation_id} and account_id=${job.account_id}`;if(!operation)throw new ExecutionError('operation_missing');
   const s=operation.input_snapshot as CoverSnapshot;
   const fence=async(tx:postgres.TransactionSql)=>{
    const [account]=await tx`select id from accounts where id=${job.account_id} and status='active' for update`;if(!account)throw new ExecutionError('account_unavailable');
    await assertExecutionAuthority(tx,job.account_id,'cover.generate');
    const [project]=await tx`select id from projects where id=${s.project_id} and account_id=${job.account_id} and status='active' for update`;if(!project)throw new ExecutionError('project_unavailable');
    const [approval]=await tx`select id from bible_approvals where id=${s.bible_approval_id} and account_id=${job.account_id} and project_id=${s.project_id}`;if(!approval)throw new ExecutionError('bible_approval_missing');
    const [lease]=await tx`select j.id from mw2_private.jobs j join operations o on o.id=j.operation_id where j.id=${job.id} and j.lease_token=${job.lease_token} and j.status='running' and j.cancelled_at is null and j.lease_until>clock_timestamp() and o.status not in ('cancelled','failed','succeeded','superseded','paused') for update of j,o`;if(!lease)throw new ExecutionError('lease_or_intent_lost');
   };
   await this.db.begin(async tx=>{await fence(tx);await tx`update operations set status='running',updated_at=now() where id=${job.operation_id}`;});
   await ensureArtifactBucket();
   const output=await generateReference({db:this.db,accountId:job.account_id,operationId:job.operation_id,snapshot:s,fence,stage:'cover_image',role:'cover'});
   await this.db.begin(async tx=>{
    await fence(tx);const artifact=output.artifact;
    await tx`insert into media_artifacts(id,revision_id,account_id,project_id,media_kind,media_type,storage_path,content_hash,byte_length,width,height,metadata,provenance,operation_id) values(${s.artifact_id},${s.artifact_revision_id},${job.account_id},${s.project_id},'cover',${artifact.media_type},${artifact.storage_path},${artifact.content_hash},${artifact.byte_length},${artifact.width},${artifact.height},${tx.json({role:'cover',validation:output.validation} as postgres.JSONValue)},${tx.json({origin:'generated',provider:'openai',model:s.model,bible_approval_id:s.bible_approval_id,style_revision_id:s.style_revision_id})},${job.operation_id}) on conflict(id) do nothing`;
    await tx`insert into project_covers(id,account_id,project_id,artifact_id,artifact_revision_id,source,bible_approval_id,style_revision_id,prompt,operation_id,actor_user_id) values(${s.cover_id},${job.account_id},${s.project_id},${s.artifact_id},${s.artifact_revision_id},'generated',${s.bible_approval_id},${s.style_revision_id},${s.prompt},${job.operation_id},${s.actor_user_id}) on conflict(id) do nothing`;
    await tx`update projects set updated_at=now() where id=${s.project_id} and account_id=${job.account_id}`;
    const result={cover_id:s.cover_id,artifact_id:s.artifact_id,content_hash:artifact.content_hash};
    await tx`update operations set status='succeeded',result=${tx.json(result)},error_code=null,updated_at=now() where id=${job.operation_id}`;
    await tx`update mw2_private.jobs set status='succeeded',lease_until=null,checkpoint=${tx.json(result)} where id=${job.id}`;
    await tx`select mw2_private.reconcile_operation_allowance(${job.operation_id})`;
    await tx`insert into mw2_private.audit_events(account_id,actor_user_id,request_id,operation_id,action,target_id) values(${job.account_id},${s.actor_user_id},${operation.request_id},${job.operation_id},'cover.publish',${s.cover_id})`;
   });
   this.log({event:'cover_job_completed',job_id:job.id,operation_id:job.operation_id,cover_id:s.cover_id});
  }catch(error){
   const code=error instanceof ExecutionError||error instanceof DomainError?error.code:'cover_generation_failed';
   await this.db.begin(async tx=>{
    await tx`select id from accounts where id=${job.account_id} for update`;
    const [lease]=await tx`select id,cancelled_at from mw2_private.jobs where id=${job.id} and lease_token=${job.lease_token} and status='running' and lease_until>clock_timestamp() for update`;if(!lease)return;
    const [operation]=await tx`select status from operations where id=${job.operation_id} for update`;
    const status=lease.cancelled_at||operation?.status==='cancelled'?'cancelled':'blocked';
    await tx`update operations set status=${status},error_code=${code},updated_at=now() where id=${job.operation_id}`;
    await tx`update mw2_private.jobs set status=${status},last_error_code=${code},lease_until=null where id=${job.id}`;
    await tx`select mw2_private.reconcile_operation_allowance(${job.operation_id})`;
   });
   this.log({event:'cover_job_stopped',job_id:job.id,operation_id:job.operation_id,error_code:code,detail:code==='cover_generation_failed'&&error instanceof Error?error.message.slice(0,300):undefined});
  }finally{clearInterval(heartbeat);}
 }
}
