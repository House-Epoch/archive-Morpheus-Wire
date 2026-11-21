import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtemp,readFile,writeFile} from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import {createCampaignBudget,createSingleSeatCampaignBudget,campaignReservationMicros} from '../src/qualification/campaign-budget.mjs';
const sessionIds=Array.from({length:9},(_,i)=>'session_'+(i+1));
async function fixture(ceilingMicros=3_000_000){return {directory:await mkdtemp(path.join(os.tmpdir(),'morpheus-campaign-budget-')),campaignId:'approved_campaign',sessionIds,ceilingMicros};}
const call=(requestId='request_1',sessionId=sessionIds[0])=>({requestId,sessionId,maxInputTokens:64_096,maxOutputTokens:1200});

test('fixed conservative microUSD arithmetic covers all108 bounded calls without estimating lower cache prices',()=>{
 assert.equal(campaignReservationMicros(64_096,1200),20609);
 assert.equal(108*campaignReservationMicros(64_096,1200),2225772);
 for(const [input,output] of [[64097,1200],[64096,1201],[-1,1],[1,0],[0.5,1],[1,NaN]])assert.throws(()=>campaignReservationMicros(input,output));
});

test('concurrent reservations serialize, single host lock excludes another server, duplicate IDs never authorize redispatch',async()=>{
 const config=await fixture(),budget=await createCampaignBudget(config);
 try{
  await assert.rejects(createCampaignBudget(config),{code:'campaign_locked'});
  const results=await Promise.allSettled([budget.reserve(call('a')),budget.reserve(call('b'))]);
  assert.equal(results.filter(x=>x.status==='fulfilled').length,1);
  assert.equal(results.find(x=>x.status==='rejected').reason.code,'campaign_call_in_flight');
  const item=results.find(x=>x.status==='fulfilled').value;
  assert.equal(item.dispatchAllowed,true);
  assert.equal((await budget.reserve(call(item.requestId))).dispatchAllowed,false);
  await assert.rejects(budget.reserve({...call(item.requestId),maxOutputTokens:1199}),{code:'campaign_request_conflict'});
  assert.equal((await budget.snapshot()).calls,1);
 }finally{await budget.close();}
});

test('pending and uncertain full reservations survive fresh hosts, with bounded settlement and no lost usage',async()=>{
 const config=await fixture();let budget=await createCampaignBudget(config);
 await budget.reserve(call('a'));await budget.close();
 budget=await createCampaignBudget(config);
 assert.equal((await budget.snapshot()).reservedMicros,20609);
 assert.equal((await budget.reserve(call('a'))).dispatchAllowed,false);
 await assert.rejects(budget.reserve(call('b')),{code:'campaign_call_in_flight'});
 await budget.uncertain({requestId:'a'});await budget.close();
 budget=await createCampaignBudget(config);
 try{
  await assert.rejects(budget.settle({requestId:'a',observedMicros:20610}),{code:'campaign_settlement_exceeds_reservation'});
  assert.equal((await budget.snapshot()).reservedMicros,20609);
  await budget.reserve(call('b'));
  await budget.settle({requestId:'b',observedMicros:100,usage:{input_tokens:100,output_tokens:10,input_tokens_details:{cached_tokens:0},untrusted:'not retained'}});
  const view=await budget.snapshot();assert.equal(view.reservedMicros,20609);assert.equal(view.observedMicros,100);assert.equal(view.committedMicros,20709);
  assert.equal(view.reservations.find(x=>x.requestId==='b').usage.untrusted,undefined);
  await assert.rejects(budget.settle({requestId:'b',observedMicros:99}),{code:'campaign_settlement_conflict'});
 }finally{await budget.close();}
 budget=await createCampaignBudget(config);
 try{const view=await budget.snapshot();assert.equal(view.reservedMicros,20609);assert.equal(view.observedMicros,100);}finally{await budget.close();}
});

test('ceiling and zero-budget fail closed before creating a new reservation; immutable approval cannot be raised on restart',async()=>{
 const config=await fixture(0),budget=await createCampaignBudget(config);
 await assert.rejects(budget.reserve(call()),{code:'campaign_budget_exhausted'});
 assert.equal((await budget.snapshot()).calls,0);await budget.close();
 await assert.rejects(createCampaignBudget({...config,ceilingMicros:3_000_000}),{code:'campaign_configuration_mismatch'});
 await assert.rejects(createCampaignBudget({...config,ceilingMicros:3_000_001}),{code:'invalid_campaign_budget'});
 const smaller=await fixture(200),other=await createCampaignBudget(smaller);
 try{
  const small={requestId:'a',sessionId:sessionIds[0],maxInputTokens:100,maxOutputTokens:100};
  await other.reserve(small);await other.uncertain({requestId:'a'});
  await assert.rejects(other.reserve({...small,requestId:'b'}),{code:'campaign_budget_exhausted'});
  assert.equal((await other.snapshot()).reservedMicros,145);
 }finally{await other.close();}
});

