import { useCallback, useEffect, useMemo, useState } from 'react';
import { Coins, Loader2, RefreshCw, Search } from 'lucide-react';
import {
  grantAllowance,
  listAllowances,
  listAllowanceTransactions,
  type AllowanceTransaction,
  type UserAllowance,
} from '../../lib/adminConsoleApi';

const KIND_LABELS: Record<string, string> = {
  admin_grant: 'Admin grant',
  admin_debit: 'Admin reclaim',
  trial_grant: 'Trial grant',
  signup_bonus: 'Signup bonus',
  pack_purchase: 'Credit pack',
  subscription_grant: 'Subscription',
  job_hold: 'Job hold',
  job_settle: 'Job settlement',
  hold_release: 'Hold released',
  refund: 'Refund',
  expiry: 'Expiry',
};

function formatCredits(v: number): string {
  return v.toLocaleString(undefined, { maximumFractionDigits: 2 });
}

function formatWhen(iso: string | null): string {
  if (!iso) return '—';
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? '—' : d.toLocaleString();
}

export function AllowancesTab({ accessToken }: { accessToken: string }) {
  const [allowances, setAllowances] = useState<UserAllowance[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState('');

  // Grant form
  const [grantTarget, setGrantTarget] = useState('');
  const [grantAmount, setGrantAmount] = useState('');
  const [grantNote, setGrantNote] = useState('');
  const [granting, setGranting] = useState(false);
  const [grantStatus, setGrantStatus] = useState<string | null>(null);

  // Ledger drill-in
  const [openUserId, setOpenUserId] = useState<string | null>(null);
  const [transactions, setTransactions] = useState<AllowanceTransaction[]>([]);
  const [ledgerLoading, setLedgerLoading] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setAllowances(await listAllowances({ accessToken }));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load allowances');
    } finally {
      setLoading(false);
    }
  }, [accessToken]);

  useEffect(() => {
    load();
  }, [load]);

  const filtered = useMemo(() => {
    const needle = filter.trim().toLowerCase();
    if (!needle) return allowances;
    return allowances.filter(
      (a) => (a.email || '').toLowerCase().includes(needle) || a.user_id.toLowerCase().includes(needle),
    );
  }, [allowances, filter]);

  const totals = useMemo(
    () => ({
      wallets: allowances.length,
      balance: allowances.reduce((sum, a) => sum + (a.balance_credits || 0), 0),
      granted: allowances.reduce((sum, a) => sum + (a.lifetime_granted || 0), 0),
    }),
    [allowances],
  );

  const submitGrant = async (target?: { userId?: string; email?: string }) => {
    const credits = Number(grantAmount);
    if (!Number.isFinite(credits) || credits === 0) {
      setGrantStatus('Enter a non-zero credit amount (negative reclaims).');
      return;
    }
    const resolved =
      target ??
      (grantTarget.includes('@') ? { email: grantTarget.trim() } : { userId: grantTarget.trim() });
    if (!resolved.userId && !resolved.email) {
      setGrantStatus('Enter a user email or user id.');
      return;
    }
    setGranting(true);
    setGrantStatus(null);
    try {
      await grantAllowance(
        { ...resolved, credits, description: grantNote.trim() || undefined },
        { accessToken },
      );
      setGrantStatus(`${credits > 0 ? 'Granted' : 'Reclaimed'} ${formatCredits(Math.abs(credits))} credits.`);
      setGrantAmount('');
      setGrantNote('');
      await load();
      window.dispatchEvent(new Event('morpheus:economy-refresh'));
    } catch (err) {
      setGrantStatus(err instanceof Error ? err.message : 'Grant failed');
    } finally {
      setGranting(false);
    }
  };

  const toggleLedger = async (userId: string) => {
    if (openUserId === userId) {
      setOpenUserId(null);
      return;
    }
    setOpenUserId(userId);
    setLedgerLoading(true);
    setTransactions([]);
    try {
      setTransactions(await listAllowanceTransactions(userId, { accessToken }));
    } catch {
      setTransactions([]);
    } finally {
      setLedgerLoading(false);
    }
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
      <div className="admin-console-card" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 12 }}>
        <div>
          <p className="admin-console-eyebrow">Token allowance</p>
          <h3>Credit wallets</h3>
        </div>
        <div style={{ display: 'flex', gap: 12, alignItems: 'center', flexWrap: 'wrap' }}>
          <span className="admin-console-badge" style={{ background: 'var(--accent-dim, rgba(101, 211, 255, 0.14))', color: 'var(--accent, #65d3ff)' }}>
            <Coins size={12} />
            {formatCredits(totals.balance)} credits across {totals.wallets} wallets
          </span>
          <button type="button" className="admin-console-back" onClick={() => load()} disabled={loading}>
            {loading ? <Loader2 size={14} className="spin" /> : <RefreshCw size={14} />}
            Refresh
          </button>
        </div>
      </div>

      {/* Grant / reclaim */}
      <div className="admin-console-card">
        <p className="admin-console-eyebrow">Grant or reclaim credits</p>
        <div style={{ display: 'flex', gap: 10, marginTop: 10, flexWrap: 'wrap', alignItems: 'center' }}>
          <input
            type="text"
            placeholder="user email or user id"
            value={grantTarget}
            onChange={(e) => setGrantTarget(e.target.value)}
            style={{ flex: '2 1 240px', padding: '8px 12px', borderRadius: 10, border: '1px solid var(--border-subtle, rgba(215, 234, 255, 0.08))', fontSize: 13 }}
          />
          <input
            type="number"
            placeholder="credits (negative reclaims)"
            value={grantAmount}
            onChange={(e) => setGrantAmount(e.target.value)}
            style={{ flex: '1 1 160px', padding: '8px 12px', borderRadius: 10, border: '1px solid var(--border-subtle, rgba(215, 234, 255, 0.08))', fontSize: 13 }}
          />
          <input
            type="text"
            placeholder="note (shown in ledger)"
            value={grantNote}
            onChange={(e) => setGrantNote(e.target.value)}
            style={{ flex: '2 1 220px', padding: '8px 12px', borderRadius: 10, border: '1px solid var(--border-subtle, rgba(215, 234, 255, 0.08))', fontSize: 13 }}
          />
          <button type="button" className="admin-console-back" onClick={() => submitGrant()} disabled={granting}>
            {granting ? <Loader2 size={14} className="spin" /> : <Coins size={14} />}
            Apply
          </button>
        </div>
        {grantStatus && (
          <p style={{ marginTop: 8, fontSize: 12, color: 'var(--text-secondary, #a4b5c8)' }}>{grantStatus}</p>
        )}
      </div>

      {/* Wallet list */}
      <div className="admin-console-card">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
          <p className="admin-console-eyebrow">Wallets</p>
          <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
            <Search size={13} style={{ color: 'var(--text-secondary, #a4b5c8)' }} />
            <input
              type="text"
              placeholder="filter by email or id"
              value={filter}
              onChange={(e) => setFilter(e.target.value)}
              style={{ padding: '6px 10px', borderRadius: 10, border: '1px solid var(--border-subtle, rgba(215, 234, 255, 0.08))', fontSize: 12 }}
            />
          </div>
        </div>
        {error && <p style={{ marginTop: 10, fontSize: 13, color: '#f87171' }}>{error}</p>}
        {!error && filtered.length === 0 && !loading && (
          <p style={{ marginTop: 10, fontSize: 13, color: 'var(--text-secondary, #a4b5c8)' }}>
            No wallets yet — wallets appear when a user receives trial credits, a grant, or makes a purchase.
          </p>
        )}
        <div style={{ display: 'grid', gap: 4, marginTop: 10 }}>
          {filtered.map((a) => (
            <div key={a.user_id}>
              <div
                style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, padding: '10px 0', borderBottom: '1px solid var(--border-subtle, rgba(215, 234, 255, 0.08))', cursor: 'pointer', flexWrap: 'wrap' }}
                onClick={() => toggleLedger(a.user_id)}
              >
                <div style={{ minWidth: 220 }}>
                  <div style={{ fontSize: 13, fontWeight: 600 }}>{a.email || a.user_id}</div>
                  <div style={{ fontSize: 11, color: 'var(--text-secondary, #a4b5c8)' }}>
                    {a.tier_id ? `tier: ${a.tier_id}` : 'no subscription'} · last sign-in {formatWhen(a.last_sign_in_at)}
                  </div>
                </div>
                <div style={{ display: 'flex', gap: 16, alignItems: 'center', flexWrap: 'wrap' }}>
                  <span style={{ fontSize: 12, color: 'var(--text-secondary, #a4b5c8)' }}>
                    granted {formatCredits(a.lifetime_granted)} · spent {formatCredits(a.lifetime_spent)}
                  </span>
                  <span style={{ fontSize: 14, fontWeight: 700, color: a.balance_credits > 0 ? 'var(--accent, #65d3ff)' : 'var(--text-secondary, #a4b5c8)' }}>
                    {formatCredits(a.balance_credits)} cr
                  </span>
                  <button
                    type="button"
                    className="admin-console-back"
                    onClick={(e) => {
                      e.stopPropagation();
                      setGrantTarget(a.email || a.user_id);
                    }}
                  >
                    Select
                  </button>
                </div>
              </div>
              {openUserId === a.user_id && (
                <div style={{ padding: '8px 0 12px 12px', borderBottom: '1px solid var(--border-subtle, rgba(215, 234, 255, 0.08))' }}>
                  {ledgerLoading ? (
                    <p style={{ fontSize: 12, color: 'var(--text-secondary, #a4b5c8)' }}>Loading ledger…</p>
                  ) : transactions.length === 0 ? (
                    <p style={{ fontSize: 12, color: 'var(--text-secondary, #a4b5c8)' }}>No transactions.</p>
                  ) : (
                    transactions.map((t) => (
                      <div key={t.id} style={{ display: 'flex', justifyContent: 'space-between', gap: 10, fontSize: 12, padding: '4px 0' }}>
                        <span style={{ color: 'var(--text-secondary, #a4b5c8)' }}>
                          {formatWhen(t.created_at)} · {KIND_LABELS[t.kind] || t.kind}
                          {t.description ? ` — ${t.description}` : ''}
                        </span>
                        <span style={{ fontWeight: 600, color: t.credits >= 0 ? '#22c55e' : '#f87171' }}>
                          {t.credits >= 0 ? '+' : ''}{formatCredits(t.credits)} → {formatCredits(t.balance_after)}
                        </span>
                      </div>
                    ))
                  )}
                </div>
              )}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
