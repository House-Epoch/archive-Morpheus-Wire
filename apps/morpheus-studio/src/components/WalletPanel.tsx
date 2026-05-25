import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  ArrowDownLeft,
  ArrowUpRight,
  CreditCard,
  Loader2,
  RefreshCw,
  Wallet,
  X,
} from 'lucide-react';

import { useMorpheusStore } from '../store';
import { getApiAccessToken } from '../services';
import {
  getBalance,
  listTransactions,
  type CreditTransaction,
  type WalletBalance,
} from '../lib/economyApi';

const KIND_LABELS: Record<string, string> = {
  pack_purchase: 'Credit pack',
  subscription_grant: 'Subscription',
  trial_grant: 'Trial grant',
  job_hold: 'Job hold',
  job_settle: 'Job settle',
  job_refund: 'Job refund',
  manual_grant: 'Manual grant',
};

const KIND_COLORS: Record<string, string> = {
  pack_purchase: 'text-emerald-400',
  subscription_grant: 'text-blue-400',
  trial_grant: 'text-violet-400',
  job_hold: 'text-amber-400',
  job_settle: 'text-red-400',
  job_refund: 'text-emerald-400',
  manual_grant: 'text-violet-400',
};

function formatDate(iso: string): string {
  try {
    return new Date(iso).toLocaleDateString(undefined, {
      month: 'short',
      day: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
    });
  } catch {
    return iso;
  }
}

