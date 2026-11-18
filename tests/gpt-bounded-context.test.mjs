import test from 'node:test';
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import {createGptQualificationSeatFactory,GPT_QUALIFICATION_POLICY,qualificationBudgetProof} from '../src/qualification/gpt-seat.mjs';
import {createCampaignBudget} from '../src/qualification/campaign-budget.mjs';

const tools=['catalog.list','skills.discover','skills.read','story.inspect','story.patchTimePoint'].map(name=>({name,description:'Read or modify only the explicitly scoped public fixture operation '+name,inputSchema:{type:'object',additionalProperties:false,properties:{projectId:{type:'string'},expectedRevision:{type:'integer'},payload:{type:'object'}},required:['payload']}}));
const task='Project project_fixture. Discover the appropriate public skill, read its task and contract, inspect the existing beat, add exactly0.25 seconds as already authorized, inspect and continue. Preserve dialogue and identities. No generation or other provider calls.';
const taskBody='# Complete task body\n'+('Preserve every field and use the chosen participation guidance. This is fixture documentation.\n'.repeat(92))+'\nEXACT_TASK_END';
const nextBody='# Next task body\n'+('This is complete source text of the next discovered fixture task.\n'.repeat(90))+'\nEXACT_NEXT_END';
const schema={type:'object',additionalProperties:false,properties:{tp_id:{type:'string',pattern:'^tp_[0-9]{4,}$'},duration_seconds:{type:'number',exclusiveMinimum:0},duration_source:{type:'string',enum:['model_estimate','user_edit','measured_audio']}},required:['tp_id','duration_seconds'],description:'Complete fixture contract description. '.repeat(150)};
const ids={sourceId:'source_exact_fixture',tpId:'tp_0001',speaker:'ent_01M7P0MYK87J5JNCTT86YW6NCX',location:'ent_01M7P0MYK80ZTCFW1TMZKX1QKA'};
const catalogue=Array.from({length:44},(_,i)=>({operation:'public_fixture_operation_'+i,owner:'runtime',description:'Complete public operation catalogue metadata. '.repeat(7),inputSchemaRef:'fixture.command/1',outputSchemaRef:'runtime.result/1',transports:['http','sdk','cli','mcp']}));
const sequence=[
 ['skills.discover',{payload:{role:'worker',medium:'Story'}},{layer:'entry',items:[],remainingItems:0}],
 ['skills.discover',{payload:{role:'orchestrator'}},{layer:'entry',items:[{skillId:'fixture/manual-edit',version:'1.0.0',releaseDigest:'a'.repeat(64),description:'Role and participation guidance. '.repeat(30)}],remainingItems:0}],
 ['catalog.list',{payload:{kind:'tools'}},{kind:'tools',items:catalogue}],
 ['skills.discover',{payload:{role:'orchestrator'}},{layer:'entry',items:[{skillId:'fixture/manual-edit',version:'1.0.0',releaseDigest:'a'.repeat(64),description:'Role and participation guidance. '.repeat(30)}],remainingItems:0}],
 ['catalog.list',{payload:{kind:'tools'}},{kind:'tools',items:catalogue}],
 ['skills.read',{payload:{skillId:'fixture/manual-edit',layer:'task'}},{skillId:'fixture/manual-edit',layer:'task',playbookMarkdown:taskBody,compatibleContracts:['story.time_point/1'],next:'fixture/next-step',version:'1.0.0',releaseDigest:'a'.repeat(64)}],
 ['skills.read',{payload:{skillId:'fixture/manual-edit',layer:'contract',contractIds:['story.time_point/1']}},{skillId:'fixture/manual-edit',layer:'contract',contractFragments:[{contractId:'story.time_point/1',schema}],version:'1.0.0',releaseDigest:'a'.repeat(64)}],
 ['story.inspect',{payload:{sourceId:ids.sourceId,limit:1}},{sourceId:ids.sourceId,timePoints:[{tpId:ids.tpId,revision:1,durationSeconds:2.25,dialogue:[{text:'The boat is late.',speaker_entity_id:ids.speaker}],locationEntityId:ids.location}]}],
 ['story.patchTimePoint',{expectedRevision:1,payload:{sourceId:ids.sourceId,tpId:ids.tpId,patch:{duration_seconds:2.50,duration_source:'user_edit'}}},{sourceId:ids.sourceId,timePoint:{tpId:ids.tpId,revision:2,durationSeconds:2.50,dialogue:[{text:'The boat is late.',speaker_entity_id:ids.speaker}],locationEntityId:ids.location}}],
 ['story.inspect',{payload:{sourceId:ids.sourceId,limit:1}},{sourceId:ids.sourceId,timePoints:[{tpId:ids.tpId,revision:2,durationSeconds:2.50,dialogue:[{text:'The boat is late.',speaker_entity_id:ids.speaker}],locationEntityId:ids.location}]}],
 ['skills.read',{payload:{skillId:'fixture/next-step',layer:'task'}},{skillId:'fixture/next-step',layer:'task',playbookMarkdown:nextBody,version:'1.0.0',releaseDigest:'b'.repeat(64)}],
];
function response(output,id){return new Response(JSON.stringify({id,model:'gpt-6-luna',status:'completed',service_tier:'default',usage:{input_tokens:900,output_tokens:120,input_tokens_details:{cached_tokens:400}},output}),{status:200,headers:{'content-type':'application/json','x-request-id':'provider_'+id}});}
function findValues(value,predicate,found=[]){if(predicate(value))found.push(value);if(value&&typeof value==='object')for(const child of Object.values(value))findValues(child,predicate,found);if(typeof value==='string'&&(value.startsWith('{')||value.includes('Transport checkpoint'))){const index=value.indexOf('{');if(index>=0)try{findValues(JSON.parse(value.slice(index)),predicate,found);}catch{}}return found;}
function assertProtocol(body){const calls=body.input.filter(x=>x.type==='function_call'),outputs=body.input.filter(x=>x.type==='function_call_output');assert.equal(calls.length,outputs.length);for(const call of calls)assert.equal(outputs.filter(output=>output.call_id===call.call_id).length,1);assert.ok(body.input.filter(x=>x.type==='reasoning').length<=1);assert.equal(body.previous_response_id,undefined);assert.equal(body.reasoning.effort,'high');assert.equal(body.store,false);assert.equal(body.max_output_tokens,1200);}
async function removeFixture(directory){const relative=path.relative(path.resolve(os.tmpdir()),path.resolve(directory));assert.ok(relative&&!relative.startsWith('..')&&!path.isAbsolute(relative));await fs.rm(directory,{recursive:true,force:true});}

