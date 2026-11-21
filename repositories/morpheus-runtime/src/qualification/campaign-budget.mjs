import {mkdir,open,readFile,rename,unlink} from 'node:fs/promises';
import path from 'node:path';
import crypto from 'node:crypto';

// Operator-owned filesystem evidence, not a product owner database or a provider
// credit limit. Only the trusted, single operator server receives this object.
export const CAMPAIGN_BUDGET_POLICY=Object.freeze({
  ceilingMicros:3_000_000,maxSessions:9,maxCallsPerSession:12,maxCalls:108,
  maxInputTokens:64_096,maxOutputTokens:1_200,
  inputUsdPerMillion:'0.30',outputUsdPerMillion:'1.15',
});
export const SINGLE_SEAT_BUDGET_POLICY=Object.freeze({...CAMPAIGN_BUDGET_POLICY,ceilingMicros:250_000,maxSessions:1,maxCalls:12,approvalScope:'one_hands_on_followup_20261117'});
const fail=(code,message)=>Object.assign(new Error(message),{code});
const integer=(value,name,max=Number.MAX_SAFE_INTEGER)=>{
 if(!Number.isSafeInteger(value)||value<0||value>max)throw fail('invalid_campaign_budget',`Invalid ${name}`);
 return value;
};
const digest=value=>crypto.createHash('sha256').update(JSON.stringify(value)).digest('hex');
export function campaignReservationMicros(maxInputTokens,maxOutputTokens){
 integer(maxInputTokens,'maxInputTokens',CAMPAIGN_BUDGET_POLICY.maxInputTokens);
 integer(maxOutputTokens,'maxOutputTokens',CAMPAIGN_BUDGET_POLICY.maxOutputTokens);
 if(maxOutputTokens===0)throw fail('invalid_campaign_budget','A positive output bound is required');
 // $0.30/M and $1.15/M are respectively 0.30 and 1.15 microUSD/token.
 return Number((BigInt(maxInputTokens)*30n+BigInt(maxOutputTokens)*115n+99n)/100n);
}
function usageNumbers(value){
 if(value===undefined)return null;
 if(!value||typeof value!=='object'||Array.isArray(value))throw fail('invalid_campaign_usage','Usage must be an object');
 const allowed=['input_tokens','output_tokens','total_tokens','cached_tokens','reasoning_tokens','input_tokens_details','output_tokens_details'];
 const result={};
 for(const [key,number] of Object.entries(value)){
  if(!allowed.includes(key))continue;
  result[key]=key.endsWith('_details')?usageNumbers(number):integer(number,key);
 }
 return result;
}

/** Persistent reservations must precede API dispatch. Existing request IDs never
 * authorize another dispatch. Uncertain requests retain their entire reservation.
 * A crashed host's lock fails closed; an operator must verify it is stopped before
 * removing that stale lock. No automatic stale-lock stealing or API retry occurs.
 */
export async function createCampaignBudget(options={}) {
 return createBudget(options,CAMPAIGN_BUDGET_POLICY);
}

/** One separately approved seat. No configurable cap, extra IDs or reused nine-seat ledger. */
export async function createSingleSeatCampaignBudget({directory,campaignId,sessionId,...unknown}={}) {
 if(Object.keys(unknown).length)throw fail('invalid_campaign_budget','Single-seat approval cannot be expanded');
 return createBudget({directory,campaignId,sessionIds:[sessionId],ceilingMicros:250_000,maxCallsPerSession:12,maxTotalCalls:12},SINGLE_SEAT_BUDGET_POLICY);
}

