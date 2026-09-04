// Economy / payments API client. One wrapper per endpoint in web/economy_api.py.
// Same-origin absolute paths (independent of the project runtime base), with the
// Supabase bearer token threaded through so the gateway can resolve the user.

import { fetchWithTimeout } from './fetchWithTimeout';

export interface EconomyApiOptions {
  accessToken: string | null;
  signal?: AbortSignal;
}

export interface CreditPack {
  id: string;
  name: string;
  price_usd: number;
  credits: number;
  /** PAYG credits before an eligible subscriber rate is applied. */
  base_credits?: number;
  pricing_tier_id?: string;
  subscriber_discount_pct?: number;
  effective_price_per_credit_usd?: number;
  display_order: number;
  active: boolean;
}

export interface SubscriptionTier {
  id: string;
  name: string;
  monthly_price_usd: number;
  included_credits: number;
  api_markup_rate: number;
  priority_queue: boolean;
  display_order: number;
  active: boolean;
}

export interface WalletBalance {
  balance_credits: number;
  lifetime_purchased: number;
  lifetime_spent: number;
  lifetime_granted: number;
  tier_id: string;
  markup_rate: number;
  /** $/credit at the viewer's tier (core/financials.tier_credit_price). */
  usd_per_credit?: number;
  usd_per_credit_payg?: number;
}

export interface CheckoutSession {
  order_id: string;
  client_secret: string | null;
  checkout_url: string | null;
  publishable_key: string;
  amount_usd: number;
  credits: number;
  status: string;
}

export type OrderStatus = 'pending' | 'processing' | 'succeeded' | 'failed' | 'cancelled';

export interface PaymentOrder {
  order_id: string;
  status: OrderStatus;
  order_type: 'pack' | 'subscription';
  target_id: string;
  credits_granted: number | null;
  failure_reason: string | null;
}

async function request<T>(
  path: string,
  { accessToken, signal }: EconomyApiOptions,
  init?: RequestInit,
): Promise<T> {
  const headers: Record<string, string> = {
    ...(init?.headers as Record<string, string> | undefined),
    'Content-Type': 'application/json',
  };
  if (accessToken) {
    headers.Authorization = `Bearer ${accessToken}`;
  }
  // no-store: balances/orders/usage are live data, and a stale HTTP-cache
  // entry here is worse than useless — a cached SPA-fallback HTML response
  // for an /api path (seen after gateway restarts in local dev) makes every
  // .json() parse fail and silently hides the whole billing UI.
  const response = await fetchWithTimeout(path, { ...init, signal, headers, cache: 'no-store' });
  if (!response.ok) {
    let detail = `${response.status}`;
    try {
      const body = await response.json();
      detail = body?.detail || body?.title || detail;
    } catch {
      // non-JSON error body — keep the status code
    }
    throw new Error(detail);
  }
  return response.json() as Promise<T>;
}

export interface PaymentConfig {
  enabled: boolean;
  provider: string;
  publishable_key: string;
  economy_enabled?: boolean;
  /** Balance (credits) a wallet must show to open a project. Nothing is taken. */
  project_open_minimum_credits?: number;
  /** @deprecated Same number under the old key; kept for cached bundles. */
  project_open_fee_credits?: number;
  usd_per_credit_payg?: number;
}

/** Whether the payment provider is configured — lets the UI disable purchase
 *  buttons instead of surfacing a checkout failure (Stripe is deferred until
 *  after alpha). */
export function getPaymentConfig(opts: EconomyApiOptions): Promise<PaymentConfig> {
  return request('/api/economy/config', opts);
}

export function listCreditPacks(opts: EconomyApiOptions): Promise<CreditPack[]> {
  return request('/api/economy/packs', opts);
}

export function listSubscriptionTiers(opts: EconomyApiOptions): Promise<SubscriptionTier[]> {
  return request('/api/economy/tiers', opts);
}

export function getBalance(opts: EconomyApiOptions): Promise<WalletBalance> {
  return request('/api/economy/balance', opts);
}

export function createPackCheckout(packId: string, opts: EconomyApiOptions): Promise<CheckoutSession> {
  return request('/api/economy/purchase-pack', opts, {
    method: 'POST',
    body: JSON.stringify({ pack_id: packId }),
  });
}