for(const profile of ['hands_on','collaborate','delegate'])test('12-turn '+profile+' context retains exact task values and native protocol inside the unchanged60000-byte cap',async()=>{
 const directory=await fs.mkdtemp(path.join(os.tmpdir(),'gpt-context-proof-')),events=[],bodies=[],legacyInput=[],legacyBytes=[],sizes=[];let turn=0;
 const sessionId='cold_'+profile;
 const budget=await createCampaignBudget({directory,campaignId:'offline_'+profile,sessionIds:[sessionId,...Array.from({length:8},(_,i)=>sessionId+'_unused_'+i)],ceilingMicros:3000000,maxCallsPerSession:12,maxTotalCalls:108});
 const journal=path.join(directory,'public-observations.jsonl');
 const factory=createGptQualificationSeatFactory({budget,getApiKey:async()=>'fake_offline_credential',onEvent:async event=>{events.push(event);await fs.appendFile(journal,JSON.stringify(event)+'\n');},fetchImpl:async(url,init)=>{
  assert.equal(url,'https://api.openai.com/v1/responses');const body=JSON.parse(init.body);bodies.push(body);sizes.push(Buffer.byteLength(init.body));assertProtocol(body);
  assert.equal(body.input.find(x=>x.role==='user').content,task);assert.ok(Buffer.byteLength(init.body)<=60000);
  legacyBytes.push(Buffer.byteLength(JSON.stringify({...body,input:structuredClone(legacyInput)})));
  if(turn>=6)assert.ok(findValues(body,value=>value===taskBody).length,'earlier task body must remain complete');
  if(turn>=7)assert.ok(findValues(body,value=>value===schema.description).length,'contract text must remain complete');
  if(turn>=9){assert.ok(JSON.stringify(body).includes(ids.tpId));assert.ok(JSON.stringify(body).includes(ids.speaker));assert.ok(JSON.stringify(body).includes('The boat is late.'));}
  const index=turn++,output=[{id:'reasoning_'+profile+'_'+index,type:'reasoning',summary:[],encrypted_content:'OPAQUE_'+profile+'_'+index+'_'+Buffer.alloc(4096,index).toString('base64')}];
  if(index<sequence.length)output.push({id:'fc_'+index,type:'function_call',call_id:'call_'+profile+'_'+index,name:sequence[index][0].replaceAll('.','_'),arguments:JSON.stringify(sequence[index][1]),status:'completed'});
  else output.push({id:'message_'+index,type:'message',role:'assistant',content:[{type:'output_text',text:'Observed fixture workflow complete.'}],status:'completed'});
  legacyInput.push(...structuredClone(output));return response(output,'response_'+profile+'_'+index);
 }});
 try{
  const seat=await factory({sessionId,profile}),messages=[{role:'user',content:task}];legacyInput.push({role:'user',content:task});
  for(let index=0;index<12;index++){
   const reply=await seat.next({messages:structuredClone(messages),tools,maxOutputTokens:1200});messages.push({role:'assistant',content:reply.text,toolCalls:reply.toolCalls});
   for(const call of reply.toolCalls){const raw=JSON.stringify({contract:'runtime.result/1',requestId:'public_request_'+profile+'_'+index,requestDigestSha256:String(index).padStart(64,'0'),outcome:'applied',revision:1,data:sequence[index][2],error:null});messages.push({role:'tool',toolCallId:call.id,name:call.name,content:raw});legacyInput.push({type:'function_call_output',call_id:call.id,output:raw});}
  }
  assert.equal(turn,12);assert.ok(Math.max(...legacyBytes)>60000,'reconstructed old append-only encoding would exceed the fixed cap');assert.equal(events.filter(x=>x.type==='tool_observation_recorded').length,11);
  const recorded=events.filter(x=>x.type==='tool_observation_recorded');assert.equal(JSON.parse(recorded[5].output).data.playbookMarkdown,taskBody);assert.equal(JSON.parse(recorded[10].output).data.playbookMarkdown,nextBody);assert.equal(recorded[8].publicRequestId,'public_request_'+profile+'_8');assert.equal(recorded[8].nativeCallId,'call_'+profile+'_8');assert.equal(recorded[8].providerRequestId,'provider_response_'+profile+'_8');
  const text=await fs.readFile(journal,'utf8');assert.equal(text.includes('OPAQUE_'),false);assert.equal(text.includes('fake_offline_credential'),false);
  const ledger=await budget.snapshot();assert.equal(ledger.reservations.length,12);assert.ok(ledger.reservations.every(row=>row.state==='settled'));
  const proof={profile,turns:12,payloadBytes:sizes,reconstructedAppendOnlyBytes:legacyBytes,maxPayloadBytes:Math.max(...sizes),allWithinFixedCap:true,completeTaskAndContractValues:true,nativeProtocolIntegrity:true,opaqueReasoningJournalled:false,actualProviderRequests:0};
  const evidence=process.env.GPT_CONTEXT_PROOF_DIRECTORY;if(evidence){await fs.mkdir(evidence,{recursive:true});await fs.writeFile(path.join(evidence,profile+'-12-turns.json'),JSON.stringify(proof,null,2)+'\n');}
 }finally{await budget.close();await removeFixture(directory);}
});

