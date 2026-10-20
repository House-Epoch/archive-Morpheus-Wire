// Conversation approval is separate from widget presses. The authenticated agent attests the
// person's current response; this service cannot authenticate a raw chat/voice transcript.
import {createHash,randomBytes} from 'node:crypto';
import {ownedProject} from './projects.mjs';
import {getWorkspace} from './workspaces.mjs';
import {canonical} from './presses.mjs';

export const PRESENTATION_TTL_MS=15*60*1000;
const KIND='approval_confirmation',SCOPES=['projects:read','projects:write','media:read','media:write'];
const fail=code=>{throw Error(code);};
const hash=value=>createHash('sha256').update(canonical(value)).digest('hex');
const instant=now=>new Date(now).toISOString();
export const approvalItemsHash=items=>hash(items);
const yes=new Set(['yes','yes please','yes proceed','yes go ahead','yes i approve','i approve','approve','approved','sure','sure go ahead','okay','ok','go ahead','please proceed','proceed','absolutely','certainly']);
const no=new Set(['no','no thanks','no thank you','nope','not now','not yet','do not proceed',"don't proceed",'do not approve',"don't approve",'decline','declined','cancel','cancel that','stop']);
export function personAnswer(quote){
  if(typeof quote!=='string'||quote.length>2000)return null;
  const normalized=quote.trim().toLowerCase().replaceAll('’',"'").replace(/[.,!?;:]/g,'').replace(/\s+/g,' ');
  if(yes.has(normalized)||/^(?:yes|yeah|yep|yup|sure|okay|ok)(?: (?:please|do it|proceed|go ahead|please proceed|please go ahead|i approve|that sounds good))?$/.test(normalized))return 'yes';
  if(no.has(normalized)||/^(?:no|nope|nah)(?: (?:please|thanks|thank you|please don't|please do not|don't|do not|not now|not yet))?$/.test(normalized))return 'no';
  return null;
}
function validWave(w,a){
  if(!w||w.project_id!==a.project_id||w.workspace_id!==a.workspace_id||w.wave_id!==a.wave_id
    ||!/^[a-f0-9]{64}$/.test(w.manifest_hash)||!Number.isInteger(w.version)||w.version<1
    ||!Array.isArray(w.items)||!w.items.length||w.items.length>500
    ||w.estimate_credits===null||w.estimate_credits===undefined||w.estimate_credits===''
    ||!Number.isFinite(Number(w.estimate_credits))||Number(w.estimate_credits)<0)fail('INVALID_CANONICAL_APPROVAL');
  return w;
}
const bindingOf=w=>({project_id:w.project_id,workspace_id:w.workspace_id,wave_id:w.wave_id,manifest_hash:w.manifest_hash,
  expected_version:w.version,estimate_credits:Number(w.estimate_credits),items_hash:approvalItemsHash(w.items)});
const same=(b,w)=>w.project_id===b.project_id&&w.workspace_id===b.workspace_id&&w.wave_id===b.wave_id
  &&w.manifest_hash===b.manifest_hash&&Number(w.estimate_credits)===b.estimate_credits&&approvalItemsHash(w.items)===b.items_hash;
