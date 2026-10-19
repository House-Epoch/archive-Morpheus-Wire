import {createHash} from 'node:crypto';
import type postgres from 'postgres';
import sharp from 'sharp';
import {PDFDocument} from 'pdf-lib';
import JSZip from 'jszip';
import {comicOverlaySvg,type ResolvedComicOverlay,type ComicLayout} from '@morpheus-wire/spatial';
import {DomainError} from './core.js';
import {assertCreativeJobFence} from './creative-job-fence.js';
import {comicFont} from './comic-data.js';
import {assertComicPlanCurrent} from './comic.js';
import {generateComicPage,type ComicSnapshot} from './comic-provider.js';
import {downloadArtifactBytes,ensureArtifactBucket,inspectStillImage,uploadArtifactBytes} from './media-storage.js';
const json=(v:unknown)=>v as postgres.JSONValue;
type ExportPage={id:string;page_id:string;page_revision_id:string;layout_revision_id:string|null;artifact_id:string;artifact_revision_id:string;storage_path:string;content_hash:string;width:number;height:number;layout:ComicLayout;resolved_overlays:ResolvedComicOverlay[]};
export type ComicExportSnapshot={schema_version:'1.0';project_id:string;production_id:string;edition_id:string;edition_revision_id:string;pages:ExportPage[];format:'pdf'|'png_zip';artifact_id:string;artifact_revision_id:string;requested_at:string;snapshot_policy:'export_pinned_revision'};
const hash=(bytes:Buffer)=>createHash('sha256').update(bytes).digest('hex');
export async function packageComic(snapshot:ComicExportSnapshot,images:Buffer[]){
 if(images.length!==snapshot.pages.length||images.length<1||images.length>40)throw new DomainError(422,'comic_export_page_count_invalid');
 const font=await comicFont(),output:Buffer[]=[],manifest={...snapshot,renderer:'mw2-comic-glyphs-1.0.0',font:'DejaVu Sans 2.37',page_files:[] as {file:string;sha256:string}[]};
 let total=0;
 for(const [index,page] of snapshot.pages.entries()){
  const bytes=images[index]!,info=await inspectStillImage(bytes);if(hash(bytes)!==page.content_hash||info.width!==page.width||info.height!==page.height)throw new DomainError(409,'comic_art_integrity_invalid');
  const overlay=comicOverlaySvg(page.width,page.height,page.resolved_overlays,font);if(overlay.conflicts.length)throw new DomainError(422,'comic_overlay_render_conflict');
  const rendered=await sharp(bytes).composite([{input:Buffer.from(overlay.svg),left:0,top:0}]).png().toBuffer();
  total+=rendered.length;if(total>45_000_000)throw new DomainError(422,'comic_export_size_limit');output.push(rendered);manifest.page_files.push({file:`${String(index+1).padStart(4,'0')}.png`,sha256:hash(rendered)});
 }
 if(snapshot.format==='png_zip'){const zip=new JSZip();zip.file('manifest.json',JSON.stringify(manifest,null,2));for(const [index,bytes] of output.entries())zip.file(manifest.page_files[index]!.file,bytes);return {bytes:await zip.generateAsync({type:'nodebuffer',compression:'STORE'}),media_type:'application/zip',extension:'zip',manifest};}
 const pdf=await PDFDocument.create();pdf.setTitle('Morpheus Wire — Comic edition');pdf.setProducer('Morpheus Wire comic export 1.0.0');pdf.setCreationDate(new Date(snapshot.requested_at));pdf.setModificationDate(new Date(snapshot.requested_at));
 for(const [index,bytes] of output.entries()){const spec=snapshot.pages[index]!,image=await pdf.embedPng(bytes),page=pdf.addPage([spec.width*0.5,spec.height*0.5]);page.drawImage(image,{x:0,y:0,width:page.getWidth(),height:page.getHeight()});}
 await pdf.attach(Buffer.from(JSON.stringify(manifest,null,2)),'manifest.json',{mimeType:'application/json',description:'Pinned page art, editable overlay geometry, dialogue references, and exported page checksums'});
 const bytes=Buffer.from(await pdf.save());if((await PDFDocument.load(bytes)).getPageCount()!==output.length)throw new DomainError(422,'comic_export_pdf_invalid');return {bytes,media_type:'application/pdf',extension:'pdf',manifest};
}
export class ComicWorker{
 private timer:ReturnType<typeof setTimeout>|undefined;private running=false;private stopped=false;
 constructor(private db:postgres.Sql,private log:(event:object)=>void){}
 start(){this.schedule(0);}private schedule(ms:number){if(!this.stopped)this.timer=setTimeout(()=>void this.tick(),ms);}
 async stop(){this.stopped=true;clearTimeout(this.timer);while(this.running)await new Promise(resolve=>setTimeout(resolve,50));}
 private async tick(){if(this.stopped)return;this.running=true;try{const [job]=await this.db`select * from mw2_private.claim_job(ARRAY['comic.page','comic.export']::text[])`;if(job)await this.run(job);}catch{this.log({event:'comic_worker_tick_failed'});}finally{this.running=false;this.schedule(2000);}}
 async run(job:Record<string,any>){
  this.log({event:'comic_job_started',job_id:job.id,operation_id:job.operation_id,kind:job.kind});
  const heartbeat=setInterval(()=>void this.db`update mw2_private.jobs set lease_until=clock_timestamp()+interval '60 seconds' where id=${job.id} and lease_token=${job.lease_token} and status='running' and lease_until>clock_timestamp()`.catch(()=>{}),15000);
  try{
   const [op]=await this.db`select operation_type,input_snapshot from operations where account_id=${job.account_id} and id=${job.operation_id}`;if(!op||!['comic.page','comic.export'].includes(op.operation_type))throw new DomainError(409,'comic_operation_unavailable');
   const fence=async(tx:postgres.TransactionSql)=>{await assertCreativeJobFence(tx,job as any,op.operation_type);if(op.operation_type==='comic.page')await assertComicPlanCurrent(tx,job.account_id,op.input_snapshot as ComicSnapshot);};
   await this.db.begin(async tx=>{await fence(tx);await tx`update operations set status='running',updated_at=now() where id=${job.operation_id}`;});await ensureArtifactBucket();
   if(op.operation_type==='comic.page'){
    const s=op.input_snapshot as ComicSnapshot,output=await generateComicPage({db:this.db,accountId:job.account_id,operationId:job.operation_id,snapshot:s,fence}),artifact=output.artifact;
    await this.db.begin(async tx=>{
     await fence(tx);
     await tx`insert into media_artifacts(id,revision_id,account_id,project_id,production_id,media_kind,media_type,storage_path,content_hash,byte_length,width,height,metadata,provenance,operation_id) values(${s.artifact_id},${s.artifact_revision_id},${job.account_id},${s.project_id},${s.production_id},'comic_page_art',${artifact.media_type},${artifact.storage_path},${artifact.content_hash},${artifact.byte_length},${artifact.width},${artifact.height},${tx.json(json({validation:output.validation}))},${tx.json(json({origin:'generated',provider:'openai',model:'gpt-image-2',plan_revision_id:s.plan_revision_id,storyboard_revision_id:s.storyboard_revision_id,style_revision_id:s.style_revision_id,inputs:s.inputs}))},${job.operation_id}) on conflict(id) do nothing`;
     await tx`insert into comic_pages(id,revision_id,account_id,project_id,production_id,plan_id,artifact_id,artifact_revision_id,validation,operation_id) values(${s.page_id},${s.page_revision_id},${job.account_id},${s.project_id},${s.production_id},${s.comic_plan_id},${s.artifact_id},${s.artifact_revision_id},${tx.json(json(output.validation))},${job.operation_id}) on conflict(id) do nothing`;
     await this.finish(tx,job,{page_id:s.page_id,page_revision_id:s.page_revision_id,artifact_id:s.artifact_id,layout_review_required:true});
    });this.log({event:'comic_page_published',operation_id:job.operation_id,page_id:s.page_id,artifact_id:s.artifact_id,content_hash:artifact.content_hash});
   }else{
    const s=op.input_snapshot as ComicExportSnapshot,images:Buffer[]=[];let total=0;
    for(const [index,page] of s.pages.entries()){const bytes=await downloadArtifactBytes(page.storage_path);total+=bytes.length;if(total>45_000_000)throw new DomainError(422,'comic_export_source_size_limit');images.push(bytes);const checkpoint=await this.db`update mw2_private.jobs set checkpoint=${this.db.json({phase:'reading_page_art',completed:index+1,total:s.pages.length})} where id=${job.id} and lease_token=${job.lease_token} and status='running' and cancelled_at is null and lease_until>clock_timestamp() returning id`;if(!checkpoint.length)throw new DomainError(409,'comic_export_lease_lost');}
    const output=await packageComic(s,images),stored=await uploadArtifactBytes(job.account_id,s.artifact_id,s.artifact_revision_id,'comic_export',output.bytes,output.media_type,output.extension);
    await this.db.begin(async tx=>{await fence(tx);await tx`insert into media_artifacts(id,revision_id,account_id,project_id,production_id,media_kind,media_type,storage_path,content_hash,byte_length,metadata,provenance,operation_id) values(${s.artifact_id},${s.artifact_revision_id},${job.account_id},${s.project_id},${s.production_id},'comic_export',${stored.media_type},${stored.storage_path},${stored.content_hash},${stored.byte_length},${tx.json(json(output.manifest))},${tx.json({source:'pinned_comic_edition',edition_revision_id:s.edition_revision_id})},${job.operation_id}) on conflict(id) do nothing`;await this.finish(tx,job,{artifact_id:s.artifact_id,artifact_revision_id:s.artifact_revision_id,content_hash:stored.content_hash,page_count:s.pages.length});});this.log({event:'comic_export_published',operation_id:job.operation_id,artifact_id:s.artifact_id,content_hash:stored.content_hash});
   }
  }catch(error){const code=error instanceof DomainError?error.code:'comic_operation_failed';await this.db.begin(async tx=>{await tx`select id from accounts where id=${job.account_id} for update`;const [lease]=await tx`select id from mw2_private.jobs where id=${job.id} and lease_token=${job.lease_token} and status='running' and lease_until>clock_timestamp() for update`;if(!lease)return;await tx`update mw2_private.jobs set status='failed',last_error_code=${code},lease_until=null where id=${job.id}`;await tx`update operations set status='blocked',error_code=${code},updated_at=now() where id=${job.operation_id} and status in ('queued','running','collecting','validating','publishing','recovering')`;});this.log({event:'comic_job_stopped',operation_id:job.operation_id,error_code:code});}finally{clearInterval(heartbeat);}
 }
 private async finish(tx:postgres.TransactionSql,job:Record<string,any>,result:object){await tx`update operations set status='succeeded',result=${tx.json(json(result))},error_code=null,updated_at=now() where id=${job.operation_id}`;await tx`update mw2_private.jobs set status='succeeded',lease_until=null,checkpoint=${tx.json(json(result))} where id=${job.id}`;}
}
