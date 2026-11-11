// Conversation approval is separate from widget presses. The authenticated agent attests the
// person's current response; this service cannot authenticate a raw chat/voice transcript.
import {createHash,randomBytes} from 'node:crypto';
import {ownedProject} from './projects.mjs';
import {getWorkspace} from './workspaces.mjs';
import {canonical} from './presses.mjs';

// What a person reads on the card: a node's name, or the moment a frame belongs to (a time point has no name of its own).
export const itemName=(item,names,index)=>names.get(item.node)||(item.time_point?'Moment '+Number(String(item.time_point).replace(/\D/g,'')):'Media item '+(index+1));

export const PRESENTATION_TTL_MS=15*60*1000;
const KIND='approval_confirmation',SCOPES=['projects:read','projects:write','media:read','media:write'];
const fail=code=>{throw Error(code);};
const hash=value=>createHash('sha256').update(canonical(value)).digest('hex');
const instant=now=>new Date(now).toISOString();
export const approvalItemsHash=items=>hash(items);
// Owner decision (D2): the account's selection is the default; a provider the person names on approve or confirm overrides it for every item of
// the wave Morpheus prepares. Not part of the frozen binding (the same wave may run on either), and never stored here.
export const WAVE_PROVIDERS=Object.freeze(['higgsfield','runway','morpheus_wallet']);
const providerOf=a=>a.provider!==undefined?{provider:a.provider}:{};
const yes=new Set(['yes','yes please','yes proceed','yes go ahead','yes i approve','i approve','approve','approved','sure','sure go ahead','okay','ok','go ahead','please proceed','proceed','absolutely','certainly']);
const no=new Set(['no','no thanks','no thank you','nope','not now','not yet','do not proceed',"don't proceed",'do not approve',"don't approve",'decline','declined','cancel','cancel that','stop']);
export function personAnswer(quote){
  if(typeof quote!=='string'||quote.length>2000)return null;
  const normalized=quote.trim().toLowerCase().replaceAll('’',"'").replace(/[.,!?;:]/g,'').replace(/\s+/g,' ');
  if(yes.has(normalized)||/^(?:yes|yeah|yep|yup|sure|okay|ok)(?: (?:please|do it|proceed|go ahead|please proceed|please go ahead|i approve|that sounds good))?$/.test(normalized))return 'yes';
  // A direct, reference-only answer to the just-presented frozen references wave is affirmative.
  // Keep this strict: other waves, conditions and added requests are not inferred as consent.
  if(/^(?:i )?approve (?:for )?(?:the )?(?:references|reference batch|reference wave)(?: only)?$/.test(normalized))return 'yes';
  if(no.has(normalized)||/^(?:no|nope|nah)(?: (?:please|thanks|thank you|please don't|please do not|don't|do not|not now|not yet))?$/.test(normalized))return 'no';
  return null;
}
// Morpheus prepares the approved items itself and answers with preparation {complete, items, prepared, refused[], results[]}. A refused item is
// never hidden: each carries the item, its code (from the media error), the reason and the missing fields when Morpheus names them.
export function preparationOf(res){
  const p=res?.preparation;
  if(!p||typeof p!=='object')return null;
  const refused=(Array.isArray(p.refused)?p.refused:[]).filter(x=>x&&typeof x==='object').map(x=>{
    const d=x.details&&typeof x.details==='object'?x.details:{};
    const code=x.code??x.error??null,reason=x.reason??x.message??d.reason??d.message??null;
    const missing=x.missing??x.missing_fields??d.missing??d.missing_fields??d.fields??(d.field?[d.field]:null);
    return {...x,item:x.item??null,code,...(reason?{reason}:{}),...(missing?{missing}:{})};
  });
  return {...p,refused};
}
const refusedNote=p=>p?.refused?.length?' '+p.refused.length+' of '+(p.items??'?')+' items were REFUSED at preparation (see preparation.refused: item, code, reason, missing fields); fix those inputs and the refused items are not made.':'';
// OWNER DECISION 2026-11-09 (Nik): no price blocking. A wave or job is never refused or held for a missing, unknown or unapproved
// price; a known estimate travels as information only (estimate_credits, null when unknown). What remains checked is integrity:
// the wave is the one asked for (project, workspace, wave id, manifest hash, version, items).
const estimateOf=w=>{const n=w?.estimate_credits===null||w?.estimate_credits===undefined||w?.estimate_credits===''?NaN:Number(w.estimate_credits);return Number.isFinite(n)&&n>=0?n:null;};
function validWave(w,a){
  if(!w||w.project_id!==a.project_id||w.workspace_id!==a.workspace_id||w.wave_id!==a.wave_id
    ||!/^[a-f0-9]{64}$/.test(w.manifest_hash)||!Number.isInteger(w.version)||w.version<1
    ||!Array.isArray(w.items)||!w.items.length||w.items.length>500)fail('INVALID_CANONICAL_APPROVAL');
  return w;
}
const bindingOf=w=>({project_id:w.project_id,workspace_id:w.workspace_id,wave_id:w.wave_id,manifest_hash:w.manifest_hash,
  expected_version:w.version,estimate_credits:estimateOf(w),items_hash:approvalItemsHash(w.items)});