const approved=(b,w)=>same(b,w)&&w.state==='approved'&&w.version===b.expected_version+1&&(!w.expires_at||Date.parse(w.expires_at)>Date.now());
function receipt(row,w){
  const r=row.result;
  return {presentation_id:r.presentation_id,project_id:row.project_id,workspace_id:r.binding.workspace_id,wave_id:r.binding.wave_id,
    manifest_hash:r.binding.manifest_hash,expected_version:r.binding.expected_version,estimate_credits:r.binding.estimate_credits,
    unit:'Higgsfield credits',expires_at:r.expires_at,question:r.question,items:r.items,
    outcome:r.decision==='no'?'declined':approved(r.binding,w)?'approved':r.decision==='yes'?'delivery_unknown':Date.parse(r.expires_at)<=Date.now()?'expired':'awaiting_person',
    wave_state:w.state,confirmation:r.evidence||null,
    instructions:r.decision==='no'?'This presentation was declined; no cancellation or approval was performed. The saved wave state is reported separately. Do not execute it based on this declined presentation. Reconsider only after an explicit new request, using a fresh frozen wave and presentation.'
      :r.decision==='yes'?'Read saved state before continuing. An uncertain result is not permission to repeat approval or provider submission.'
      :'Present this exact estimate and question in chat or voice, then wait for the person’s current contextual answer. Never invent a quote. A preview or refresh grants no approval.'};
}
async function rowOf(ctx,user,a){
  if(typeof a.presentation_id!=='string'||!/^approval_[a-f0-9]{64}\.[a-f0-9]{24}$/.test(a.presentation_id))fail('NO_SUCH_APPROVAL_PRESENTATION');
  const row=await ctx.store.get('sa_runs',{id:a.presentation_id?.split('.')[0]});
  if(!row||row.kind!==KIND||row.project_id!==a.project_id||row.result?.user_id!==user
    ||row.result?.binding.workspace_id!==a.workspace_id||row.result?.binding.wave_id!==a.wave_id
    ||row.result?.presentation_id!==a.presentation_id)fail('NO_SUCH_APPROVAL_PRESENTATION');
  return row;
}
export async function conversationApproval(ctx,user,a){
  if(!SCOPES.every(s=>ctx.scopes?.includes(s)))fail('FORBIDDEN_SCOPE');
  const project=await ownedProject(ctx.store,user,a.project_id),ws=await getWorkspace(ctx.store,a.project_id,a.workspace_id);
  if(!/^wave_[a-f0-9]{32}$/.test(a.wave_id||''))fail('INVALID_APPROVAL');
  const w=validWave(await ctx.morpheus.reviewWave(user,{project_id:a.project_id,workspace_id:ws.id,wave_id:a.wave_id}),a);
  if(a.action==='present'){
    if(w.state!=='pending_approval'||(w.expires_at&&Date.parse(w.expires_at)<=Date.now()))fail('APPROVAL_NOT_PENDING');
    const binding=bindingOf(w),id='approval_'+hash([user,binding]),now=Date.now();
    let row=await ctx.store.get('sa_runs',{id});
    if(row&&(row.project_id!==a.project_id||row.kind!==KIND||row.result?.user_id!==user||canonical(row.result.binding)!==canonical(binding)))fail('APPROVAL_CONTEXT_MISMATCH');
    if(row&&(row.result.decision||Date.parse(row.result.expires_at)>now))return receipt(row,w);
    const ids=[...new Set(w.items.map(i=>i.node).filter(x=>typeof x==='string'))].slice(0,25);
    const names=new Map((ids.length?await ctx.store.list('sa_nodes',{project_id:a.project_id,id:ids},{limit:25}):[]).map(n=>[n.id,n.name]));
    const items=w.items.map((i,index)=>({label:(names.get(i.node)||'Media item '+(index+1))+' · '+String(i.slot||'media').replaceAll('_',' '),credits:Number(i.credits)}));
    const title=({references:'References',cover:'Project cover',storyboards:'Storyboards',output:'Output media',rebuild:'Rebuild stale media'})[w.wave]||'Media';
    const question=title+' for '+ws.name+' in '+project.name+': '+items.length+' items, estimated '+binding.estimate_credits+' Higgsfield credits. Do you approve this batch? Say yes to approve or no to decline. This covers only this frozen batch.';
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
  if(!['confirm','status'].includes(a.action))fail('UNKNOWN_ACTION');
  const row=await rowOf(ctx,user,a),r=row.result,b=r.binding;
  if(a.action==='status'||r.decision)return receipt(row,w);
  if(Date.parse(r.expires_at)<=Date.now())fail('APPROVAL_PRESENTATION_EXPIRED');
  if(!same(b,w)||w.version!==b.expected_version||w.state!=='pending_approval'||(w.expires_at&&Date.parse(w.expires_at)<=Date.now()))fail('APPROVAL_PRESENTATION_STALE');
  if(a.in_reply_to_presented_estimate!==true||!['chat','voice'].includes(a.channel))fail('APPROVAL_CLARIFICATION_REQUIRED');
  const decision=personAnswer(a.person_quote);
  if(!decision)fail('APPROVAL_CLARIFICATION_REQUIRED');
  const evidence={provenance:'agent_attested_person_response',channel:a.channel,quote:a.person_quote,
    in_reply_to_presented_estimate:true,recorded_at:instant(Date.now()),...(typeof a.person_message_id==='string'?{person_message_id:a.person_message_id.slice(0,200)}:{})};
  const reserved=await ctx.store.update('sa_runs',{id:row.id},{job:row.job+1,result:{...r,decision,evidence,outcome:decision==='no'?'declined':'delivery_unknown'},updated_at:instant(Date.now())},{job:row.job});
  if(!reserved)return receipt(await rowOf(ctx,user,a),w); // first decision wins independent of wording
  if(decision==='no')return receipt(reserved,w);
  try{
    const result=validWave(await ctx.morpheus.confirmWave(user,{...b,presentation_id:r.presentation_id}),a);
    return receipt(reserved,result);
  }catch{
    // Approval may have committed. Reconcile only: never create another presentation or repeat the forward.
    try{return receipt(reserved,validWave(await ctx.morpheus.reviewWave(user,{project_id:a.project_id,workspace_id:ws.id,wave_id:a.wave_id}),a));}
    catch{return {...receipt(reserved,w),outcome:'delivery_unknown',instructions:'Approval delivery is unconfirmed. Use status for this same presentation; do not repeat approval or submit provider jobs.'};}
  }
}
// Internal MW verification, separate from verify_press. Never reports a conversation response as a widget press.
export async function verifyApprovalConfirmation(store,user,a){
  await ownedProject(store,user,a.project_id);
  const row=await rowOf({store},user,a),r=row.result;
  if(r.decision!=='yes'||r.evidence?.provenance!=='agent_attested_person_response'||Date.parse(r.expires_at)<=Date.now()
    ||canonical(r.binding)!==canonical(Object.fromEntries(Object.keys(r.binding).map(k=>[k,a[k]]))))return {valid:false,reason:'mismatch'};
  // One grant for this first recorded decision. A lost verification/approval response is read-reconciled, not replayed.
  const used=await store.update('sa_runs',{id:row.id},{jobs:1},{jobs:0,job:row.job});
  return used?{valid:true,provenance:r.evidence.provenance,channel:r.evidence.channel,presentation_id:r.presentation_id}:{valid:false,reason:'used'};
}
