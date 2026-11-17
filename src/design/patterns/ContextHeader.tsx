import type { ReactNode } from 'react';

/** Layer 4 Pattern: Context header with breadcrumb segments and trailing controls. */
export function ContextHeader({
  segments,
  actions,
  testId,
}: {
  segments: ReadonlyArray<string>;
  actions?: ReactNode;
  testId?: string;
}) {
  return (
    <header
      data-testid={testId}
      style={{
        display: 'flex',
        flexWrap: 'wrap',
        alignItems: 'center',
        justifyContent: 'space-between',
        gap: 10,
        padding: '8px 12px',
        borderBottom: '1px solid var(--mw-border-quiet)',
      }}
    >
      <div style={{ fontSize: 12, color: 'var(--mw-text-muted)' }}>
        {segments.filter(Boolean).join(' / ')}
      </div>
      {actions ? <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>{actions}</div> : null}
    </header>
  );
}
