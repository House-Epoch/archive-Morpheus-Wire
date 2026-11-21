import { createHash,randomUUID } from 'node:crypto';
import { PDFDocument,StandardFonts,rgb } from 'pdf-lib';
import JSZip from 'jszip';
import type { FastifyInstance } from 'fastify';
import type postgres from 'postgres';
import { z } from 'zod';
import { resolveStoryboard,StoryboardSchema,TICKS_PER_SECOND } from '@morpheus-wire/spatial';
import { DomainError,assertExecutionAuthority,type ApiContext } from './core.js';
import { assertCreativeJobFence } from './creative-job-fence.js';
import { mediaStorage,ensureArtifactBucket,uploadArtifactBytes,signedArtifactUrl,inspectStillImage } from './media-storage.js';
const json=(value:unknown)=>value as postgres.JSONValue;
const digest=(value:string|Buffer)=>createHash('sha256').update(value).digest('hex');
const requestSchema=z.object({expected_storyboard_revision_id:z.string().uuid(),format:z.enum(['pdf','png_zip'])}).strict();
type ExportEntry={id:string;moment_id:string;moment_revision_id:string;name:string;capture_storage_path:string;capture_hash:string;start_tick:number;end_tick:number;duration_ticks:number;transition:'cut'|'hold'|'continuous'};
type ExportSnapshot={schema_version:'1.0';project_id:string;production_id:string;storyboard_id:string;storyboard_revision_id:string;format:'pdf'|'png_zip';snapshot_policy:'export_pinned_revision';entries:ExportEntry[];cues:unknown[];ticks_per_second:number;duration_ticks:number;artifact_id:string;artifact_revision_id:string;requested_at:string};

export async function packageStoryboard(snapshot:ExportSnapshot,images:Buffer[]){
 if(images.length!==snapshot.entries.length||images.length===0)throw new DomainError(422,'export_capture_count_mismatch');
 const manifest={...snapshot,renderer:'mw2-storyboard-pdf-1.0.0',image_files:snapshot.entries.map((entry,i)=>({entry_id:entry.id,file:`${String(i+1).padStart(4,'0')}.png`,sha256:entry.capture_hash}))};
 for(let i=0;i<images.length;i++)if(digest(images[i]!)!==snapshot.entries[i]!.capture_hash)throw new DomainError(422,'export_capture_hash_mismatch');
 if(snapshot.format==='png_zip'){
  const zip=new JSZip();zip.file('manifest.json',JSON.stringify(manifest,null,2));for(let i=0;i<images.length;i++)zip.file(`${String(i+1).padStart(4,'0')}.png`,images[i]!);
  return {bytes:await zip.generateAsync({type:'nodebuffer',compression:'STORE'}),media_type:'application/zip',extension:'zip',manifest};
 }
 const pdf=await PDFDocument.create(),font=await pdf.embedFont(StandardFonts.Helvetica),bold=await pdf.embedFont(StandardFonts.HelveticaBold);
 pdf.setTitle('Morpheus Wire - Storyboard');pdf.setProducer('Morpheus Wire storyboard export 1.0.0');pdf.setCreator('Morpheus Wire');pdf.setCreationDate(new Date(snapshot.requested_at));pdf.setModificationDate(new Date(snapshot.requested_at));
 for(let i=0;i<images.length;i++){
  const entry=snapshot.entries[i]!,image=await pdf.embedPng(images[i]!);const page=pdf.addPage([842,595]);
  page.drawRectangle({x:0,y:0,width:842,height:595,color:rgb(0.965,0.966,0.95)});
  page.drawText('MORPHEUS WIRE',{x:42,y:551,size:10,font:bold,color:rgb(0.24,0.30,0.22)});
  page.drawText(`STORYBOARD / ${String(i+1).padStart(3,'0')}`,{x:629,y:551,size:10,font:bold,color:rgb(0.24,0.30,0.22)});
  const fit=image.scale(Math.min(758/image.width,422/image.height));page.drawImage(image,{x:(842-fit.width)/2,y:85+(422-fit.height)/2,width:fit.width,height:fit.height});
  const start=(entry.start_tick/TICKS_PER_SECOND).toFixed(3),end=(entry.end_tick/TICKS_PER_SECOND).toFixed(3);
  page.drawText(`${start}s - ${end}s  /  ${(entry.duration_ticks/TICKS_PER_SECOND).toFixed(3)}s  /  ${entry.transition.toUpperCase()}`,{x:42,y:56,size:11,font:bold,color:rgb(0.19,0.22,0.18)});
  page.drawText(`Moment revision: ${entry.moment_revision_id}`,{x:42,y:35,size:8,font,color:rgb(0.42,0.46,0.41)});
  page.drawText(`${i+1} / ${images.length}`,{x:760,y:35,size:9,font,color:rgb(0.42,0.46,0.41)});
 }
 await pdf.attach(Buffer.from(JSON.stringify(manifest,null,2)),'manifest.json',{mimeType:'application/json',description:'Exact storyboard, captures, timing and canonical dialogue references'});
 const bytes=Buffer.from(await pdf.save());const checked=await PDFDocument.load(bytes);if(checked.getPageCount()!==images.length)throw new DomainError(422,'export_page_count_invalid');
 return {bytes,media_type:'application/pdf',extension:'pdf',manifest};
}