test('session/call/token/rate bounds cannot be expanded or under-reserved by caller fields',async()=>{
 const config=await fixture();
 await assert.rejects(createCampaignBudget({...config,inputUsdPerMillion:0}),{code:'invalid_campaign_budget'});
 await assert.rejects(createCampaignBudget({...config,maxCallsPerSession:13}),{code:'invalid_campaign_budget'});
 await assert.rejects(createCampaignBudget({...config,sessionIds:sessionIds.slice(1)}),{code:'invalid_campaign_budget'});
 const budget=await createCampaignBudget(config);
 try{
  await assert.rejects(budget.reserve({...call(),reservedMicros:1}),{code:'campaign_under_reserved'});
  await assert.rejects(budget.reserve(call('unknown','outside_session')),{code:'invalid_campaign_reservation'});
  for(let i=0;i<12;i++){await budget.reserve(call('r_'+i));await budget.settle({requestId:'r_'+i,observedMicros:0});}
  await assert.rejects(budget.reserve(call('thirteenth')),{code:'campaign_call_limit'});
  assert.equal((await budget.snapshot()).calls,12);
 }finally{await budget.close();}
});

test('corrupt persisted events reject reopening, and a failed rebind does not replace owner history',async()=>{
 const config=await fixture(),budget=await createCampaignBudget(config);
 await budget.reserve(call());const {ledgerPath}=await budget.snapshot();await budget.close();
 const before=await readFile(ledgerPath,'utf8');
 await assert.rejects(createCampaignBudget({...config,sessionIds:sessionIds.map((s,i)=>i===0?'new_session':s)}),{code:'campaign_configuration_mismatch'});
 assert.equal(await readFile(ledgerPath,'utf8'),before);
 const corrupted=JSON.parse(before);corrupted.events[0].reservedMicros=1;await writeFile(ledgerPath,JSON.stringify(corrupted));
 await assert.rejects(createCampaignBudget(config),{code:'campaign_ledger_corrupt'});
});


test('single-seat follow-up has a distinct immutable250000microUSD approval and permits one ID/twelve calls only',async()=>{
 const config=await fixture();const single={directory:config.directory,campaignId:'separate_followup',sessionId:'approved_hands_on'};
 await assert.rejects(createSingleSeatCampaignBudget({...single,ceilingMicros:3000000}),{code:'invalid_campaign_budget'});
 await assert.rejects(createSingleSeatCampaignBudget({...single,sessionIds:['extra']}),{code:'invalid_campaign_budget'});
 let budget=await createSingleSeatCampaignBudget(single);
 assert.equal((await budget.snapshot()).ceilingMicros,250000);
 assert.deepEqual((await budget.snapshot()).sessionIds,['approved_hands_on']);
 assert.equal(12*campaignReservationMicros(64096,1200),247308);
 await assert.rejects(budget.reserve(call('outside','extra_session')),{code:'invalid_campaign_reservation'});
 for(let i=0;i<12;i++){await budget.reserve(call('one_'+i,'approved_hands_on'));await budget.settle({requestId:'one_'+i,observedMicros:1});}
 await assert.rejects(budget.reserve(call('thirteen','approved_hands_on')),{code:'campaign_call_limit'});
 await budget.close();budget=await createSingleSeatCampaignBudget(single);
 try{assert.equal((await budget.snapshot()).calls,12);await assert.rejects(budget.reserve(call('fourteen','approved_hands_on')),{code:'campaign_call_limit'});}finally{await budget.close();}
});

test('a single-seat approval cannot reopen or rewrite the archived nine-seat budget',async()=>{
 const config=await fixture(),original=await createCampaignBudget(config);
 await original.reserve(call());await original.uncertain({requestId:'request_1'});
 const {ledgerPath}=await original.snapshot();await original.close();
 const before=await readFile(ledgerPath,'utf8');
 await assert.rejects(createSingleSeatCampaignBudget({directory:config.directory,campaignId:config.campaignId,sessionId:sessionIds[0]}),{code:'campaign_configuration_mismatch'});
 assert.equal(await readFile(ledgerPath,'utf8'),before);
 const reopened=await createCampaignBudget(config);
 try{assert.equal((await reopened.snapshot()).reservedMicros,20609);}finally{await reopened.close();}
});
