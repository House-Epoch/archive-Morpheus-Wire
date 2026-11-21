import { createHash,randomBytes } from 'node:crypto';
import type { FastifyInstance } from 'fastify';
import type postgres from 'postgres';
import { z } from 'zod';
import { DeletionConfirmationSchema } from '@morpheus-wire/contracts';
import { DomainError,type ApiContext } from './core.js';
const digest=(value:string)=>createHash('sha256').update(value).digest('hex');
const idOf=(params:unknown)=>z.object({id:z.string().uuid()}).parse(params).id;
export function registerDeletionPlanRoutes(app:FastifyInstance,{db,actor,account,mutate}:ApiContext) {
 async function manifest(sql:postgres.Sql|postgres.TransactionSql,accountId:string,projectId:string) {
  const inventory=await sql`select table_name,bool_or(column_name='revision_id') as revisioned from information_schema.columns where table_schema='public' and table_name not in('deletion_plans','deletion_requests') group by table_name having bool_or(column_name='account_id') and bool_or(column_name='project_id') and bool_or(column_name='id') order by table_name`;
  const records:Record<string,{id:string;revision_id:string}[]>={};
  for(const table of inventory){records[table.table_name]=await sql`select id::text,${sql(table.revisioned?'revision_id':'id')}::text as revision_id from public.${sql(table.table_name)} where account_id=${accountId} and project_id=${projectId} order by id` as unknown as {id:string;revision_id:string}[];}
  const library=await sql`select id,revision_id,display_name from public.library_resources where account_id=${accountId} and source_project_id=${projectId} order by id`;
  const operations=await sql`select o.id,o.status,o.operation_type,j.status as job_status,(select held_usd::text from mw2_private.provider_reservations r where r.operation_id=o.id) as held_provider_allowance_usd,(select count(*)::int from mw2_private.provider_calls c where c.operation_id=o.id and c.status in('dispatching','submission_unknown')) as uncertain_provider_calls from public.operations o left join mw2_private.jobs j on j.operation_id=o.id where o.account_id=${accountId} and o.project_id=${projectId} and o.status not in('succeeded','failed','cancelled','superseded') order by o.id`;
  const grants=await sql`select grant_id from public.mcp_grant_projects where account_id=${accountId} and project_id=${projectId} order by grant_id`;
  const training=await sql`select id,revision_id,eligibility_status from public.training_examples where account_id=${accountId} and project_id=${projectId} order by id`;
  const usd=await sql`select r.operation_id,r.held_usd::text,r.accounted_estimate_usd::text from mw2_private.provider_reservations r join public.operations o on o.id=r.operation_id where r.account_id=${accountId} and o.project_id=${projectId} order by r.operation_id`;
  const credit_reservations=await sql`select r.id,r.operation_id,r.amount_millicredits::text,r.status from public.credit_reservations r join public.operations o on o.id=r.operation_id where r.account_id=${accountId} and o.project_id=${projectId} order by r.id`;
  const uncertain_calls=await sql`select c.id,c.operation_id,c.provider,c.stage,c.status from mw2_private.provider_calls c join public.operations o on o.id=c.operation_id where o.account_id=${accountId} and o.project_id=${projectId} and(c.status in('dispatching','submission_unknown') or(c.status='completed' and ((c.provider<>'meshy' and c.estimated_cost_usd is null) or(c.provider='meshy' and c.usage->>'provider_credits' is null)))) order by c.id`;
  const [nativeTable]=await sql`select to_regclass('mw2_private.native_provider_reservations') is not null as present`;
  const native=nativeTable?.present?await sql`select r.operation_id,r.provider,r.reserved_credits,r.settled_credits from mw2_private.native_provider_reservations r join public.operations o on o.id=r.operation_id where r.account_id=${accountId} and o.project_id=${projectId} order by r.operation_id`:[];
  return {project_id:projectId,records,retained_account_library:library,active_operations:operations,scoped_mcp_grants:grants,training_contributions:training,retained_financial_evidence:{usd_allowances:usd,native_allowances:native,credit_reservations,uncertain_calls},retention_policy:{archive:'reversible_status_change',delete:'physical_purge_of_project_rows_after_exact_name_and_current_manifest',retained:'account_library_and_financial_evidence',provider_holds:'uncertain_calls_remain_until_reconciliation'},actions:['fence_project_access_and_publication','cancel_remaining_work','preserve_uncertain_provider_costs','withdraw_training_eligibility','detach_remote_project_access','purge_project_rows_on_confirmed_delete'],physical_purge:'available_after_exact_name_confirmation_and_matching_manifest'};
 }
 app.post('/projects/:id/deletion-plan',async req=>{
  const id=idOf(req.params),a=await account(actor(req));
  return db.begin(async tx=>{
   await tx`select id from public.accounts where id=${a.id} and status='active' for update`;
   const [project]=await tx`select id,name,revision_id from public.projects where id=${id} and account_id=${a.id} and status in('active','archived') for share`;
   if(!project)throw new DomainError(404,'project_not_found');
   const impact=await manifest(tx,a.id,id),token=randomBytes(32).toString('base64url');
   const [plan]=await tx`insert into public.deletion_plans(account_id,project_id,project_revision_id,manifest,manifest_hash,token_hash) values(${a.id},${id},${project.revision_id},${tx.json(impact as postgres.JSONValue)},${digest(JSON.stringify(impact))},${digest(token)}) returning id,expires_at`;
   return {plan_id:plan!.id,plan_token:token,expires_at:plan!.expires_at,project_name:project.name,manifest:impact};
  });
 });
 app.post('/projects/:id/deletion-request',async req=>{
  const id=idOf(req.params),input=DeletionConfirmationSchema.parse(req.body);
  return mutate(actor(req),req.id,'project.delete.request',req.headers['idempotency-key'],{id,plan_id:input.plan_id,confirmation_name:input.confirmation_name},async(tx,a)=>{
   const [plan]=await tx`select * from public.deletion_plans where id=${input.plan_id} and account_id=${a} and project_id=${id} and used_at is null and expires_at>now() for update`;
   if(!plan||plan.token_hash!==digest(input.plan_token))throw new DomainError(409,'deletion_plan_expired_or_invalid');
   const [project]=await tx`select * from public.projects where id=${id} and account_id=${a} and status in('active','archived') for update`;
   if(!project||project.revision_id!==plan.project_revision_id)throw new DomainError(409,'deletion_project_changed');
   if(project.name!==input.confirmation_name)throw new DomainError(400,'project_name_confirmation_mismatch');
   const current=await manifest(tx,a,id);if(digest(JSON.stringify(current))!==plan.manifest_hash)throw new DomainError(409,'deletion_manifest_changed');
   const jobs=await tx`select j.id,j.operation_id,j.status,(select count(*)::int from mw2_private.provider_calls c where c.operation_id=j.operation_id) as calls from mw2_private.jobs j join public.operations o on o.id=j.operation_id where o.account_id=${a} and o.project_id=${id} and o.status not in('succeeded','failed','cancelled','superseded') for update of j,o`;
   for(const job of jobs){
    await tx`update mw2_private.jobs set cancelled_at=coalesce(cancelled_at,now()),status=case when status='running' and ${job.calls}>0 then 'running' else 'cancelled' end where id=${job.id}`;
    await tx`update public.operations set status='cancelled',cancel_requested_at=now(),error_code='project_deletion_requested',updated_at=now() where id=${job.operation_id}`;
    await tx`update public.knowledge_runs set status='cancelled' where operation_id=${job.operation_id}`;
   }
   await tx`delete from public.mcp_grant_projects where account_id=${a} and project_id=${id}`;
   if(input.action==='archive'){
    const [updated]=await tx`update public.projects set status='archived',revision_id=gen_random_uuid(),updated_at=now() where id=${id} and account_id=${a} returning *`;
    await tx`insert into mw2_private.project_revisions(revision_id,account_id,project_id,name,description,status) values(${updated!.revision_id},${a},${id},${updated!.name},${updated!.description},${updated!.status})`;
    await tx`update public.deletion_plans set used_at=now() where id=${plan.id}`;
    return {targetId:id,result:{project:updated,action:'archive',physically_deleted:false}};
   }
   const skip=new Set(['library_resources','deletion_plans','deletion_requests','ledger_entries','credit_reservations']);
   for(const table of Object.keys(current.records).reverse()){
    if(skip.has(table))continue;
    await tx`delete from public.${tx(table)} where account_id=${a} and project_id=${id}`;
   }
   await tx`update public.library_resources set source_project_id=null where account_id=${a} and source_project_id=${id}`;
   await tx`delete from public.deletion_plans where project_id=${id} and account_id=${a}`;
   const [removed]=await tx`delete from public.projects where id=${id} and account_id=${a} returning id,name`;
   if(!removed)throw new DomainError(409,'project_delete_failed');
   return {targetId:id,result:{project:removed,action:'delete',physically_deleted:true}};
  });
 });
 app.get('/account/deletion-requests',async req=>{const a=await account(actor(req));return {requests:await db`select id,project_id,status,manifest,requested_at from public.deletion_requests where account_id=${a.id} order by requested_at desc limit 100`};});
}
