import { buildFailureReport, sanitizeTelemetryPayload } from '../../observability/trace-and-report.mjs';
import { withRuntimeTx, listPendingOutboxEvents, applyInboxEvent, patchOutboxEvent } from './store.mjs';

/** Post-commit work has its own durable state. It can never authorize another command effect. */
export async function processLifecycleEvent({ event, hookDispatcher, acknowledge, persist, diagnostic = async()=>{}, maxAttempts = 3, onlyCommit = false }) {
  let current=event;
  const failures=[];
  const save=async patch=>{current=await persist(patch);};
  async function report(boundary,error){
    const code=error?.denialCode??error?.code??'lifecycle_delivery_deferred';
    const report=buildFailureReport({stage:'post_commit_lifecycle',code,boundary,
      observedFacts:[`Committed state is preserved; pending ${boundary} delivery for event ${current.eventId}.`],
      observed:{eventId:current.eventId,committedPreserved:true,detail:error?.message??code},causeStatus:'reconcile_required'});
    failures.push({boundary,code,committedPreserved:true});
    try{await diagnostic(report);}catch{} // Telemetry outage cannot roll back an acknowledged command.
  }
  async function hook(boundary,input,attemptField,max){
    if(!hookDispatcher?.dispatchBoundary){await report(boundary,{code:'lifecycle_hook_dispatcher_unavailable'});return false;}
    const declared=hookDispatcher.listDefinitions?.().filter(def=>def.eventType===boundary&&def.requirement!=='advisory').map(def=>def.maxAttempts).filter(Number.isSafeInteger)??[];
    const bound=Math.min(max,...declared);
    for(let retry=0;retry<bound;retry++){
      const attempt=Number(current[attemptField]??0)+1;
      // Persist the attempt before invoking a handler. A crash is recovered using
      // the same source event and handler idempotency key, never the command.
      await save({[attemptField]:attempt});
      let result;
      try{result=await hookDispatcher.dispatchBoundary({boundary,eventId:current.eventId,projectId:current.projectId,
        ownerAuthId:current.ownerAuthId,runId:current.payload?.runId??current.aggregateId,
        deliveryAttempt:attempt,input});}
      catch(error){await report(boundary,error);continue;}
      if(result?.ok){
        for(const failure of result.advisoryFailures??[])await report(boundary,{code:failure.diagnosticCodes?.[0]??'advisory_hook_failed'});
        return true;
      }
      await report(boundary,result??{code:'lifecycle_hook_result_missing'});
    }
    return false;
  }
  if(current.commitHookPending){
    const ok=await hook('command.receiptCommitted',{receiptId:current.committedReceiptId,requestId:current.payload?.requestId,
      outboxEventId:current.eventId},'commitHookAttempt',1);
    if(!ok)return {event:current,pending:true,failures};
    await save({commitHookPending:false});
  }
  if(onlyCommit)return {event:current,pending:!current.deliveredAt,failures};
  if(current.turnEndHookPending){
    // Only a persisted host observation owns this boundary. Commands and a
    // generic session detach never manufacture a turn-ended event.
    const ok=await hook('agent.turn.ended',current.turnEndInput,'turnEndHookAttempt',1);
    if(!ok)return {event:current,pending:true,failures};
    await save({turnEndHookPending:false});
  }
  if(current.postHookPending){
    const ok=await hook(current.postHookBoundary,current.postHookInput,'postHookAttempt',1);
    if(!ok)return {event:current,pending:true,failures};
    await save({postHookPending:false});
  }
  let deduplicated=Boolean(current.deliveredAt),deliveryAttempts=0;
  if(!current.deliveredAt){
    let acknowledged=false;
    for(let attempt=1;attempt<=maxAttempts;attempt++){
      deliveryAttempts=attempt;
      try{const response=await acknowledge(current,attempt);if(!response?.ok)throw Object.assign(new Error(response?.code??'consumer_ack_missing'),{code:response?.code});deduplicated=Boolean(response.deduplicated);acknowledged=true;break;}
      catch(error){await report('outbox.consumer_acknowledged',error);}
    }
    if(!acknowledged)return {event:current,pending:true,failures};
    // applyInboxEvent already saves acknowledgement in the same SQL transaction.
    // The memory implementation saves the same state here.
    await save({deliveredAt:current.deliveredAt??new Date().toISOString(),deliveryHookPending:true});
  }
  if(current.deliveryHookPending){
    const ok=await hook('receipt.delivered',{eventId:current.eventId,delivered:true},'deliveryHookAttempt',maxAttempts);
    if(!ok)return {event:current,pending:true,failures,consumerAcknowledged:true,deduplicated,attempts:deliveryAttempts};
    await save({deliveryHookPending:false});
  }
  return {event:current,pending:false,failures,consumerAcknowledged:true,deduplicated,attempts:deliveryAttempts};
}

