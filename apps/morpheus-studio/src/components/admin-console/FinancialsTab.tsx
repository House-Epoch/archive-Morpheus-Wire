import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { Coins, Download, Loader2, TrendingUp } from 'lucide-react';

import {
  downloadFinancialsXlsx,
  fetchFinancials,
  type FinancialsResponse,
  type FinancialsSummary,
} from '../../lib/adminConsoleApi';

interface FinancialsTabProps {
  teamId: string;
  accessToken: string;
}

interface ProjInputs {
  trial: number;
  payg: number;
  starter: number;
  creator: number;
  pro: number;
  growth: number;          // %
  churn: number;           // %
  jobs: number;            // jobs / user / month
  utilization: number;     // %
  paygCreditPrice: number; // $/credit (PAYG)
  months: number;
}

const usd = (n: number) => `$${n.toLocaleString(undefined, { maximumFractionDigits: 0 })}`;
const usd2 = (n: number) => `$${n.toFixed(2)}`;
const usd4 = (n: number) => `$${n.toFixed(4)}`;
const pct = (n: number) => `${(n * 100).toFixed(1)}%`;

interface ProjRow {
  month: number;
  users: number;
  revenue: number;
  cogs: number;
  gross: number;
  marginPct: number;
  costPerUser: number;
}

// Mirror of core.financials — runs client-side for instant tuning.
function projectYear(s: FinancialsSummary, inp: ProjInputs): ProjRow[] {
  const paid = ['starter', 'creator', 'pro'] as const;
  const base = s.representative_job_cost.total;
  const baseMarkup = s.tiers.payg.markup;
  const g = inp.growth / 100;
  const ch = inp.churn / 100;
  const util = inp.utilization / 100;
  const cp = inp.paygCreditPrice;
  const costBasis = cp / (1 + baseMarkup);
  const tierCreditPrice = (markup: number) => (cp * (1 + markup)) / (1 + baseMarkup);
  const bundle = (id: (typeof paid)[number]) =>
    Math.round(s.tiers[id].price / tierCreditPrice(s.tiers[id].markup));
  const trialBundle = s.tiers.trial.bundle_credits;
  // Projection economics use exact credits, matching core.financials.job_margin.
  // Wallet settlement rounds only at charge time; using rounded runtime credits
  // here made revenue jump discontinuously when the analyst tuned $/credit.
  const jobCreditsExact = cp > 0 ? (base * (1 + baseMarkup)) / cp : 0;
  const paymentFee = (amount: number) =>
    amount > 0
      ? amount * s.payment_processing.domestic_card_rate + s.payment_processing.fixed_fee
      : 0;

  const users: Record<string, number> = {
    trial: inp.trial, payg: inp.payg, starter: inp.starter, creator: inp.creator, pro: inp.pro,
  };
  const rows: ProjRow[] = [];
  for (let m = 1; m <= inp.months; m += 1) {
    if (m > 1) {
      for (const k of Object.keys(users)) users[k] = users[k] * (1 + g) * (1 - ch);
    }
    const total = Object.values(users).reduce((a, b) => a + b, 0);
    const mrr = paid.reduce((a, t) => a + users[t] * s.tiers[t].price, 0);
    const paygJobs = users.payg * inp.jobs;
    const paygRev = paygJobs * jobCreditsExact * cp;
    const revenue = mrr + paygRev;

    let provider = 0;
    for (const t of paid) provider += users[t] * bundle(t) * util * costBasis;
    provider += paygJobs * base;
    provider += users.trial * trialBundle * util * costBasis;
    const infra = s.infra.railway_compute_monthly + s.infra.fixed_monthly + total * s.infra.variable_per_user;
    const paygBatch = s.payment_processing.payg_modeled_charge_usd;
    const paygPayment = paygBatch > 0 ? (paygRev / paygBatch) * paymentFee(paygBatch) : 0;
    const payment = paid.reduce((sum, t) => sum + users[t] * paymentFee(s.tiers[t].price), 0)
      + paygPayment;
    const cogs = provider + infra + payment;

    rows.push({
      month: m,
      users: Math.round(total),
      revenue: Math.round(revenue),
      cogs: Math.round(cogs),
      gross: Math.round(revenue - cogs),
      marginPct: revenue ? (revenue - cogs) / revenue : 0,
      costPerUser: total ? cogs / total : 0,
    });
  }
  return rows;
}

