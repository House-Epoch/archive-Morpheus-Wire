import OpenAI from 'openai';
import { zodTextFormat } from 'openai/helpers/zod';
import type { z } from 'zod';
import { createHash } from 'node:crypto';
import type postgres from 'postgres';

// Dated standard-service token tariff. This is an estimate, not an invoice.
export const textPricing = {model:'gpt-5.4',input:2.5,cached:0.25,output:15,per:1_000_000,
 source:'https://developers.openai.com/api/docs/models/gpt-5.4',checked_at:'2026-09-19',evidence_status:'estimated_from_reported_usage'};
export function estimateTextCost(usage:{input_tokens:number;output_tokens:number;input_tokens_details?:{cached_tokens?:number}}) {
 const cached=Math.min(usage.input_tokens,usage.input_tokens_details?.cached_tokens??0);
 return ((usage.input_tokens-cached)*textPricing.input+cached*textPricing.cached+usage.output_tokens*textPricing.output)/textPricing.per;
}
export class ExecutionError extends Error {constructor(public code:string,public detail?:Record<string,unknown>){super(code);}}
export type ProviderContext={db:postgres.Sql;accountId:string;operationId:string;model:string;maxCost:number;fence:(tx:postgres.TransactionSql)=>Promise<void>};
export async function assertTextCallAllowance(tx:postgres.TransactionSql,ctx:Pick<ProviderContext,'accountId'|'operationId'|'maxCost'>,upper:number){
 const [used]=await tx`select coalesce(sum(estimated_cost_usd),0)::float8 as cost,count(*) filter(where status in('dispatching','submission_unknown') or(status='completed' and estimated_cost_usd is null))::int as unknown from mw2_private.provider_calls where operation_id=${ctx.operationId}`;
 if(Number(used?.unknown??0)>0)throw new ExecutionError('cost_reconciliation_required');
 const [reservation]=await tx`select held_usd::float8,accounted_estimate_usd::float8 from mw2_private.provider_reservations where account_id=${ctx.accountId} and operation_id=${ctx.operationId} for update`;
 if(!reservation)throw new ExecutionError('provider_reservation_missing');
 const [budget]=await tx`select held_usd::float8 from mw2_private.provider_budgets where account_id=${ctx.accountId} for update`;
 const cost=Number(used?.cost??0),unaccounted=Math.max(0,cost-Number(reservation.accounted_estimate_usd));
 if(cost+upper>ctx.maxCost+1e-9||Number(reservation.held_usd)+1e-9<unaccounted+upper||!budget||Number(budget.held_usd)+1e-9<Number(reservation.held_usd))throw new ExecutionError('operation_budget_exhausted');
}

/** Tokens reserved per attached image in the pre-dispatch upper bound (high-detail 1280x720 is well under this). */
const IMAGE_TOKEN_UPPER=2500;
export type CallImage={media_type:'image/png'|'image/jpeg'|'image/webp';base64:string};
/**
 * One bounded reasoning call. Images, when present, are attached to the same user turn so Astra can look at
 * actual renders or captures; they are hashed into the checkpoint like any other input.
 */
export async function textCall<T>(ctx:ProviderContext,stage:string,instructions:string,input:string,maxOutput:number,schema?:z.ZodType<T>,images:CallImage[]=[]):Promise<string>{
 if(ctx.model!==textPricing.model)throw new ExecutionError('model_pricing_not_verified');
 if(images.length>4)throw new ExecutionError('too_many_call_images');
 const format=schema?zodTextFormat(schema,stage):undefined;
 const content=images.length?[{role:'user' as const,content:[{type:'input_text' as const,text:input},...images.map(image=>({type:'input_image' as const,image_url:`data:${image.media_type};base64,${image.base64}`,detail:'high' as const}))]}]:input;
 const request={model:ctx.model,instructions,input:content,max_output_tokens:maxOutput,store:false,service_tier:'default' as const,
  reasoning:{effort:'low' as const},...(format?{text:{format}}:{})};
 const hash=createHash('sha256').update(JSON.stringify(request)).digest('hex');
 const dispatch=await ctx.db.begin(async tx=>{
  await ctx.fence(tx);
  const [prior]=await tx`select * from mw2_private.provider_calls where operation_id=${ctx.operationId} and stage=${stage} for update`;
  if(prior){
   if(prior.request_hash!==hash)throw new ExecutionError('provider_checkpoint_changed');
   if(prior.status==='completed'){
    if(prior.response?.status!=='completed')throw new ExecutionError('provider_output_incomplete');
    if(prior.estimated_cost_usd===null)throw new ExecutionError('provider_usage_missing');
    if(!prior.response?.text)throw new ExecutionError('provider_output_empty');
    return {prior};
   }
   throw new ExecutionError(prior.status==='failed'?'provider_request_rejected':'submission_unknown');
  }
  // UTF-8 bytes are a conservative upper bound on text tokens for this bounded request.
  const textRequest={...request,input:images.length?input:request.input};
  const upper=((Buffer.byteLength(JSON.stringify(textRequest),'utf8')+images.length*IMAGE_TOKEN_UPPER)*textPricing.input+maxOutput*textPricing.output)/textPricing.per;
  await assertTextCallAllowance(tx,ctx,upper);
  const [call]=await tx`insert into mw2_private.provider_calls(account_id,operation_id,stage,provider,model,request_hash,status,pricing_evidence)
    values(${ctx.accountId},${ctx.operationId},${stage},'openai',${ctx.model},${hash},'dispatching',${tx.json(textPricing)}) returning id`;
  return {callId:call!.id};
 });
 if('prior' in dispatch&&dispatch.prior)return String(dispatch.prior.response.text);
 const client=new OpenAI({apiKey:process.env.OPENAI_API_KEY,maxRetries:0,timeout:180_000});
 let response:Awaited<ReturnType<typeof client.responses.create>>;
 try {
  response=await client.responses.create(request);
 } catch(error){
  // No automatic retry after a possibly accepted paid request.
  const rejected=error instanceof OpenAI.APIError&&!!error.status&&[400,401,403,404,422,429].includes(error.status);
  await ctx.db`update mw2_private.provider_calls set status=${rejected?'failed':'submission_unknown'} where id=${dispatch.callId}`;
  throw new ExecutionError(rejected?'provider_request_rejected':'submission_unknown');
 }
 if(!('output_text' in response))throw new ExecutionError('provider_response_invalid');
 const usage=response.usage;
 const estimate=usage?estimateTextCost(usage):null;
 // Evidence ingestion is allowed after lease loss; domain publication is separately fenced.
 await ctx.db`update mw2_private.provider_calls set status='completed',provider_request_id=${response._request_id??null},provider_response_id=${response.id},
  response=${ctx.db.json({text:response.output_text,status:response.status})},usage=${usage?ctx.db.json(usage as unknown as postgres.JSONValue):null},estimated_cost_usd=${estimate}
  where id=${dispatch.callId}`;
 if(response.status!=='completed')throw new ExecutionError('provider_output_incomplete');
 if(!usage)throw new ExecutionError('provider_usage_missing');
 if(!response.output_text)throw new ExecutionError('provider_output_empty');
 return response.output_text;
}