export async function persistLifecycleDiagnostic(sql,{projectId,ownerAuthId,eventId,report}){
  const payload=sanitizeTelemetryPayload({actor:'morpheus-runtime',committedPreserved:true,eventId,report:report.wireReport??report});
  return withRuntimeTx(sql,ownerAuthId,tx=>tx`INSERT INTO runtime_private.hook_receipts(receipt_id,project_id,owner_auth_id,hook_name,event_key,payload)
    VALUES(${'lifecycle_diag_'+eventId},${projectId},${ownerAuthId}::uuid,'runtime.lifecycle_diagnostic',${eventId},${tx.json(payload)})
    ON CONFLICT(receipt_id) DO UPDATE SET payload=EXCLUDED.payload
    WHERE runtime_private.hook_receipts.project_id=EXCLUDED.project_id AND runtime_private.hook_receipts.owner_auth_id=EXCLUDED.owner_auth_id`);
}

export async function deliverPendingOutbox({sql,hookDispatcher=null,projectId,ownerAuthId,consumerName='runtime_continuation',deliverFn=null,maxAttempts=3,eventIds=null,onlyCommit=false,onTelemetryEvent=null}){
  if(!Number.isSafeInteger(maxAttempts)||maxAttempts<1||maxAttempts>10)throw new Error('Invalid bounded outbox attempt count');
  const pending=await listPendingOutboxEvents(sql,{projectId,ownerAuthId});
  const delivered=[],deferred=[];
  for(const body of pending){
    if(eventIds&&!eventIds.includes(body.eventId))continue;
    const event={...body,ownerAuthId};
    try{
      const result=await processLifecycleEvent({event,hookDispatcher,maxAttempts,onlyCommit,
        persist:patch=>patchOutboxEvent(sql,{projectId,ownerAuthId,eventId:event.eventId,patch}).then(updated=>({...updated,ownerAuthId})),
        diagnostic:async report=>{await persistLifecycleDiagnostic(sql,{projectId,ownerAuthId,eventId:event.eventId,report});if(onTelemetryEvent)await onTelemetryEvent(report);},
        acknowledge:async(ev,attempt)=>{if(deliverFn)await deliverFn(ev,attempt);return applyInboxEvent(sql,{consumerName,producerDomain:'runtime',eventId:ev.eventId,projectId,ownerAuthId,payloadDigest:ev.payloadDigest,eventPayload:ev.payload});},
      });
      if(result.pending)deferred.push({eventId:event.eventId,status:'pending_delivery',reason:result.failures.at(-1)?.code??'lifecycle_pending',committedPreserved:true,consumerAcknowledged:Boolean(result.consumerAcknowledged)});
      else delivered.push({eventId:event.eventId,deduplicated:result.deduplicated,attempts:result.attempts,advisoryFailures:result.failures});
    }catch(error){deferred.push({eventId:event.eventId,status:'pending_delivery',reason:error.code??'lifecycle_store_unavailable',committedPreserved:true});}
  }
  return {delivered,deferred,pendingCount:deferred.length};
}

export async function safeDeliverPendingOutbox(options){
  try{return await deliverPendingOutbox(options);}catch(error){return {delivered:[],deferred:[{status:'pending_delivery',reason:error.code??'lifecycle_store_unavailable',committedPreserved:true}],pendingCount:1};}
}
