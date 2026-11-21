import {randomBytes} from 'node:crypto';
import type {FastifyInstance} from 'fastify';
import type postgres from 'postgres';
import {z} from 'zod';
import {hasPlatformPermission,type PlatformRole} from '@morpheus-wire/contracts';
import {DomainError,type ApiContext} from './core.js';

/**
 * Promotions: promoters share trial links; each redemption records a time-bound trial on the redeeming account and
 * a reward line for the promoter. Rewards are a status until commercial policy sets amounts; actual credits move only
 * through the ledger grant tool. Admins see who hands out links and whether they are used.
 */
const uuid=z.string().uuid();
export const PromotionLinkSchema=z.object({label:z.string().trim().min(1).max(120),trial_days:z.number().int().min(1).max(90),max_uses:z.number().int().min(1).max(500)}).strict();
export const PromotionRevokeSchema=z.object({reason:z.string().trim().min(1).max(2000)}).strict();
export const TrialRedeemSchema=z.object({code:z.string().trim().toUpperCase().regex(/^[A-Z2-9]{10}$/)}).strict();
export const RewardDecisionSchema=z.object({status:z.enum(['granted','withheld']),note:z.string().trim().min(1).max(2000)}).strict();
const ALPHABET='ABCDEFGHJKLMNPQRSTUVWXYZ23456789';
export function promotionCode(random:Buffer=randomBytes(10)){return [...random.subarray(0,10)].map(b=>ALPHABET[b%ALPHABET.length]).join('');}
/** Abuse signals are descriptive, not verdicts: many links with few uses, or a burst of new links. */
export function promoterSignals(p:{links_total:number;uses_total:number;links_last_7_days:number}){
 const signals:string[]=[];
 if(p.links_total>=10&&p.uses_total<p.links_total*0.2)signals.push('many_links_few_uses');
 if(p.links_last_7_days>=15)signals.push('link_burst');
 return signals;
}