const same=(b,w)=>w.project_id===b.project_id&&w.workspace_id===b.workspace_id&&w.wave_id===b.wave_id
  &&w.manifest_hash===b.manifest_hash&&estimateOf(w)===b.estimate_credits&&approvalItemsHash(w.items)===b.items_hash;
const approved=(b,w)=>same(b,w)&&w.state==='approved'&&w.version===b.expected_version+1&&(!w.expires_at||Date.parse(w.expires_at)>Date.now());
const pending=(b,w)=>same(b,w)&&w.state==='pending_approval'&&w.version===b.expected_version&&(!w.expires_at||Date.parse(w.expires_at)>Date.now());
// HTTP request-timeout/client-disconnect responses do not prove the handler stopped.
const definitiveRejection=e=>e?.message==='MORPHEUS_REJECTED'&&Number.isInteger(e.status)&&e.status>=400&&e.status<500&&!([408,499].includes(e.status));
function timelyDecision(r){
  const presented=Date.parse(r.presented_at),decided=Date.parse(r.evidence?.recorded_at),expires=Date.parse(r.expires_at);
  return [presented,decided,expires].every(Number.isFinite)&&presented<=decided&&decided<expires;
}
const rejectedUnused=row=>row.result.decision==='yes'&&row.result.outcome==='delivery_rejected'&&row.jobs===0
  &&row.result.delivery_rejection?.code==='MORPHEUS_REJECTED'
  &&definitiveRejection({message:row.result.delivery_rejection.code,status:row.result.delivery_rejection.status})&&timelyDecision(row.result);