function simpleFixture(fetchImpl){const events=[],reserved=[];return {events,reserved,factory:createGptQualificationSeatFactory({budget:{reserve:async request=>{reserved.push(request);return {dispatchAllowed:true};},settle:async()=>{},uncertain:async()=>{},snapshot:async()=>({})},getApiKey:async()=>'fake_offline_credential',fetchImpl,onEvent:async event=>events.push(event)})};}

test('a huge public result is visibly excerpted with its original read descriptor and complete durable observation',async()=>{
 const bodies=[];let turn=0;const f=simpleFixture(async(_url,init)=>{bodies.push(JSON.parse(init.body));const id='huge_'+turn++;return response([{type:'reasoning',id:'rs_'+id,encrypted_content:'opaque_'+id},{type:'function_call',id:'fc_'+id,call_id:'call_'+id,name:'skills_read',arguments:'{"payload":{"skillId":"fixture/large","layer":"task"}}'}],'response_'+id);});
 const seat=await f.factory({sessionId:'huge',profile:'hands_on'}),messages=[{role:'user',content:'Read the explicitly selected source without guessing omitted text.'}];const first=await seat.next({messages,tools,maxOutputTokens:1200});
 const full=JSON.stringify({contract:'runtime.result/1',requestId:'original_public_request',outcome:'applied',data:{skillId:'fixture/large',layer:'task',playbookMarkdown:'😀é物'.repeat(30000)}});
 messages.push({role:'assistant',toolCalls:first.toolCalls},{role:'tool',toolCallId:first.toolCalls[0].id,name:'skills.read',content:full});await seat.next({messages,tools,maxOutputTokens:1200});
 assertProtocol(bodies[1]);const output=bodies[1].input.find(x=>x.type==='function_call_output');const excerpt=JSON.parse(output.output);assert.equal(excerpt.contextExcerpt.truncated,true);assert.equal(excerpt.contextExcerpt.publicReadMore.operation,'skills.read');assert.equal(excerpt.contextExcerpt.publicReadMore.arguments.payload.skillId,'fixture/large');assert.equal(JSON.stringify(excerpt).includes('\ufffd'),false);
 assert.equal(f.events.find(x=>x.type==='tool_observation_recorded').output,full);assert.ok(Buffer.byteLength(JSON.stringify(bodies[1]))<=60000);
});

