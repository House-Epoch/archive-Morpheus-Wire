import crypto from 'node:crypto';
import {createBoundedQualificationContext} from './bounded-context.mjs';

export const GPT_QUALIFICATION_POLICY = Object.freeze({
  model:'gpt-6-luna',reasoningEffort:'high',serviceTier:'default',
  payloadByteLimit:60000,protocolTokenAllowance:4096,maxOutputTokens:1200,
  conservativeInputUsdPerMillion:0.30,conservativeOutputUsdPerMillion:1.15,
  maxSessions:9,maxCallsPerSession:12,maxTotalCalls:108,capMicroUsd:3000000,
  pricingSource:'https://developers.openai.com/api/docs/models/gpt-6-luna',
});
const SAFE_TOOLS=new Set(['catalog.list','skills.discover','skills.read','story.inspect','story.patchTimePoint']);

export function qualificationBudgetProof() {
  const p=GPT_QUALIFICATION_POLICY;
  const maxReservationPerCallMicroUsd=Math.ceil((p.payloadByteLimit+p.protocolTokenAllowance)*p.conservativeInputUsdPerMillion
    +p.maxOutputTokens*p.conservativeOutputUsdPerMillion);
  return {policy:p,maxReservationPerCallMicroUsd,maxCampaignReservationMicroUsd:maxReservationPerCallMicroUsd*p.maxTotalCalls,
    belowApprovedCap:maxReservationPerCallMicroUsd*p.maxTotalCalls<=p.capMicroUsd,
    assumptions:['UTF-8 request bytes plus4096 conservatively bound input tokens and function protocol overhead.',
      'The provider honors max_output_tokens including hidden reasoning, model and Standard/default service tier.',
      'Rates conservatively cover approved Standard input/cache-write/long-context/regional rates; Fast/native paid tools are disabled.',
      'Reservations are durable before send; unknown outcomes keep their full reservation. Observed usage is not an invoice.']};
}

/** Operator-owned credential gateway. A model seat receives next(), never the key or ledger.
 * This factory makes no request; only an explicitly constructed seat.next() can send.
 */
