// Separate conversation confirmation handoff. No widget press_id is fabricated.
import {z} from 'zod';
import {createHash} from 'node:crypto';
import {canonicalJson} from '../press.js';
import {projectId,workspaceId,waveId} from '../ids.js';
import {unitOf} from './waves.js';
import {FRAME_LOOP_NEXT,prepareWaveItem} from '../tools/execution.js';
import {detailsOf} from '../surfaces.js';
import {beginWavePreparation,completeWavePreparation,startWavePreparationItem,finishWavePreparationItem} from './wave-preparation-status.js';
const scope={project_id:projectId,workspace_id:workspaceId,wave_id:waveId};
export const reviewWaveInput=z.object(scope).strict();
export const confirmWaveInput=z.object({...scope,presentation_id:z.string().regex(/^approval_[a-f0-9]{64}\.[a-f0-9]{24}$/),
  manifest_hash:z.string().regex(/^[a-f0-9]{64}$/),expected_version:z.number().int().positive(),
  estimate_credits:z.number().finite().nonnegative().optional(),items_hash:z.string().regex(/^[a-f0-9]{64}$/),
  provider:z.enum(['higgsfield','runway','morpheus_wallet']).optional()}).strict();
const fail=(message,status=409)=>{throw Object.assign(Error(message),{status});};
export async function reviewConversationWave(ctx,p){
  const w=await ctx.repo.wave(ctx.owner,'read',p);
  if(w.project_id!==p.project_id||w.workspace_id!==p.workspace_id||w.wave_id!==p.wave_id)fail('approval_context_mismatch',403);
  return w;
}
// The exact frozen binding the person (or agent) was shown: still pending, same version, manifest hash, price and item list, not expired.
// items_hash is checked when given. A stale binding is refused (409) before anything is approved. No price blocking (owner decision
// 2026-11-09): the estimate is information only, so a missing or different estimate never refuses the approval.
function assertFrozen(w,p){
  const items_hash=createHash('sha256').update(canonicalJson(w.items)).digest('hex');
  if(w.state!=='pending_approval'||w.version!==p.expected_version||w.manifest_hash!==p.manifest_hash
    ||(p.items_hash!==undefined&&items_hash!==p.items_hash)||(w.expires_at&&Date.parse(w.expires_at)<=Date.now()))fail('approval_presentation_stale');
}
export const approveWaveInput=z.object({...scope,manifest_hash:z.string().regex(/^[a-f0-9]{64}$/),expected_version:z.number().int().positive(),
  estimate_credits:z.number().finite().nonnegative().optional(),items_hash:z.string().regex(/^[a-f0-9]{64}$/).optional(),
  // Owner decision (D2): the account's selection is the default; a provider the person names overrides it for every item of this wave.
  provider:z.enum(['higgsfield','runway','morpheus_wallet']).optional()}).strict();
// An agent's own tool call approves one frozen wave directly (Nik D-20261031-122). Nothing about the delegation is stored; the existing approval
// SQL (mwcp_wave_approve) still checks owner, hash and version. The price is returned on every approval. generate_all's wave is one wave.
// The approved wave's items are prepared server-side, exactly as the Studio does after its own approval (one path: prepareWaveItem: the provider the
// approve call names, else the provider selected in the person's account, else the Wallet: execution/native.js selectRoute; keyed per item so a repeat prepares nothing twice). The queue then submits them. A refused item is reported, never hidden, and does
// not undo the approval. Answers within PREPARE_WAIT_MS; slower items keep preparing and the result says so (read_wave shows the jobs).
const PREPARE_WAIT_MS=8000;
export const prepareKey=(wave_id,item)=>('prep_'+wave_id+'_'+item).replace(/[^a-z0-9_]/gi,'_').slice(0,100);
export async function prepareApprovedWave(ctx,w,{wait=PREPARE_WAIT_MS,provider}={}){
  const results=[];
  const progress=beginWavePreparation({owner:ctx.owner,project_id:w.project_id,workspace_id:w.workspace_id,wave_id:w.wave_id},w.items?.length??0);
  const waveCtx={...ctx,wavePreparation:progress};
  const work=(async()=>{
    try{
      for(const it of w.items??[]){
        const item=it?.key;if(typeof item!=='string')continue;
        startWavePreparationItem(progress,it);
        try{
          const r=(await prepareWaveItem(waveCtx,{project_id:w.project_id,wave_id:w.wave_id,item,...(provider?{provider}:{}),idempotency_key:prepareKey(w.wave_id,item)})).data;
          const result={item,state:r?.state??null,job_id:r?.job_id??null};
          results.push(result);
          finishWavePreparationItem(progress,result);
        }catch(error){
          // A later frame of a board waits for the frame before it to be kept (D1): it is not a refusal; it is prepared after that keep.
          if(error.message==='previous_frame_not_kept'){
            const result={item,state:'waits_for_kept_frame',previous:error.details?.item??null};
            results.push(result);finishWavePreparationItem(progress,result);continue;
          }
          const details=detailsOf(error);
          const code=error.code??error.message;
          ctx.log?.({event:'wave_item_prepare_failed',wave_id:w.wave_id,item,code,...(details?{details}:{})});
          const result={item,error:error.message,code,reason:details?.missing?'The graph does not give '+details.missing.join(', ')+(details.route?' for '+details.route:'')+'.':(error.details?.reason??error.message),...(details?{details}:{})};
          results.push(result);
          finishWavePreparationItem(progress,result);
        }
      }
      return true;
    }finally{
      completeWavePreparation(progress);
    }
  })();
  let timer;
  const done=await Promise.race([work,new Promise(r=>{timer=setTimeout(()=>r(false),wait);})]);
  clearTimeout(timer);
  const later=results.filter(r=>r.state==='waits_for_kept_frame');
  const frames=(w.items??[]).some(i=>i?.route==='board_frame');
  return {complete:done,items:w.items?.length??0,prepared:results.filter(r=>!r.error&&r.state!=='waits_for_kept_frame').length,refused:results.filter(r=>r.error),
    ...(later.length?{waits_for_kept_frame:later.map(r=>r.item)}:{}),...(frames?{next:FRAME_LOOP_NEXT}:{}),results:[...results]};
}
export async function approveFrozenWave(ctx,p){
  const w=await reviewConversationWave(ctx,p);
  assertFrozen(w,p);
  const result=await ctx.repo.approveWave(ctx.owner,p.wave_id,p.manifest_hash,p.expected_version);
  return {...result,price:{estimate_credits:Number(result.estimate_credits??w.estimate_credits),unit:unitOf(w.items),items:w.items.length},preparation:await prepareApprovedWave(ctx,w,{provider:p.provider})};
}
export async function confirmConversationWave(ctx,p){
  const w=await reviewConversationWave(ctx,p);
  assertFrozen(w,p);
  const answer=await ctx.storyAtom.verifyApprovalConfirmation(ctx.owner,p);
  if(answer?.valid!==true||answer.provenance!=='agent_attested_person_response'||!['chat','voice'].includes(answer.channel)
    ||answer.presentation_id!==p.presentation_id)fail('approval_confirmation_required',403);
  // Existing SQL locks the owned wave and compares frozen hash/version; no job/provider submission happens here.
  const result=await ctx.repo.approveWave(ctx.owner,p.wave_id,p.manifest_hash,p.expected_version);
  return {...result,approval_provenance:{kind:answer.provenance,channel:answer.channel,presentation_id:p.presentation_id},preparation:await prepareApprovedWave(ctx,w,{provider:p.provider})};
}
