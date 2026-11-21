import type { FastifyInstance } from 'fastify';
import type postgres from 'postgres';
import { z } from 'zod';
import { NotificationReadSchema,OperationControlSchema,ReconciliationRequestSchema,operationControlAvailability,hasPlatformPermission,type PlatformRole } from '@morpheus-wire/contracts';
import { DomainError,type ApiContext } from './core.js';
import { reconcileMeshyOperation } from './meshy-reconciliation.js';

const idOf=(params:unknown)=>z.object({id:z.string().uuid()}).parse(params).id;
const asCount=(v:unknown)=>Number(v??0);
export function registerOperationControlRoutes(app:FastifyInstance,{db,actor,account,mutate}:ApiContext) {
 async function projection(accountId:string,id?:string) {
  const rows=await db`select o.id,o.project_id,o.operation_type,o.status,o.error_code,o.cancel_requested_at,o.created_at,o.updated_at,
   j.status as job_status,j.attempts,j.max_attempts,j.lease_until,j.cancelled_at,
   (select count(*)::int from mw2_private.provider_calls c where c.operation_id=o.id) as provider_call_count,
   (select count(*)::int from mw2_private.provider_calls c where c.operation_id=o.id and(c.status in('dispatching','submission_unknown') or(c.status='completed' and c.estimated_cost_usd is null))) as uncertain_provider_calls,
   (select held_usd::text from mw2_private.provider_reservations r where r.operation_id=o.id) as held_provider_allowance_usd
   from public.operations o join mw2_private.jobs j on j.operation_id=o.id and j.account_id=o.account_id where o.account_id=${accountId} and (${id??null}::uuid is null or o.id=${id??null}::uuid) order by o.updated_at desc limit 100`;
  return rows.map(row=>({...row,controls:operationControlAvailability({status:row.status,job_status:row.job_status,provider_call_count:asCount(row.provider_call_count),uncertain_provider_calls:asCount(row.uncertain_provider_calls),cancel_requested:!!row.cancel_requested_at})}));
 }
 app.get('/operations',async req=>{const a=await account(actor(req));return {operations:await projection(a.id)};});
 app.get('/operations/:id',async req=>{
  const a=await account(actor(req)),id=idOf(req.params),[operation]=await projection(a.id,id);if(!operation)throw new DomainError(404,'operation_not_found');
  const events=await db`select * from public.operation_events where account_id=${a.id} and operation_id=${id} order by created_at,id`;
  const provider_calls=await db`select id,stage,provider,model,status,provider_request_id,provider_response_id,estimated_cost_usd::text,actual_cost_usd::text,created_at from mw2_private.provider_calls where account_id=${a.id} and operation_id=${id} order by created_at`;
  const reconciliations=await db`select * from public.provider_reconciliation_requests where account_id=${a.id} and operation_id=${id} order by created_at desc`;
  return {operation,events,provider_calls,reconciliations};
 });
 for(const control of ['pause','resume','cancel'] as const)app.post(`/operations/:id/${control}`,async req=>{
  const id=idOf(req.params),input=OperationControlSchema.parse(req.body);
  return mutate(actor(req),req.id,`operation.${control}`,req.headers['idempotency-key'],{operation_id:id,...input},async(tx,a)=>{
   const [op]=await tx`select o.*,j.id as job_id,j.status as job_status,j.cancelled_at from public.operations o join mw2_private.jobs j on j.operation_id=o.id and j.account_id=o.account_id where o.id=${id} and o.account_id=${a} for update of o,j`;
   if(!op)throw new DomainError(404,'operation_not_found');
   if(op.status!==input.expected_status)throw new DomainError(409,'operation_status_changed');
   const [evidence]=await tx`select count(*)::int as calls,count(*) filter(where status in('dispatching','submission_unknown') or(status='completed' and estimated_cost_usd is null))::int as uncertain from mw2_private.provider_calls where operation_id=${id}`;
   const available=operationControlAvailability({status:op.status,job_status:op.job_status,provider_call_count:asCount(evidence?.calls),uncertain_provider_calls:asCount(evidence?.uncertain),cancel_requested:!!op.cancel_requested_at});
   if(!available[control])throw new DomainError(409,control==='resume'?'resume_requires_undispatched_paused_work':`${control}_unavailable_in_current_state`);
   if(control==='pause'){
    await tx`update mw2_private.jobs set status='blocked',last_error_code='user_paused',lease_until=null where id=${op.job_id}`;
    await tx`update public.operations set status='paused',error_code=null,updated_at=now() where id=${id}`;
   }else if(control==='resume'){
    if(op.project_id){const [project]=await tx`select id,revision_id from public.projects where id=${op.project_id} and account_id=${a} and status='active' for share`;if(!project)throw new DomainError(409,'project_unavailable');if(op.input_snapshot?.expected_project_revision_id&&project.revision_id!==op.input_snapshot.expected_project_revision_id)throw new DomainError(409,'snapshot_changed');}
    await tx`update mw2_private.jobs set status='queued',last_error_code=null,available_at=now(),lease_until=null,lease_token=null where id=${op.job_id}`;
    await tx`update public.operations set status='queued',error_code=null,updated_at=now() where id=${id}`;
   }else{
    // Keep an executing lease alive for late evidence ingestion; the cancelled intent fences publication.
    await tx`update mw2_private.jobs set cancelled_at=coalesce(cancelled_at,now()),status=case when status='running' and ${asCount(evidence?.calls)}>0 then 'running' else 'cancelled' end where id=${op.job_id}`;
    await tx`update public.operations set status='cancelled',cancel_requested_at=coalesce(cancel_requested_at,now()),error_code=case when ${asCount(evidence?.uncertain)}>0 then 'cancelled_awaiting_provider_evidence' else null end,updated_at=now() where id=${id}`;
    await tx`update public.knowledge_runs set status='cancelled' where operation_id=${id} and account_id=${a}`;
   }
   const [updated]=await tx`select id,status,cancel_requested_at,error_code from public.operations where id=${id}`;
   return {targetId:id,result:{operation:updated,provider_execution:control==='cancel'&&asCount(evidence?.uncertain)>0?'may_still_be_running':'unchanged',new_spend_authorized:false}};
  });
 });
 app.post('/operations/:id/reconciliation',async req=>{
  const id=idOf(req.params),input=ReconciliationRequestSchema.parse(req.body);
  const owner=await account(actor(req));
  const [target]=await db`select operation_type from public.operations where id=${id} and account_id=${owner.id} and status in('blocked','cancelled','failed','succeeded')`;
  if(!target)throw new DomainError(409,'operation_not_ready_for_reconciliation');
  const providerRefresh=['model.generate','model.rig'].includes(target.operation_type)?await reconcileMeshyOperation(db,id,owner.id):null;
  return mutate(actor(req),req.id,'operation.reconciliation.request',req.headers['idempotency-key'],{operation_id:id,...input},async(tx,a)=>{
   const [op]=await tx`select id from public.operations where id=${id} and account_id=${a} and status in('blocked','cancelled','failed','succeeded') for update`;
   if(!op)throw new DomainError(409,'operation_not_ready_for_reconciliation');
   const [recorded]=['model.generate','model.rig'].includes(target.operation_type)?await tx`select mw2_private.reconcile_native_provider_allowance(${id}) as result`:await tx`select mw2_private.reconcile_operation_allowance(${id}) as result`;
   if(recorded!.result.state==='awaiting_provider_evidence')await tx`insert into public.provider_reconciliation_requests(account_id,operation_id,requested_by,note) values(${a},${id},${actor(req)},${input.note}) on conflict(operation_id) where status='pending_provider_evidence' do nothing`;
   return {targetId:id,result:{reconciliation:recorded!.result,provider_refresh:providerRefresh,provider_retry_dispatched:false}};
  });
 });
 app.get('/account/notifications',async req=>{
  const a=await account(actor(req));
  const notifications=await db`select n.*,o.status as operation_status,o.project_id from public.notifications n left join public.operations o on o.id=n.operation_id and o.account_id=n.account_id where n.account_id=${a.id} and n.deliver_at<=now() order by n.created_at desc limit 100`;
  const [counts]=await db`select count(*) filter(where read_at is null and deliver_at<=now())::int as unread from public.notifications where account_id=${a.id}`;
  return {notifications,unread_count:counts!.unread};
 });
 app.post('/account/notifications/read',async req=>{
  const input=NotificationReadSchema.parse(req.body);
  return mutate(actor(req),req.id,'notification.read',req.headers['idempotency-key'],input,async(tx,a)=>{
   const selected=await tx`select id from public.notifications where account_id=${a} and id=any(${input.notification_ids}::uuid[]) for update`;
   if(selected.length!==new Set(input.notification_ids).size)throw new DomainError(404,'notification_not_found');
   const notifications=await tx`update public.notifications set read_at=coalesce(read_at,now()) where account_id=${a} and id=any(${input.notification_ids}::uuid[]) returning id,read_at`;
   return {targetId:a,result:{notifications}};
  });
 });
 app.get('/admin/operations',async req=>{
  const a=await account(actor(req));const roles=await db`select role from public.account_roles where account_id=${a.id}`;
  if(!hasPlatformPermission(roles.map(r=>r.role as PlatformRole),'operations'))throw new DomainError(403,'operations_permission_required');
  const operations=await db`select o.id,o.account_id,o.project_id,o.operation_type,o.status,o.error_code,o.updated_at,j.status as job_status,j.attempts,j.max_attempts,j.lease_until,
   (select count(*)::int from mw2_private.provider_calls c where c.operation_id=o.id and c.status in('dispatching','submission_unknown')) as uncertain_calls
   from public.operations o join mw2_private.jobs j on j.operation_id=o.id order by o.updated_at desc limit 100`;
  const reconciliations=await db`select id,account_id,operation_id,status,created_at from public.provider_reconciliation_requests where status='pending_provider_evidence' order by created_at limit 100`;
  return {operations,reconciliations,content_access:'Creative source text, provider outputs and member notes are excluded from this operational projection.'};
 });
}
