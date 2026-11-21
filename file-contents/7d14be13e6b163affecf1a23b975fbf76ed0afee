import { useState } from 'react';
import type { ProjectDestination } from './resolveProjectLocation.mjs';
import type { V2ProjectOverview } from './v2Api';

type Props = {
  projectName: string;
  involvementLabel: string;
  lensLabel: string;
  outputs: Array<{ id: string; name: string; output: string; stage: string; gapCount?: number }>;
  overviewData: V2ProjectOverview | null;
  busyAction: string | null;
  onSynthesizeStarterCards: () => void | Promise<void>;
  onOpenVault: () => void;
  onNavigateDestination: (dest: ProjectDestination) => void;
  onSelectOutput: (outputId: string) => void;
  onAsk?: (text: string) => void;
};

export function DestinationOverview({
  projectName,
  involvementLabel,
  lensLabel,
  outputs,
  overviewData,
  busyAction,
  onSynthesizeStarterCards,
  onOpenVault,
  onNavigateDestination,
  onSelectOutput,
  onAsk,
}: Props) {
  const [filterStatus, setFilterStatus] = useState<'all' | 'ready' | 'pending' | 'completed'>('all');
  const queue = overviewData?.queue;
  const spend = overviewData?.spend;
  const spentUsd = spend?.spent_usd ?? 0;
  const capUsd = spend?.usd_cap ?? 20;
  const pct = Math.min(100, Math.round((spentUsd / Math.max(0.01, capUsd)) * 100));

  const visibleSteps = (queue?.steps ?? []).filter((s) =>
    filterStatus === 'all' ? true : s.status === filterStatus,
  );

  return (
    <section
      data-testid="dest-view-overview"
      style={{ display: 'grid', gap: 12, padding: '0 12px 12px', minWidth: 0 }}
    >
      <div
        className="st-card-head"
        style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}
      >
        <div>
          <h2 style={{ margin: 0, color: '#f4f6fa' }}>{projectName || 'Untitled project'}</h2>
          <p style={{ margin: '4px 0 0', fontSize: 13, color: '#b9c6ff' }}>
            Involvement: {involvementLabel} · Lens: {lensLabel}
          </p>
        </div>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          <button
            type="button"
            className="splash-button"
            data-testid="overview-starter-cards-btn"
            disabled={busyAction === 'starter-cards'}
            onClick={() => void onSynthesizeStarterCards()}
          >
            {busyAction === 'starter-cards' ? 'Building cards…' : 'Engine-Made Starter Cards'}
          </button>
          <button
            type="button"
            className="cc-btn-quiet"
            data-testid="overview-open-vault-btn"
            onClick={onOpenVault}
          >
            BYO Connections &amp; Keys
          </button>
          {onAsk ? (
            <button type="button" className="cc-btn-quiet" onClick={() => onAsk('Where does my story stand?')}>
              Continue current work
            </button>
          ) : null}
        </div>
      </div>

      {/* Live $20.00 Spend Tracker Meter */}
      <div
        data-testid="overview-spend-tracker"
        style={{
          padding: 12,
          borderRadius: 10,
          background: '#0f1529',
          border: '1px solid rgba(155, 170, 255, 0.24)',
          display: 'grid',
          gap: 8,
        }}
      >
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
          <strong style={{ color: '#f4f6fa' }}>API Spend Tracker</strong>
          <span data-testid="spend-meter-value" style={{ color: '#8df0ff', fontWeight: 600 }}>
            ${spentUsd.toFixed(2)} / ${capUsd.toFixed(2)}
          </span>
        </div>
        <div
          role="progressbar"
          aria-label="API spend meter"
          aria-valuenow={spentUsd}
          aria-valuemin={0}
          aria-valuemax={capUsd}
          style={{
            height: 8,
            borderRadius: 999,
            background: '#05070b',
            overflow: 'hidden',
            border: '1px solid rgba(155, 170, 255, 0.2)',
          }}
        >
          <div
            style={{
              width: `${pct}%`,
              height: '100%',
              background: pct >= 90 ? '#ff9f9f' : '#8df0ff',
            }}
          />
        </div>
        <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', fontSize: 12, color: '#b9c6ff' }}>
          <span>Anthropic: ${(spend?.by_provider?.anthropic ?? 0).toFixed(2)}</span>
          <span>OpenAI: ${(spend?.by_provider?.openai ?? 0).toFixed(2)}</span>
          <span>Higgsfield: ${(spend?.by_provider?.higgsfield ?? 0).toFixed(2)}</span>
          <span>Cards: {overviewData?.cards?.items?.length ?? 0}</span>
        </div>
      </div>

      {/* Guided Harness Ready / Pending Queue & Prerequisite Notices */}
      {queue ? (
        <div
          data-testid="overview-guided-harness"
          style={{
            padding: 12,
            borderRadius: 10,
            background: '#0f1529',
            border: '1px solid rgba(155, 170, 255, 0.24)',
            display: 'grid',
            gap: 10,
          }}
        >
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
            <strong style={{ color: '#f4f6fa' }}>
              Guided Harness ({queue.ready.length} ready · {queue.pending.length} pending · {queue.completed.length} done)
            </strong>
            <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap' }}>
              {(['all', 'ready', 'pending', 'completed'] as const).map((k) => (
                <button
                  key={k}
                  type="button"
                  className={filterStatus === k ? 'splash-button' : 'cc-btn-quiet'}
                  data-testid={`harness-filter-${k}`}
                  onClick={() => setFilterStatus(k)}
                >
                  {k}
                </button>
              ))}
            </div>
          </div>

          <ul style={{ listStyle: 'none', padding: 0, margin: 0, display: 'grid', gap: 8 }}>
            {visibleSteps.map((step) => {
              const badgeColor =
                step.status === 'completed'
                  ? '#b5f1d1'
                  : step.status === 'ready'
                    ? '#8df0ff'
                    : '#ffd58a';
              return (
                <li
                  key={step.step_id}
                  data-testid={`harness-step-${step.step_id}`}
                  style={{
                    padding: 10,
                    borderRadius: 8,
                    background: '#0b1020',
                    border: '1px solid rgba(155, 170, 255, 0.18)',
                    display: 'grid',
                    gap: 6,
                  }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                      <span
                        data-testid={`harness-status-${step.step_id}`}
                        style={{
                          fontSize: 11,
                          fontWeight: 700,
                          textTransform: 'uppercase',
                          padding: '2px 8px',
                          borderRadius: 999,
                          border: `1px solid ${badgeColor}`,
                          color: badgeColor,
                        }}
                      >
                        {step.status}
                      </span>
                      <strong style={{ color: '#f4f6fa' }}>{step.label}</strong>
                    </div>
                    <button
                      type="button"
                      className="cc-btn-quiet"
                      onClick={() => onNavigateDestination(step.destination)}
                    >
                      Open {step.destination}
                    </button>
                  </div>
                  {step.prerequisite_notice ? (
                    <div
                      data-testid={`prerequisite-notice-${step.step_id}`}
                      style={{ fontSize: 12, color: '#ffd58a' }}
                    >
                      Prerequisite: {step.prerequisite_notice}
                    </div>
                  ) : null}
                </li>
              );
            })}
          </ul>
        </div>
      ) : null}

      {/* Output workspaces */}
      {outputs.length ? (
        <ul style={{ listStyle: 'none', padding: 0, margin: 0, display: 'grid', gap: 8 }}>
          {outputs.map((o) => (
            <li
              key={o.id}
              style={{
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center',
                padding: 10,
                borderRadius: 8,
                background: '#0f1529',
                border: '1px solid rgba(155, 170, 255, 0.2)',
                gap: 8,
                flexWrap: 'wrap',
              }}
            >
              <div>
                <strong style={{ color: '#f4f6fa' }}>{o.name}</strong> ·{' '}
                <span style={{ fontSize: 12, color: '#b9c6ff' }}>{o.output}</span>
                <div style={{ fontSize: 12, color: '#b9c6ff' }}>
                  Stage: {o.stage}
                  {o.gapCount ? ` (${o.gapCount} gaps)` : ''}
                </div>
              </div>
              <button
                type="button"
                className="cc-btn-quiet"
                onClick={() => onSelectOutput(o.id)}
              >
                Open output
              </button>
            </li>
          ))}
        </ul>
      ) : (
        <p style={{ color: '#b9c6ff', margin: 0 }}>No outputs</p>
      )}
    </section>
  );
}