export function createSubscriptionCheckout(tierId: string, opts: EconomyApiOptions): Promise<CheckoutSession> {
  return request('/api/economy/subscribe', opts, {
    method: 'POST',
    body: JSON.stringify({ tier_id: tierId }),
  });
}

export function getOrder(orderId: string, opts: EconomyApiOptions): Promise<PaymentOrder> {
  return request(`/api/economy/orders/${encodeURIComponent(orderId)}`, opts);
}

export interface ActiveSubscription {
  id: string;
  tier_id: string;
  status: string;
  current_period_start: string;
  current_period_end: string;
  stripe_subscription_id: string | null;
  created_at: string;
}

export interface CreditTransaction {
  id: string;
  user_id: string;
  kind: string;
  credits: number;
  balance_after: number;
  reference_id: string | null;
  reference_kind: string | null;
  project_id?: string | null;
  tier_id: string | null;
  api_markup_rate: number | null;
  description: string | null;
  created_at: string;
  /** Server-side display enrichment (may be absent on older deployments). */
  project_name?: string | null;
  stage_label?: string | null;
}

export function getSubscription(opts: EconomyApiOptions): Promise<ActiveSubscription | null> {
  return request('/api/economy/subscription', opts);
}

export function listTransactions(
  opts: EconomyApiOptions,
  params?: { limit?: number; offset?: number; kind?: string },
): Promise<CreditTransaction[]> {
  const query = new URLSearchParams();
  if (params?.limit) query.set('limit', String(params.limit));
  if (params?.offset) query.set('offset', String(params.offset));
  if (params?.kind) query.set('kind', params.kind);
  const qs = query.toString();
  return request(`/api/economy/transactions${qs ? `?${qs}` : ''}`, opts);
}

export interface ProjectCreditSpend {
  project_id: string;
  /** Net wallet cost: debits minus all refunds/releases for this project. */
  net_credits: number;
  debited_credits: number;
  credited_credits: number;
  transaction_count: number;
}

export function getProjectCreditSpend(
  projectId: string,
  opts: EconomyApiOptions,
): Promise<ProjectCreditSpend> {
  return request(
    `/api/economy/projects/${encodeURIComponent(projectId)}/spend`,
    opts,
  );
}

export function cancelSubscription(opts: EconomyApiOptions): Promise<{ cancelled: boolean; subscription_id: string }> {
  return request('/api/economy/cancel-subscription', opts, { method: 'POST' });
}

// Per-job usage — one entry per pipeline run, with token totals and the
// credits actually held/settled for it. hold_status semantics:
//   'settled'  → credits_charged is the final figure
//   'held'     → job still running; credits_charged is the pending hold
//   'released' → job failed/cancelled; nothing charged
//   null       → run predates the economy (or it was disabled); only
//                estimated_credits (cost × (1+markup)) is available.
export interface UsageJobEntry {
  usage_job_id: string;
  project_id: string;
  project_name: string | null;
  job_key: string;
  phase: string | null;
  status: string | null;
  started_at: string | null;
  completed_at: string | null;
  duration_ms: number | null;
  calls: number;
  media_calls: number;
  input_tokens: number;
  output_tokens: number;
  total_tokens: number;
  cost_usd: number;
  estimated_credits: number;
  credits_charged: number | null;
  hold_status: 'held' | 'settled' | 'released' | null;
}

export interface UsageSummary {
  month_jobs: number;
  month_credits: number;
  month_cost_usd: number;
  pending_credits: number;
}

export interface UsageHistory {
  jobs: UsageJobEntry[];
  summary: UsageSummary;
  tier_id: string;
  markup_rate: number;
  has_more: boolean;
}

export function getUsageHistory(
  opts: EconomyApiOptions,
  params?: { limit?: number; offset?: number },
): Promise<UsageHistory> {
  const query = new URLSearchParams();
  if (params?.limit) query.set('limit', String(params.limit));
  if (params?.offset) query.set('offset', String(params.offset));
  const qs = query.toString();
  return request(`/api/economy/usage${qs ? `?${qs}` : ''}`, opts);
}

