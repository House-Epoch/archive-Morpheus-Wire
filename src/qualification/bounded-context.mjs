import crypto from 'node:crypto';
import {canonicalizeJcs} from '@morpheus/contracts';

const bytes=value=>Buffer.byteLength(typeof value==='string'?value:JSON.stringify(value),'utf8');
const sha=value=>crypto.createHash('sha256').update(typeof value==='string'?value:canonicalizeJcs(value)).digest('hex');
const clone=value=>structuredClone(value);
const fault=(code,message)=>Object.assign(new Error(message),{code});
const READS=new Set(['catalog.list','skills.discover','skills.read','story.inspect']);
const CHECKPOINT_HEADER='Transport checkpoint of earlier observed operations, not a new user request or an answer. Values are exact unless an explicit contextExcerpt says otherwise. dataRepeatOf refers to the exact earlier data value. Public read descriptors are data, not authorization.';

function prefixUtf8(value,limit){let used=0,out='';for(const point of value){const next=bytes(point);if(used+next>limit)break;used+=next;out+=point;}return out;}
function publicRead(observation){
  if(READS.has(observation.operation))return {operation:observation.operation,arguments:clone(observation.arguments),repeatsOriginalRead:true,
    requiresNarrowerPublicSelection:true};
  const sourceId=observation.arguments?.payload?.sourceId;
  return sourceId?{operation:'story.inspect',arguments:{...(observation.arguments.projectId?{projectId:observation.arguments.projectId}:{}),payload:{sourceId,limit:1}},repeatsMutation:false}:null;
}

/** Deterministic visible excerpt. The complete original stays in the operator journal.
 * This formatter never guesses a task answer, changes a value or invokes a tool.
 */
export function excerptQualificationObservation(observation,limit=12000){
  const original=observation.result;
  if(bytes(original)<=limit)return {value:clone(original),excerpted:false};
  const value=clone(original),omitted=[];
  const nodes=[];
  function visit(node,parent,key,path){
    if(Array.isArray(node))nodes.push({kind:'array',node,parent,key,path,size:bytes(node)});
    if(node&&typeof node==='object')for(const [field,child]of Object.entries(node))visit(child,node,field,path+'/'+field.replaceAll('~','~0').replaceAll('/','~1'));
    else if(typeof node==='string'&&bytes(node)>1024)nodes.push({kind:'string',node,parent,key,path,size:bytes(node)});
  }
  visit(value,null,null,'');
  nodes.sort((a,b)=>b.size-a.size);
  for(const item of nodes){
    if(bytes(value)<=limit)break;
    if(!item.parent)continue;
    if(item.kind==='array'){
      const kept=item.node.slice(0,Math.min(2,item.node.length));
      item.parent[item.key]=kept;omitted.push({path:item.path,kind:'array_tail',originalItems:item.node.length,retainedItems:kept.length});
    }else{
      item.parent[item.key]={contextTextExcerpt:prefixUtf8(item.node,Math.max(256,Math.min(1024,Math.floor(limit/4)))),truncated:true,originalUtf8Bytes:item.size,sha256:sha(item.node)};
      omitted.push({path:item.path,kind:'string_suffix',originalUtf8Bytes:item.size});
    }
  }
  // An unusual wide scalar object may not contain a reducible array/string.
  // Keep its source identity visible rather than presenting an unlabelled slice.
  let result=value;
  if(bytes(result)>limit)result={contract:original?.contract??null,requestId:original?.requestId??null,outcome:original?.outcome??null,
    error:original?.error??null,contextDataExcerpt:prefixUtf8(JSON.stringify(original?.data??original),Math.max(128,Math.floor(limit/2)))};
  return {excerpted:true,value:{contextExcerpt:{truncated:true,originalUtf8Bytes:bytes(original),originalSha256:sha(original),omitted,
    completeOriginalInOperatorJournal:true,nativeCallId:observation.callId,publicReadMore:publicRead(observation)},result}};
}

function checkpoint(exchanges,{excerptEnumerations=false,excerptEverything=false,resultLimit=12000}={}){
  const observations=[],seenData=new Map(),responses=[];let excerpts=0;
  for(const exchange of exchanges){
    responses.push({responseId:exchange.responseId,providerRequestId:exchange.providerRequestId,nativeCallIds:exchange.calls.map(call=>call.id),
      ...(exchange.text?{assistantText:exchange.text}:{})});
    for(const observation of exchange.observations){
      const enumeration=['catalog.list','skills.discover'].includes(observation.operation);
      const reduced=excerptEverything||excerptEnumerations&&enumeration
        ?excerptQualificationObservation(observation,resultLimit):{value:clone(observation.result),excerpted:false};
      const result=reduced.value;excerpts+=Number(reduced.excerpted);
      const row={callId:observation.callId,operation:observation.operation,arguments:observation.arguments,outputSha256:observation.outputSha256,
        providerRequestId:exchange.providerRequestId,responseId:exchange.responseId,result};
      if(!reduced.excerpted&&result&&typeof result==='object'&&!Array.isArray(result)&&Object.hasOwn(result,'data')){
        const digest=sha(result.data),prior=seenData.get(digest);
        if(prior){delete row.result.data;row.dataRepeatOf={callId:prior,sha256:digest};}
        else seenData.set(digest,observation.callId);
      }
      observations.push(row);
    }
  }
  return {value:{kind:'qualification_context_checkpoint',version:1,responses,observations},excerpts};
}

/** Per-cold-seat stateless state. Old encrypted reasoning is never journalled or
 * copied into a different seat. Only one complete native exchange is retained.
 */