function receipt(row,w){
  const r=row.result,retry_allowed=rejectedUnused(row)&&pending(r.binding,w);
  return {presentation_id:r.presentation_id,project_id:row.project_id,workspace_id:r.binding.workspace_id,wave_id:r.binding.wave_id,
    manifest_hash:r.binding.manifest_hash,expected_version:r.binding.expected_version,estimate_credits:r.binding.estimate_credits,
    unit:'Higgsfield credits',expires_at:r.expires_at,question:r.question,items:r.items,
    outcome:r.decision==='no'?'declined':approved(r.binding,w)?'approved':retry_allowed?'delivery_rejected':r.decision==='yes'?'delivery_unknown':Date.parse(r.expires_at)<=Date.now()?'expired':'awaiting_person',
    wave_state:w.state,confirmation:r.evidence||null,retry_allowed,delivery_rejection:r.delivery_rejection||null,
    instructions:r.decision==='no'?'This presentation was declined; no cancellation or approval was performed. The saved wave state is reported separately. Do not execute it based on this declined presentation. Reconsider only after an explicit new request, using a fresh frozen wave and presentation.'
      :retry_allowed?'Morpheus definitively rejected this delivery before the one-use grant was consumed. The exact frozen wave is still pending. After correcting the rejection, explicitly use retry_delivery with this same presentation_id. The original yes and evidence remain unchanged; do not submit provider jobs from this receipt.'
      :r.decision==='yes'&&r.outcome==='delivery_rejected'&&!approved(r.binding,w)?'This rejected delivery cannot be retried against the current wave. Changed scope, an expired wave or a consumed grant requires a fresh frozen wave and presentation with a new person decision. Do not reuse this yes or submit provider jobs.'
      :r.decision==='yes'?'Read saved state before continuing. An uncertain result is not permission to repeat approval or provider submission.'
      :'Optional: ask the person this question in chat or voice and record their answer with confirm; or start the wave directly with action approve (no price approval is required). Never invent a quote.'};
}
async function rowOf(ctx,user,a){
  if(typeof a.presentation_id!=='string'||!/^approval_[a-f0-9]{64}\.[a-f0-9]{24}$/.test(a.presentation_id))fail('NO_SUCH_APPROVAL_PRESENTATION');
  const row=await ctx.store.get('sa_runs',{id:a.presentation_id?.split('.')[0]});
  if(!row||row.kind!==KIND||row.project_id!==a.project_id||row.result?.user_id!==user
    ||row.result?.binding.workspace_id!==a.workspace_id||row.result?.binding.wave_id!==a.wave_id
    ||row.result?.presentation_id!==a.presentation_id)fail('NO_SUCH_APPROVAL_PRESENTATION');
  return row;
}
async function forwardDecision(ctx,user,a,reserved,w){
  const r=reserved.result;
  try{
    const raw=await ctx.morpheus.confirmWave(user,{...r.binding,presentation_id:r.presentation_id,...providerOf(a)});
    const result=validWave(raw,a),preparation=preparationOf(raw),out=receipt(reserved,result);
    return preparation?{...out,preparation,instructions:out.instructions+refusedNote(preparation)}:out;
  }catch(e){
    // A 4xx can follow grant consumption. Never reset jobs; persist rejection only while
    // this exact attempt still owns an unused grant. Keep that fact across read outages.
    const rejected=definitiveRejection(e)?await ctx.store.update('sa_runs',{id:reserved.id},
      {job:reserved.job+1,result:{...r,outcome:'delivery_rejected',delivery_rejection:{code:e.message,status:e.status}},updated_at:instant(Date.now())},
      {job:reserved.job,jobs:0}):null;
    const current=rejected||await rowOf(ctx,user,a);
    try{return receipt(current,validWave(await ctx.morpheus.reviewWave(user,{project_id:a.project_id,workspace_id:a.workspace_id,wave_id:a.wave_id}),a));}
    catch{return {...receipt(current,w),outcome:'delivery_unknown',retry_allowed:false,instructions:'Approval delivery is unconfirmed. Use status for this same presentation; do not repeat approval or submit provider jobs. Recovery requires a fresh canonical read returning retry_allowed:true.'};}
  }
}
// The person delegated approval in the chat; the agent approves the exact frozen wave in one call. Nothing about the
// delegation is stored here (no presentation row, no evidence): the chat holds it. Returns the items and the estimate when one is known.
async function directApproval(ctx,user,a,w){
  // No price approval and no chat delegation are required (owner decision 2026-11-09): the agent starts the frozen wave.
  const binding=bindingOf(w);
  const view=x=>({project_id:x.project_id,workspace_id:x.workspace_id,wave_id:x.wave_id,wave:x.wave||null,manifest_hash:x.manifest_hash,expected_version:binding.expected_version,
    estimate_credits:estimateOf(x),unit:'Higgsfield credits',item_count:x.items.length,items:x.items,wave_state:x.state,version:x.version});
  // A wave that is not waiting (already approved or running, or expired) is reported as it is; nothing is refused.
  if(w.state!=='pending_approval'||(w.expires_at&&Date.parse(w.expires_at)<=Date.now()))
    return {...view(w),outcome:w.state==='approved'||w.state==='running'?'already_started':'not_pending',
      instructions:'This wave is '+w.state+'; nothing was started. Read it with read_wave; for new work request a new wave.'};
  let result;
  try{result=validWave(await ctx.morpheus.approveWave(user,{...binding,...providerOf(a)}),a);}
  catch(e){
    // A lost or rejected response says nothing about the grant: read the saved wave before reporting anything.
    try{result=validWave(await ctx.morpheus.reviewWave(user,{project_id:a.project_id,workspace_id:a.workspace_id,wave_id:a.wave_id}),a);}
    catch{return {...view(w),outcome:'delivery_unknown',instructions:'Approval delivery is unconfirmed. Read the wave state (read_wave) before doing anything; do not repeat approval or submit provider jobs from this result.'};}
  }
  const ok=approved(binding,result),preparation=preparationOf(result);
  return {...view(result),...(preparation?{preparation}:{}),outcome:ok?'approved':'not_approved',
    instructions:ok?'Started the exact frozen wave. Morpheus prepares and runs its items on its own (on the provider named here, else the account selection): no per-item call; read_wave shows the jobs (preparation.refused names every item it refused).'+refusedNote(preparation)+' Tell the person what started (and the estimate when one is known), then show each picture inline as it finishes. Continue with the next step of the flow.'
      :'The wave is not approved (state '+result.state+'). Nothing was approved; read the wave and, if needed, request a fresh frozen wave.'};
}
// A prepared single job (the Studio "Make this change" cast edit, or a single image) is approved by the same delegated call:
// the job id goes to the same media endpoint and the media answer comes back text-first. A media refusal keeps its code,
// message and details (the same way the native media bridge passes them) in the error detail.
async function jobApproval(ctx,user,a,ws){
  // No price approval and no chat delegation are required (owner decision 2026-11-09).
  if(a.wave_id)fail('INVALID_APPROVAL');
  let hash=a.manifest_hash,version=a.expected_version;
  if(hash===undefined&&version===undefined){
    // The prepared job's own binding, read through the native media path as this same user.
    if(typeof ctx.readJob!=='function')fail('MORPHEUS_NOT_CONFIGURED');
    const job=await ctx.readJob({project_id:a.project_id,job_id:a.job_id});
    if(!job||job.job_id!==a.job_id)fail('APPROVAL_CONTEXT_MISMATCH');
    hash=job.manifest_hash;version=job.version;
  }
  if(!/^[a-f0-9]{64}$/.test(hash||'')||!Number.isInteger(version)||version<1)fail('INVALID_APPROVAL');
  let res;
  try{res=await ctx.morpheus.approveWave(user,{project_id:a.project_id,job_id:a.job_id,manifest_hash:hash,expected_version:version});}
  catch(e){
    const r=e?.refusal;
    if(e?.message!=='MORPHEUS_REJECTED'||!r)throw e;
    const code=/^[A-Z][A-Z0-9_]*$/.test(r.code||'')?r.code:'MORPHEUS_REJECTED';
    throw Object.assign(Error(code),{detail:{...(r.code?{code:r.code}:{}),...(r.message?{message:r.message,reason:r.message}:{}),...(r.details?{details:r.details}:{}),http_status:e.status}});
  }
  const data=res&&typeof res==='object'?res:{};
  const credits=data.credits??data.price?.estimate_credits??null;
  const out={job_id:data.job_id??a.job_id,route:data.route??null,status:data.status??null,credits,
    ...(data.price?{price:data.price}:{}),project_id:a.project_id,workspace_id:ws.id};
  const text=typeof data.summary==='string'&&data.summary?data.summary:'Approved job '+out.job_id+(out.route?' on route '+out.route:'')+(out.status?', status '+out.status:'')+(credits!==null?', credits '+credits:'')+'.';
  return {text,...out,...(data.job?{job:data.job}:{}),instructions:text+' This approves only this job. Read it with morpheus_read_provider_job and report the result to the person.'};
}
export async function conversationApproval(ctx,user,a){
  if(!SCOPES.every(s=>ctx.scopes?.includes(s)))fail('FORBIDDEN_SCOPE');
  if(a.provider!==undefined&&!WAVE_PROVIDERS.includes(a.provider))fail('INVALID_APPROVAL');
  const project=await ownedProject(ctx.store,user,a.project_id),ws=await getWorkspace(ctx.store,a.project_id,a.workspace_id);
  if(a.job_id!==undefined){
    if(a.action!=='approve'||!/^job_[a-f0-9]{32}$/.test(a.job_id))fail('INVALID_APPROVAL');
    return jobApproval(ctx,user,a,ws);
  }
  if(!/^wave_[a-f0-9]{32}$/.test(a.wave_id||''))fail('INVALID_APPROVAL');
  const w=validWave(await ctx.morpheus.reviewWave(user,{project_id:a.project_id,workspace_id:ws.id,wave_id:a.wave_id}),a);
  if(a.action==='approve')return directApproval(ctx,user,a,w);
  if(a.action==='present'){
    // Optional since 2026-11-09: presenting asks the person; nothing waits on it. A wave that is not waiting is reported, not refused.
    if(w.state!=='pending_approval'||(w.expires_at&&Date.parse(w.expires_at)<=Date.now()))
      return {project_id:a.project_id,workspace_id:ws.id,wave_id:w.wave_id,wave_state:w.state,estimate_credits:estimateOf(w),outcome:'not_pending',
        instructions:'This wave is '+w.state+'; there is nothing to present. Read it with read_wave.'};
    const binding=bindingOf(w),id='approval_'+hash([user,binding]),now=Date.now();
    let row=await ctx.store.get('sa_runs',{id});
    if(row&&(row.project_id!==a.project_id||row.kind!==KIND||row.result?.user_id!==user||canonical(row.result.binding)!==canonical(binding)))fail('APPROVAL_CONTEXT_MISMATCH');
    if(row&&(row.result.decision||Date.parse(row.result.expires_at)>now))return receipt(row,w);
    const ids=[...new Set(w.items.map(i=>i.node).filter(x=>typeof x==='string'))].slice(0,25);
    const names=new Map((ids.length?await ctx.store.list('sa_nodes',{project_id:a.project_id,id:ids},{limit:25}):[]).map(n=>[n.id,n.name]));
    const items=w.items.map((i,index)=>({label:itemName(i,names,index)+' · '+String(i.slot||'media').replaceAll('_',' '),credits:Number.isFinite(Number(i.credits))&&i.credits!==null&&i.credits!==''?Number(i.credits):null}));
    const title=({references:'References',cover:'Project cover',storyboards:'Storyboards',output:'Output media',clip:'Clips',rebuild:'Rebuild stale media',all:'All stages'})[w.wave]||'Media';
    const cost=binding.estimate_credits===null?'':', estimated '+binding.estimate_credits+' Higgsfield credits';
    const question=title+' for '+ws.name+' in '+project.name+': '+items.length+' items'+cost+'. Shall I start this batch? Say yes to start or no to hold it. This covers only this frozen batch.';
    const result={user_id:user,binding,presentation_id:id+'.'+randomBytes(12).toString('hex'),presented_at:instant(now),expires_at:instant(now+PRESENTATION_TTL_MS),question,items,decision:null,outcome:'awaiting_person'};
    // status done means this recording operation completed; result.outcome is the approval state.
    // It must never enter the background ingest run queue or its interrupted-run sweep.
    if(row){
      const renewed=await ctx.store.update('sa_runs',{id},{job:row.job+1,result,updated_at:instant(now)},{job:row.job});
      row=renewed||await ctx.store.get('sa_runs',{id});
    }else{
      try{row=await ctx.store.insert('sa_runs',{id,project_id:a.project_id,kind:KIND,status:'done',job:0,jobs:0,result,error:null,finished_at:instant(now)});}
      catch(e){if(e.message!=='CONFLICT')throw e;row=await ctx.store.get('sa_runs',{id});}
    }
    return receipt(row,w);
  }
  if(!['confirm','status','retry_delivery'].includes(a.action))fail('UNKNOWN_ACTION');
  const row=await rowOf(ctx,user,a),r=row.result,b=r.binding;
  if(a.action==='status')return receipt(row,w);
  if(a.action==='retry_delivery'){
    if(r.decision==='yes'&&approved(b,w))return receipt(row,w);
    if(!rejectedUnused(row))fail('APPROVAL_DELIVERY_NOT_RETRYABLE');
    if(!pending(b,w))fail('APPROVAL_PRESENTATION_STALE');
    const reserved=await ctx.store.update('sa_runs',{id:row.id},
      {job:row.job+1,result:{...r,outcome:'delivery_unknown',delivery_rejection:null},updated_at:instant(Date.now())},{job:row.job,jobs:0});
    if(!reserved)return receipt(await rowOf(ctx,user,a),w);
    return forwardDecision(ctx,user,a,reserved,w);
  }
  if(r.decision)return receipt(row,w);
  const decidedAt=Date.now();
  if(!Number.isFinite(Date.parse(r.expires_at))||Date.parse(r.expires_at)<=decidedAt||!Number.isFinite(Date.parse(r.presented_at))||Date.parse(r.presented_at)>decidedAt)fail('APPROVAL_PRESENTATION_EXPIRED');
  if(!pending(b,w))fail('APPROVAL_PRESENTATION_STALE');
  if(a.in_reply_to_presented_estimate!==true||!['chat','voice'].includes(a.channel))fail('APPROVAL_CLARIFICATION_REQUIRED');
  const decision=personAnswer(a.person_quote);
  if(!decision)fail('APPROVAL_CLARIFICATION_REQUIRED');
  const evidence={provenance:'agent_attested_person_response',channel:a.channel,quote:a.person_quote,
    in_reply_to_presented_estimate:true,recorded_at:instant(decidedAt),...(typeof a.person_message_id==='string'?{person_message_id:a.person_message_id.slice(0,200)}:{})};
  const reserved=await ctx.store.update('sa_runs',{id:row.id},{job:row.job+1,result:{...r,decision,evidence,outcome:decision==='no'?'declined':'delivery_unknown'},updated_at:instant(decidedAt)},{job:row.job});
  if(!reserved)return receipt(await rowOf(ctx,user,a),w); // first decision wins independent of wording
  if(decision==='no')return receipt(reserved,w);
  return forwardDecision(ctx,user,a,reserved,w);
}
// Internal MW verification, separate from verify_press. Never reports a conversation response as a widget press.
export async function verifyApprovalConfirmation(store,user,a){
  await ownedProject(store,user,a.project_id);
  const row=await rowOf({store},user,a),r=row.result;
  if(r.decision!=='yes'||r.outcome!=='delivery_unknown'||r.evidence?.provenance!=='agent_attested_person_response'||!timelyDecision(r)
    ||canonical(r.binding)!==canonical(Object.fromEntries(Object.keys(r.binding).map(k=>[k,a[k]]))))return {valid:false,reason:'mismatch'};
  // Consent must have arrived inside its presentation window; later verification does not
  // invalidate a timely decision. MW separately checks the current canonical wave expiry.
  // One grant for this first recorded decision. Lost delivery or a consumed grant is never replayed.
  const used=await store.update('sa_runs',{id:row.id},{jobs:1},{jobs:0,job:row.job});
  return used?{valid:true,provenance:r.evidence.provenance,channel:r.evidence.channel,presentation_id:r.presentation_id}:{valid:false,reason:'used'};
}
