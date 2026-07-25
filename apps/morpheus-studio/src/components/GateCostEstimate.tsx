import { useEffect, useState } from 'react';
import { MediaSpendAPI, PAID_STAGES_BY_GATE } from '../services/api';
import {
  getCostEstimateQuiet,
  getEconomyBalance,
  type CostEstimate,
} from '../lib/economyApi';

/**
 * Pre-approval cost estimate pill shown next to the ProgressButton whenever a
 * gate is open. Paid media gates sum the worst-case media spend plans; gates
 * that only run text phases fall back to the per-phase estimate table the
 * preflight gate itself uses (/api/economy/estimate?phases=...). Either way
 * the USD figure is translated to credits at the viewer's tier — the estimate
 * the user sees BEFORE the click that spends.
 *
 * When the wallet balance is below the estimate, the pill flips to the
 * insufficient state so the user learns they are short BEFORE the server 402.
 *
 * Renders nothing when there is nothing billable or the economy backend is
 * unavailable (the quiet helpers return null).
 */

type GateName = 'skeleton' | 'entity_review' | 'references' | 'script' | 'timeline' | 'video';

// Pipeline phases each gate approval kicks off, used when the gate has no
// payable media plan (LLM-only steps). Mirrors the phase vocabulary in
// core/economy.py PHASE_BASE_COST_ESTIMATES_USD.
const GATE_FALLBACK_PHASES: Readonly<Partial<Record<GateName, readonly number[]>>> = {
  skeleton: [2, 3],
  entity_review: [4],
  references: [3],
  script: [5],
  timeline: [6],
};

interface GateCostEstimateProps {
  projectId: string;
  gate: GateName | null;
  visible: boolean;
}

interface EstimateState {
  /** Gate the fetched figures belong to — stale entries are ignored at
   *  render instead of being cleared synchronously inside the effect
   *  (react-hooks/set-state-in-effect). */
  forGate: GateName;
  usd: number;
  estimate: CostEstimate | null;
  balanceCredits: number | null;
}

export function GateCostEstimate({ projectId, gate, visible }: GateCostEstimateProps) {
  const [state, setState] = useState<EstimateState | null>(null);

  const active = visible && Boolean(projectId) && Boolean(gate);

  useEffect(() => {
    if (!active || !gate) {
      return;
    }
    let cancelled = false;
    const controller = new AbortController();
    void (async () => {
      try {
        const paidStages = PAID_STAGES_BY_GATE[gate as keyof typeof PAID_STAGES_BY_GATE] ?? [];
        const plans = await Promise.all(
          paidStages.map((stage) =>
            MediaSpendAPI.getPlan(projectId, stage).catch(() => ({ plan: null })),
          ),
        );
        const mediaUsd = plans.reduce(
          (sum, { plan }) => sum + (plan ? Number(plan.estimatedMaxUsd) || 0 : 0),
          0,
        );
        // Media plans already include the phase's generation spend; only fall
        // back to the phase table when the gate has no payable media.
        const fallbackPhases = mediaUsd > 0 ? undefined : GATE_FALLBACK_PHASES[gate];
        if (mediaUsd <= 0 && !fallbackPhases?.length) {
          if (!cancelled) setState(null);
          return;
        }
        const [estimate, balance] = await Promise.all([
          getCostEstimateQuiet(
            mediaUsd > 0 ? { baseCostUsd: mediaUsd } : { phases: fallbackPhases },
            controller.signal,
          ),
          getEconomyBalance(controller.signal),
        ]);
        if (cancelled) return;
        if (!estimate && mediaUsd <= 0) {
          // No economy backend and nothing payable to show in USD either.
          setState(null);
          return;
        }
        setState({
          forGate: gate,
          usd: estimate ? estimate.base_cost_usd : mediaUsd,
          estimate,
          balanceCredits: balance ? balance.credits : null,
        });
      } catch {
        if (!cancelled) setState(null);
      }
    })();
    return () => {
      cancelled = true;
      controller.abort();
    };
  }, [active, projectId, gate]);

  if (!active || !state || state.forGate !== gate) return null;

  const credits = state.estimate ? Math.ceil(state.estimate.estimated_credits) : null;
  const usdLabel = `$${state.usd.toFixed(2)}`;
  const insufficient =
    credits != null && state.balanceCredits != null && state.balanceCredits < credits;
  const shortBy = insufficient ? Math.ceil(credits - (state.balanceCredits ?? 0)) : 0;
  const label = insufficient
    ? `Needs ${credits.toLocaleString('en-US')} CR — ${shortBy.toLocaleString('en-US')} short`
    : credits != null
      ? `≈ ${credits.toLocaleString('en-US')} CR`
      : `≈ ${usdLabel}`;
  const title = insufficient
    ? `This step is estimated at ${credits!.toLocaleString('en-US')} credits but your balance is ${Math.floor(state.balanceCredits ?? 0).toLocaleString('en-US')}. Approving will be blocked — add credits first.`
    : credits != null
      ? `Approving this step generates media estimated at up to ${credits.toLocaleString('en-US')} credits (~${usdLabel} provider max) at your tier. Unused hold is refunded after the run.`
      : `Approving this step generates media estimated at up to ${usdLabel} (provider max).`;

  return (
    <span
      className={`nav-gate-cost-estimate${insufficient ? ' is-insufficient' : ''}`}
      data-testid="gate-cost-estimate"
      title={title}
      aria-label={title}
    >
      {label}
    </span>
  );
}

export default GateCostEstimate;