export function createGptQualificationSeatFactory({budget,getApiKey,fetchImpl=globalThis.fetch,onEvent=async()=>{}}={}) {
  if (!budget || !['reserve','settle','uncertain','snapshot'].every(k=>typeof budget[k]==='function')
    || typeof getApiKey!=='function' || typeof fetchImpl!=='function') throw new Error('Durable shared budget and operator credential resolver required');
  const usedSessions=new Set();
  return async function createSeat({sessionId,profile}={}) {
    if (!sessionId || usedSessions.has(sessionId) || usedSessions.size>=9) throw new Error('Each of the nine cold sessions may be created once');
    usedSessions.add(sessionId);
    const context=createBoundedQualificationContext({sessionId,profile,onObservation:onEvent});
    let turn=0,failed=false;
    return {async next({messages,tools,maxOutputTokens,signal}) {
      if(failed)throw new Error('This GPT session failed; no paid retry is permitted');
      if (++turn>12) throw new Error('GPT seat call cap reached; no paid retry');
      if (maxOutputTokens!==1200) throw new Error('GPT qualification output cap is fixed at1200 including reasoning');
      const aliases=new Map();
      for(const tool of tools){
        if(!SAFE_TOOLS.has(tool.name))throw new Error('Only scoped safe public qualification tools are allowed');
        aliases.set(tool.name.replaceAll('.','_'),tool);
      }
      if(aliases.size!==tools.length)throw new Error('Duplicate public tool aliases');
      await context.ingest(messages);
      const baseBody={model:'gpt-6-luna',reasoning:{effort:'high'},service_tier:'default',
        max_output_tokens:1200,parallel_tool_calls:false,store:false,include:['reasoning.encrypted_content'],
        tools:[...aliases].map(([name,tool])=>({type:'function',name,description:tool.description,parameters:tool.inputSchema,strict:false}))};
      const prepared=context.prepare(baseBody,GPT_QUALIFICATION_POLICY.payloadByteLimit);
      const {serialized,payloadBytes}=prepared;
      if(payloadBytes>60000)throw new Error('GPT request exceeds the approved60000-byte cap; no call sent');
      const inputTokenBound=payloadBytes+4096;
      const reservedMicroUsd=Math.ceil(inputTokenBound*0.30+1200*1.15);
      const requestId='gptq_'+crypto.randomUUID();
      const permit=await budget.reserve({sessionId,requestId,reservedMicros:reservedMicroUsd,maxInputTokens:inputTokenBound,maxOutputTokens:1200});
      if(permit.dispatchAllowed!==true)throw new Error('Existing reservation does not authorize another provider dispatch');
      let settled=false;
      try {
        await onEvent({type:'model_reserved',sessionId,profile,turn,requestId,payloadBytes,inputTokenBound,reservedMicroUsd,context:prepared.metadata});
        const key=await getApiKey();if(typeof key!=='string'||!key.trim())throw new Error('Operator OpenAI credential is unavailable');
        await onEvent({type:'model_send_started',sessionId,profile,turn,requestId});
        const response=await fetchImpl('https://api.openai.com/v1/responses',{method:'POST',redirect:'error',signal,
          headers:{authorization:'Bearer '+key,'content-type':'application/json','x-client-request-id':requestId},body:serialized});
        const providerRequestId=response.headers?.get?.('x-request-id') ?? null;
        if(!response.ok){const error=await response.json().catch(()=>({}));throw Object.assign(new Error('OpenAI HTTP '+response.status+' '+String(error.error?.code ?? 'unknown')),
          {code:'gpt_http_'+response.status,httpStatus:response.status,providerRequestId});}
        const reply=await response.json(),usage=reply.usage;
        if(!usage||!Number.isInteger(usage.input_tokens)||!Number.isInteger(usage.output_tokens)||usage.input_tokens<0||usage.output_tokens<0)
          throw Object.assign(new Error('OpenAI usage is absent; full reservation retained'),{code:'gpt_usage_uncertain'});
        if(usage.input_tokens>inputTokenBound||usage.output_tokens>1200)
          throw Object.assign(new Error('Observed provider usage exceeded the approved conservative bound; stop campaign'),{code:'gpt_budget_bound_exceeded'});
        const observedMicroUsd=Math.ceil(usage.input_tokens*0.30+usage.output_tokens*1.15);
        await budget.settle({requestId,observedMicros:observedMicroUsd,usage});settled=true;
        // Opaque native reasoning is retained only with this seat's newest
        // complete exchange. Old exchanges are checkpointed without it.
        const text=(reply.output ?? []).filter(item=>item.type==='message').flatMap(item=>item.content ?? []).filter(item=>item.type==='output_text').map(item=>item.text).join('\n');
        const calls=(reply.output ?? []).filter(item=>item.type==='function_call');
        const toolCalls=calls.map(item=>{
          const tool=aliases.get(item.name);if(!tool)throw new Error('GPT returned an unadvertised tool');
          const args=JSON.parse(item.arguments);if(!args||typeof args!=='object'||Array.isArray(args))throw Object.assign(new Error('GPT function arguments must be a JSON object'),{code:'gpt_function_arguments_invalid'});
          return {id:item.call_id,name:tool.name,arguments:args};
        });
        context.acceptResponse({reply,toolCalls,providerRequestId,text});
        const cached=Number(usage.input_tokens_details?.cached_tokens ?? 0);
        const standardUpperEstimateMicroUsd=Math.ceil(Math.max(0,usage.input_tokens-cached)*0.125+cached*0.01+usage.output_tokens*0.50);
        await onEvent({type:'model_observed',sessionId,profile,turn,requestId,providerRequestId,responseId:reply.id,
          actualModel:reply.model,status:reply.status,serviceTier:reply.service_tier ?? null,usage,
          reservedMicroUsd,observedConservativeMicroUsd:observedMicroUsd,standardUpperEstimateMicroUsd,
          text,toolNames:toolCalls.map(item=>item.name),nativeCalls:toolCalls.map(item=>({callId:item.id,operation:item.name,arguments:item.arguments}))});
        return {text,toolCalls,usage};
      }catch(error){
        failed=true;
        if(!settled&&!error.code)error.code='gpt_request_uncertain';
        if(!settled)await budget.uncertain({requestId,reason:error.code ?? error.name ?? 'unknown'});
        await onEvent({type:'model_failed',sessionId,profile,turn,requestId,code:error.code ?? error.name,
          message:error.message,fullReservationRetained:!settled});
        throw error;
      }
    }};
  };
}