async function createBudget(options,policy) {
 const {directory,campaignId,sessionIds,ceilingMicros=policy.ceilingMicros,maxCallsPerSession=12,maxTotalCalls=policy.maxCalls,...unknown}=options;
 const cap=ceilingMicros;
 if(Object.keys(unknown).length)throw fail('invalid_campaign_budget','Unknown campaign configuration');
 if(!directory||!path.isAbsolute(directory)||!/^[-A-Za-z0-9_]{1,100}$/.test(campaignId??''))throw fail('invalid_campaign_budget','Explicit absolute directory and bounded campaignId required');
 if(!Array.isArray(sessionIds)||sessionIds.length!==policy.maxSessions||new Set(sessionIds).size!==policy.maxSessions||sessionIds.some(id=>typeof id!=='string'||!/^[-A-Za-z0-9_:]{1,160}$/.test(id)))throw fail('invalid_campaign_budget','The immutable approval requires exactly '+policy.maxSessions+' distinct session IDs');
 integer(cap,'ceilingMicros',policy.ceilingMicros);
 if(maxCallsPerSession!==12||maxTotalCalls!==policy.maxCalls)throw fail('invalid_campaign_budget','Campaign call limits are fixed by the approved policy');
 const config={campaignId,sessionIds:[...sessionIds].sort(),capMicroUsd:cap,policy};
 const dir=path.resolve(directory,campaignId);await mkdir(dir,{recursive:true,mode:0o700});
 const filename=path.join(dir,'ledger.json'),lockname=path.join(dir,'server.lock'),token=crypto.randomUUID();
 let lock;
 try{lock=await open(lockname,'wx',0o600);await lock.writeFile(JSON.stringify({pid:process.pid,token}));await lock.sync();}
 catch(error){if(error.code==='EEXIST')throw fail('campaign_locked','Another operator owns this campaign or its stopped host needs explicit stale-lock recovery');throw error;}
 let state,tail=Promise.resolve(),closed=false;
 const replay=state=>{
  if(state.version!==1||JSON.stringify(state.config)!==JSON.stringify(config))throw fail('campaign_configuration_mismatch','Persisted campaign configuration is immutable');
  const reservations=new Map();let head=digest(config),seq=0;
  for(const event of state.events){
   const {hash,...content}=event;
   if(content.seq!==++seq)throw fail('campaign_ledger_corrupt','Invalid sequence');
   if(content.previous!==head||hash!==digest(content))throw fail('campaign_ledger_corrupt','Campaign event hash mismatch');
   head=hash;
   if(event.type==='reserved'){
    if(reservations.has(event.requestId))throw fail('campaign_ledger_corrupt','Duplicate reservation');
    reservations.set(event.requestId,{requestId:event.requestId,reservationId:event.requestId,sessionId:event.sessionId,maxInputTokens:event.maxInputTokens,maxOutputTokens:event.maxOutputTokens,reservedMicros:event.reservedMicros,state:'reserved'});
   }else{
    const item=reservations.get(event.requestId);if(!item)throw fail('campaign_ledger_corrupt','Missing reservation');
    if(event.type==='settled'){item.state='settled';item.observedMicros=event.observedMicros;item.usage=event.usage;}
    else if(event.type==='uncertain')item.state='uncertain';
    else throw fail('campaign_ledger_corrupt','Unknown event');
   }
  }
  if(head!==state.head)throw fail('campaign_ledger_corrupt','Ledger head mismatch');
  const items=[...reservations.values()],observedMicros=items.filter(x=>x.state==='settled').reduce((n,x)=>n+x.observedMicros,0),reservedMicros=items.filter(x=>x.state!=='settled').reduce((n,x)=>n+x.reservedMicros,0);
  if(observedMicros+reservedMicros>cap)throw fail('campaign_ledger_corrupt','Persisted campaign exceeds its ceiling');
  return {reservations,head,observedMicros,reservedMicros,committedMicros:observedMicros+reservedMicros,remainingMicros:cap-observedMicros-reservedMicros};
 };
 async function persist(next){
  const temp=path.join(dir,'ledger-'+crypto.randomUUID()+'.tmp');let handle;
  try{handle=await open(temp,'wx',0o600);await handle.writeFile(JSON.stringify(next,null,2)+'\n');await handle.sync();await handle.close();handle=null;await rename(temp,filename);state=next;}
  finally{if(handle)await handle.close();await unlink(temp).catch(error=>{if(error.code!=='ENOENT')throw error;});}
 }
 async function release(){await lock.close();const held=JSON.parse(await readFile(lockname,'utf8'));if(held.token!==token)throw fail('campaign_lock_changed','Campaign lock ownership changed');await unlink(lockname);}
 try{try{state=JSON.parse(await readFile(filename,'utf8'));replay(state);}catch(error){if(error.code!=='ENOENT')throw error;state={version:1,config,events:[],head:digest(config)};await persist(state);}}
 catch(error){await release();throw error;}
 function serial(fn){const job=tail.then(()=>{if(closed)throw fail('campaign_closed','Campaign host is closed');return fn();});tail=job.catch(()=>{});return job;}
 async function append(type,data){const event={seq:state.events.length+1,previous:state.head,type,...data,at:new Date().toISOString()};event.hash=digest(event);const next={...state,events:[...state.events,event],head:event.hash};replay(next);await persist(next);}
 const dto=(item,dispatchAllowed=false)=>({...structuredClone(item),dispatchAllowed});
 return {
  reserve({requestId,sessionId,maxInputTokens,maxOutputTokens,reservedMicros}={}){return serial(async()=>{
   if(typeof requestId!=='string'||!/^[-A-Za-z0-9_:]{1,160}$/.test(requestId)||!config.sessionIds.includes(sessionId))throw fail('invalid_campaign_reservation','Unknown session or request identity');
   const minimum=campaignReservationMicros(maxInputTokens,maxOutputTokens),amount=reservedMicros??minimum;integer(amount,'reservedMicros');
   if(amount<minimum)throw fail('campaign_under_reserved','Reservation is below the fixed conservative token bound');
   const current=replay(state),prior=current.reservations.get(requestId);
   if(prior){if(prior.sessionId!==sessionId||prior.maxInputTokens!==maxInputTokens||prior.maxOutputTokens!==maxOutputTokens||prior.reservedMicros!==amount)throw fail('campaign_request_conflict','Request ID was already used for different bounds');return dto(prior);}
   if([...current.reservations.values()].some(item=>item.state==='reserved'))throw fail('campaign_call_in_flight','Only one unresolved active API call is permitted');
   if([...current.reservations.values()].filter(item=>item.sessionId===sessionId).length>=12||current.reservations.size>=policy.maxCalls)throw fail('campaign_call_limit','Approved campaign call count exhausted');
   if(current.committedMicros+amount>cap)throw fail('campaign_budget_exhausted','Campaign reservation would exceed the approved hard ceiling');
   await append('reserved',{requestId,sessionId,maxInputTokens,maxOutputTokens,reservedMicros:amount});return dto(replay(state).reservations.get(requestId),true);
  });},
  settle({requestId,reservationId,observedMicros,usage}={}){return serial(async()=>{
   const key=requestId??reservationId,current=replay(state),item=current.reservations.get(key);
   if(!item)throw fail('campaign_reservation_missing','A durable reservation must exist before settlement');integer(observedMicros,'observedMicros');
   if(observedMicros>item.reservedMicros)throw fail('campaign_settlement_exceeds_reservation','Observed charge exceeds the reserved upper bound; reservation remains held');
   if(item.state==='settled'){if(item.observedMicros!==observedMicros)throw fail('campaign_settlement_conflict','A settled charge cannot be changed');return dto(item);}
   await append('settled',{requestId:key,observedMicros,usage:usageNumbers(usage)});return dto(replay(state).reservations.get(key));
  });},
  uncertain({requestId,reservationId}={}){return serial(async()=>{
   const key=requestId??reservationId,item=replay(state).reservations.get(key);if(!item)throw fail('campaign_reservation_missing','Missing reservation');
   if(item.state==='settled')throw fail('campaign_settlement_conflict','Settled request cannot become uncertain');
   if(item.state!=='uncertain')await append('uncertain',{requestId:key});return dto(replay(state).reservations.get(key));
  });},
  snapshot(){return serial(()=>{const view=replay(state);return {campaignId,capMicroUsd:cap,ceilingMicros:cap,observedMicros:view.observedMicros,reservedMicros:view.reservedMicros,committedMicros:view.committedMicros,remainingMicros:view.remainingMicros,calls:view.reservations.size,sessionIds:[...config.sessionIds],reservations:[...view.reservations.values()].map(item=>dto(item)),ledgerPath:filename,head:state.head};});},
  close(){return serial(async()=>{closed=true;await release();});},
 };
}
