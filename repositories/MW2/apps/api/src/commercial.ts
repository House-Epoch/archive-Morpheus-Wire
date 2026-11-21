import type {FastifyInstance} from 'fastify';
import type postgres from 'postgres';
import {z} from 'zod';
import {parsePricingPolicy,PricingPolicySchema,hasPlatformPermission,type PlatformRole} from '@morpheus-wire/contracts';
import {DomainError,type ApiContext} from './core.js';

const uuid=z.string().uuid();
export const PricingPolicyPublishSchema=z.object({
  policy:PricingPolicySchema,
  effective_at:z.string().datetime(),
  reason:z.string().trim().min(1).max(2000),
}).strict();
export const StripeStubSchema=z.object({
  kind:z.enum(['checkout_session','subscription_change','webhook']),
  note:z.string().trim().min(1).max(500),
}).strict();

function asPolicy(row:Record<string,unknown>){
  return {id:row.id,revision:row.revision,effective_at:row.effective_at,status:row.status,policy:row.policy};
}

export function registerCommercialRoutes(app:FastifyInstance,{db,actor,account,mutate}:ApiContext){
  async function rolesOf(sql:postgres.Sql|postgres.TransactionSql,accountId:string):Promise<PlatformRole[]>{
    const rows=await sql`select role from public.account_roles where account_id=${accountId}`;
    return [...new Set<PlatformRole>(['member',...rows.map(r=>r.role as PlatformRole)])];
  }
  async function currentPolicy(sql:postgres.Sql){
    const [row]=await sql`select * from public.pricing_policies where status='published' and effective_at<=now() order by revision desc limit 1`;
    if(!row)throw new DomainError(409,'pricing_policy_unpublished');
    return row;
  }
  app.get('/billing/plans',async()=>{
    const policy=await currentPolicy(db);
    return {policy:asPolicy(policy),stripe:{mode:'stub_labelled',grants_credits:false,message:'Stripe is an isolated documentation stub. It does not charge cards, grant credits, or change subscriptions.'}};
  });
  app.post('/billing/stripe/stub',async req=>{
    const input=StripeStubSchema.parse(req.body);
    return mutate(actor(req),req.id,'billing.stripe.stub',req.headers['idempotency-key'],input,async(tx,a)=>{
      const [event]=await tx`insert into public.stripe_stub_events(account_id,kind,payload) values(${a},${input.kind},${tx.json({note:input.note,labelled:'stripe_sandbox_stub',grants_credits:false})}) returning id,kind,labelled,created_at`;
      return {targetId:event!.id,result:{stub:event,credits_granted:false,subscription_changed:false}};
    });
  });
  app.get('/admin/finance',async req=>{
    const a=await account(actor(req));
    if(!hasPlatformPermission(await rolesOf(db,a.id),'admin'))throw new DomainError(403,'admin_permission_required');
    const policy=await currentPolicy(db);
    const typed=parsePricingPolicy(policy.policy);
    const [ledger]=await db`select coalesce(sum(amount_millicredits),0)::text as millicredits from public.ledger_entries`;
    const credits=Number(ledger!.millicredits)/1000;
    const [provider]=await db`select coalesce(sum(actual_cost_usd),0)::float8 as usd,count(*) filter(where actual_cost_usd is null)::int as unsettled from mw2_private.provider_calls`;
    const daily=await db`select date_trunc('day',created_at)::date as day,coalesce(sum(actual_cost_usd),0)::float8 as provider_usd from mw2_private.provider_calls where created_at>now()-interval '30 days' group by 1 order by 1`;
    const workers=await db`select resource_class,count(*)::int as n from mw2_private.service_heartbeats where seen_at>now()-interval '90 seconds' group by 1`;
    const cogs=Number(provider!.usd);
    const listUsd=credits*typed.credit_list_usd;
    const infraUnmeasured=typed.cogs.railway_monthly.measurement==='unmeasured'||typed.cogs.supabase_monthly.measurement==='unmeasured';
    return {
      policy:{...asPolicy(policy),typed},
      meters:{
        mrr_usd:0,
        mrr_note:'No live Stripe subscriptions. MRR stays 0 until credentials exist.',
        ledger_credits:credits,
        list_value_usd:listUsd,
        cogs_usd:cogs,
        cogs_scope:infraUnmeasured?'provider_recorded_only':'provider_plus_measured_infra',
        unit_cost_usd:credits>0?cogs/credits:null,
        margin:listUsd>0?(listUsd-cogs)/listUsd:null,
        unsettled_provider_calls:provider!.unsettled,
        infra:{
          railway:typed.cogs.railway_monthly,
          supabase:typed.cogs.supabase_monthly,
          worker_classes:typed.cogs.worker_classes,
          note:infraUnmeasured?'Railway and Supabase monthly COGS are unmeasured. Zeros are explicit unmeasured state, not a claim of free infrastructure.':'Infrastructure invoice feeds are measured.',
        },
      },
      charts:{
        mrr:[{label:'MRR (stub)',usd:0}],
        cogs:daily.map(row=>({day:row.day,usd:row.provider_usd})),
        unit_cost:[{label:'Unit cost vs list credits',usd:credits>0?cogs/credits:0}],
        margin:[{label:'Margin vs list ledger',ratio:listUsd>0?(listUsd-cogs)/listUsd:0}],
      },
      series:daily.map(row=>({day:row.day,cogs_usd:row.provider_usd})),
      workers,
      stripe:{mode:'stub_labelled',grants_credits:false},
    };
  });
  app.post('/admin/pricing-policies',async req=>{
    const input=PricingPolicyPublishSchema.parse(req.body);
    return mutate(actor(req),req.id,'admin.pricing.policy.publish',req.headers['idempotency-key'],input,async(tx,a)=>{
      const roles=await rolesOf(tx,a);
      if(!hasPlatformPermission(roles,'admin'))throw new DomainError(403,'admin_permission_required');
      const [last]=await tx`select coalesce(max(revision),0)::int as n from public.pricing_policies`;
      await tx`update public.pricing_policies set status='retired' where status='published'`;
      const [row]=await tx`insert into public.pricing_policies(revision,effective_at,status,policy) values(${Number(last!.n)+1},${input.effective_at},'published',${tx.json(input.policy as postgres.JSONValue)}) returning *`;
      return {targetId:row!.id,result:{policy:asPolicy(row!),reason:input.reason}};
    });
  });
}

export function registerAuthEmailRoutes(app:FastifyInstance,db:postgres.Sql){
  app.post('/api/auth/email-check',async(req,reply)=>{
    const email=z.object({email:z.string().trim().email().max(320)}).parse(req.body).email.toLowerCase();
    const started=Date.now();
    let next:'password'|'signup'='password';
    try{
      const [row]=await db`select 1 from auth.users where lower(email)=${email} limit 1`;
      next=row?'password':'signup';
    }catch{
      next='password';
    }
    const wait=220- (Date.now()-started);
    if(wait>0)await new Promise(r=>setTimeout(r,wait));
    return reply.send({next,anti_enumeration:'constant_time_branch',create_available:true});
  });
}
