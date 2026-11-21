import type postgres from 'postgres';
import {customerCostUsd,customerMillicredits,executionMultiplier,parsePricingPolicy,type PricingPolicy,type SubscriptionPlanCode} from '@morpheus-wire/contracts';
import {DomainError} from './core.js';

export async function loadPricingPolicy(sql:postgres.Sql|postgres.TransactionSql):Promise<PricingPolicy>{
 const [row]=await sql`select policy from public.pricing_policies where status='published' and effective_at<=now() order by revision desc limit 1`;
 return parsePricingPolicy(row?.policy??{});
}

export async function accountPlan(sql:postgres.Sql|postgres.TransactionSql,accountId:string,policy:PricingPolicy):Promise<SubscriptionPlanCode>{
 const [row]=await sql`select preferences from public.accounts where id=${accountId}`;
 const code=(row?.preferences as {billing_plan?:string}|undefined)?.billing_plan;
 return code==='pro'||code==='studio'||code==='creator'?code:policy.default_plan;
}

export async function reserveProviderSpend(tx:postgres.TransactionSql,accountId:string,providerUsd:number){
 const policy=await loadPricingPolicy(tx);
 const plan=await accountPlan(tx,accountId,policy);
 const multiplier=executionMultiplier(policy,plan);
 const customerUsd=customerCostUsd(providerUsd,multiplier);
 const millicredits=customerMillicredits(providerUsd,multiplier);
 const [budget]=await tx`update mw2_private.provider_budgets set held_usd=held_usd+${customerUsd},updated_at=now() where account_id=${accountId} and authorized_usd-spent_usd-held_usd>=${customerUsd} returning account_id,authorized_usd,spent_usd,held_usd`;
 if(!budget)throw new DomainError(409,'provider_spend_authorization_required');
 const [ratio]=await tx`select case when authorized_usd<=0 then 0 else (spent_usd+held_usd)/authorized_usd end as used from mw2_private.provider_budgets where account_id=${accountId}`;
 return {policy,plan,multiplier,provider_usd:providerUsd,customer_usd:customerUsd,customer_millicredits:millicredits,budget_used_ratio:Number(ratio?.used??0)};
}
