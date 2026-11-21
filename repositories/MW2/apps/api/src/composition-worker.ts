import {createHash} from 'node:crypto';
import {mkdtemp,writeFile,readFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import type postgres from 'postgres';
import {CompositionStateSchema,compositionDuration,type CompositionState} from '@morpheus-wire/contracts';
import {DomainError} from './core.js';
import {assertCreativeJobFence} from './creative-job-fence.js';
import {mediaProcess,probeFile,removeMediaScratch} from './media-process.js';
import {downloadArtifactBytes,ensureArtifactBucket,uploadArtifactBytes} from './media-storage.js';
const seconds=(ticks:number)=>(ticks/24000).toFixed(6);
export function compositionFilters(state:CompositionState,sources:Record<string,any>[],paths:string[]){
 const duration=compositionDuration(state),deliveryDuration=Math.ceil(duration/1000)*1000,args:string[]=[],filters:string[]=[`color=c=black:s=1280x720:r=24:d=${seconds(deliveryDuration)},format=rgba[base]`];
 const items=[...state.items].sort((a,b)=>state.tracks.findIndex(t=>t.id===a.track_id)-state.tracks.findIndex(t=>t.id===b.track_id));
 let base='base';const audio:string[]=[];
 for(const [index,item]of items.entries()){
  const source=sources.find(s=>s.id===item.artifact_id&&s.revision_id===item.artifact_revision_id),path=source?paths[sources.indexOf(source)]:undefined;
  if(!source||!path)throw new DomainError(409,'composition_source_missing');
  args.push('-protocol_whitelist','file,pipe');if(item.kind==='image')args.push('-loop','1','-framerate','24');args.push('-i',path);
  const length=seconds(item.duration_ticks),offset=seconds(item.source_in_tick),start=seconds(item.start_tick),end=seconds(item.start_tick+item.duration_ticks);
  if(item.kind!=='audio'){
   const fades=[item.fade_in_ticks?`fade=t=in:st=0:d=${seconds(item.fade_in_ticks)}:alpha=1`:null,item.fade_out_ticks?`fade=t=out:st=${seconds(item.duration_ticks-item.fade_out_ticks)}:d=${seconds(item.fade_out_ticks)}:alpha=1`:null].filter(Boolean);
   filters.push(`[${index}:v]trim=start=${offset}:duration=${length},setpts=PTS-STARTPTS,scale=1280:720:force_original_aspect_ratio=decrease:flags=lanczos,format=rgba,pad=1280:720:(ow-iw)/2:(oh-ih)/2:color=black@0,setsar=1,colorchannelmixer=aa=${item.opacity}${fades.length?','+fades.join(','):''},setpts=PTS+${start}/TB[v${index}]`);
   filters.push(`[${base}][v${index}]overlay=0:0:eof_action=pass:repeatlast=0:enable='gte(t,${start})*lt(t,${end})'[mix${index}]`);base=`mix${index}`;
  }
  const track=state.tracks.find(t=>t.id===item.track_id)!;
  if(!item.muted&&!track.muted&&(item.kind==='audio'||(item.kind==='video'&&item.native_audio&&source.metadata.has_audio))){
   const fades=[item.fade_in_ticks?`afade=t=in:st=0:d=${seconds(item.fade_in_ticks)}`:null,item.fade_out_ticks?`afade=t=out:st=${seconds(item.duration_ticks-item.fade_out_ticks)}:d=${seconds(item.fade_out_ticks)}`:null].filter(Boolean);
   filters.push(`[${index}:a]atrim=start=${offset}:duration=${length},asetpts=PTS-STARTPTS,aformat=sample_rates=48000:channel_layouts=stereo,volume=${10**(item.gain_db/20)}${fades.length?','+fades.join(','):''},adelay=${item.start_tick*2}S:all=1[a${index}]`);audio.push(`[a${index}]`);
  }
 }
 filters.push(`[${base}]format=yuv420p[outv]`);
 if(audio.length){filters.push(`anullsrc=r=48000:cl=stereo,atrim=duration=${seconds(deliveryDuration)}[silence]`);filters.push(`[silence]${audio.join('')}amix=inputs=${audio.length+1}:normalize=0:duration=first:dropout_transition=0[outa]`);}
 return {args,filter:filters.join(';'),audio:audio.length>0,frames:Math.ceil(duration/1000),duration_ticks:duration,delivery_duration_ticks:deliveryDuration};
}
export async function renderComposition(state:CompositionState,sources:Record<string,any>[],paths:string[],directory:string){
 const specification=compositionFilters(state,sources,paths),output=join(directory,'composition.mp4');
 const args=['-nostdin','-y','-v','error','-filter_complex_threads','1',...specification.args,'-filter_complex',specification.filter,'-map','[outv]',...(specification.audio?['-map','[outa]','-c:a','aac','-b:a','192k','-ar','48000']:['-an']),'-c:v','libx264','-preset','fast','-crf','18','-pix_fmt','yuv420p','-r','24','-frames:v',String(specification.frames),'-t',seconds(specification.delivery_duration_ticks),'-movflags','+faststart',output];
 await mediaProcess(process.env.FFMPEG_PATH??'ffmpeg',args,20*60_000);
 const measured=await probeFile(output);
 if(measured.width!==1280||measured.height!==720||measured.frame_count!==specification.frames||Math.abs(measured.duration_ticks-specification.duration_ticks)>1500)throw new DomainError(422,'composition_export_measurement_mismatch');
 return {bytes:await readFile(output),measured};
}
export class CompositionWorker{
 private timer:ReturnType<typeof setTimeout>|undefined;private stopped=false;private running=false;
 constructor(private db:postgres.Sql,private log:(event:object)=>void){}
 start(){this.schedule(0);}private schedule(ms:number){if(!this.stopped)this.timer=setTimeout(()=>void this.tick(),ms);}
 async stop(){this.stopped=true;clearTimeout(this.timer);while(this.running)await new Promise(r=>setTimeout(r,50));}
 private async tick(){if(this.stopped)return;this.running=true;try{const [job]=await this.db`select * from mw2_private.claim_job(ARRAY['composition.export']::text[])`;if(job)await this.run(job);}catch{this.log({event:'composition_tick_failed'});}finally{this.running=false;this.schedule(2000);}}
 async run(job:Record<string,any>){
  let directory:string|undefined;
  const heartbeat=setInterval(()=>void this.db`update mw2_private.jobs set lease_until=clock_timestamp()+interval '60 seconds' where id=${job.id} and lease_token=${job.lease_token} and status='running' and lease_until>clock_timestamp()`.catch(()=>{}),15_000);
  try{
   const snapshot=await this.db.begin(async tx=>{
    await assertCreativeJobFence(tx,job as any,'composition.export');
    const [operation]=await tx`select input_snapshot from operations where id=${job.operation_id}`;
    await tx`update operations set status='running',updated_at=now() where id=${job.operation_id}`;
    return operation!.input_snapshot;
   });
   const state=CompositionStateSchema.parse(snapshot.state);
   directory=await mkdtemp(join(tmpdir(),'mw2-media-composition-'));const paths:string[]=[];
   for(const [i,source]of snapshot.sources.entries()){
    const bytes=await downloadArtifactBytes(source.storage_path);if(createHash('sha256').update(bytes).digest('hex')!==source.content_hash)throw new DomainError(422,'composition_source_hash_mismatch');
    const path=join(directory,`source-${i}.${source.media_type.startsWith('image/')?'png':source.media_type.includes('webm')?'webm':'media'}`);await writeFile(path,bytes);paths.push(path);
   }
   this.log({event:'composition_render_started',operation_id:job.operation_id,composition_revision_id:snapshot.composition_revision_id});
   const output=await renderComposition(state,snapshot.sources,paths,directory);await ensureArtifactBucket();
   const stored=await uploadArtifactBytes(job.account_id,snapshot.artifact_id,snapshot.artifact_revision_id,'composition_export',output.bytes,'video/mp4','mp4');
   await this.db.begin(async tx=>{
    await assertCreativeJobFence(tx,job as any,'composition.export');
    const metadata={...output.measured,name:'Composition export',composition_revision_id:snapshot.composition_revision_id,requested_duration_ticks:snapshot.duration_ticks,renderer:'mw2-composition-1.0',preset:snapshot.preset};
    await tx`insert into media_artifacts(id,revision_id,account_id,project_id,production_id,media_kind,media_type,storage_path,content_hash,byte_length,width,height,metadata,provenance,operation_id) values(${snapshot.artifact_id},${snapshot.artifact_revision_id},${job.account_id},${snapshot.project_id},${snapshot.production_id},'composition_export','video/mp4',${stored.storage_path},${stored.content_hash},${stored.byte_length},1280,720,${tx.json(metadata)},${tx.json({source:'composition_revision',revision_id:snapshot.composition_revision_id,source_refs:snapshot.sources.map((s:any)=>({id:s.id,revision_id:s.revision_id,content_hash:s.content_hash})),state})},${job.operation_id}) on conflict(id) do nothing`;
    await tx`update operations set status='succeeded',result=${tx.json({artifact_id:snapshot.artifact_id,artifact_revision_id:snapshot.artifact_revision_id,content_hash:stored.content_hash,duration_ticks:output.measured.duration_ticks})},error_code=null,updated_at=now() where id=${job.operation_id} and status in ('queued','running','collecting','validating','publishing','recovering')`;
    await tx`update mw2_private.jobs set status='succeeded',lease_until=null,checkpoint=${tx.json({phase:'published',frames:output.measured.frame_count})} where id=${job.id}`;
   });this.log({event:'composition_export_published',operation_id:job.operation_id,artifact_id:snapshot.artifact_id,content_hash:stored.content_hash});
  }catch(error){const code=error instanceof DomainError?error.code:'composition_export_failed';await this.db.begin(async tx=>{const [lease]=await tx`select id from mw2_private.jobs where id=${job.id} and lease_token=${job.lease_token} and status='running' and lease_until>clock_timestamp() for update`;if(!lease)return;await tx`update mw2_private.jobs set status='failed',last_error_code=${code},lease_until=null where id=${job.id}`;await tx`update operations set status='failed',error_code=${code},updated_at=now() where id=${job.operation_id} and status in ('queued','running','collecting','validating','publishing','recovering')`;});this.log({event:'composition_export_failed',operation_id:job.operation_id,error_code:code});}
  finally{clearInterval(heartbeat);if(directory)await removeMediaScratch(directory);}
 }
}
