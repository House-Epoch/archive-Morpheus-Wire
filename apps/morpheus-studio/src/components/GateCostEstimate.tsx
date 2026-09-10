import { useEffect, useState } from 'react';
import { isAuthoringPackageBlock, MediaSpendAPI, PAID_STAGES_BY_GATE } from '../services/api';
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
  // Which projectId:gate this estimate belongs to. Stale entries stay in
  // state but never render (see the key check below), which lets the fetch
  // effect avoid the synchronous reset-setState that
  // react-hooks/set-state-in-effect forbids.
  key: string;
  usd: number;
  estimate: CostEstimate | null;
  balanceCredits: number | null;
  authoringPending: boolean;
}

export function GateCostEstimate({ projectId, gate, visible }: GateCostEstimateProps) {
  const [state, setState] = useState<EstimateState | null>(null);

  const active = visible && Boolean(projectId) && Boolean(gate);
  const stateKey = `${projectId}:${gate}`;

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
            MediaSpendAPI.getPlan(projectId, stage).catch((err) => {
              if (isAuthoringPackageBlock(err)) {
                throw err;
              }
              return { plan: null };
            }),
          ),
        );
        const authoringPending = plans.some(({ plan }) => {
          const items = plan?.expectedItems ?? [];
          return items.length > 0 && items.every((item) => item.startsWith('clip_ceiling:'));
        });
        const mediaUsd = plans.reduce(
          (sum, { plan }) =>
            sum +
            (plan && !plan.expectedItems.every((item) => item.startsWith('clip_ceiling:'))
              ? Number(plan.estimatedMaxUsd) || 0
              : 0),
          0,
        );
        // Media plans already include the phase's generation spend; only fall
        // back to the phase table when the gate has no payable media.
        const fallbackPhases =
          mediaUsd > 0 || authoringPending ? undefined : GATE_FALLBACK_PHASES[gate];
        if (authoringPending && mediaUsd <= 0) {
          if (!cancelled) {
            setState({
              key: `${projectId}:${gate}`,
              usd: 0,
              estimate: null,
              balanceCredits: null,
              authoringPending: true,
            });
          }
          return;
        }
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
          key: `${projectId}:${gate}`,
          usd: estimate ? estimate.base_cost_usd : mediaUsd,
          estimate,
          balanceCredits: balance ? balance.credits : null,
          authoringPending,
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

  const current = state && state.key === stateKey ? state : null;
  if (!active || !current) return null;

  if (current.authoringPending) {
    return (
      <span
        className="nav-gate-cost-estimate"
        data-testid="gate-cost-estimate"
        title="Story Atom will author the exact clip plan first. No video provider work starts until that plan is priced and held."
        aria-label="Clip plan priced before video generation"
      >
        Plan clips first
      </span>
    );
  }

  const credits = current.estimate ? Math.ceil(current.estimate.estimated_credits) : null;
  const usdLabel = `$${current.usd.toFixed(2)}`;
  const insufficient =
    credits != null && current.balanceCredits != null && current.balanceCredits < credits;
  const shortBy = insufficient ? Math.ceil(credits - (current.balanceCredits ?? 0)) : 0;
  const label = insufficient
    ? `Needs ${credits.toLocaleString('en-US')} CR — ${shortBy.toLocaleString('en-US')} short`
    : credits != null
      ? `≈ ${credits.toLocaleString('en-US')} CR`
      : `≈ ${usdLabel}`;
  const title = insufficient
    ? `This step is estimated at ${credits!.toLocaleString('en-US')} credits but your balance is ${Math.floor(current.balanceCredits ?? 0).toLocaleString('en-US')}. Approving will be blocked — add credits first.`
    : credits != null
      ? `Approving this step generates media estimated at up to ${credits.toLocaleString('en-US')} credits (~${usdLabel} provider max) at your tier. Credits are charged only after each API result is saved successfully.`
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