export default function WalletPanel() {
  const { economyPanel, closeEconomyPanel, openCheckout } = useMorpheusStore();
  const open = economyPanel.open && economyPanel.view === 'wallet';

  const [balance, setBalance] = useState<WalletBalance | null>(null);
  const [transactions, setTransactions] = useState<CreditTransaction[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [hasMore, setHasMore] = useState(true);

  const accessToken = useMemo(() => getApiAccessToken(), []);
  const opts = useMemo(() => ({ accessToken }), [accessToken]);

  const refresh = useCallback(() => {
    if (!accessToken) return;
    setLoading(true);
    Promise.all([
      getBalance(opts),
      listTransactions(opts, { limit: 25 }),
    ])
      .then(([b, txns]) => {
        setBalance(b);
        setTransactions(txns);
        setHasMore(txns.length >= 25);
      })
      .catch(() => undefined)
      .finally(() => setLoading(false));
  }, [accessToken, opts]);

  useEffect(() => {
    if (open) refresh();
  }, [open, refresh]);

  const loadMore = useCallback(() => {
    if (!accessToken || loadingMore || !hasMore) return;
    setLoadingMore(true);
    listTransactions(opts, { limit: 25, offset: transactions.length })
      .then((txns) => {
        setTransactions((prev) => [...prev, ...txns]);
        setHasMore(txns.length >= 25);
      })
      .catch(() => undefined)
      .finally(() => setLoadingMore(false));
  }, [accessToken, opts, transactions.length, loadingMore, hasMore]);

  if (!open) return null;

  return (
    <div className="fixed inset-0 z-[200] flex items-center justify-center bg-black/70 backdrop-blur-sm p-4">
      <div className="relative w-full max-w-lg max-h-[85vh] flex flex-col rounded-xl border border-white/10 bg-[#0f0f12] text-white shadow-2xl">
        <button
          type="button"
          aria-label="Close"
          onClick={closeEconomyPanel}
          className="absolute right-4 top-4 z-10 text-white/50 hover:text-white"
        >
          <X size={18} />
        </button>

        {/* Header */}
        <div className="shrink-0 p-6 pb-4">
          <div className="flex items-center gap-2">
            <Wallet size={20} className="text-white/70" />
            <h2 className="text-lg font-medium">Wallet</h2>
            <button
              type="button"
              onClick={refresh}
              className="ml-auto text-white/40 hover:text-white transition-colors"
              aria-label="Refresh"
            >
              <RefreshCw size={14} className={loading ? 'animate-spin' : ''} />
            </button>
          </div>

          {/* Balance card */}
          {balance ? (
            <div className="mt-4 rounded-lg border border-white/10 bg-white/[0.03] p-4">
              <div className="text-sm text-white/50">Available balance</div>
              <div className="mt-1 text-2xl font-semibold tabular-nums">
                {balance.balance_credits.toFixed(2)} <span className="text-sm font-normal text-white/50">credits</span>
              </div>
              <div className="mt-3 flex items-center gap-4 text-xs text-white/40">
                <span>Purchased: {balance.lifetime_purchased.toFixed(2)}</span>
                <span>Spent: {balance.lifetime_spent.toFixed(2)}</span>
                <span>Granted: {balance.lifetime_granted.toFixed(2)}</span>
              </div>
              <div className="mt-3 flex items-center gap-3">
                <span className="rounded-md bg-white/10 px-2 py-0.5 text-xs font-medium uppercase">
                  {balance.tier_id}
                </span>
                <span className="text-xs text-white/40">
                  {(balance.markup_rate * 100).toFixed(0)}% markup
                </span>
              </div>
              <button
                type="button"
                onClick={() => {
                  closeEconomyPanel();
                  openCheckout('credits');
                }}
                className="mt-3 flex items-center gap-1.5 rounded-md bg-white px-3 py-1.5 text-sm font-medium text-black hover:bg-white/90 transition-colors"
              >
                <CreditCard size={14} />
                Add credits
              </button>
            </div>
          ) : loading ? (
            <div className="mt-4 flex items-center gap-2 text-sm text-white/50">
              <Loader2 size={14} className="animate-spin" /> Loading wallet…
            </div>
          ) : (
            <div className="mt-4 text-sm text-white/50">
              No wallet found. Purchase credits to get started.
            </div>
          )}
        </div>

        {/* Transaction history */}
        <div className="shrink-0 px-6 pt-2 pb-2">
          <h3 className="text-sm font-medium text-white/60">Transaction history</h3>
        </div>
        <div className="flex-1 overflow-y-auto px-6 pb-6">
          {loading ? (
            <div className="flex items-center gap-2 py-4 text-sm text-white/50">
              <Loader2 size={14} className="animate-spin" /> Loading…
            </div>
          ) : transactions.length === 0 ? (
            <p className="py-4 text-sm text-white/40">No transactions yet.</p>
          ) : (
            <div className="space-y-1">
              {transactions.map((txn) => {
                const isCredit = txn.credits > 0;
                return (
                  <div
                    key={txn.id}
                    className="flex items-center gap-3 rounded-md px-3 py-2 transition-colors hover:bg-white/[0.03]"
                  >
                    <div
                      className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-full ${
                        isCredit ? 'bg-emerald-500/10' : 'bg-red-500/10'
                      }`}
                    >
                      {isCredit ? (
                        <ArrowDownLeft size={14} className="text-emerald-400" />
                      ) : (
                        <ArrowUpRight size={14} className="text-red-400" />
                      )}
                    </div>
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-2">
                        <span className={`text-xs font-medium ${KIND_COLORS[txn.kind] || 'text-white/60'}`}>
                          {KIND_LABELS[txn.kind] || txn.kind}
                        </span>
                        <span className="text-[10px] text-white/30">{formatDate(txn.created_at)}</span>
                      </div>
                      {txn.description ? (
                        <p className="truncate text-xs text-white/40">{txn.description}</p>
                      ) : null}
                    </div>
                    <div
                      className={`shrink-0 text-sm font-medium tabular-nums ${
                        isCredit ? 'text-emerald-400' : 'text-red-400'
                      }`}
                    >
                      {isCredit ? '+' : ''}{txn.credits.toFixed(2)}
                    </div>
                  </div>
                );
              })}
              {hasMore ? (
                <button
                  type="button"
                  onClick={loadMore}
                  disabled={loadingMore}
                  className="mt-2 w-full rounded-md border border-white/10 py-2 text-xs text-white/50 hover:bg-white/[0.03] disabled:opacity-50"
                >
                  {loadingMore ? (
                    <span className="flex items-center justify-center gap-1.5">
                      <Loader2 size={12} className="animate-spin" /> Loading…
                    </span>
                  ) : (
                    'Load more'
                  )}
                </button>
              ) : null}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
