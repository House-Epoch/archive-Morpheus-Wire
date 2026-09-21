import {createHash} from 'node:crypto';
import type postgres from 'postgres';
import {DomainError} from './core.js';
import {downloadArtifactBytes} from './media-storage.js';
import {extractPdf,pdfExtractionDisposition,extractDocx,type DocxExtraction} from './source-extractor.js';
import {DOCX_MEDIA_TYPE} from '@morpheus-wire/contracts';
import {interpretSourceImage} from './source-vision.js';
import {assertSourceUploadFence,type SourceJob,type SourceSnapshot} from './source-fence.js';
export async function publishPdfExtraction(db:postgres.Sql,job:SourceJob,snapshot:SourceSnapshot,extraction:Awaited<ReturnType<typeof extractPdf>>){
 const disposition=pdfExtractionDisposition(extraction);
 await db.begin(async tx=>{
  await assertSourceUploadFence(tx,job,snapshot);
  const [source]=disposition.publish_text?await tx`insert into sources(account_id,project_id,title,authored_text,content_hash,origin) values(${job.account_id},${snapshot.project_id},${snapshot.filename},${extraction.text},${createHash('sha256').update(extraction.text).digest('hex')},'uploaded_pdf') returning id,revision_id`:[];
  await tx`insert into source_extractions(account_id,upload_id,upload_revision_id,parser,content,operation_id) values(${job.account_id},${snapshot.upload_id},${snapshot.upload_revision_id},${extraction.parser},${tx.json(extraction)},${job.operation_id})`;
  await tx`update source_uploads set status=${disposition.status},source_id=${source?.id??null},source_revision_id=${source?.revision_id??null},extraction=${tx.json({...extraction,missing_pages:disposition.missing_pages,partial_text_review_required:disposition.status==='needs_review'})},updated_at=now() where id=${snapshot.upload_id}`;
  await tx`update operations set status='succeeded',result=${tx.json({source_id:source?.id??null,page_count:extraction.page_count,extraction_status:disposition.status,missing_pages:disposition.missing_pages})},updated_at=now() where id=${job.operation_id}`;await tx`update mw2_private.jobs set status='succeeded',lease_until=null where id=${job.id}`;
 });
}
export async function publishDocxExtraction(db:postgres.Sql,job:SourceJob,snapshot:SourceSnapshot,extraction:DocxExtraction){
 await db.begin(async tx=>{
  await assertSourceUploadFence(tx,job,snapshot);const ready=!!extraction.text.trim()&&!extraction.review_required;
  const [source]=ready?await tx`insert into sources(account_id,project_id,title,authored_text,content_hash,origin) values(${job.account_id},${snapshot.project_id},${snapshot.filename},${extraction.text},${createHash('sha256').update(extraction.text).digest('hex')},'uploaded_docx') returning id,revision_id`:[];
  await tx`insert into source_extractions(account_id,upload_id,upload_revision_id,parser,content,operation_id) values(${job.account_id},${snapshot.upload_id},${snapshot.upload_revision_id},${extraction.parser},${tx.json(extraction)},${job.operation_id})`;
  await tx`update source_uploads set status=${ready?'extracted':'needs_review'},source_id=${source?.id??null},source_revision_id=${source?.revision_id??null},extraction=${tx.json(extraction)},updated_at=now() where id=${snapshot.upload_id}`;
  await tx`update operations set status='succeeded',result=${tx.json({source_id:source?.id??null,paragraph_count:extraction.paragraph_count,extraction_status:ready?'extracted':'needs_review',review_required:extraction.review_required})},updated_at=now() where id=${job.operation_id}`;await tx`update mw2_private.jobs set status='succeeded',lease_until=null where id=${job.id}`;
 });
}
export class SourceExtractionWorker{
 private timer:ReturnType<typeof setTimeout>|undefined;private stopped=false;private running=false;
 constructor(private db:postgres.Sql,private log:(event:object)=>void){}
 start(){this.schedule(0);}private schedule(ms:number){if(!this.stopped)this.timer=setTimeout(()=>void this.tick(),ms);}async stop(){this.stopped=true;clearTimeout(this.timer);while(this.running)await new Promise(r=>setTimeout(r,50));}
 private async tick(){if(this.stopped)return;this.running=true;try{const[job]=await this.db`select * from mw2_private.claim_job(ARRAY['source.extract','source.image.interpret']::text[])`;if(job)await this.run(job);}catch{this.log({event:'source_worker_tick_failed'});}finally{this.running=false;this.schedule(2000);}}
 async run(job:Record<string,any>){
  const heartbeat=setInterval(()=>void this.db`update mw2_private.jobs set lease_until=clock_timestamp()+interval '60 seconds' where id=${job.id} and lease_token=${job.lease_token} and status='running' and lease_until>clock_timestamp()`.catch(()=>{}),15000);
  try{
   const snapshot=await this.db.begin(async tx=>{const [op]=await tx`select input_snapshot from operations where id=${job.operation_id} and account_id=${job.account_id}`;if(!op)throw new DomainError(404,'operation_not_found');const input=op.input_snapshot as SourceSnapshot;await assertSourceUploadFence(tx,job as SourceJob,input);await tx`update operations set status='running',updated_at=now() where id=${job.operation_id}`;if(job.kind==='source.extract')await tx`update source_uploads set status='extracting' where id=${input.upload_id} and revision_id=${input.upload_revision_id}`;return input;});
   if(job.kind==='source.image.interpret'){await interpretSourceImage(this.db,job,snapshot);this.log({event:'source_image_proposed',operation_id:job.operation_id,upload_id:snapshot.upload_id});return;}
   const bytes=await downloadArtifactBytes(snapshot.storage_path);if(createHash('sha256').update(bytes).digest('hex')!==snapshot.content_hash)throw new DomainError(422,'source_hash_mismatch');
   if(snapshot.media_type===DOCX_MEDIA_TYPE){const extraction=await extractDocx(bytes);await publishDocxExtraction(this.db,job as SourceJob,snapshot,extraction);this.log({event:'source_extracted',format:'docx',operation_id:job.operation_id,upload_id:snapshot.upload_id,paragraph_count:extraction.paragraph_count,has_text:!!extraction.text});}
   else{const extraction=await extractPdf(bytes);await publishPdfExtraction(this.db,job as SourceJob,snapshot,extraction);this.log({event:'source_extracted',format:'pdf',operation_id:job.operation_id,upload_id:snapshot.upload_id,page_count:extraction.page_count,has_text:!!extraction.text});}
  }catch(error){const code=error instanceof DomainError?error.code:'source_extraction_failed';await this.db.begin(async tx=>{await tx`select id from accounts where id=${job.account_id} for update`;const [lease]=await tx`select j.id,o.input_snapshot from mw2_private.jobs j join operations o on o.id=j.operation_id and o.account_id=j.account_id where j.id=${job.id} and j.account_id=${job.account_id} and j.operation_id=${job.operation_id} and j.lease_token=${job.lease_token} and j.status='running' and j.lease_until>clock_timestamp() and j.cancelled_at is null and o.status in('queued','running') for update of j,o`;if(!lease)return;if(job.kind==='source.extract')await tx`update source_uploads set status='failed',error_code=${code},updated_at=now() where id=${lease.input_snapshot.upload_id} and revision_id=${lease.input_snapshot.upload_revision_id} and account_id=${job.account_id}`;await tx`update operations set status='failed',error_code=${code},updated_at=now() where id=${job.operation_id}`;await tx`update mw2_private.jobs set status='failed',last_error_code=${code},lease_until=null where id=${job.id}`;});this.log({event:'source_extraction_failed',operation_id:job.operation_id,error_code:code});}finally{clearInterval(heartbeat);}
 }
}