test('an oversized complete native exchange rebases as observed data without slicing opaque reasoning or orphaning call IDs',async()=>{
 const bodies=[];let turn=0;const secret='OPAQUE_OVERSIZED_'+('x'.repeat(100000));const f=simpleFixture(async(_url,init)=>{bodies.push(JSON.parse(init.body));return response([{id:'rs_'+turn,type:'reasoning',encrypted_content:secret},{id:'fc_'+turn,type:'function_call',call_id:'native_'+turn++,name:'catalog_list',arguments:'{}'}],'response_rebase_'+turn);});
 const seat=await f.factory({sessionId:'rebase',profile:'delegate'}),messages=[{role:'user',content:task}];const first=await seat.next({messages,tools,maxOutputTokens:1200});messages.push({role:'assistant',toolCalls:first.toolCalls},{role:'tool',toolCallId:first.toolCalls[0].id,name:'catalog.list',content:'{"requestId":"actual_public_id","outcome":"applied","data":{"items":[]}}'});await seat.next({messages,tools,maxOutputTokens:1200});
 assertProtocol(bodies[1]);assert.equal(bodies[1].input.some(x=>x.type==='reasoning'||x.type==='function_call'||x.type==='function_call_output'),false);assert.ok(JSON.stringify(bodies[1]).includes('native_0'));assert.ok(JSON.stringify(bodies[1]).includes('actual_public_id'));assert.equal(JSON.stringify(bodies[1]).includes(secret),false);assert.equal(JSON.stringify(f.events).includes(secret),false);
 assert.equal(f.events.filter(x=>x.type==='model_reserved')[1].context.strategy,'fresh_checkpoint_rebase');
});

test('orphan output, missing output and changed cold task fail before another reservation or provider request',async()=>{
 for(const mode of ['orphan','missing','rewritten']){
  let calls=0;const f=simpleFixture(async()=>{calls++;return response([{type:'function_call',call_id:'native',name:'catalog_list',arguments:'{}'}],'response_guard');});const seat=await f.factory({sessionId:mode,profile:'collaborate'}),messages=[{role:'user',content:task}];const first=await seat.next({messages,tools,maxOutputTokens:1200});
  if(mode==='orphan')messages.push({role:'tool',toolCallId:'wrong_native_id',content:'{}'});if(mode==='missing')messages.push({role:'assistant',toolCalls:first.toolCalls});if(mode==='rewritten')messages[0].content='Different hidden task';
  await assert.rejects(seat.next({messages,tools,maxOutputTokens:1200}),error=>error.code.startsWith('gpt_context_'));assert.equal(calls,1);assert.equal(f.reserved.length,1);
 }
});

test('repeated native call identity is rejected instead of manufacturing a replacement ID',async()=>{
 const f=simpleFixture(async()=>response([{type:'function_call',call_id:'same_native',name:'catalog_list',arguments:'{}'}],'repeated'));const seat=await f.factory({sessionId:'same',profile:'hands_on'}),messages=[{role:'user',content:task}];const first=await seat.next({messages,tools,maxOutputTokens:1200});messages.push({role:'tool',toolCallId:first.toolCalls[0].id,content:'{}'});await assert.rejects(seat.next({messages,tools,maxOutputTokens:1200}),{code:'gpt_context_duplicate_native_call'});
});

test('context repair does not change the fixed model, effort, byte, output or monetary budget proof',()=>{
 assert.equal(GPT_QUALIFICATION_POLICY.model,'gpt-6-luna');assert.equal(GPT_QUALIFICATION_POLICY.reasoningEffort,'high');assert.equal(GPT_QUALIFICATION_POLICY.payloadByteLimit,60000);assert.equal(GPT_QUALIFICATION_POLICY.maxOutputTokens,1200);assert.equal(GPT_QUALIFICATION_POLICY.maxCallsPerSession,12);assert.equal(qualificationBudgetProof().maxCampaignReservationMicroUsd,2225772);
});