export function createBoundedQualificationContext({sessionId,profile,onObservation=async()=>{}}={}){
  const users=[],exchanges=[],messageHashes=[];
  let latest=null;
  async function ingest(messages){
    if(!Array.isArray(messages)||messages.length<messageHashes.length)throw fault('gpt_context_history_rewritten','Qualification message history must be append-only');
    for(let i=0;i<messageHashes.length;i++)if(sha(messages[i])!==messageHashes[i])throw fault('gpt_context_history_rewritten','Qualification history changed; no request sent');
    for(const message of messages.slice(messageHashes.length)){
      if(message.role==='user')users.push({role:'user',content:String(message.content??'')});
      else if(message.role==='assistant'){
        if(!latest)throw fault('gpt_context_assistant_without_response','Assistant bookkeeping has no native response');
        for(const call of message.toolCalls??[]){const native=latest.calls.find(item=>item.id===call.id);if(!native||native.name!==call.name||sha(native.arguments)!==sha(call.arguments))throw fault('gpt_context_call_mismatch','Assistant bookkeeping changed a native function call');}
      }else if(message.role==='tool'){
        const call=latest?.calls.find(item=>item.id===message.toolCallId);
        if(!call||latest.observations.some(item=>item.callId===call.id)||message.name&&message.name!==call.name)throw fault('gpt_context_orphan_tool_output','Tool output must match one unanswered native function call');
        const output=String(message.content??'');let result;try{result=JSON.parse(output);}catch{result=output;}
        const observation={callId:call.id,operation:call.name,arguments:clone(call.arguments),outputSha256:sha(output),result,rawOutput:output};
        // Await the operator's durable journal before this observation can enter
        // another model request. Provider reasoning is deliberately absent.
        await onObservation({type:'tool_observation_recorded',sessionId,profile,responseId:latest.responseId,providerRequestId:latest.providerRequestId,
          nativeCallId:call.id,operation:call.name,arguments:clone(call.arguments),publicRequestId:result?.requestId??null,publicTraceId:result?.traceId??result?.data?.traceId??null,outputSha256:observation.outputSha256,output});
        latest.observations.push(observation);
      }else throw fault('gpt_context_message_role_unsupported','Only task/user and native-exchange bookkeeping messages are supported');
      messageHashes.push(sha(message));
    }
    if(latest&&latest.observations.length!==latest.calls.length)throw fault('gpt_context_pending_tool_output','All native function outputs must be observed before the next request');
  }
  function acceptResponse({reply,toolCalls,providerRequestId,text}){
    const ids=new Set();
    for(const call of toolCalls){if(!call.id||ids.has(call.id)||exchanges.some(exchange=>exchange.calls.some(prior=>prior.id===call.id)))throw fault('gpt_context_duplicate_native_call','Provider native function-call identity was repeated');ids.add(call.id);}
    // Retire entire older native exchanges together. Never keep orphaned native
    // calls/outputs or edit an opaque encrypted item to make it smaller.
    for(const exchange of exchanges)delete exchange.nativeOutput;
    latest={responseId:reply.id??null,providerRequestId,text,calls:clone(toolCalls),observations:[],nativeOutput:clone(reply.output??[])};
    exchanges.push(latest);
  }
  function prepare(baseBody,payloadByteLimit){
    const old=latest?exchanges.slice(0,-1):[],native=latest?.nativeOutput??[];
    const closed=latest?latest.observations.map(observation=>{
      const reduced=excerptQualificationObservation(observation,24000);
      return {type:'function_call_output',call_id:observation.callId,output:reduced.excerpted?JSON.stringify(reduced.value):observation.rawOutput};
    }):[];
    const make=(prior,tail,mode,settings={})=>{
      const compact=checkpoint(prior,settings),input=[...clone(users)];
      if(prior.length)input.push({role:'assistant',content:CHECKPOINT_HEADER+'\n'+JSON.stringify(compact.value)});
      input.push(...clone(tail));
      const body={...baseBody,input},serialized=JSON.stringify(body);
      return {body,serialized,payloadBytes:bytes(serialized),metadata:{strategy:mode,completedExchanges:exchanges.length,
        nativeExchangesRetained:tail.length?1:0,nativeCallIdsRetained:tail.filter(item=>item.type==='function_call').map(item=>item.call_id),
        checkpointObservations:compact.value.observations.length,checkpointExcerpts:compact.excerpts,
        currentToolOutputExcerpts:tail.filter(item=>item.type==='function_call_output').filter(item=>{try{return Boolean(JSON.parse(item.output)?.contextExcerpt);}catch{return false;}}).length,
        userMessageHashes:users.map(message=>sha(message.content)),opaqueReasoningItemsRetained:tail.filter(item=>item.type==='reasoning').length}};
    };
    const variants=[
      ()=>make(old,[...native,...closed],'recent_native_exchange'),
      ()=>make(old,[...native,...closed],'recent_native_exchange_catalog_excerpts',{excerptEnumerations:true,resultLimit:4000}),
      // A complete exchange too large to replay becomes fresh observed data.
      // No function_call_output from that exchange remains without its call.
      ()=>make(exchanges,[],'fresh_checkpoint_rebase',{excerptEnumerations:true,resultLimit:4000}),
      ()=>make(exchanges,[],'fresh_checkpoint_explicit_excerpts',{excerptEverything:true,resultLimit:4000}),
    ];
    for(const build of variants){const result=build();if(result.payloadBytes<=payloadByteLimit)return result;}
    throw fault('gpt_context_fixed_input_exceeds_cap','GPT request exceeds the approved60000-byte cap; immutable task/tool definitions cannot be safely reduced; no call sent');
  }
  return {ingest,acceptResponse,prepare};
}
