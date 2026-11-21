import {randomUUID,createHash} from 'node:crypto';
import type {FastifyInstance} from 'fastify';
import type postgres from 'postgres';
import {z} from 'zod';
import {SaveCompositionSchema,CompositionStateSchema,compositionDuration,type CompositionState} from '@morpheus-wire/contracts';
import {DomainError,assertExecutionAuthority,type ApiContext} from './core.js';
import {ensureArtifactBucket,uploadArtifactBytes,signedArtifactUrl,inspectStillImage} from './media-storage.js';
import {probeMediaBytes} from './media-process.js';
const uuid=z.string().uuid(),idOf=(params:unknown)=>z.object({id:uuid}).parse(params).id;
const json=(value:unknown)=>value as postgres.JSONValue;
export function registerCompositionRoutes(app:FastifyInstance,{db,actor,account,mutate}:ApiContext){
 app.addContentTypeParser('application/octet-stream',{parseAs:'buffer',bodyLimit:50_000_000},(_req,body,done)=>done(null,body));
 async function production(sql:postgres.Sql|postgres.TransactionSql,id:string,a:string,write=false){const [p]=await sql`select p.* from productions p join projects s on p.project_id=s.id and p.account_id=s.account_id where p.id=${id} and p.account_id=${a} and s.status in ${sql(write?['active']:['active','archived'])}`;if(!p)throw new DomainError(404,'production_not_found');return p;}
 app.get('/productions/:id/composition',async req=>{
  const a=await account(actor(req)),id=idOf(req.params),p=await production(db,id,a.id);
  const [composition]=await db`select * from compositions where account_id=${a.id} and production_id=${id}`;
  const media=await db`select m.* from media_artifacts m where m.account_id=${a.id} and m.media_kind<>'source_original' and (m.production_id=${id} or m.project_id=${p.project_id}) and (m.media_type like 'image/%' or m.media_type like 'audio/%' or m.media_type like 'video/%') and (not exists(select 1 from reference_images r where r.artifact_id=m.id) or exists(select 1 from reference_images r join reference_selections s on s.reference_id=r.id and s.account_id=m.account_id where r.artifact_id=m.id)) order by m.created_at desc limit 200`;
  const files=await Promise.all(media.map(async m=>{const {storage_path,storage_bucket,...safe}=m;return {...safe,url:await signedArtifactUrl(storage_path)};}));
  const unlabeled=await db`select u.id,u.status,u.question,u.artifact_id,u.artifact_revision_id from public.unlabeled_stills u where u.account_id=${a.id} and u.project_id=${p.project_id} and u.status='awaiting_identity' order by u.created_at desc limit 50`;
  const identities=await db`select id,display_name,entity_kind from public.entities where account_id=${a.id} and project_id=${p.project_id} and identity_status='established' order by display_name`;
  return {composition:composition??null,media:files,unlabeled_stills:unlabeled,identities};
 });
 app.post('/productions/:id/media',{bodyLimit:50_000_000},async req=>{
  const id=idOf(req.params),bytes=req.body;if(!Buffer.isBuffer(bytes)||!bytes.length)throw new DomainError(400,'media_bytes_required');
  const declared=z.enum(['image/png','image/jpeg','image/webp','video/mp4','video/webm','audio/mpeg','audio/wav','audio/x-wav','audio/mp4','audio/webm','audio/flac']).parse(req.headers['x-media-type']);
  let name='';try{name=decodeURIComponent(z.string().min(1).max(1500).parse(req.headers['x-file-name']));}catch{throw new DomainError(400,'media_name_required');}
  name=z.string().trim().min(1).max(200).parse(name);
  const a=await account(actor(req));await production(db,id,a.id,true);
  const measured=declared.startsWith('image/')?{...await inspectStillImage(bytes),kind:'image',duration_ticks:null,has_audio:false}:await probeMediaBytes(bytes);
  const hash=createHash('sha256').update(bytes).digest('hex');
  return mutate(actor(req),req.id,'media.import',req.headers['idempotency-key'],{production_id:id,name,content_hash:hash},async(tx,accountId)=>{
   const p=await production(tx,id,accountId,true),artifactId=randomUUID(),revision=randomUUID();
   await ensureArtifactBucket();const stored=await uploadArtifactBytes(accountId,artifactId,revision,'user_import',bytes,measured.media_type,measured.extension);
   const [artifact]=await tx`insert into media_artifacts(id,revision_id,account_id,project_id,production_id,media_kind,media_type,storage_path,content_hash,byte_length,width,height,metadata,provenance) values(${artifactId},${revision},${accountId},${p.project_id},${id},'user_import',${stored.media_type},${stored.storage_path},${stored.content_hash},${stored.byte_length},${measured.width??null},${measured.height??null},${tx.json(json({...measured,name}))},${tx.json({origin:'user_upload',actor_user_id:actor(req),original_name:name})}) returning id,revision_id,media_kind,media_type,metadata`;
   if(String(stored.media_type).startsWith('image/'))await tx`insert into public.unlabeled_stills(account_id,project_id,artifact_id,artifact_revision_id,question) values(${accountId},${p.project_id},${artifactId},${revision},'Who is this?')`;
   return {targetId:artifactId,result:{artifact,needs_identity:String(stored.media_type).startsWith('image/')}};
  });
 });
 app.put('/productions/:id/composition',async req=>{
  const id=idOf(req.params),input=SaveCompositionSchema.parse(req.body);
  return mutate(actor(req),req.id,'composition.save',req.headers['idempotency-key'],{production_id:id,...input},async(tx,a)=>{
   const p=await production(tx,id,a,true);
   const [prior]=await tx`select id,revision_id from compositions where production_id=${id} and account_id=${a} for update`;
   if((prior?.revision_id??null)!==input.expected_revision_id)throw new DomainError(409,'revision_conflict');
   if(input.composition.items.length){
    const ids=[...new Set(input.composition.items.map(i=>i.artifact_id))];const media=await tx`select * from media_artifacts where account_id=${a} and id in ${tx(ids)}`;
    for(const item of input.composition.items){
     const source=media.find(m=>m.id===item.artifact_id&&m.revision_id===item.artifact_revision_id);
     if(!source)throw new DomainError(409,'composition_source_unavailable');
     if(source.project_id!==p.project_id)throw new DomainError(409,'composition_source_requires_project_import');
     const nativeKind=String(source.media_type).split('/')[0];
     if(item.kind!==nativeKind&&!(item.kind==='audio'&&nativeKind==='video'&&source.metadata.has_audio))throw new DomainError(422,'composition_media_type_mismatch');
     if(item.kind!=='image'&&(!Number.isSafeInteger(source.metadata.duration_ticks)||item.source_in_tick+item.duration_ticks>source.metadata.duration_ticks))throw new DomainError(422,'composition_trim_outside_source');
     const [reference]=await tx`select r.id,s.id as selection_id from reference_images r left join reference_selections s on s.reference_id=r.id and s.account_id=r.account_id where r.artifact_id=${source.id} and r.account_id=${a}`;
     if(reference&&!reference.selection_id)throw new DomainError(409,'reference_review_required');
    }
   }
   const revision=randomUUID(),state=tx.json(json(input.composition));
   const [composition]=prior?await tx`update compositions set revision_id=${revision},state=${state},updated_at=now() where id=${prior.id} returning *`:await tx`insert into compositions(account_id,project_id,production_id,revision_id,state) values(${a},${p.project_id},${id},${revision},${state}) returning *`;
   await tx`insert into composition_revisions(revision_id,account_id,production_id,composition_id,state) values(${revision},${a},${id},${composition!.id},${state})`;
   return {targetId:composition!.id,result:{composition}};
  });
 });
 app.post('/productions/:id/composition-exports',async req=>{
  const id=idOf(req.params),input=z.object({expected_revision_id:uuid}).strict().parse(req.body),key=z.string().min(8).max(200).parse(req.headers['idempotency-key']);
  return db.begin(async tx=>{
   const [a]=await tx`select id from accounts where user_id=${actor(req)} and status='active' for update`;if(!a)throw new DomainError(403,'account_unavailable');
   await assertExecutionAuthority(tx,a.id,'composition.export');
   const p=await production(tx,id,a.id,true);const hash=createHash('sha256').update(JSON.stringify({id,...input})).digest('hex');
   const [prior]=await tx`select id,status,request_hash from operations where account_id=${a.id} and operation_type='composition.export' and idempotency_key=${key}`;if(prior){if(prior.request_hash!==hash)throw new DomainError(409,'idempotency_conflict');return {operation:prior};}
   const [composition]=await tx`select * from compositions where account_id=${a.id} and production_id=${id} and revision_id=${input.expected_revision_id}`;if(!composition)throw new DomainError(409,'revision_conflict');
   const state=CompositionStateSchema.parse(composition.state),duration=compositionDuration(state);
   if(duration<=0||duration>24000*300||state.items.length>40)throw new DomainError(422,'export_limit_5_minutes_40_placements');
   const sources=await tx`select id,revision_id,storage_path,content_hash,media_type,metadata from media_artifacts where account_id=${a.id} and id in ${tx([...new Set(state.items.map(i=>i.artifact_id))])}`;
   if(state.items.some(i=>!sources.some(s=>s.id===i.artifact_id&&s.revision_id===i.artifact_revision_id)))throw new DomainError(409,'composition_source_unavailable');
   const operationId=randomUUID(),snapshot={production_id:id,project_id:p.project_id,composition_id:composition.id,composition_revision_id:composition.revision_id,state,sources,duration_ticks:duration,artifact_id:randomUUID(),artifact_revision_id:randomUUID(),preset:{width:1280,height:720,fps:24,sample_rate:48000,codec:'h264',audio_codec:'aac'},actor_user_id:actor(req)};
   await tx`insert into operations(id,account_id,project_id,operation_type,idempotency_key,request_hash,status,request_id,input_snapshot) values(${operationId},${a.id},${p.project_id},'composition.export',${key},${hash},'queued',${req.id},${tx.json(json(snapshot))})`;
   await tx`insert into mw2_private.jobs(account_id,operation_id,kind) values(${a.id},${operationId},'composition.export')`;
   await tx`insert into mw2_private.audit_events(account_id,actor_user_id,request_id,operation_id,action,target_id) values(${a.id},${actor(req)},${req.id},${operationId},'composition.export',${composition.id})`;
   return {operation:{id:operationId,status:'queued'}};
  });
 });
 app.get('/productions/:id/composition-exports',async req=>{
  const id=idOf(req.params),a=await account(actor(req));await production(db,id,a.id);
  const operations=await db`select id,status,error_code,result,created_at from operations where account_id=${a.id} and operation_type='composition.export' and input_snapshot->>'production_id'=${id} order by created_at desc limit 25`;
  const files=await db`select id,revision_id,storage_path,metadata,created_at from media_artifacts where account_id=${a.id} and production_id=${id} and media_kind='composition_export' order by created_at desc limit 25`;
  return {operations,artifacts:await Promise.all(files.map(async f=>{const {storage_path,...safe}=f;return {...safe,url:await signedArtifactUrl(storage_path)};}))};
 });
 app.post('/productions/:id/unlabeled-stills/:stillId/bind',async req=>{
  const productionId=idOf(req.params),stillId=z.string().uuid().parse((req.params as {stillId:string}).stillId);
  const input=z.object({entity_id:z.string().uuid()}).strict().parse(req.body);
  return mutate(actor(req),req.id,'unlabeled.still.bind',req.headers['idempotency-key'],{productionId,stillId,...input},async(tx,a)=>{
   const p=await production(tx,productionId,a,true);
   const [still]=await tx`select * from public.unlabeled_stills where id=${stillId} and account_id=${a} and project_id=${p.project_id} and status='awaiting_identity' for update`;
   if(!still)throw new DomainError(404,'unlabeled_still_not_found');
   const [entity]=await tx`select id from public.entities where id=${input.entity_id} and account_id=${a} and project_id=${p.project_id} and identity_status='established'`;
   if(!entity)throw new DomainError(409,'established_identity_required');
   const [updated]=await tx`update public.unlabeled_stills set status='bound',bound_entity_id=${entity.id} where id=${still.id} returning *`;
   return {targetId:still.id,result:{still:updated}};
  });
 });
}
