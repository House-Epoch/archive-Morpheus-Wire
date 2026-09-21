import OpenAI,{toFile} from 'openai';
import type {ImagesResponse} from 'openai/resources/images';
import type postgres from 'postgres';
import {createHash} from 'node:crypto';
import {DomainError} from './core.js';
import {imagePricing,imageUsageEstimate} from './reference-provider.js';
import {mediaStorage,downloadArtifactBytes,inspectStillImage,uploadArtifactBytes} from './media-storage.js';
export type ComicInput={kind:'moment'|'reference';id:string;revision_id:string;entry_id?:string;event_id?:string|null;dialogue_associations?:{dialogue_id:string;dialogue_revision_id:string}[];artifact_id?:string;artifact_revision_id?:string;storage_path:string;content_hash:string;label:string};
export type ComicSnapshot={project_id:string;production_id:string;comic_plan_id:string;plan_revision_id:string;storyboard_revision_id:string;style_revision_id:string;actor_user_id:string;model:'gpt-image-2';size:'1152x1536'|'1024x1536';quality:'low'|'medium'|'high';prompt:string;request_hash:string;max_cost_usd:number;inputs:ComicInput[];artifact_id:string;artifact_revision_id:string;page_id:string;page_revision_id:string;snapshot_policy:'export_pinned_revision'};
type Context={db:postgres.Sql;accountId:string;operationId:string;snapshot:ComicSnapshot;fence:(tx:postgres.TransactionSql)=>Promise<void>};
export async function generateComicPage(ctx:Context){
 const s=ctx.snapshot;
 const [prior]=await ctx.db`select * from mw2_private.provider_calls where operation_id=${ctx.operationId} and stage='comic_page'`;
 if(prior){
  if(prior.request_hash!==s.request_hash)throw new DomainError(409,'comic_checkpoint_changed');
  if(prior.status==='completed'&&prior.response?.artifact){if(prior.estimated_cost_usd===null)throw new DomainError(409,'provider_usage_missing');return prior.response as Awaited<ReturnType<typeof persist>>;}
  if(prior.status==='completed'&&typeof prior.response?.raw_b64==='string')return persist(ctx,prior.id,prior.response.raw_b64,prior.estimated_cost_usd);
  throw new DomainError(409,prior.status==='failed'?'provider_request_rejected':prior.status==='completed'?'provider_output_recovery_unavailable':'submission_unknown');
 }
 if(s.inputs.length<1||s.inputs.length>10)throw new DomainError(422,'comic_input_count_invalid');
 const images:Awaited<ReturnType<typeof toFile>>[]=[];let totalBytes=0;
 for(const [index,input] of s.inputs.entries()){
  let bytes:Buffer;
  if(input.kind==='moment'){const result=await mediaStorage().from('mw2-captures').download(input.storage_path);if(result.error)throw new DomainError(503,'comic_moment_unavailable');bytes=Buffer.from(await result.data.arrayBuffer());}
  else bytes=await downloadArtifactBytes(input.storage_path);
  if(createHash('sha256').update(bytes).digest('hex')!==input.content_hash)throw new DomainError(409,'comic_input_hash_mismatch');
  const info=await inspectStillImage(bytes);totalBytes+=bytes.length;if(totalBytes>40_000_000)throw new DomainError(422,'comic_input_size_limit');
  images.push(await toFile(bytes,`${String(index+1).padStart(2,'0')}-${input.kind}.${info.extension}`,{type:info.media_type}));
 }
 const call=await ctx.db.begin(async tx=>{await ctx.fence(tx);const [row]=await tx`insert into mw2_private.provider_calls(account_id,operation_id,stage,provider,model,request_hash,status,pricing_evidence) values(${ctx.accountId},${ctx.operationId},'comic_page','openai','gpt-image-2',${s.request_hash},'dispatching',${tx.json(imagePricing)}) returning id`;return row!;});
 const client=new OpenAI({apiKey:process.env.OPENAI_API_KEY,maxRetries:0,timeout:300_000});
 let response:ImagesResponse&{_request_id?:string|null};
 try{response=await client.images.edit({model:'gpt-image-2',image:images,prompt:s.prompt,n:1,size:s.size,quality:s.quality,output_format:'png',background:'opaque'});}
 catch(error){const rejected=error instanceof OpenAI.APIError&&!!error.status&&[400,401,403,404,422,429].includes(error.status);await ctx.db`update mw2_private.provider_calls set status=${rejected?'failed':'submission_unknown'} where id=${call.id}`;throw new DomainError(409,rejected?'provider_request_rejected':'submission_unknown');}
 const estimate=imageUsageEstimate(response.usage),raw=response.data?.length===1?response.data[0]?.b64_json:null;
 // Real raw output and usage survive validation or lease failure, without reissuing a paid request.
 await ctx.db`update mw2_private.provider_calls set status='completed',provider_request_id=${response._request_id??null},response=${ctx.db.json({created:response.created,output_count:response.data?.length??0,raw_b64:raw??null})},usage=${response.usage?ctx.db.json(response.usage as unknown as postgres.JSONValue):null},estimated_cost_usd=${estimate} where id=${call.id}`;
 if(!raw)throw new DomainError(422,'comic_provider_output_count_invalid');
 return persist(ctx,call.id,raw,estimate);
}
async function persist(ctx:Context,callId:string,base64:string,estimate:unknown){
 const s=ctx.snapshot,bytes=Buffer.from(base64,'base64'),info=await inspectStillImage(bytes),[width,height]=s.size.split('x').map(Number);
 if(info.media_type!=='image/png'||info.width!==width||info.height!==height)throw new DomainError(422,'comic_provider_dimensions_invalid');
 const stored=await uploadArtifactBytes(ctx.accountId,s.artifact_id,s.artifact_revision_id,'comic_art',bytes,'image/png','png');
 const output={artifact:{...stored,width:info.width,height:info.height},validation:{decoded:true,expected_dimensions:true,exact_output_count:true,input_image_count:s.inputs.length,model:s.model,layout_review_required:true,lettering_review_required:true,output_has_no_lettering:'human_review_required'}};
 await ctx.db`update mw2_private.provider_calls set response=${ctx.db.json(output)} where id=${callId}`;
 if(estimate===null)throw new DomainError(409,'provider_usage_missing');return output;
}
