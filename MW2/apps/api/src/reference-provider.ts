import OpenAI,{toFile} from 'openai';
import type {ImagesResponse} from 'openai/resources/images';
import {createHash} from 'node:crypto';
import type postgres from 'postgres';
import {ExecutionError} from './provider.js';
import {downloadArtifactBytes,inspectStillImage,uploadArtifactBytes} from './media-storage.js';
export const imagePricing={model:'gpt-image-2',text_input_per_million:5,image_input_per_million:8,image_output_per_million:30,checked_at:'2026-09-19',source:'https://developers.openai.com/api/docs/pricing#image-generation',estimate_status:'reported_usage_estimate_not_invoice'};
export function referenceEstimate(prompt:string,quality:'low'|'medium'|'high',hasImage:boolean,size='1024x1024'){
 const [width,height]=size.split('x').map(Number);
 const output={low:0.006,medium:0.053,high:0.211}[quality]*width!*height!/1048576;
 return {image_output_estimate_usd:output,conservative_text_estimate_usd:Buffer.byteLength(prompt,'utf8')*5/1_000_000,
  image_output_estimate_method:size==='1024x1024'?'documented_square_price':'area_scaled_square_price_estimate',
  reserve_recommended_usd:Math.ceil((output+Buffer.byteLength(prompt,'utf8')*5/1_000_000+(hasImage?0.25:0)+0.2)*100)/100};
}
export function imageUsageEstimate(usage:ImagesResponse.Usage|undefined):number|null{
 if(!usage||!usage.input_tokens_details||![usage.input_tokens_details.text_tokens,usage.input_tokens_details.image_tokens,usage.output_tokens].every(value=>Number.isFinite(value)&&value>=0))return null;
 // Cached usage is not itemized by this SDK response contract; using uncached
 // rates is conservative and is never presented as the provider invoice.
 return (usage.input_tokens_details.text_tokens*5+usage.input_tokens_details.image_tokens*8+usage.output_tokens*30)/1_000_000;
}
export type ImageSize='1024x1024'|'1152x2048'|'1536x1024'|'1024x1536';
/** What one bounded gpt-image-2 call needs; reference plates, hero images and story covers all share it. */
export type ImageGenerationSnapshot={project_id:string;model:'gpt-image-2';size:ImageSize;quality:'low'|'medium'|'high';prompt:string;request_hash:string;kind:'root'|'age'|'state'|'hero'|'cover';parent_artifact_id:string|null;artifact_id:string;artifact_revision_id:string};
export type ReferenceSnapshot=ImageGenerationSnapshot&{entity_id:string;entity_revision_id:string;style_revision_id:string;reference_plan_id:string;plan_revision_id:string;actor_user_id:string;size:'1024x1024'|'1152x2048'|'1536x1024';max_cost_usd:number;kind:'root'|'age'|'state'|'hero';branch_label:string;parent_reference_id:string|null;parent_revision_id:string|null;root_reference_id:string|null;reference_image_id:string};
type ProviderContext={db:postgres.Sql;accountId:string;operationId:string;snapshot:ImageGenerationSnapshot;fence:(tx:postgres.TransactionSql)=>Promise<void>;stage?:string;role?:string};
export async function generateReference(ctx:ProviderContext){
 const s=ctx.snapshot,stage=ctx.stage??'reference_image';
 const [previous]=await ctx.db`select * from mw2_private.provider_calls where operation_id=${ctx.operationId} and stage=${stage}`;
 if(previous){
  if(previous.request_hash!==s.request_hash)throw new ExecutionError('reference_checkpoint_changed');
  if(previous.status==='completed'&&previous.response?.artifact){
   if(previous.estimated_cost_usd===null)throw new ExecutionError('provider_usage_missing');
   return previous.response as {artifact:{storage_path:string;content_hash:string;byte_length:number;media_type:string;width:number;height:number};validation:object};
  }
  if(previous.status==='completed'&&typeof previous.response?.raw_b64==='string')return persistReferenceOutput(ctx,previous.id,previous.response.raw_b64,previous.estimated_cost_usd);
  if(previous.status==='completed')throw new ExecutionError('provider_image_output_recovery_unavailable');
  throw new ExecutionError(previous.status==='failed'?'provider_request_rejected':'submission_unknown');
 }
 let image:Awaited<ReturnType<typeof toFile>>|undefined;
 if(s.parent_artifact_id){
  const [artifact]=await ctx.db`select storage_path,content_hash from media_artifacts where id=${s.parent_artifact_id} and account_id=${ctx.accountId} and project_id=${s.project_id}`;
  if(!artifact)throw new ExecutionError('reference_input_missing');
  const bytes=await downloadArtifactBytes(artifact.storage_path);
  if(createHash('sha256').update(bytes).digest('hex')!==artifact.content_hash)throw new ExecutionError('reference_input_hash_mismatch');
  await inspectStillImage(bytes);image=await toFile(bytes,'reference.png',{type:'image/png'});
 }
 // Root plates and covers are text-only; age, state and hero images edit exactly one selected input image.
 if((s.kind==='root'||s.kind==='cover')!==!image)throw new ExecutionError('reference_input_contract_invalid');
 const call=await ctx.db.begin(async tx=>{
  await ctx.fence(tx);
  const [row]=await tx`insert into mw2_private.provider_calls(account_id,operation_id,stage,provider,model,request_hash,status,pricing_evidence) values(${ctx.accountId},${ctx.operationId},${stage},'openai',${s.model},${s.request_hash},'dispatching',${tx.json(imagePricing)}) returning id`;
  return row!;
 });
 const client=new OpenAI({apiKey:process.env.OPENAI_API_KEY,maxRetries:0,timeout:300_000});
 const request={model:s.model,prompt:s.prompt,n:1,size:s.size,quality:s.quality,output_format:'png' as const,background:'opaque' as const};
 let response:ImagesResponse&{_request_id?:string|null};
 try{response=image?await client.images.edit({...request,image}):await client.images.generate(request);}
 catch(error){
  const rejected=error instanceof OpenAI.APIError&&!!error.status&&[400,401,403,404,422,429].includes(error.status);
  await ctx.db`update mw2_private.provider_calls set status=${rejected?'failed':'submission_unknown'} where id=${call.id}`;
  throw new ExecutionError(rejected?'provider_request_rejected':'submission_unknown');
 }
 const estimate=imageUsageEstimate(response.usage);
 // Record received usage immediately, even if bytes later fail validation or a lease is lost.
 await ctx.db`update mw2_private.provider_calls set status='completed',provider_request_id=${response._request_id??null},response=${ctx.db.json({created:response.created,output_count:response.data?.length??0,raw_b64:response.data?.length===1?response.data[0]?.b64_json??null:null})},usage=${response.usage?ctx.db.json(response.usage as unknown as postgres.JSONValue):null},estimated_cost_usd=${estimate} where id=${call.id}`;
 if(response.data?.length!==1||!response.data[0]?.b64_json)throw new ExecutionError('provider_image_output_invalid');
 return persistReferenceOutput(ctx,call.id,response.data[0].b64_json,estimate);
}
async function persistReferenceOutput(ctx:ProviderContext,callId:string,base64:string,estimate:unknown){
 const s=ctx.snapshot;
 const bytes=Buffer.from(base64,'base64'),info=await inspectStillImage(bytes);
 const [width,height]=s.size.split('x').map(Number);
 if(info.media_type!=='image/png'||info.width!==width||info.height!==height)throw new ExecutionError('provider_image_dimensions_invalid');
 const stored=await uploadArtifactBytes(ctx.accountId,s.artifact_id,s.artifact_revision_id,ctx.role??'reference',bytes,'image/png','png');
 const result={artifact:{...stored,width:info.width,height:info.height},validation:{decoded:true,expected_dimensions:true,exact_output_count:true,clean_reference_semantics:'requires_reference_review',model:s.model,input_image_count:s.parent_artifact_id?1:0}};
 await ctx.db`update mw2_private.provider_calls set response=${ctx.db.json(result)} where id=${callId}`;
 if(estimate===null)throw new ExecutionError('provider_usage_missing');
 return result;
}
