import {ExecutionError} from './provider.js';
export const MESHY_PROFILE={provider:'meshy',model:'meshy-7',model_status:'documented_deprecated_no_fallback',estimated_credits:30,texture_included:true,checked_at:'2026-09-19',source:'https://docs.meshy.ai/en/api/image-to-3d',pricing_source:'https://docs.meshy.ai/en/api/pricing',adapter_revision:'meshy-image-2026-09-19'} as const;
export const MESHY_RIG_PROFILE={provider:'meshy',operation:'rigging',estimated_credits:5,source:'https://docs.meshy.ai/en/api/rigging',pricing_source:'https://docs.meshy.ai/en/api/pricing',checked_at:'2026-09-19',supported_body_type:'standard_humanoid_biped',adapter_revision:'meshy-rigging-2026-09-19'} as const;
export type MeshyTask={id:string;status:'PENDING'|'IN_PROGRESS'|'SUCCEEDED'|'FAILED'|'CANCELED';progress?:number;consumed_credits?:number;model_urls?:{glb?:string};result?:{rigged_character_glb_url?:string;basic_animations?:Record<string,string>};task_error?:{message?:string};ai_model?:string};
export function buildMeshyRigRequest(sourceTaskId:string,heightMeters:number){
 if(!sourceTaskId||!Number.isFinite(heightMeters)||heightMeters<=0||heightMeters>10000)throw new ExecutionError('rigging_input_invalid');
 return {input_task_id:sourceTaskId,height_meters:heightMeters};
}
export async function meshyRequest(path:string,method='GET',body?:object){
 if(!process.env.MESHY_API_KEY)throw new ExecutionError('meshy_not_configured');
 const response=await fetch(`https://api.meshy.ai/openapi/v1/${path}`,{method,headers:{Authorization:`Bearer ${process.env.MESHY_API_KEY}`,'Content-Type':'application/json'},...(body?{body:JSON.stringify(body)}:{}),signal:AbortSignal.timeout(30_000),redirect:'error'});
 if(!response.ok){
  if(method==='POST'&&[400,401,402,403,404,422,429].includes(response.status))throw new ExecutionError(response.status===402?'meshy_insufficient_provider_credits':'meshy_request_rejected');
  throw new ExecutionError(method==='POST'?'submission_unknown':'meshy_poll_unavailable');
 }
 return response.json() as Promise<Record<string,any>>;
}
export const MESHY_MOTION_PROFILE={provider:'meshy',operation:'text_to_motion',source:'https://docs.meshy.ai/en/api/text-to-motion',paid_dispatch:'blocked_this_pass',checked_at:'2026-09-20'} as const;
export function meshyTextToMotionAdapter(prompt:string){
 if(!prompt.trim())throw new ExecutionError('meshy_motion_prompt_required');
 if(!process.env.MESHY_API_KEY)return {status:'unavailable' as const,code:'meshy_not_configured',paid_dispatch:false,profile:MESHY_MOTION_PROFILE};
 return {status:'unpaid_blocked' as const,code:'meshy_text_to_motion_not_dispatched',paid_dispatch:false,configured:true,profile:MESHY_MOTION_PROFILE};
}
export function buildMeshyRequest(imageDataUri:string,entityKind:string){
 if(!/^data:image\/png;base64,[A-Za-z0-9+/]+=*$/.test(imageDataUri))throw new ExecutionError('meshy_requires_single_clean_png');
 return {ai_model:'meshy-7',model_type:'standard',image_url:imageDataUri,should_texture:true,enable_pbr:true,should_remesh:true,target_polycount:30000,pose_mode:entityKind==='cast'?'a-pose':'',target_formats:['glb']};
}
export async function downloadMeshyGlb(url:string){
 const parsed=new URL(url);
 if(parsed.protocol!=='https:'||parsed.hostname!=='assets.meshy.ai'||parsed.username||parsed.password)throw new ExecutionError('meshy_asset_host_invalid');
 const response=await fetch(parsed,{signal:AbortSignal.timeout(90_000),redirect:'error'});
 if(!response.ok||!response.body)throw new ExecutionError('meshy_asset_download_failed');
 if(Number(response.headers.get('content-length')??0)>50_000_000)throw new ExecutionError('model_size_limit');
 const chunks:Buffer[]=[];let size=0;
 const reader=response.body.getReader();
 try{while(true){const {done,value}=await reader.read();if(done)break;size+=value.byteLength;if(size>50_000_000){await reader.cancel();throw new ExecutionError('model_size_limit');}chunks.push(Buffer.from(value));}}finally{reader.releaseLock();}
 return Buffer.concat(chunks);
}
