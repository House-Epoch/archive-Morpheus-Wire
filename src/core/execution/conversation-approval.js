// Separate conversation confirmation handoff. No widget press_id is fabricated.
import {z} from 'zod';
import {createHash} from 'node:crypto';
import {canonicalJson} from '../press.js';
import {projectId,workspaceId,waveId} from '../ids.js';
const scope={project_id:projectId,workspace_id:workspaceId,wave_id:waveId};
export const reviewWaveInput=z.object(scope).strict();
export const confirmWaveInput=z.object({...scope,presentation_id:z.string().regex(/^approval_[a-f0-9]{64}\.[a-f0-9]{24}$/),
  manifest_hash:z.string().regex(/^[a-f0-9]{64}$/),expected_version:z.number().int().positive(),
  estimate_credits:z.number().finite().nonnegative(),items_hash:z.string().regex(/^[a-f0-9]{64}$/)}).strict();
const fail=(message,status=409)=>{throw Object.assign(Error(message),{status});};
export async function reviewConversationWave(ctx,p){
  const w=await ctx.repo.wave(ctx.owner,'read',p);
  if(w.project_id!==p.project_id||w.workspace_id!==p.workspace_id||w.wave_id!==p.wave_id)fail('approval_context_mismatch',403);
  return w;
}
// The exact frozen binding the person (or agent) was shown: still pending, same version, manifest hash, price and item list, not expired.
// estimate_credits and items_hash are checked when given. A stale binding is refused (409) before anything is approved.
function assertFrozen(w,p){
  const items_hash=createHash('sha256').update(canonicalJson(w.items)).digest('hex');
  if(w.state!=='pending_approval'||w.version!==p.expected_version||w.manifest_hash!==p.manifest_hash
    ||w.estimate_credits===null||w.estimate_credits===undefined
    ||(p.estimate_credits!==undefined&&Number(w.estimate_credits)!==p.estimate_credits)
    ||(p.items_hash!==undefined&&items_hash!==p.items_hash)||(w.expires_at&&Date.parse(w.expires_at)<=Date.now()))fail('approval_presentation_stale');
}
export const approveWaveInput=z.object({...scope,manifest_hash:z.string().regex(/^[a-f0-9]{64}$/),expected_version:z.number().int().positive(),
  estimate_credits:z.number().finite().nonnegative().optional(),items_hash:z.string().regex(/^[a-f0-9]{64}$/).optional()}).strict();
// An agent's own tool call approves one frozen wave directly (Nik D-20261031-122). Nothing about the delegation is stored; the existing approval
// SQL (mwcp_wave_approve) still checks owner, hash and version. The price is returned on every approval. generate_all's wave is one wave.
export async function approveFrozenWave(ctx,p){
  const w=await reviewConversationWave(ctx,p);
  assertFrozen(w,p);
  const result=await ctx.repo.approveWave(ctx.owner,p.wave_id,p.manifest_hash,p.expected_version);
  return {...result,price:{estimate_credits:Number(result.estimate_credits??w.estimate_credits),unit:'Higgsfield credits',items:w.items.length}};
}
export async function confirmConversationWave(ctx,p){
  const w=await reviewConversationWave(ctx,p);
  assertFrozen(w,p);
  const answer=await ctx.storyAtom.verifyApprovalConfirmation(ctx.owner,p);
  if(answer?.valid!==true||answer.provenance!=='agent_attested_person_response'||!['chat','voice'].includes(answer.channel)
    ||answer.presentation_id!==p.presentation_id)fail('approval_confirmation_required',403);
  // Existing SQL locks the owned wave and compares frozen hash/version; no job/provider submission happens here.
  const result=await ctx.repo.approveWave(ctx.owner,p.wave_id,p.manifest_hash,p.expected_version);
  return {...result,approval_provenance:{kind:answer.provenance,channel:answer.channel,presentation_id:p.presentation_id}};
}