export function FinancialsTab({ teamId, accessToken }: FinancialsTabProps) {
  const [data, setData] = useState<FinancialsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [view, setView] = useState<'overview' | 'projections'>('overview');
  const [downloading, setDownloading] = useState(false);
  const [inputs, setInputs] = useState<ProjInputs | null>(null);

  useEffect(() => {
    let cancelled = false;
    fetchFinancials(teamId, { accessToken })
      .then((res) => {
        if (cancelled) return;
        setData(res);
        const a = res.summary.assumptions as Record<string, number | Record<string, number>>;
        const start = (a.starting_users as Record<string, number>) || {};
        setInputs({
          trial: start.trial ?? 200, payg: start.payg ?? 60, starter: start.starter ?? 40,
          creator: start.creator ?? 20, pro: start.pro ?? 10,
          growth: ((a.monthly_growth_rate as number) ?? 0.15) * 100,
          churn: ((a.monthly_churn_rate as number) ?? 0.05) * 100,
          jobs: (a.jobs_per_user_per_month as number) ?? 4,
          utilization: ((a.credit_utilization as number) ?? 0.7) * 100,
          paygCreditPrice: res.summary.usd_per_credit_payg,
          months: (a.months as number) ?? 12,
        });
      })
      .catch((err) => { if (!cancelled) setError(err instanceof Error ? err.message : 'Failed to load financials'); })
      .finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, [teamId, accessToken]);

  const projection = useMemo(
    () => (data && inputs ? projectYear(data.summary, inputs) : []),
    [data, inputs],
  );
  const last = projection[projection.length - 1];

  const handleDownload = useCallback(() => {
    setDownloading(true);
    downloadFinancialsXlsx(teamId, { accessToken })
      .catch((err) => setError(err instanceof Error ? err.message : 'Export failed'))
      .finally(() => setDownloading(false));
  }, [teamId, accessToken]);

  if (loading) {
    return <div className="team-console-card"><Loader2 size={16} className="spin" /> Loading financial model…</div>;
  }
  if (error || !data) {
    return <div className="team-console-card" style={{ color: '#b91c1c' }}>{error || 'No data'}</div>;
  }

  const s = data.summary;
  const num = (v: number, set: (n: number) => void, step = 1) => (
    <input
      type="number" value={v} step={step}
      onChange={(e) => set(Number(e.target.value))}
      style={{ width: 90, padding: '6px 8px', borderRadius: 8, border: '1px solid rgba(15,23,42,0.12)' }}
    />
  );

  return (
    <div style={{ display: 'grid', gap: 16 }}>
      {/* Header / view switch / download */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
        <div style={{ display: 'flex', gap: 6 }}>
          {(['overview', 'projections'] as const).map((v) => (
            <button
              key={v} type="button" onClick={() => setView(v)}
              className={`team-console-pill ${view === v ? 'is-active' : ''}`}
              style={{ cursor: 'pointer', background: view === v ? '#14223A' : undefined, color: view === v ? '#fff' : undefined }}
            >
              {v === 'overview' ? 'Overview' : 'Projections'}
            </button>
          ))}
        </div>
        <button
          type="button" onClick={handleDownload} disabled={downloading}
          className="team-console-usage-export-button" style={{ marginLeft: 'auto' }}
        >
          {downloading ? <Loader2 size={14} className="spin" /> : <Download size={14} />} Download .xlsx
        </button>
      </div>

      {view === 'overview' ? (
        <>
          {/* Model summary callout */}
          <div className="team-console-card" style={{ borderLeft: '4px solid #2563EB' }}>
            <h3 style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <Coins size={18} color="#2563EB" /> Credit economics
            </h3>
            <p>
              1 credit = <strong>{usd2(s.usd_per_credit_payg)}</strong> to PAYG users; the provider cost behind a
              consumed credit is <strong>{usd4(s.credit_cost_basis)}</strong>. Every job costs a uniform
              {' '}<strong>{s.representative_job_cost.credits} credits</strong> (~{usd2(s.representative_job_cost.total)} raw).
              The subscription discount is a cheaper $/credit. Provider gross-margin targets run from
              {' '}<strong>65% PAYG</strong> to <strong>59% Pro</strong>; contribution margin separately
              includes payment processing and platform costs. Active subscribers receive that same
              tier rate on top-up packs through additional credits.
            </p>
            {data.baseline ? (
              <p style={{ marginTop: 6 }}>
                Observed: a real heavy user costs <strong>{usd2(data.baseline.monthly_provider_cost_usd)}/mo</strong> in
                provider spend — credit/usage billing keeps that user profitable, where a flat subscription would not.
              </p>
            ) : null}
          </div>

          {/* Per-tier table */}
          <div className="team-console-card">
            <h3>Per-tier economics</h3>
            <div style={{ overflowX: 'auto' }}>
              <table className="team-console-table" style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
                <thead>
                  <tr style={{ textAlign: 'left', color: '#5f6b7a' }}>
                    <th>Tier</th><th>Monthly</th><th>Cost markup</th><th>$/credit</th>
                    <th>Bundle</th><th>Provider margin</th><th>Contribution margin</th>
                  </tr>
                </thead>
                <tbody>
                  {Object.entries(s.tiers).map(([id, t]) => (
                    <tr key={id} style={{ borderTop: '1px solid rgba(15,23,42,0.06)' }}>
                      <td style={{ padding: '6px 4px', fontWeight: 600 }}>{t.name}</td>
                      <td>{t.price > 0 ? usd2(t.price) : '—'}</td>
                      <td>{pct(t.markup)}</td>
                      <td>{usd4(t.credit_price)}</td>
                      <td>{t.bundle_credits > 0 ? t.bundle_credits.toLocaleString() : '—'}</td>
                      <td style={{ color: '#1F9D63', fontWeight: 700 }}>{pct(t.job_margin.margin_pct)}</td>
                      <td style={{ color: t.per_user.gross_margin_pct < 0 ? '#D64545' : '#1F9D63', fontWeight: 600 }}>
                        {t.price > 0 || id === 'payg' ? pct(t.per_user.gross_margin_pct) : '—'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p style={{ color: '#5f6b7a', fontSize: 12, marginTop: 8 }}>
              Representative job provider cost: <strong>{usd2(s.representative_job_cost.total)}</strong>
              {' '}(frames {usd2(s.representative_job_cost.frames)}, video {usd2(s.representative_job_cost.video)},
              LLM {usd2(s.representative_job_cost.llm)}). Contribution margin includes modeled card fees and
              amortized infrastructure; reconciled reporting substitutes actual provider invoices and Stripe fees.
            </p>
          </div>

          <div className="team-console-card">
            <h3>Subscriber top-up economics</h3>
            <div style={{ overflowX: 'auto' }}>
              <table className="team-console-table" style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
                <thead>
                  <tr style={{ textAlign: 'left', color: '#5f6b7a' }}>
                    <th>Pack</th><th>Price</th><th>PAYG credits</th>
                    <th>Starter</th><th>Creator</th><th>Pro</th>
                  </tr>
                </thead>
                <tbody>
                  {Object.entries(s.credit_packs).map(([id, pack]) => (
                    <tr key={id} style={{ borderTop: '1px solid rgba(15,23,42,0.06)' }}>
                      <td style={{ padding: '6px 4px', fontWeight: 600 }}>{id}</td>
                      <td>{usd2(pack.price)}</td>
                      <td>{pack.credits}</td>
                      {(['starter', 'creator', 'pro'] as const).map((tierId) => {
                        const quote = pack.subscriber_quotes?.[tierId];
                        return (
                          <td key={tierId}>
                            {quote
                              ? `${quote.credits} · ${pct(quote.subscriber_discount_pct)} less/credit`
                              : '—'}
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p style={{ color: '#5f6b7a', fontSize: 12, marginTop: 8 }}>
              Checkout prices stay at or above $9.99. The order snapshots the eligible
              subscriber tier and awarded credits before payment, so later subscription
              changes cannot alter fulfillment.
            </p>
          </div>
        </>
      ) : (
        inputs && (
          <>
            {/* Tunable inputs */}
            <div className="team-console-card">
              <h3 style={{ display: 'flex', alignItems: 'center', gap: 8 }}><TrendingUp size={18} /> Scenario inputs</h3>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 16, fontSize: 13 }}>
                <label>Trial users<br />{num(inputs.trial, (n) => setInputs({ ...inputs, trial: n }))}</label>
                <label>PAYG users<br />{num(inputs.payg, (n) => setInputs({ ...inputs, payg: n }))}</label>
                <label>Starter<br />{num(inputs.starter, (n) => setInputs({ ...inputs, starter: n }))}</label>
                <label>Creator<br />{num(inputs.creator, (n) => setInputs({ ...inputs, creator: n }))}</label>
                <label>Pro<br />{num(inputs.pro, (n) => setInputs({ ...inputs, pro: n }))}</label>
                <label>Growth %/mo<br />{num(inputs.growth, (n) => setInputs({ ...inputs, growth: n }))}</label>
                <label>Churn %/mo<br />{num(inputs.churn, (n) => setInputs({ ...inputs, churn: n }))}</label>
                <label>Jobs/user/mo<br />{num(inputs.jobs, (n) => setInputs({ ...inputs, jobs: n }))}</label>
                <label>Bundle utilization %<br />{num(inputs.utilization, (n) => setInputs({ ...inputs, utilization: n }))}</label>
                <label>PAYG $/credit<br />{num(inputs.paygCreditPrice, (n) => setInputs({ ...inputs, paygCreditPrice: n }), 0.05)}</label>
                <label>Months<br />{num(inputs.months, (n) => setInputs({ ...inputs, months: Math.max(1, Math.min(36, n)) }))}</label>
              </div>
            </div>

            {/* KPI cards */}
            {last && (
              <div className="team-console-card-grid">
                <div className="team-console-card"><p className="team-console-eyebrow">Month {last.month} revenue</p><h3>{usd(last.revenue)}</h3></div>
                <div className="team-console-card"><p className="team-console-eyebrow">Gross profit</p><h3 style={{ color: last.gross < 0 ? '#D64545' : '#1F9D63' }}>{usd(last.gross)}</h3></div>
                <div className="team-console-card"><p className="team-console-eyebrow">Gross margin</p><h3>{pct(last.marginPct)}</h3></div>
                <div className="team-console-card"><p className="team-console-eyebrow">Cost / user</p><h3>{usd2(last.costPerUser)}</h3></div>
              </div>
            )}

            {/* Charts */}
            <div className="team-console-card">
              <h3>Revenue vs COGS vs Gross profit</h3>
              <ResponsiveContainer width="100%" height={300}>
                <LineChart data={projection}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#eef2f7" />
                  <XAxis dataKey="month" /><YAxis /><Tooltip formatter={(v: number) => usd(v)} /><Legend />
                  <Line type="monotone" dataKey="revenue" stroke="#2563EB" strokeWidth={2} name="Revenue" />
                  <Line type="monotone" dataKey="cogs" stroke="#D64545" strokeWidth={2} name="COGS" />
                  <Line type="monotone" dataKey="gross" stroke="#1F9D63" strokeWidth={2} name="Gross profit" />
                </LineChart>
              </ResponsiveContainer>
            </div>
            <div className="team-console-card">
              <h3>Total users</h3>
              <ResponsiveContainer width="100%" height={220}>
                <BarChart data={projection}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#eef2f7" />
                  <XAxis dataKey="month" /><YAxis /><Tooltip />
                  <Bar dataKey="users" fill="#7B5CFF" name="Users" />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </>
        )
      )}
    </div>
  );
}
