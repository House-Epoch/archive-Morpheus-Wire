import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { CSSProperties } from 'react';

type Stage = {
  stage: string;
  operation: string;
  status: string;
  completionTrue: boolean;
  approved: boolean;
};

type ProgressionSnapshot = {
  workspaceStatus: string;
  machineState: string;
  progress: number;
  nextOperation?: string | null;
  stages: Stage[];
};

type SmokePayload = {
  schema: string;
  mediaExecution: string;
  providerCalls: number;
  billingWrites: number;
  costMode: string;
  authoringRevision: string;
  sourceTraceHash: string;
  packageCount: number;
  startingCredits: number;
  endingCredits: number;
  simulatedCreditsSpent: number;
  walkthroughHash: string;
  snapshots: Array<{ moment: string; snapshot: ProgressionSnapshot }>;
  operations: Array<{
    operation: string;
    gate: string;
    status: string;
    unitCount: number;
  }>;
  costLedger: Array<{
    operation: string;
    unitId: string;
    credits: number;
    balanceAfter: number;
  }>;
};

const gateLabel = (value: string) => value.replaceAll('_', ' ').replace(/\b\w/g, (c) => c.toUpperCase());

export function PackageSmokeStudio() {
  const [payload, setPayload] = useState<SmokePayload | null>(null);
  const [step, setStep] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const hydrationStarted = useRef(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const response = await fetch('/api/dev/storyatom-package-smoke');
      if (!response.ok) {
        let detail = `${response.status} ${response.statusText}`;
        try {
          const body = await response.json() as { detail?: unknown };
          if (typeof body.detail === 'string') detail = body.detail;
        } catch {
          // Preserve the HTTP status when the response is not JSON.
        }
        throw new Error(detail);
      }
      const next = await response.json() as SmokePayload;
      setPayload(next);
      setStep(0);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Unknown smoke-load failure');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (hydrationStarted.current) return;
    hydrationStarted.current = true;
    void load();
  }, [load]);

  const current = payload?.snapshots[Math.min(step, (payload?.snapshots.length ?? 1) - 1)];
  const cumulativeCost = useMemo(() => {
    if (!payload || !current) return 0;
    const completed = new Set(
      payload.snapshots
        .slice(0, step + 1)
        .filter((row) => row.moment.endsWith('_complete'))
        .map((row) => row.moment.replace(/_complete$/, '')),
    );
    return payload.costLedger
      .filter((row) => completed.has(row.operation))
      .reduce((sum, row) => sum + row.credits, 0);
  }, [current, payload, step]);

  if (loading) {
    return <main style={styles.center} data-testid="package-smoke-loading">Loading frozen package smoke…</main>;
  }

  if (error || !payload || !current) {
    return (
      <main style={styles.center} data-testid="package-smoke-error">
        <section style={styles.errorCard}>
          <h1 style={styles.title}>Package smoke could not start</h1>
          <p style={styles.errorText}>{error ?? 'The smoke response was incomplete.'}</p>
          <p style={styles.muted}>Start the stack with bin/local-dev.bat so the dev-only fixture route is enabled.</p>
          <button style={styles.button} onClick={() => void load()}>Retry</button>
        </section>
      </main>
    );
  }

  const atEnd = step >= payload.snapshots.length - 1;
  const snapshot = current.snapshot;

  return (
    <main style={styles.page} data-testid="package-smoke-studio">
      <header style={styles.header}>
        <div>
          <p style={styles.eyebrow}>Morpheus Studio · deterministic transport smoke</p>
          <h1 style={styles.title}>Frozen Story Atom package walkthrough</h1>
          <p style={styles.muted}>One preset graph, no Story Atom rerun, no media provider, no billing write.</p>
        </div>
        <a href="/?surface=studio" style={styles.link}>Return to Studio</a>
      </header>

      <section style={styles.metrics}>
        <Metric label="Packages" value={String(payload.packageCount)} />
        <Metric label="Provider calls" value={String(payload.providerCalls)} good />
        <Metric label="Billing writes" value={String(payload.billingWrites)} good />
        <Metric label="Simulated spend" value={`${cumulativeCost.toFixed(2)} cr`} />
        <Metric label="Current state" value={gateLabel(snapshot.workspaceStatus)} />
      </section>

      <section style={styles.card}>
        <div style={styles.rowBetween}>
          <div>
            <p style={styles.eyebrow}>Transition {step + 1} / {payload.snapshots.length}</p>
            <h2 style={styles.subtitle} data-testid="package-smoke-moment">{gateLabel(current.moment)}</h2>
            <p style={styles.muted}>{snapshot.machineState} · next: {snapshot.nextOperation ?? 'none'}</p>
          </div>
          <button
            style={{ ...styles.button, ...(atEnd ? styles.buttonDone : {}) }}
            disabled={atEnd}
            data-testid="package-smoke-next"
            onClick={() => setStep((value) => Math.min(value + 1, payload.snapshots.length - 1))}
          >
            {atEnd ? 'Walkthrough complete' : 'Advance exact gate state'}
          </button>
        </div>
        <div style={styles.track}><div style={{ ...styles.fill, width: `${snapshot.progress}%` }} /></div>
      </section>

      <section style={styles.grid}>
        <article style={styles.card}>
          <h2 style={styles.subtitle}>Canonical progression</h2>
          <div style={styles.stageList}>
            {snapshot.stages.map((stage) => (
              <div key={stage.stage} style={styles.stageRow} data-testid={`package-smoke-stage-${stage.stage}`}>
                <span>{gateLabel(stage.stage)}</span>
                <span style={{ ...styles.pill, ...(stage.completionTrue ? styles.pillGood : {}) }}>
                  {stage.status}
                </span>
              </div>
            ))}
          </div>
        </article>

        <article style={styles.card}>
          <h2 style={styles.subtitle}>Exact operation batches</h2>
          <div style={styles.stageList}>
            {payload.operations.map((operation) => (
              <div key={operation.operation} style={styles.stageRow}>
                <span>{gateLabel(operation.gate)} → {operation.operation}</span>
                <span style={styles.muted}>{operation.unitCount} text unit(s)</span>
              </div>
            ))}
          </div>
        </article>
      </section>

      <footer style={styles.footer}>
        <span>revision {payload.authoringRevision}</span>
        <span>trace {payload.sourceTraceHash}</span>
        <span>walkthrough {payload.walkthroughHash}</span>
      </footer>
    </main>
  );
}

