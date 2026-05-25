// Economy / payments API client. One wrapper per endpoint in web/economy_api.py.
// Same-origin absolute paths (independent of the project runtime base), with the
// Supabase bearer token threaded through so the gateway can resolve the user.

export interface EconomyApiOptions {
  accessToken: string | null;
  signal?: AbortSignal;
}

export interface CreditPack {
  id: string;
  name: string;
  price_usd: number;
  credits: number;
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
  const response = await fetch(path, { ...init, signal, headers });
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
