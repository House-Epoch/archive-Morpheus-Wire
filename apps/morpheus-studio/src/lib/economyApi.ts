/**
 * Thin client for the credit-economy gateway routes. The economy backend
 * (added in PR #94 / #98) is gated behind MORPHEUSWIRE_ECONOMY_ENABLED and
 * may not be deployed in every environment — getBalance() returns null on
 * 404 / 5xx / network errors so callers can hide their UI cleanly without
 * surfacing a noisy error.
 */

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

export async function getBalance(signal?: AbortSignal): Promise<EconomyBalance | null> {
  try {
    const headers: Record<string, string> = { Accept: 'application/json' };
    const token = authHeader?.();
    if (token) headers.Authorization = token.startsWith('Bearer ') ? token : `Bearer ${token}`;

    const response = await fetch('/api/economy/balance', { headers, signal });
    if (!response.ok) return null;
    const payload = (await response.json()) as Partial<EconomyBalance> & { balance?: number };
    const credits = Number(payload.credits ?? payload.balance ?? 0);
    if (!Number.isFinite(credits)) return null;
    return {
      credits,
      lifetime_purchased: Number(payload.lifetime_purchased ?? 0) || undefined,
      tier: payload.tier ?? null,
    };
  } catch {
    return null;
  }
}

export function formatCredits(credits: number): string {
  return `${credits.toLocaleString('en-US')} credits`;
}