export function registerStoryboardExportRoutes(app:FastifyInstance,context:ApiContext){
 const {db,actor,account}=context;
 app.post('/productions/:id/storyboard-exports',async req=>{
  const productionId=z.object({id:z.string().uuid()}).parse(req.params).id,input=requestSchema.parse(req.body),key=z.string().min(8).max(200).parse(req.headers['idempotency-key']);
  mediaStorage();
  return db.begin(async tx=>{
   const [a]=await tx`select id from accounts where user_id=${actor(req)} and status='active' for update`;if(!a)throw new DomainError(403,'account_unavailable');
   await assertExecutionAuthority(tx,a.id,'storyboard.export');
   const hash=digest(JSON.stringify({productionId,...input}));
   const [prior]=await tx`select id,status,request_hash from operations where account_id=${a.id} and operation_type='storyboard.export' and idempotency_key=${key}`;
   if(prior){if(prior.request_hash!==hash)throw new DomainError(409,'idempotency_conflict');return {operation:{id:prior.id,status:prior.status}};}
   const [production]=await tx`select p.id,p.project_id from productions p join projects s on s.id=p.project_id and s.account_id=p.account_id where p.id=${productionId} and p.account_id=${a.id} and s.status='active'`;if(!production)throw new DomainError(404,'production_not_found');
   const [board]=await tx`select id,revision_id,state from storyboards where account_id=${a.id} and production_id=${productionId} and revision_id=${input.expected_storyboard_revision_id}`;if(!board)throw new DomainError(409,'storyboard_revision_conflict');
   const timing=resolveStoryboard(StoryboardSchema.parse(board.state));if(timing.entries.length===0)throw new DomainError(422,'storyboard_empty');if(timing.entries.length>40)throw new DomainError(422,'export_limit_40_moments');if(timing.conflicts.length)throw new DomainError(409,'dialogue_timing_conflicts');
   const moments=await tx`select * from moments where account_id=${a.id} and production_id=${productionId} and revision_id in ${tx(timing.entries.map(e=>e.moment_revision_id))}`;
   const entries=timing.entries.map(entry=>{const moment=moments.find(m=>m.revision_id===entry.moment_revision_id&&m.id===entry.moment_id);if(!moment)throw new DomainError(409,'moment_revision_unavailable');return {...entry,name:String(moment.name),capture_storage_path:String(moment.capture_storage_path),capture_hash:String(moment.capture_hash)};});
   const opId=randomUUID();const snapshot:ExportSnapshot={schema_version:'1.0',project_id:production.project_id,production_id:productionId,storyboard_id:board.id,storyboard_revision_id:board.revision_id,format:input.format,snapshot_policy:'export_pinned_revision',entries,cues:timing.cues.filter(c=>c.enabled),ticks_per_second:TICKS_PER_SECOND,duration_ticks:timing.duration_ticks,artifact_id:randomUUID(),artifact_revision_id:randomUUID(),requested_at:new Date().toISOString()};
   await tx`insert into operations(id,account_id,project_id,operation_type,idempotency_key,request_hash,status,request_id,input_snapshot) values(${opId},${a.id},${production.project_id},'storyboard.export',${key},${hash},'queued',${req.id},${tx.json(json(snapshot))})`;
   await tx`insert into mw2_private.jobs(account_id,operation_id,kind) values(${a.id},${opId},'storyboard.export')`;
   await tx`insert into mw2_private.audit_events(account_id,actor_user_id,request_id,operation_id,action,target_id) values(${a.id},${actor(req)},${req.id},${opId},'storyboard.export',${board.id})`;
   return {operation:{id:opId,status:'queued'}};
  });
 });
 app.get('/productions/:id/storyboard-exports',async req=>{
  const productionId=z.object({id:z.string().uuid()}).parse(req.params).id,a=await account(actor(req));
  const operations=await db`select o.id,o.status,o.error_code,o.input_snapshot->>'format' as format,o.created_at,o.result,j.checkpoint from operations o left join mw2_private.jobs j on j.operation_id=o.id where o.account_id=${a.id} and o.operation_type='storyboard.export' and o.input_snapshot->>'production_id'=${productionId} order by o.created_at desc limit 25`;
  const artifacts=await db`select id,revision_id,storage_path,media_type,metadata,created_at from media_artifacts where account_id=${a.id} and production_id=${productionId} and media_kind='storyboard_export' order by created_at desc limit 25`;
  const outputs=await Promise.all(artifacts.map(async artifact=>{const {storage_path,...visible}=artifact;return {...visible,url:await signedArtifactUrl(storage_path)};}));return {operations,artifacts:outputs};
 });
}

