import { z } from 'zod';

export const PRICING_POLICY_VERSION = '1.0' as const;

export const SubscriptionPlanSchema = z.object({
  code: z.enum(['creator', 'pro', 'studio']),
  label: z.string().min(1).max(40),
  price_usd: z.number().positive(),
  credits: z.number().int().positive(),
  multiplier: z.number().positive().max(4),
  margin_floor: z.number().min(0).max(1),
}).strict();

export const InfraCostInputSchema = z.object({
  amount_usd: z.number().nonnegative(),
  measurement: z.enum(['measured', 'unmeasured']),
  note: z.string().max(500).optional(),
}).strict();

export const PricingPolicySchema = z.object({
  schema_version: z.literal(PRICING_POLICY_VERSION).default(PRICING_POLICY_VERSION),
  currency: z.literal('USD'),
  credit_list_usd: z.literal(0.01),
  millicredits_per_credit: z.literal(1000),
  note: z.string().max(2000),
  plans: z.tuple([
    z.object({code: z.literal('creator'), label: z.literal('Creator'), price_usd: z.literal(29), credits: z.literal(1000), multiplier: z.literal(1.2), margin_floor: z.number()}).strict(),
    z.object({code: z.literal('pro'), label: z.literal('Pro'), price_usd: z.literal(79), credits: z.literal(4000), multiplier: z.literal(1.08), margin_floor: z.number()}).strict(),
    z.object({code: z.literal('studio'), label: z.literal('Studio'), price_usd: z.literal(199), credits: z.literal(12000), multiplier: z.literal(1), margin_floor: z.number()}).strict(),
  ]),
  default_plan: z.enum(['creator', 'pro', 'studio']).default('creator'),
  cogs: z.object({
    railway_monthly: InfraCostInputSchema,
    supabase_monthly: InfraCostInputSchema,
    worker_classes: z.object({
      cpu_small: z.object({usd_per_hour: z.number().nonnegative()}).strict(),
      cpu_medium: z.object({usd_per_hour: z.number().nonnegative()}).strict(),
      gpu_render: z.object({usd_per_hour: z.number().nonnegative()}).strict(),
    }).strict(),
  }).strict(),
  stripe: z.object({mode: z.literal('stub_labelled'), grants_credits: z.literal(false)}).strict(),
}).strict();

export type PricingPolicy = z.infer<typeof PricingPolicySchema>;
export type SubscriptionPlanCode = PricingPolicy['plans'][number]['code'];

export const DEFAULT_PRICING_POLICY: PricingPolicy = {
  schema_version: PRICING_POLICY_VERSION,
  currency: 'USD',
  credit_list_usd: 0.01,
  millicredits_per_credit: 1000,
  note: 'Pack prices are product policy. Internal ledger remains millicredits. One list-credit equals one US cent. Stripe stays a labelled stub and never grants credits.',
  plans: [
    {code: 'creator', label: 'Creator', price_usd: 29, credits: 1000, multiplier: 1.2, margin_floor: 0.4},
    {code: 'pro', label: 'Pro', price_usd: 79, credits: 4000, multiplier: 1.08, margin_floor: 0.35},
    {code: 'studio', label: 'Studio', price_usd: 199, credits: 12000, multiplier: 1, margin_floor: 0.3},
  ],
  default_plan: 'creator',
  cogs: {
    railway_monthly: {amount_usd: 0, measurement: 'unmeasured', note: 'No Railway invoice feed is wired.'},
    supabase_monthly: {amount_usd: 0, measurement: 'unmeasured', note: 'No Supabase invoice feed is wired.'},
    worker_classes: {cpu_small: {usd_per_hour: 0.04}, cpu_medium: {usd_per_hour: 0.08}, gpu_render: {usd_per_hour: 0.35}},
  },
  stripe: {mode: 'stub_labelled', grants_credits: false},
};

export function parsePricingPolicy(value: unknown): PricingPolicy {
  const raw = value && typeof value === 'object' ? value as Record<string, unknown> : {};
  const plans = Array.isArray(raw.plans) ? raw.plans : DEFAULT_PRICING_POLICY.plans;
  const cogs = raw.cogs && typeof raw.cogs === 'object' ? raw.cogs as Record<string, unknown> : {};
  const railway = Number((cogs.railway_usd_per_month as number | undefined) ?? (cogs.railway_monthly as {amount_usd?: number} | undefined)?.amount_usd ?? 0);
  const supabase = Number((cogs.supabase_usd_per_month as number | undefined) ?? (cogs.supabase_monthly as {amount_usd?: number} | undefined)?.amount_usd ?? 0);
  return PricingPolicySchema.parse({
    ...DEFAULT_PRICING_POLICY,
    ...raw,
    plans: plans.length === 3 ? [
      {...DEFAULT_PRICING_POLICY.plans[0], ...(plans[0] as object), code: 'creator', label: 'Creator', price_usd: 29, credits: 1000, multiplier: 1.2},
      {...DEFAULT_PRICING_POLICY.plans[1], ...(plans[1] as object), code: 'pro', label: 'Pro', price_usd: 79, credits: 4000, multiplier: 1.08},
      {...DEFAULT_PRICING_POLICY.plans[2], ...(plans[2] as object), code: 'studio', label: 'Studio', price_usd: 199, credits: 12000, multiplier: 1},
    ] : DEFAULT_PRICING_POLICY.plans,
    cogs: {
      railway_monthly: {amount_usd: railway, measurement: railway > 0 ? 'measured' : 'unmeasured'},
      supabase_monthly: {amount_usd: supabase, measurement: supabase > 0 ? 'measured' : 'unmeasured'},
      worker_classes: DEFAULT_PRICING_POLICY.cogs.worker_classes,
    },
  });
}

export function executionMultiplier(policy: PricingPolicy, plan: SubscriptionPlanCode = policy.default_plan): number {
  return policy.plans.find(p => p.code === plan)?.multiplier ?? 1.2;
}

/** Customer millicredits for a provider USD amount after the execution multiplier. 1 credit = $0.01 list. */
export function customerMillicredits(providerUsd: number, multiplier: number): number {
  return Math.round(providerUsd * multiplier * 100 * 1000);
}

export function customerCostUsd(providerUsd: number, multiplier: number): number {
  return Math.round(providerUsd * multiplier * 1e6) / 1e6;
}

export function productUpdateVisibleTo(audience: string, roles: readonly string[]): boolean {
  if (audience === 'all' || audience === 'members') return true;
  if (audience === 'promoters') return roles.includes('promoter') || roles.includes('admin') || roles.includes('super_admin');
  if (audience === 'staff') return roles.includes('admin') || roles.includes('super_admin') || roles.includes('it');
  return false;
}
