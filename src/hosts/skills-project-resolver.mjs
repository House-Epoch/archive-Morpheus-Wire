import {withRuntimeTx} from '../application/runs/store.mjs';

export const STORY_SKILL_CONTEXT_HANDLES=Object.freeze(['context.time_points','context.tp_pool_window','context.source_window',
  'context.dialogue_fragments','context.dialogue_lines','context.beat_intervals','context.story_occurrences',
  'context.class_lexicon','context.prop_states','context.progression_timeline','context.wardrobe_state_pair']);

/** Composition adapter: Story reads its own database; Runtime reads only its receipts. */
export function createSkillsProjectResolver({storyReadPort=null,sql=null}={}){
 return{
  async resolveContext({projectId,ownerAuthId,handles,sourceId,dataCursor=0,dataLimit=5}){
   if(!projectId||!ownerAuthId)throw new Error('Verified owner and project scope required');
   const values={};
   for(const handle of handles){
    if(!STORY_SKILL_CONTEXT_HANDLES.includes(handle)){
     values[handle]={status:'unsupported',data:null,provenance:'unobserved',reason:'owner_context_handle_not_implemented',
      note:'This declared handle has no configured public owner resolver. No data or media was synthesized.'};continue;
    }
    if(typeof storyReadPort?.readSkillContextPage!=='function'){
     values[handle]={status:'unsupported',data:null,provenance:'unobserved',reason:'story_context_read_port_unavailable'};continue;
    }
    const result=await storyReadPort.readSkillContextPage({projectId,ownerAuthId,handle,sourceId,cursor:dataCursor,limit:dataLimit});
    values[handle]={...result,scope:{projectId,ownerAuthId},owner:'story-atom',
      provenance:result?.data===null?'unobserved':result?.provenance ?? 'story_owner_read'};
   }
   return values;
  },
  async resolveRecovery({projectId,ownerAuthId,failureRequestId,failureOperation}){
   if(!projectId||!ownerAuthId)throw new Error('Verified owner and project scope required');
   if(!sql)return{status:'unobserved',data:null,provenance:'unobserved',reason:'runtime_receipt_store_unavailable'};
   return withRuntimeTx(sql,ownerAuthId,async tx=>{
    const rows=await tx`SELECT receipt_id,payload,created_at FROM runtime_private.hook_receipts
      WHERE project_id=${projectId} AND owner_auth_id=${ownerAuthId}::uuid
      AND hook_name='runtime.command_receipt' AND payload->>'kind'='command_receipt'
      AND payload->>'requestId'=${failureRequestId}
      AND (${failureOperation ?? null}::text IS NULL OR payload->>'operation'=${failureOperation ?? null})
      ORDER BY created_at DESC,receipt_id LIMIT 2`;
    if(rows.length!==1)return{status:'unobserved',data:null,provenance:'unobserved',
      reason:rows.length?'ambiguous_failure_request_add_operation':'scoped_failure_receipt_not_found'};
    const row=rows[0],stored=row.payload,result=stored.result;
    if(!['failed','blocked','conflict','uncertain'].includes(result?.outcome))return{
      status:'unobserved',data:null,provenance:'unobserved',reason:'selected_receipt_is_not_a_failure'};
    return{status:'observed',provenance:'runtime_owner_receipt',scope:{projectId,ownerAuthId},
      data:{receiptId:row.receipt_id,requestId:stored.requestId,operation:stored.operation,outcome:result.outcome,
        revision:result.revision ?? 0,error:result.error ?? null,recordedAt:row.created_at}};
   });
  },
 };
}