export class StoryboardExportWorker{
 private timer:ReturnType<typeof setTimeout>|undefined;private running=false;private stopped=false;
 constructor(private db:postgres.Sql,private log:(event:object)=>void){}
 start(){this.schedule(0);}private schedule(ms:number){if(!this.stopped)this.timer=setTimeout(()=>void this.tick(),ms);}
 async stop(){this.stopped=true;clearTimeout(this.timer);while(this.running)await new Promise(resolve=>setTimeout(resolve,50));}
 private async tick(){if(this.stopped)return;this.running=true;try{const [job]=await this.db`select * from mw2_private.claim_job(ARRAY['storyboard.export']::text[])`;if(job)await this.run(job);}catch{this.log({event:'export_worker_tick_failed'});}finally{this.running=false;this.schedule(2000);}}
 async run(job:Record<string,any>){
  this.log({event:'storyboard_export_started',job_id:job.id,operation_id:job.operation_id});
  const heartbeat=setInterval(()=>void this.db`update mw2_private.jobs set lease_until=clock_timestamp()+interval '60 seconds' where id=${job.id} and lease_token=${job.lease_token} and status='running' and lease_until>clock_timestamp()`.catch(()=>{}),15_000);
  try{
   const [op]=await this.db`select input_snapshot from operations where id=${job.operation_id} and account_id=${job.account_id}`;if(!op)throw new DomainError(409,'export_operation_missing');const snapshot=op.input_snapshot as ExportSnapshot;
   await this.db.begin(async tx=>{await assertCreativeJobFence(tx,job as any,'storyboard.export');await tx`update operations set status='running',updated_at=now() where id=${job.operation_id}`;});
   const images:Buffer[]=[];let totalBytes=0;
   for(let i=0;i<snapshot.entries.length;i++){
    const result=await mediaStorage().from('mw2-captures').download(snapshot.entries[i]!.capture_storage_path);if(result.error)throw new DomainError(503,'export_capture_unavailable');const bytes=Buffer.from(await result.data.arrayBuffer());await inspectStillImage(bytes);totalBytes+=bytes.length;if(totalBytes>80_000_000)throw new DomainError(422,'export_source_size_limit');images.push(bytes);
    const updated=await this.db`update mw2_private.jobs set checkpoint=${this.db.json({completed:i+1,total:snapshot.entries.length,phase:'reading_captures'})} where id=${job.id} and lease_token=${job.lease_token} and status='running' and lease_until>clock_timestamp() and cancelled_at is null returning id`;if(!updated.length)throw new DomainError(409,'export_lease_lost');
   }
   const output=await packageStoryboard(snapshot,images);await ensureArtifactBucket();const stored=await uploadArtifactBytes(job.account_id,snapshot.artifact_id,snapshot.artifact_revision_id,'storyboard_export',output.bytes,output.media_type,output.extension);
   await this.db.begin(async tx=>{
    await assertCreativeJobFence(tx,job as any,'storyboard.export');
    await tx`insert into media_artifacts(id,revision_id,account_id,project_id,production_id,media_kind,media_type,storage_path,content_hash,byte_length,metadata,provenance,operation_id) values(${snapshot.artifact_id},${snapshot.artifact_revision_id},${job.account_id},${snapshot.project_id},${snapshot.production_id},'storyboard_export',${stored.media_type},${stored.storage_path},${stored.content_hash},${stored.byte_length},${tx.json(json(output.manifest))},${tx.json({source:'saved_moment_captures',storyboard_revision_id:snapshot.storyboard_revision_id})},${job.operation_id}) on conflict(id) do nothing`;
    await tx`update operations set status='succeeded',result=${tx.json({artifact_id:snapshot.artifact_id,artifact_revision_id:snapshot.artifact_revision_id,content_hash:stored.content_hash,entry_count:snapshot.entries.length})},error_code=null,updated_at=now() where id=${job.operation_id} and status in ('queued','running','collecting','validating','publishing','recovering')`;
    await tx`update mw2_private.jobs set status='succeeded',lease_until=null,checkpoint=${tx.json({completed:snapshot.entries.length,total:snapshot.entries.length,phase:'published'})} where id=${job.id}`;
   });this.log({event:'storyboard_export_published',operation_id:job.operation_id,artifact_id:snapshot.artifact_id,content_hash:stored.content_hash});
  }catch(error){const code=error instanceof DomainError?error.code:'storyboard_export_failed';await this.db.begin(async tx=>{const [lease]=await tx`select id from mw2_private.jobs where id=${job.id} and lease_token=${job.lease_token} and status='running' and lease_until>clock_timestamp() for update`;if(!lease)return;await tx`update mw2_private.jobs set status='failed',last_error_code=${code},lease_until=null where id=${job.id}`;await tx`update operations set status='failed',error_code=${code},updated_at=now() where id=${job.operation_id} and status in ('queued','running','collecting','validating','publishing','recovering')`;});this.log({event:'storyboard_export_failed',operation_id:job.operation_id,error_code:code});}finally{clearInterval(heartbeat);}
 }
}
