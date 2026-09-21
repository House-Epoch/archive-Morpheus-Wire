import {z} from 'zod';
import {SEEDANCE_MODEL} from '@morpheus-wire/contracts';
import {ExecutionError} from './provider.js';
const MAX_VIDEO_BYTES=50_000_000;
async function readBounded(response:Response,code:string){
 if(!response.body)throw new ExecutionError(code);
 if(Number(response.headers.get('content-length')??0)>MAX_VIDEO_BYTES)throw new ExecutionError('video_output_size_limit');
 const reader=response.body.getReader(),chunks:Buffer[]=[];let size=0;
 try{while(true){const result=await reader.read();if(result.done)break;size+=result.value.byteLength;if(size>MAX_VIDEO_BYTES){await reader.cancel();throw new ExecutionError('video_output_size_limit');}chunks.push(Buffer.from(result.value));}}finally{reader.releaseLock();}
 return Buffer.concat(chunks);
}
/** Exact request shape for the pinned Seedance 2.0 Fast version. Reference inputs are Replicate file URLs uploaded for this operation. */
export const SeedanceSegmentRequestSchema=z.object({
 version:z.literal(SEEDANCE_MODEL.version),
 input:z.object({prompt:z.string().min(1).max(50000),reference_videos:z.array(z.string().url()).min(1).max(SEEDANCE_MODEL.limits.reference_videos_max),reference_images:z.array(z.string().url()).max(SEEDANCE_MODEL.limits.reference_images_max),duration:z.number().int().min(SEEDANCE_MODEL.limits.duration_seconds.min).max(SEEDANCE_MODEL.limits.duration_seconds.max),resolution:z.enum(['480p','720p']),aspect_ratio:z.enum(['16:9','4:3','1:1','3:4','9:16','21:9','9:21']),generate_audio:z.literal(true)}).strict(),
}).strict();
export function buildSeedanceSegmentRequest(input:unknown){return SeedanceSegmentRequestSchema.parse(input);}
function replicateHeaders(){if(!process.env.REPLICATE_API_TOKEN)throw new ExecutionError('replicate_not_configured');return {Authorization:`Bearer ${process.env.REPLICATE_API_TOKEN}`};}
/** Uploads one input file to Replicate's Files API so the model receives a URL scoped to this account. Files expire after 24 hours. Returns the served URL and Replicate's own checksum for evidence. */
export async function uploadReplicateFile(bytes:Buffer,mediaType:string,filename:string){
 const form=new FormData();form.append('content',new Blob([new Uint8Array(bytes)],{type:mediaType}),filename);
 const response=await fetch('https://api.replicate.com/v1/files',{method:'POST',headers:replicateHeaders(),body:form,redirect:'error',signal:AbortSignal.timeout(120000)});
 if(!response.ok)throw new ExecutionError('replicate_file_upload_failed');
 const file=await response.json() as Record<string,any>;
 if(typeof file.id!=='string'||typeof file.urls?.get!=='string')throw new ExecutionError('replicate_file_upload_failed');
 return {id:file.id,url:file.urls.get as string,sha256:file.checksums?.sha256 as string|undefined,size:file.size as number|undefined};
}
export async function replicateRequest(path:string,method:'GET'|'POST'='GET',body?:object){
 const response=await fetch(`https://api.replicate.com/v1/${path}`,{method,headers:{...replicateHeaders(),'Content-Type':'application/json'},...(body?{body:JSON.stringify(body)}:{}),redirect:'error',signal:AbortSignal.timeout(30000)});
 if(!response.ok){
  const detail=await response.text().catch(()=>'');
  if(method==='POST'&&[400,401,402,403,404,422,429].includes(response.status))throw new ExecutionError('replicate_request_rejected',{status:response.status,detail:detail.slice(0,2000)});
  throw new ExecutionError(method==='POST'?'submission_unknown':'replicate_poll_unavailable');
 }
 return response.json() as Promise<Record<string,any>>;
}
export async function downloadReplicateOutput(url:string){
 const parsed=new URL(url);if(parsed.protocol!=='https:'||!(parsed.hostname==='replicate.delivery'||parsed.hostname.endsWith('.replicate.delivery'))||parsed.username||parsed.password)throw new ExecutionError('replicate_output_host_invalid');
 const response=await fetch(parsed,{signal:AbortSignal.timeout(120000),redirect:'error'});
 if(!response.ok)throw new ExecutionError('replicate_output_download_failed');
 return readBounded(response,'replicate_output_download_failed');
}
export const XaiReferenceRequestSchema=z.object({model:z.literal('grok-imagine-video-1.5'),prompt:z.string().min(1).max(50000),reference_images:z.array(z.object({url:z.string().startsWith('data:image/')})).min(1).max(7),duration:z.number().int().min(1).max(15),resolution:z.literal('720p'),aspect_ratio:z.literal('16:9')}).strict();
export function buildXaiReferenceRequest(input:unknown){return XaiReferenceRequestSchema.parse(input);}
export function xaiReportedCost(usage:unknown){
 const ticks=usage&&typeof usage==='object'&&'cost_in_usd_ticks' in usage?usage.cost_in_usd_ticks:undefined;
 return typeof ticks==='number'&&Number.isSafeInteger(ticks)&&ticks>=0?ticks/1e10:null;
}
export async function xaiVideoRequest(path:string,method:'GET'|'POST'='GET',body?:object){
 if(!process.env.XAI_API_KEY)throw new ExecutionError('xai_not_configured');
 const response=await fetch(`https://api.x.ai/v1/videos/${path}`,{method,headers:{Authorization:`Bearer ${process.env.XAI_API_KEY}`,'Content-Type':'application/json'},...(body?{body:JSON.stringify(body)}:{}),redirect:'error',signal:AbortSignal.timeout(30000)});
 if(!response.ok){if(method==='POST'&&[400,401,402,403,404,422,429].includes(response.status))throw new ExecutionError('xai_request_rejected');throw new ExecutionError(method==='POST'?'submission_unknown':'xai_poll_unavailable');}
 return response.json() as Promise<Record<string,any>>;
}
export async function downloadXaiVideo(url:string){
 const parsed=new URL(url);if(parsed.protocol!=='https:'||parsed.hostname!=='vidgen.x.ai'||parsed.username||parsed.password)throw new ExecutionError('xai_output_host_invalid');
 const response=await fetch(parsed,{signal:AbortSignal.timeout(90000),redirect:'error'});
 if(!response.ok||!response.body)throw new ExecutionError('xai_output_download_failed');
 if(Number(response.headers.get('content-length')??0)>50_000_000)throw new ExecutionError('video_output_size_limit');
 const reader=response.body.getReader(),chunks:Buffer[]=[];let size=0;
 try{while(true){const result=await reader.read();if(result.done)break;size+=result.value.byteLength;if(size>50_000_000){await reader.cancel();throw new ExecutionError('video_output_size_limit');}chunks.push(Buffer.from(result.value));}}finally{reader.releaseLock();}
 return Buffer.concat(chunks);
}
