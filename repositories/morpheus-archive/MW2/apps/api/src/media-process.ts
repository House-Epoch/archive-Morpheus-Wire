import {spawn} from 'node:child_process';
import {mkdtemp,writeFile,rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join,resolve,dirname,basename} from 'node:path';
import {DomainError} from './core.js';
export function mediaProcess(command:string,args:string[],timeout=60_000):Promise<string>{
 return new Promise((resolve,reject)=>{
  const child=spawn(command,args,{windowsHide:true,stdio:['ignore','pipe','pipe']});let stdout='',stderr='';
  const timer=setTimeout(()=>{child.kill();reject(new DomainError(504,'media_processing_timeout'));},timeout);
  child.stdout.on('data',b=>{stdout+=String(b);if(stdout.length>2_000_000){child.kill();reject(new DomainError(422,'media_probe_output_limit'));}});
  child.stderr.on('data',b=>{stderr=(stderr+String(b)).slice(-4000);});
  child.on('error',()=>{clearTimeout(timer);reject(new DomainError(503,'media_tools_unavailable'));});
  child.on('close',code=>{clearTimeout(timer);code===0?resolve(stdout):reject(new DomainError(422,'media_decode_failed'));});
 });
}
export async function probeFile(path:string){
 const output=await mediaProcess(process.env.FFPROBE_PATH??'ffprobe',['-v','error','-protocol_whitelist','file,pipe','-show_format','-show_streams','-of','json',path]);
 const result=JSON.parse(output),video=result.streams.find((s:any)=>s.codec_type==='video'),audio=result.streams.find((s:any)=>s.codec_type==='audio');
 const duration=Number(result.format.duration??video?.duration??audio?.duration);
 if(!Number.isFinite(duration)||duration<=0||duration>86400)throw new DomainError(422,'media_duration_invalid');
 if(video&&!['h264','vp8','vp9','av1'].includes(video.codec_name))throw new DomainError(422,'preview_video_codec_unsupported');
 if(!video&&!audio)throw new DomainError(422,'media_stream_missing');
 if(video&&(video.width>4096||video.height>4096||video.width<=0||video.height<=0))throw new DomainError(422,'media_dimensions_unsupported');
 const format=String(result.format.format_name);
 const extension=format.includes('mov')?'mp4':format.includes('webm')||format.includes('matroska')?'webm':format==='mp3'?'mp3':format==='wav'?'wav':format==='flac'?'flac':null;
 if(!extension)throw new DomainError(422,'media_container_unsupported');
 const media_type=video?extension==='webm'?'video/webm':'video/mp4':extension==='mp3'?'audio/mpeg':extension==='wav'?'audio/wav':extension==='flac'?'audio/flac':extension==='webm'?'audio/webm':'audio/mp4';
 const videoDuration=Number(video?.duration);
 return {kind:video?'video':'audio',media_type,extension,width:video?.width??null,height:video?.height??null,duration_ticks:Math.floor(duration*24000),video_duration_ticks:video&&Number.isFinite(videoDuration)&&videoDuration>0?Math.floor(videoDuration*24000):null,has_audio:!!audio,frame_count:video?.nb_frames?Number(video.nb_frames):null,video_codec:video?.codec_name??null,audio_codec:audio?.codec_name??null,native_frame_rate:video?.avg_frame_rate??null,sample_rate:audio?.sample_rate??null};
}
export async function removeMediaScratch(directory:string){const target=resolve(directory);if(dirname(target)!==resolve(tmpdir())||!basename(target).startsWith('mw2-media-'))throw new Error('Refusing cleanup outside media scratch');await rm(target,{recursive:true,force:true});}
export async function probeMediaBytes(bytes:Buffer){
 const directory=await mkdtemp(join(tmpdir(),'mw2-media-import-'));
 try {const path=join(directory,'upload.bin');await writeFile(path,bytes);return await probeFile(path);}finally{await removeMediaScratch(directory);}
}
