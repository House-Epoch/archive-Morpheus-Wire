import type { ReactNode } from 'react';
import { Surface } from '../primitives/Surface';

export type InspectorRow = {
  label: string;
  value: string;
};

/**
 * Layer 4 Pattern: Structured entity / prop-state inspector (`Board`, `State`, `Game position`, `Reference`, `Changes`).
 * Displays concise key-value rows without explanatory paragraphs.
 */
export function InspectorSection({
  title,
  rows,
  actions,
  testId,
}: {
  title: string;
  rows: ReadonlyArray<InspectorRow>;
  actions?: ReactNode;
  testId?: string;
}) {
  return (
    <Surface title={title} actions={actions} testId={testId}>
      <dl style={{ margin: 0, display: 'grid', gap: 6 }}>
        {rows.map((r) => (
          <div key={r.label} style={{ display: 'flex', justifyContent: 'space-between', gap: 12, fontSize: 12.5 }}>
            <dt style={{ color: 'var(--mw-text-muted)' }}>{r.label}</dt>
            <dd style={{ margin: 0, color: 'var(--mw-text-primary)', textAlign: 'right' }}>{r.value}</dd>
          </div>
        ))}
      </dl>
    </Surface>
  );
}
