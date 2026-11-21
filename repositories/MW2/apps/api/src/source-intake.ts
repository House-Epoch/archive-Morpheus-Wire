import {createHash,randomUUID} from 'node:crypto';
import type {FastifyInstance} from 'fastify';
import type postgres from 'postgres';
import {z} from 'zod';
import {SOURCE_INTAKE_PROFILE,SourceImageReviewSchema,SourceImageProposalSchema,SourcePdfReviewSchema,SourceDocxReviewSchema,DOCX_MEDIA_TYPE} from '@morpheus-wire/contracts';
import {DomainError,assertExecutionAuthority,type ApiContext} from './core.js';
import {ensureArtifactBucket,inspectStillImage,uploadArtifactBytes,signedArtifactUrl} from './media-storage.js';
import {pdfExtractionDisposition} from './source-extractor.js';
import {validateDocxContainer} from './docx-parser.mjs';
const uuid=z.string().uuid(),idOf=(p:unknown)=>z.object({id:uuid}).parse(p).id;
const json=(v:unknown)=>v as postgres.JSONValue;
export function registerSourceIntakeRoutes(app:FastifyInstance,{db,actor,account,mutate}:ApiContext){
 async function project(sql:postgres.Sql|postgres.TransactionSql,id:string,a:string,write=false){const [p]=await sql`select id from projects where id=${id} and account_id=${a} and status in ${sql(write?['active']:['active','archived'])}`;if(!p)throw new DomainError(404,'project_not_found');return p;}
 app.get('/projects/:id/source-uploads',async req=>{
  const id=idOf(req.params),a=await account(actor(req));await project(db,id,a.id);
  const uploads=await db`select u.*,m.storage_path,m.width,m.height,m.byte_length,(select row_to_json(r) from source_image_reviews r where r.upload_id=u.id and r.account_id=u.account_id order by r.created_at desc limit 1) as image_review from source_uploads u join media_artifacts m on m.id=u.artifact_id and m.account_id=u.account_id and m.project_id=u.project_id where u.account_id=${a.id} and u.project_id=${id} order by u.created_at desc limit 100`;
  const operations=await db`select id,status,error_code,input_snapshot->>'upload_id' as upload_id,input_snapshot->>'upload_revision_id' as upload_revision_id,(select sum(c.estimated_cost_usd)::text from mw2_private.provider_calls c where c.operation_id=o.id) as estimated_cost_usd,created_at from operations o where account_id=${a.id} and project_id=${id} and operation_type in('source.extract','source.image.interpret') order by created_at desc limit 200`;
  return {profile:SOURCE_INTAKE_PROFILE,image_interpretation:{configured:!!process.env.OPENAI_API_KEY,model:'gpt-5.4',approval_usd:.25},operations,uploads:await Promise.all(uploads.map(async u=>{const {storage_path,...safe}=u;return {...safe,url:await signedArtifactUrl(storage_path).catch(()=>null)};}))};
 });
 app.post('/projects/:id/source-uploads',{bodyLimit:20_000_000},async req=>{
  const id=idOf(req.params),a=await account(actor(req));await project(db,id,a.id,true);
  const bytes=req.body;if(!Buffer.isBuffer(bytes)||bytes.length===0)throw new DomainError(400,'source_bytes_required');
  const mediaType=z.enum(['text/plain','text/markdown','application/pdf',DOCX_MEDIA_TYPE,'image/png','image/jpeg','image/webp']).parse(req.headers['x-media-type']);
  let filename:string;try{filename=z.string().trim().min(1).max(200).parse(decodeURIComponent(z.string().max(1500).parse(req.headers['x-file-name'])));}catch{throw new DomainError(400,'source_filename_invalid');}
  let text:string|null=null,info:{width?:number;height?:number;extension:string}={extension:mediaType===DOCX_MEDIA_TYPE?'docx':mediaType==='application/pdf'?'pdf':mediaType==='text/markdown'?'md':'txt'};
  if(mediaType.startsWith('text/')){if(bytes.length>SOURCE_INTAKE_PROFILE.text.max_bytes)throw new DomainError(422,'source_text_size_limit');try{text=new TextDecoder('utf-8',{fatal:true}).decode(bytes);}catch{throw new DomainError(422,'source_requires_utf8_text');}if(!text.trim()||text.includes('\0'))throw new DomainError(422,'source_text_invalid');}
  else if(mediaType.startsWith('image/')){const measured=await inspectStillImage(bytes);if(measured.media_type!==mediaType)throw new DomainError(422,'source_mime_mismatch');info=measured;}
  else if(mediaType===DOCX_MEDIA_TYPE){try{validateDocxContainer(bytes);}catch(error){const code=(error as Error).message;throw new DomainError(422,/^docx_[a-z_]+$/.test(code)?code:'docx_format_invalid');}}
  else if(!bytes.subarray(0,1024).includes(Buffer.from('%PDF-')))throw new DomainError(422,'pdf_format_invalid');
  const hash=createHash('sha256').update(bytes).digest('hex');
  return mutate(actor(req),req.id,'source.upload',req.headers['idempotency-key'],{project_id:id,filename,media_type:mediaType,content_hash:hash},async(tx,accountId)=>{
   await project(tx,id,accountId,true);
   const [existing]=await tx`select u.* from source_uploads u join media_artifacts m on m.id=u.artifact_id where u.account_id=${accountId} and u.project_id=${id} and u.media_type=${mediaType} and m.content_hash=${hash} limit 1`;
   if(existing)return {targetId:existing.id,result:{upload:existing,duplicate:true}};
   const artifactId=randomUUID(),artifactRev=randomUUID(),uploadId=randomUUID(),uploadRev=randomUUID();
   await ensureArtifactBucket();const stored=await uploadArtifactBytes(accountId,artifactId,artifactRev,'source_original',bytes,mediaType,info.extension);
   await tx`insert into media_artifacts(id,revision_id,account_id,project_id,media_kind,media_type,storage_path,content_hash,byte_length,width,height,metadata,provenance) values(${artifactId},${artifactRev},${accountId},${id},'source_original',${mediaType},${stored.storage_path},${hash},${bytes.length},${info.width??null},${info.height??null},${tx.json({name:filename,source_only:true})},${tx.json({origin:'user_upload',actor_user_id:actor(req)})})`;
   const [source]=text!==null?await tx`insert into sources(account_id,project_id,title,authored_text,content_hash,origin) values(${accountId},${id},${filename},${text},${hash},'uploaded_text') returning id,revision_id`:[];
   const status=text!==null?'extracted':['application/pdf',DOCX_MEDIA_TYPE].includes(mediaType)?'queued':'needs_review';
   const [upload]=await tx`insert into source_uploads(id,revision_id,account_id,project_id,artifact_id,filename,media_type,status,source_id,source_revision_id) values(${uploadId},${uploadRev},${accountId},${id},${artifactId},${filename},${mediaType},${status},${source?.id??null},${source?.revision_id??null}) returning *`;
   if(text!==null)await tx`insert into source_extractions(account_id,upload_id,upload_revision_id,parser,content) values(${accountId},${uploadId},${uploadRev},'utf8-decoder@1',${tx.json({text,origin:'retained_original_text'})})`;
   if(['application/pdf',DOCX_MEDIA_TYPE].includes(mediaType)){
    const operationId=randomUUID(),snapshot={upload_id:uploadId,upload_revision_id:uploadRev,project_id:id,artifact_id:artifactId,artifact_revision_id:artifactRev,storage_path:stored.storage_path,content_hash:hash,filename,media_type:mediaType,actor_user_id:actor(req)};
    await tx`insert into operations(id,account_id,project_id,operation_type,idempotency_key,request_hash,status,request_id,input_snapshot) values(${operationId},${accountId},${id},'source.extract',${uploadId},${hash},'queued',${req.id},${tx.json(snapshot)})`;
    await tx`insert into mw2_private.jobs(account_id,operation_id,kind) values(${accountId},${operationId},'source.extract')`;
   }
   return {targetId:uploadId,result:{upload,duplicate:false}};
  });
 });
 app.post('/projects/:id/source-uploads/:uploadId/review',async req=>{
  const {id,uploadId}=z.object({id:uuid,uploadId:uuid}).parse(req.params),input=SourceImageReviewSchema.parse(req.body);
  return mutate(actor(req),req.id,'source.image.review',req.headers['idempotency-key'],{project_id:id,upload_id:uploadId,...input},async(tx,a)=>{
   await project(tx,id,a,true);const [upload]=await tx`select * from source_uploads where id=${uploadId} and revision_id=${input.expected_revision_id} and account_id=${a} and project_id=${id} and media_type like 'image/%' for update`;
   if(!upload)throw new DomainError(409,'source_upload_revision_changed');
   if(input.proposal_operation_id){const [proposal]=await tx`select revision_id from source_extractions where operation_id=${input.proposal_operation_id} and upload_id=${uploadId} and upload_revision_id=${upload.revision_id} and account_id=${a} and parser='gpt-5.4-vision-proposal@1'`;if(!proposal)throw new DomainError(409,'image_proposal_revision_changed');}
   if(input.entity_id){const [entity]=await tx`select id from entities where id=${input.entity_id} and account_id=${a} and project_id=${id}`;if(!entity)throw new DomainError(404,'entity_not_found');}
   const original=await tx`select content_hash from media_artifacts where id=${upload.artifact_id} and account_id=${a}`;
   const text=`USER-REVIEWED IMAGE CONTEXT\nRole: ${input.role}\n${input.entity_id?`Associated entity: ${input.entity_id}\n`:''}${input.interpretation}\nUncertainties: ${input.uncertainties||'No additional uncertainty supplied.'}\nThis is an image-context interpretation approved by the user, not an exact textual quotation from the pictured scene.`;
   const [source]=await tx`insert into sources(account_id,project_id,title,authored_text,content_hash,origin) values(${a},${id},${(upload.filename+' — reviewed image').slice(0,200)},${text},${createHash('sha256').update(text).digest('hex')},'reviewed_image') returning id,revision_id`;
   const [review]=await tx`insert into source_image_reviews(account_id,project_id,upload_id,upload_revision_id,entity_id,role,interpretation,uncertainties,actor_user_id,source_id) values(${a},${id},${uploadId},${upload.revision_id},${input.entity_id},${input.role},${input.interpretation},${input.uncertainties},${actor(req)},${source!.id}) returning *`;
   await tx`insert into source_extractions(account_id,upload_id,upload_revision_id,parser,content) values(${a},${uploadId},${upload.revision_id},'user-image-review@1',${tx.json({review_id:review!.id,source_id:source!.id,source_revision_id:source!.revision_id,original_content_hash:original[0]!.content_hash,proposal_operation_id:input.proposal_operation_id,automatic_canon_or_appearance_change:false})})`;
   await tx`update source_uploads set revision_id=gen_random_uuid(),source_id=${source!.id},source_revision_id=${source!.revision_id},status='extracted',updated_at=now() where id=${uploadId}`;
   return {targetId:review!.id,result:{review,source,appearance_change_authorized:false}};
  });
 });
 app.post('/projects/:id/source-uploads/:uploadId/accept-pdf-text',async req=>{
  const {id,uploadId}=z.object({id:uuid,uploadId:uuid}).parse(req.params),input=SourcePdfReviewSchema.parse(req.body);
  return mutate(actor(req),req.id,'source.pdf.review',req.headers['idempotency-key'],{project_id:id,upload_id:uploadId,...input},async(tx,a)=>{
   await project(tx,id,a,true);const [upload]=await tx`select * from source_uploads where id=${uploadId} and revision_id=${input.expected_revision_id} and account_id=${a} and project_id=${id} and media_type='application/pdf' and status='needs_review' and source_id is null for update`;if(!upload?.extraction?.text)throw new DomainError(409,'partial_pdf_review_unavailable');
   const disposition=pdfExtractionDisposition(upload.extraction);if(!disposition.missing_pages.length)throw new DomainError(409,'partial_pdf_review_unavailable');
   const prefix=`PARTIAL PDF SOURCE — USER APPROVED AVAILABLE TEXT\nPages ${disposition.missing_pages.join(', ')} contain no selectable text and are excluded. They may contain images or unrecognized text. Do not assume their contents. OCR was not performed.\n\n`,text=prefix+upload.extraction.text;
   const [source]=await tx`insert into sources(account_id,project_id,title,authored_text,content_hash,origin) values(${a},${id},${upload.filename},${text},${createHash('sha256').update(text).digest('hex')},'uploaded_pdf') returning id,revision_id`;
   await tx`insert into source_extractions(account_id,upload_id,upload_revision_id,parser,content) values(${a},${uploadId},${upload.revision_id},'user-partial-pdf-review@1',${tx.json({missing_pages_acknowledged:true,missing_pages:disposition.missing_pages,source_start_offset:prefix.length,source_id:source!.id,source_revision_id:source!.revision_id,actor_user_id:actor(req)})})`;
   await tx`update source_uploads set revision_id=gen_random_uuid(),status='extracted',source_id=${source!.id},source_revision_id=${source!.revision_id},updated_at=now() where id=${uploadId}`;return {targetId:uploadId,result:{source,missing_pages:disposition.missing_pages,partial_text:true}};
  });
 });
 app.post('/projects/:id/source-uploads/:uploadId/interpret',async req=>{
  const {id,uploadId}=z.object({id:uuid,uploadId:uuid}).parse(req.params),input=SourceImageProposalSchema.parse(req.body),key=z.string().min(8).max(200).parse(req.headers['idempotency-key']);
  if(!process.env.OPENAI_API_KEY)throw new DomainError(409,'openai_not_configured');
  return db.begin(async tx=>{
   const [a]=await tx`select id from accounts where user_id=${actor(req)} and status='active' for update`;if(!a)throw new DomainError(403,'account_unavailable');await assertExecutionAuthority(tx,a.id,'source.image.interpret');await project(tx,id,a.id,true);
   const hash=createHash('sha256').update(JSON.stringify({project_id:id,uploadId,...input})).digest('hex');
   const [prior]=await tx`select id,status,request_hash from operations where account_id=${a.id} and operation_type='source.image.interpret' and idempotency_key=${key}`;if(prior){if(prior.request_hash!==hash)throw new DomainError(409,'idempotency_conflict');return {operation:prior};}
   const [upload]=await tx`select u.*,m.storage_path,m.content_hash,m.revision_id as artifact_revision_id from source_uploads u join media_artifacts m on m.id=u.artifact_id and m.account_id=u.account_id and m.project_id=u.project_id where u.id=${uploadId} and u.revision_id=${input.expected_revision_id} and u.project_id=${id} and u.account_id=${a.id} and u.media_type like 'image/%' for update of u`;
   if(!upload)throw new DomainError(409,'source_upload_revision_changed');
   const [previous]=await tx`select id,status from operations o where account_id=${a.id} and project_id=${id} and operation_type='source.image.interpret' and input_snapshot->>'upload_id'=${uploadId} and input_snapshot->>'upload_revision_id'=${upload.revision_id} and (status in('queued','running','paused','succeeded') or exists(select 1 from mw2_private.provider_calls c where c.operation_id=o.id and (c.status in('dispatching','submission_unknown','completed') or c.provider_response_id is not null))) order by created_at desc limit 1`;
   if(previous){if(['queued','running','paused','succeeded'].includes(previous.status))return {operation:previous,reused:true};throw new DomainError(409,'image_interpretation_requires_reconciliation');}
   const [budget]=await tx`update mw2_private.provider_budgets set held_usd=held_usd+${input.max_cost_usd},updated_at=now() where account_id=${a.id} and authorized_usd-spent_usd-held_usd>=${input.max_cost_usd} returning account_id`;if(!budget)throw new DomainError(409,'provider_spend_authorization_required');
   const opId=randomUUID(),snapshot={upload_id:uploadId,upload_revision_id:upload.revision_id,project_id:id,artifact_id:upload.artifact_id,artifact_revision_id:upload.artifact_revision_id,storage_path:upload.storage_path,content_hash:upload.content_hash,filename:upload.filename,max_cost_usd:input.max_cost_usd,actor_user_id:actor(req)};
   await tx`insert into operations(id,account_id,project_id,operation_type,idempotency_key,request_hash,status,request_id,input_snapshot) values(${opId},${a.id},${id},'source.image.interpret',${key},${hash},'queued',${req.id},${tx.json(snapshot)})`;
   await tx`insert into mw2_private.provider_reservations(operation_id,account_id,held_usd) values(${opId},${a.id},${input.max_cost_usd})`;await tx`insert into mw2_private.jobs(account_id,operation_id,kind) values(${a.id},${opId},'source.image.interpret')`;
   await tx`insert into mw2_private.audit_events(account_id,actor_user_id,request_id,operation_id,action,target_id) values(${a.id},${actor(req)},${req.id},${opId},'source.image.interpret',${uploadId})`;
   return {operation:{id:opId,status:'queued'}};
  });
 });
 app.post('/projects/:id/source-uploads/:uploadId/accept-docx-text',async req=>{
  const {id,uploadId}=z.object({id:uuid,uploadId:uuid}).parse(req.params),input=SourceDocxReviewSchema.parse(req.body);
  return mutate(actor(req),req.id,'source.docx.review',req.headers['idempotency-key'],{project_id:id,upload_id:uploadId,...input},async(tx,a)=>{
   await project(tx,id,a,true);const [upload]=await tx`select * from source_uploads where id=${uploadId} and revision_id=${input.expected_revision_id} and account_id=${a} and project_id=${id} and media_type=${DOCX_MEDIA_TYPE} and status='needs_review' and source_id is null for update`;if(!upload?.extraction?.text?.trim()||!upload.extraction.review_required)throw new DomainError(409,'docx_review_unavailable');
   const prefix=`DOCX EXTRACTION — USER REVIEWED LIMITATIONS\n${upload.extraction.review_reasons.join('\n')}\nExcluded content is not established by this source.\n\n`,text=prefix+upload.extraction.text;
   const [source]=await tx`insert into sources(account_id,project_id,title,authored_text,content_hash,origin) values(${a},${id},${upload.filename},${text},${createHash('sha256').update(text).digest('hex')},'uploaded_docx') returning id,revision_id`;
   await tx`insert into source_extractions(account_id,upload_id,upload_revision_id,parser,content) values(${a},${uploadId},${upload.revision_id},'user-docx-review@1',${tx.json({extraction_warnings_acknowledged:true,warnings:upload.extraction.warnings,source_start_offset:prefix.length,source_id:source!.id,source_revision_id:source!.revision_id,actor_user_id:actor(req)})})`;
   await tx`update source_uploads set revision_id=gen_random_uuid(),status='extracted',source_id=${source!.id},source_revision_id=${source!.revision_id},updated_at=now() where id=${uploadId}`;return {targetId:uploadId,result:{source,reviewed_extraction:true}};
  });
 });
}
