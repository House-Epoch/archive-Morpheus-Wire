import { settledRunCost, type ProgressiveRunProjection } from '../lib/progressiveRun';

interface ProgressiveCostSummaryProps {
  projection: ProgressiveRunProjection;
  balanceExhausted?: boolean;
}

/** Cost presentation only; it never estimates or mutates wallet state. */
export function ProgressiveCostSummary({ projection, balanceExhausted = false }: ProgressiveCostSummaryProps) {
  const settled = settledRunCost(projection);
  const provisional = [...projection.provisionalCosts.values()].reduce(
    (total, item) => total + item.providerActualCostUsd,
    0,
  );
  const hasSettled = settled.creditFee > 0 || settled.providerActualCostUsd > 0;
  const hasProvisional = provisional > 0;

  if (!hasSettled && !hasProvisional && !balanceExhausted) return null;
  return (
    <section aria-label="Run cost" data-testid="progressive-cost-summary">
      {hasProvisional && (
        <p data-testid="provisional-provider-cost">
          Provider spend in progress: ${provisional.toFixed(4)} (not charged yet)
        </p>
      )}
      {hasSettled && (
        <p data-testid="settled-credit-fee">
          Settled: {settled.creditFee} credits · provider cost ${settled.providerActualCostUsd.toFixed(4)}
        </p>
      )}
      {balanceExhausted && (
        <p role="status" data-testid="balance-exhausted-stop">
          Credit balance reached its limit. Completed work is saved; no new operation will start.
        </p>
      )}
    </section>
  );
}
