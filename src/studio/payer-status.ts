export type PayerId = 'wallet' | 'higgsfield' | 'runway';
export type MediaId = Exclude<PayerId, 'wallet'>;
export type MediaState = { id: MediaId; name: string; configured: boolean; connected: boolean; credits: number | null };
export type ProviderState = { available: boolean; providers: MediaState[] };

export const PAYER_NAMES: Record<PayerId, string> = { wallet: 'Morpheus Wallet', higgsfield: 'Higgsfield', runway: 'Runway' };

/** A missing or non-numeric amount shows as a dash; it never reaches toFixed. */
export const fmt = (n: number) => Number.isFinite(n) ? Number(n.toFixed(2)).toLocaleString() : '—';

/** The status line for one payer: the wallet's balance, or a provider's connection and credits. */
export function payerStatus(id: PayerId, wallet: { balance: number } | null, prov: ProviderState | null): string {
  if (id === 'wallet') return wallet ? fmt(wallet.balance) + ' credits' : '';
  if (!prov) return '';
  const m = prov.providers.find(p => p.id === id);
  if (!prov.available || !m?.configured) return 'Unavailable';
  if (!m.connected) return 'Not connected';
  return m.credits == null ? 'Connected' : fmt(m.credits) + ' credits';
}