export interface CostEstimate {
  tier_id: string;
  markup_rate: number;
  base_cost_usd: number;
  estimated_credits: number;
  estimated_usd: number;
  usd_per_credit: number;
  open_fee: number;
  profile: string;
}

export function getCostEstimate(
  opts: EconomyApiOptions,
  params?: { profile?: string; base_cost_usd?: number; phases?: string },
): Promise<CostEstimate> {
  const query = new URLSearchParams();
  if (params?.profile) query.set('profile', params.profile);
  if (params?.base_cost_usd != null) query.set('base_cost_usd', String(params.base_cost_usd));
  if (params?.phases) query.set('phases', params.phases);
  const qs = query.toString();
  return request(`/api/economy/estimate${qs ? `?${qs}` : ''}`, opts);
}

// ── Passive-caller helpers ────────────────────────────────────────────
// The economy backend is gated behind MORPHEUSWIRE_ECONOMY_ENABLED and may
// not be deployed in every environment. Lightweight UI (CreditsBadge) uses
// these instead of the wrappers above: token wired once at boot, and
// getEconomyBalance() returns null on 404 / 5xx / network errors so callers
// can hide their UI cleanly without surfacing a noisy error.

export interface EconomyBalance {
  credits: number;
  lifetime_purchased?: number;
  tier?: string | null;
}

let authHeader: (() => string | null) | null = null;

/** Wire an access-token provider once during app boot. Calls without a
 *  token still succeed against any unauthenticated stub endpoint. */
export function configureEconomyApi(getAuthHeader: () => string | null): void {
  authHeader = getAuthHeader;
}

export async function getEconomyBalance(signal?: AbortSignal): Promise<EconomyBalance | null> {
  try {
    const token = authHeader?.();
    const accessToken = token ? token.replace(/^Bearer\s+/i, '') : null;
    const payload = (await getBalance({ accessToken, signal })) as Partial<WalletBalance> & {
      credits?: number;
      balance?: number;
      tier?: string | null;
    };
    const credits = Number(payload.balance_credits ?? payload.credits ?? payload.balance ?? 0);
    if (!Number.isFinite(credits)) return null;
    return {
      credits,
      lifetime_purchased: Number(payload.lifetime_purchased ?? 0) || undefined,
      tier: payload.tier_id ?? payload.tier ?? null,
    };
  } catch {
    return null;
  }
}

export function formatCredits(credits: number): string {
  return `${credits.toLocaleString('en-US')} credits`;
}

/** Credit amounts are whole numbers by design — render them plainly, and
 *  only fall back to 2 decimals for legacy fractional ledger rows. */
export function formatCr(credits: number): string {
  const rounded = Math.round(credits);
  if (Math.abs(credits - rounded) < 1e-9) {
    return rounded.toLocaleString('en-US');
  }
  return credits.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

/** Passive pre-run estimate: converts a worst-case USD figure (or a pipeline
 *  phase list) to credits at the viewer's tier via /api/economy/estimate.
 *  Returns null on any failure (economy disabled / endpoint absent) so
 *  callers can hide their UI. */
export async function getCostEstimateQuiet(
  params: { baseCostUsd?: number; phases?: readonly number[] },
  signal?: AbortSignal,
): Promise<CostEstimate | null> {
  try {
    const token = authHeader?.();
    const accessToken = token ? token.replace(/^Bearer\s+/i, '') : null;
    // profile 'none' → no PAYG project-open fee: this estimates a mid-project
    // step, not a project launch.
    return await getCostEstimate(
      { accessToken, signal },
      {
        profile: 'none',
        ...(params.baseCostUsd != null ? { base_cost_usd: params.baseCostUsd } : {}),
        ...(params.phases?.length ? { phases: params.phases.join(',') } : {}),
      },
    );
  } catch {
    return null;
  }
}

/** Passive payment/economy config (project-open fee, economy on/off). */
export async function getPaymentConfigQuiet(signal?: AbortSignal): Promise<PaymentConfig | null> {
  try {
    const token = authHeader?.();
    const accessToken = token ? token.replace(/^Bearer\s+/i, '') : null;
    return await getPaymentConfig({ accessToken, signal });
  } catch {
    return null;
  }
}
