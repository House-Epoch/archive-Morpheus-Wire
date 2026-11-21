import test from 'node:test';
import assert from 'node:assert/strict';
import {createGptQualificationSeatFactory,qualificationBudgetProof} from '../src/qualification/gpt-seat.mjs';

const tool={name:'catalog.list',description:'Read catalog',inputSchema:{type:'object',properties:{projectId:{type:'string'},payload:{type:'object'}},required:['projectId','payload']}};
const request={messages:[{role:'user',content:'Read the public catalog.'}],tools:[tool],maxOutputTokens:1200,signal:AbortSignal.timeout(1000)};
function fixture(fetchImpl){
  const events=[],reservations=new Map();
  const budget={reserve:async r=>{events.push(['reserve',r]);reservations.set(r.requestId,{...r,status:'reserved'});return{dispatchAllowed:true};},
    settle:async r=>{events.push(['settle',r]);Object.assign(reservations.get(r.requestId),r,{status:'settled'});},
    uncertain:async r=>{events.push(['uncertain',r]);Object.assign(reservations.get(r.requestId),r,{status:'uncertain'});},snapshot:()=>({})};
  const createSeat=createGptQualificationSeatFactory({budget,getApiKey:async()=>'fake-test-credential',fetchImpl,
    onEvent:async e=>events.push(['event',e])});
  return{budget,events,reservations,createSeat};
}
function reply(output=[],usage={input_tokens:400,output_tokens:100}){
  return new Response(JSON.stringify({id:'response_fixture',model:'gpt-6-luna',service_tier:'default',status:'completed',usage,output}),
    {status:200,headers:{'content-type':'application/json','x-request-id':'provider_fixture'}});
}
test('fixed approved worst-case proof is below USD3 for all108 calls',()=>{
  const proof=qualificationBudgetProof();assert.equal(proof.maxReservationPerCallMicroUsd,20609);
  assert.equal(proof.maxCampaignReservationMicroUsd,2225772);assert.equal(proof.belowApprovedCap,true);
});
test('reserve commits before fixed GPT HIGH Standard request and usage settles conservatively',async()=>{
  let sends=0;const f=fixture(async(url,init)=>{
    sends++;assert.equal(url,'https://api.openai.com/v1/responses');assert.equal(f.events[0][0],'reserve');
    const body=JSON.parse(init.body);assert.equal(body.model,'gpt-6-luna');assert.equal(body.reasoning.effort,'high');
    assert.equal(body.service_tier,'default');assert.equal(body.max_output_tokens,1200);assert.equal(body.parallel_tool_calls,false);
    assert.ok(body.tools.every(t=>t.type==='function'));assert.equal(body.store,false);
    return reply([{type:'function_call',call_id:'call1',name:'catalog_list',arguments:'{"payload":{"kind":"tools"}}'}]);
  });
  const seat=await f.createSeat({sessionId:'s1',profile:'hands_on'});assert.equal(sends,0);
  const result=await seat.next(request);assert.equal(result.toolCalls[0].name,'catalog.list');
  assert.equal(f.events.find(x=>x[0]==='settle')[1].observedMicros,235);
});
test('each cold seat keeps its own Responses transcript and encrypted reasoning stays out of events',async()=>{
  const bodies=[];const f=fixture(async(_url,init)=>{
    bodies.push(JSON.parse(init.body));return reply([{type:'reasoning',encrypted_content:'private_reasoning_fixture'},
      {type:'function_call',call_id:'call'+bodies.length,name:'catalog_list',arguments:'{}'}]);
  });
  const a=await f.createSeat({sessionId:'a',profile:'hands_on'}),b=await f.createSeat({sessionId:'b',profile:'delegate'});
  await a.next({...request,messages:[{role:'user',content:'Only seat A knows this.'}]});
  await a.next({...request,messages:[{role:'user',content:'Only seat A knows this.'},{role:'assistant',toolCalls:[]},
    {role:'tool',toolCallId:'call1',content:'{"outcome":"applied"}'}]});
  await b.next(request);
  assert.ok(bodies[1].input.some(x=>x.type==='function_call_output'&&x.call_id==='call1'));
  assert.ok(bodies[1].input.some(x=>x.type==='reasoning'));
  assert.equal(JSON.stringify(bodies[2]).includes('Only seat A'),false);
  assert.equal(JSON.stringify(f.events).includes('private_reasoning_fixture'),false);
  await assert.rejects(()=>f.createSeat({sessionId:'a',profile:'hands_on'}),/created once/);
});
test('transport uncertainty retains full reservation and failed seat cannot retry',async()=>{
  let sends=0;const f=fixture(async()=>{sends++;throw new Error('simulated lost response');});
  const seat=await f.createSeat({sessionId:'timeout',profile:'delegate'});
  await assert.rejects(seat.next(request),/lost response/);assert.equal(sends,1);
  assert.equal([...f.reservations.values()][0].status,'uncertain');assert.equal(f.events.some(x=>x[0]==='settle'),false);
  await assert.rejects(seat.next(request),/no paid retry/);assert.equal(sends,1);
});
test('preflight denies oversized bodies and native tools without reserving or sending',async()=>{
  let sends=0;const f=fixture(async()=>{sends++;return reply();});
  const seat=await f.createSeat({sessionId:'preflight',profile:'collaborate'});
  await assert.rejects(seat.next({...request,messages:[{role:'user',content:'x'.repeat(60001)}]}),/byte cap/);
  await assert.rejects(seat.next({...request,tools:[{...tool,name:'web_search'}]}),/safe public/);
  assert.equal(sends,0);assert.equal(f.reservations.size,0);
});
test('missing usage and a provider bound violation remain uncertain and never refund reservation',async()=>{
  for(const usage of [null,{input_tokens:999999,output_tokens:1}]){
    const f=fixture(async()=>reply([],usage)),seat=await f.createSeat({sessionId:'u',profile:'collaborate'});
    await assert.rejects(seat.next(request));assert.equal([...f.reservations.values()][0].status,'uncertain');
    assert.equal(f.events.some(x=>x[0]==='settle'),false);
  }
});