export function registerPromotionRoutes(app:FastifyInstance,{db,actor,account,mutate}:ApiContext){
 async function rolesOf(sql:postgres.Sql|postgres.TransactionSql,accountId:string):Promise<PlatformRole[]>{const rows=await sql`select role from public.account_roles where account_id=${accountId}`;return [...new Set<PlatformRole>(['member',...rows.map(r=>r.role as PlatformRole)])];}
 async function requirePromotions(sql:postgres.Sql|postgres.TransactionSql,accountId:string){if(!hasPlatformPermission(await rolesOf(sql,accountId),'promotions'))throw new DomainError(403,'promotions_permission_required');}
 async function requireAdmin(sql:postgres.Sql|postgres.TransactionSql,accountId:string){if(!hasPlatformPermission(await rolesOf(sql,accountId),'admin'))throw new DomainError(403,'admin_permission_required');}
 const linkRows=(sql:postgres.Sql|postgres.TransactionSql,accountId:string)=>sql`select l.id,l.code,l.label,l.trial_days,l.max_uses,l.status,l.revoked_reason,l.created_at,(select count(*)::int from public.promotion_redemptions r where r.link_id=l.id) as uses,(select count(*)::int from public.promotion_redemptions r where r.link_id=l.id and r.trial_ends_at>now()) as active_trials from public.promotion_links l where l.account_id=${accountId} order by l.created_at desc limit 200`;

 app.get('/promotions/links',async req=>{
  const a=await account(actor(req));await requirePromotions(db,a.id);
  const links=await linkRows(db,a.id);
  const redemptions=await db`select r.id,r.link_id,r.trial_starts_at,r.trial_ends_at,r.reward_status,r.created_at from public.promotion_redemptions r where r.promoter_account_id=${a.id} order by r.created_at desc limit 200`;
  return {links,redemptions,share_path:'#/trial/',reward_policy:'Rewards are recorded per redemption and settled by an administrator; amounts follow the commercial policy once configured.'};
 });
 app.post('/promotions/links',async req=>{
  const input=PromotionLinkSchema.parse(req.body);
  return mutate(actor(req),req.id,'promoter.link.create',req.headers['idempotency-key'],input,async(tx,a)=>{
   await requirePromotions(tx,a);
   const [open]=await tx`select count(*)::int as n from public.promotion_links where account_id=${a} and status='active'`;
   if(Number(open!.n)>=50)throw new DomainError(409,'promotion_link_limit');
   let link;for(let attempt=0;attempt<5&&!link;attempt++){const code=promotionCode();[link]=await tx`insert into public.promotion_links(account_id,code,label,trial_days,max_uses,actor_user_id) values(${a},${code},${input.label},${input.trial_days},${input.max_uses},${actor(req)}) on conflict(code) do nothing returning *`;}
   if(!link)throw new DomainError(503,'promotion_code_unavailable');
   return {targetId:link.id,result:{link}};
  });
 });
 app.post('/promotions/links/:id/revoke',async req=>{
  const id=uuid.parse((req.params as {id:string}).id),input=PromotionRevokeSchema.parse(req.body);
  return mutate(actor(req),req.id,'promoter.link.revoke',req.headers['idempotency-key'],{id,...input},async(tx,a)=>{
   await requirePromotions(tx,a);
   const [link]=await tx`update public.promotion_links set status='revoked',revoked_reason=${input.reason},updated_at=now() where id=${id} and account_id=${a} and status='active' returning *`;
   if(!link)throw new DomainError(409,'promotion_link_not_active');
   return {targetId:link.id,result:{link}};
  });
 });
 app.get('/account/trial',async req=>{
  const a=await account(actor(req));
  const [trial]=await db`select r.id,r.trial_starts_at,r.trial_ends_at,r.created_at,l.label,l.code from public.promotion_redemptions r join public.promotion_links l on l.id=r.link_id where r.redeemed_account_id=${a.id}`;
  return {trial:trial?{...trial,active:new Date(trial.trial_ends_at).getTime()>Date.now()}:null,entitlement_note:'Trial access is recorded on your account; plan entitlements apply once subscriptions are configured.'};
 });
 app.post('/account/trial/redeem',async req=>{
  const input=TrialRedeemSchema.parse(req.body);
  return mutate(actor(req),req.id,'account.trial.redeem',req.headers['idempotency-key'],input,async(tx,a)=>{
   const [link]=await tx`select * from public.promotion_links where code=${input.code} for update`;
   if(!link||link.status!=='active')throw new DomainError(404,'trial_code_invalid');
   if(link.account_id===a)throw new DomainError(409,'trial_code_is_your_own');
   const [prior]=await tx`select id from public.promotion_redemptions where redeemed_account_id=${a}`;if(prior)throw new DomainError(409,'trial_already_redeemed');
   const [uses]=await tx`select count(*)::int as n from public.promotion_redemptions where link_id=${link.id}`;if(Number(uses!.n)>=link.max_uses)throw new DomainError(409,'trial_code_exhausted');
   const [redemption]=await tx`insert into public.promotion_redemptions(link_id,promoter_account_id,redeemed_account_id,trial_ends_at) values(${link.id},${link.account_id},${a},now()+make_interval(days=>${link.trial_days})) returning *`;
   return {targetId:redemption!.id,result:{trial:{...redemption,label:link.label,active:true}}};
  });
 });
 app.get('/admin/promotions',async req=>{
  const a=await account(actor(req));await requireAdmin(db,a.id);
  const promoters=await db`select acc.id as account_id,acc.display_name,acc.status,
   (select count(*)::int from public.promotion_links l where l.account_id=acc.id) as links_total,
   (select count(*)::int from public.promotion_links l where l.account_id=acc.id and l.status='active') as links_active,
   (select count(*)::int from public.promotion_links l where l.account_id=acc.id and l.created_at>now()-interval '7 days') as links_last_7_days,
   (select count(*)::int from public.promotion_redemptions r where r.promoter_account_id=acc.id) as uses_total,
   (select count(*)::int from public.promotion_redemptions r where r.promoter_account_id=acc.id and r.created_at>now()-interval '7 days') as uses_last_7_days,
   (select count(*)::int from public.promotion_redemptions r where r.promoter_account_id=acc.id and r.trial_ends_at>now()) as active_trials,
   (select count(*)::int from public.promotion_redemptions r where r.promoter_account_id=acc.id and r.reward_status='pending_policy') as rewards_pending
   from public.accounts acc where exists(select 1 from public.account_roles ro where ro.account_id=acc.id and ro.role='promoter') or exists(select 1 from public.promotion_links l where l.account_id=acc.id) order by uses_total desc,acc.created_at`;
  const redemptions=await db`select r.id,r.link_id,l.code,l.label,r.promoter_account_id,p.display_name as promoter,r.redeemed_account_id,m.display_name as member,r.trial_starts_at,r.trial_ends_at,r.reward_status,r.reward_note,r.created_at from public.promotion_redemptions r join public.promotion_links l on l.id=r.link_id join public.accounts p on p.id=r.promoter_account_id join public.accounts m on m.id=r.redeemed_account_id order by r.created_at desc limit 200`;
  return {promoters:promoters.map(p=>({...p,signals:promoterSignals({links_total:Number(p.links_total),uses_total:Number(p.uses_total),links_last_7_days:Number(p.links_last_7_days)})})),redemptions,reward_policy:'Reward amounts are commercial policy (gate X07); decisions here record status and note. Credits move only through the member credit grant tool.'};
 });
 app.post('/admin/promotions/redemptions/:id/reward',async req=>{
  const id=uuid.parse((req.params as {id:string}).id),input=RewardDecisionSchema.parse(req.body);
  return mutate(actor(req),req.id,'admin.promotion.reward',req.headers['idempotency-key'],{id,...input},async(tx,a)=>{
   await requireAdmin(tx,a);
   const [row]=await tx`update public.promotion_redemptions set reward_status=${input.status},reward_note=${input.note},reward_actor_user_id=${actor(req)},reward_decided_at=now() where id=${id} and reward_status='pending_policy' returning *`;
   if(!row)throw new DomainError(409,'reward_already_decided');
   return {targetId:row.id,result:{redemption:row}};
  });
 });
}