function Metric({ label, value, good = false }: { label: string; value: string; good?: boolean }) {
  return (
    <div style={styles.metric}>
      <span style={styles.eyebrow}>{label}</span>
      <strong style={{ ...styles.metricValue, ...(good ? styles.goodText : {}) }}>{value}</strong>
    </div>
  );
}

const styles: Record<string, CSSProperties> = {
  page: { minHeight: '100vh', padding: '40px', color: '#edf4ff', background: 'radial-gradient(circle at top left, #173149 0, #09131f 48%, #060b12 100%)', fontFamily: 'Inter, ui-sans-serif, system-ui' },
  center: { minHeight: '100vh', display: 'grid', placeItems: 'center', padding: 32, color: '#edf4ff', background: '#07111b', fontFamily: 'Inter, ui-sans-serif, system-ui' },
  header: { maxWidth: 1280, margin: '0 auto 24px', display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', gap: 24 },
  title: { margin: '4px 0 8px', fontSize: 32, letterSpacing: '-0.03em' },
  subtitle: { margin: '2px 0 10px', fontSize: 19 },
  eyebrow: { margin: 0, color: '#87a6c4', fontSize: 11, fontWeight: 700, letterSpacing: '0.11em', textTransform: 'uppercase' },
  muted: { margin: '5px 0', color: '#9eb0c2', fontSize: 13, overflowWrap: 'anywhere' },
  link: { color: '#b9dfff', textDecoration: 'none', border: '1px solid #35536d', borderRadius: 8, padding: '9px 12px' },
  metrics: { maxWidth: 1280, margin: '0 auto 18px', display: 'grid', gridTemplateColumns: 'repeat(5, minmax(0, 1fr))', gap: 12 },
  metric: { padding: 14, borderRadius: 10, border: '1px solid #294158', background: 'rgba(10, 26, 40, .86)' },
  metricValue: { display: 'block', marginTop: 7, fontSize: 19, overflowWrap: 'anywhere' },
  goodText: { color: '#73e6ad' },
  card: { maxWidth: 1280, margin: '0 auto 18px', padding: 20, borderRadius: 12, border: '1px solid #294158', background: 'rgba(8, 22, 35, .92)', boxShadow: '0 16px 50px rgba(0,0,0,.25)' },
  errorCard: { maxWidth: 620, padding: 24, borderRadius: 12, border: '1px solid #733c48', background: '#27131a' },
  errorText: { color: '#ffadbd', fontFamily: 'ui-monospace, monospace' },
  rowBetween: { display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 24 },
  button: { border: 0, borderRadius: 8, padding: '11px 15px', background: '#69b8f5', color: '#07111b', fontWeight: 800, cursor: 'pointer' },
  buttonDone: { background: '#284154', color: '#9eb0c2', cursor: 'default' },
  track: { height: 7, marginTop: 18, borderRadius: 8, overflow: 'hidden', background: '#15283a' },
  fill: { height: '100%', borderRadius: 8, background: 'linear-gradient(90deg, #4aa7ef, #6ee7b7)', transition: 'width .22s ease' },
  grid: { maxWidth: 1280, margin: '0 auto', display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 18 },
  stageList: { display: 'grid', gap: 8 },
  stageRow: { display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, padding: '9px 0', borderBottom: '1px solid #1d3448', fontSize: 13 },
  pill: { padding: '4px 8px', borderRadius: 999, color: '#acc2d6', background: '#1a3042', fontFamily: 'ui-monospace, monospace', fontSize: 11 },
  pillGood: { color: '#78e8b2', background: '#153b31' },
  footer: { maxWidth: 1280, margin: '16px auto 0', display: 'grid', gap: 4, color: '#70879b', fontFamily: 'ui-monospace, monospace', fontSize: 10, overflowWrap: 'anywhere' },
};
