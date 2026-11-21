import type {FastifyInstance} from 'fastify';
import type postgres from 'postgres';
import {z} from 'zod';
import {hasPlatformPermission,MILLICREDITS_PER_CREDIT,type PlatformRole} from '@morpheus-wire/contracts';
import {DomainError,type ApiContext} from './core.js';

/**
 * Admin console: a surface over existing authorities, never its own state. Roles are separate from plans;
 * balances change only through new ledger entries; every privileged action is audited through the operation boundary.
 */
const uuid=z.string().uuid();
export const RoleChangeSchema=z.object({role:z.enum(['beta','promoter','it','admin','super_admin']),action:z.enum(['grant','revoke']),reason:z.string().trim().min(1).max(2000)}).strict();
export const CreditGrantSchema=z.object({amount_credits:z.number().int().min(-100000).max(100000).refine(v=>v!==0,'Zero is not a grant'),basis:z.enum(['promotion','correction']),reason:z.string().trim().min(1).max(2000)}).strict();

export function registerAdminRoutes(app:FastifyInstance,{db,actor,account,mutate}:ApiContext){
 async function rolesOf(sql:postgres.Sql|postgres.TransactionSql,accountId:string):Promise<PlatformRole[]>{const rows=await sql`select role from public.account_roles where account_id=${accountId}`;return [...new Set<PlatformRole>(['member',...rows.map(r=>r.role as PlatformRole)])];}
 async function requireAdmin(sql:postgres.Sql|postgres.TransactionSql,accountId:string){const roles=await rolesOf(sql,accountId);if(!hasPlatformPermission(roles,'admin'))throw new DomainError(403,'admin_permission_required');return roles;}
 app.get('/admin/members',async req=>{
  const a=await account(actor(req));await requireAdmin(db,a.id);
  const members=await db`select acc.id,acc.display_name,acc.status,acc.created_at,coalesce((select array_agg(r.role order by r.role) from public.account_roles r where r.account_id=acc.id),'{}') as roles,(select count(*)::int from public.projects p where p.account_id=acc.id and p.status='active') as active_projects,(select coalesce(sum(l.amount_millicredits),0)::text from public.ledger_entries l where l.account_id=acc.id) as balance_millicredits,(select coalesce(sum(c.estimated_cost_usd),0)::text from mw2_private.provider_calls c where c.account_id=acc.id) as provider_cost_estimate_usd,(select max(o.created_at) from public.operations o where o.account_id=acc.id) as last_activity_at from public.accounts acc order by acc.created_at desc limit 500`;
  const recent=await db`select e.account_id,e.action,e.target_id,e.created_at from mw2_private.audit_events e where e.action in ('admin.role.grant','admin.role.revoke','ledger.grant') order by e.created_at desc limit 50`;
  return {members,recent_admin_actions:recent,visibility:{roles_are_not_plans:true,plans:'Subscription plans and Stripe are not configured; no tier is inferred for any member.'}};
 });
 app.post('/admin/members/:id/roles',async req=>{
  const targetAccount=uuid.parse((req.params as {id:string}).id),input=RoleChangeSchema.parse(req.body),userId=actor(req);
  return mutate(userId,req.id,`admin.role.${input.action}`,req.headers['idempotency-key'],{account_id:targetAccount,...input},async(tx,a)=>{
   const roles=await requireAdmin(tx,a);
   // Only a super admin manages admin-level roles; nobody removes the last super admin.
   if(['admin','super_admin'].includes(input.role)&&!roles.includes('super_admin'))throw new DomainError(403,'super_admin_required');
   const [target]=await tx`select id,status from public.accounts where id=${targetAccount} for update`;if(!target)throw new DomainError(404,'account_not_found');
   if(input.action==='grant'){
    await tx`insert into public.account_roles(account_id,role,granted_by) values(${targetAccount},${input.role},${userId}) on conflict(account_id,role) do nothing`;
   }else{
    if(input.role==='super_admin'){const [count]=await tx`select count(*)::int as n from public.account_roles where role='super_admin'`;const [has]=await tx`select 1 from public.account_roles where account_id=${targetAccount} and role='super_admin'`;if(has&&Number(count!.n)<=1)throw new DomainError(409,'last_super_admin_protected');}
    await tx`delete from public.account_roles where account_id=${targetAccount} and role=${input.role}`;
   }
   return {targetId:targetAccount,result:{account_id:targetAccount,roles:await rolesOf(tx,targetAccount),reason:input.reason}};
  });
 });
 app.post('/admin/members/:id/credits',async req=>{
  const targetAccount=uuid.parse((req.params as {id:string}).id),input=CreditGrantSchema.parse(req.body),userId=actor(req);
  return mutate(userId,req.id,'ledger.grant',req.headers['idempotency-key'],{account_id:targetAccount,...input},async(tx,a)=>{
   await requireAdmin(tx,a);
   const [target]=await tx`select id from public.accounts where id=${targetAccount} and status='active' for update`;if(!target)throw new DomainError(404,'account_not_found');
   const millicredits=BigInt(input.amount_credits)*BigInt(MILLICREDITS_PER_CREDIT);
   const [balance]=await tx`select coalesce(sum(amount_millicredits),0)::text as balance from public.ledger_entries where account_id=${targetAccount}`;
   if(BigInt(balance!.balance)+millicredits<0n)throw new DomainError(409,'grant_would_overdraw_balance');
   // Corrections never rewrite history: a new entry with its own business event id.
   const eventId=`admin-grant:${req.id}`;
   const [entry]=await tx`insert into public.ledger_entries(account_id,amount_millicredits,basis,business_event_id) values(${targetAccount},${millicredits.toString()},${input.basis},${eventId}) returning id,amount_millicredits::text,basis,business_event_id,created_at`;
   return {targetId:targetAccount,result:{entry,reason:input.reason,granted_by:userId}};
  });
 });
}
