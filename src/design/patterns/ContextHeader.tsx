import type { ReactNode } from 'react';

export type ContextSegment = string | { label: string; title?: string; onSelect?: () => void; testId?: string };

/**
 * Layer 4 Pattern: the room's context path (`Project / Trailer: Teaser / Doorway / Shot 3`) with trailing controls. A segment with
 * onSelect is a link back to that level; the last segment is the current place.
 */
export function ContextHeader({
  segments,
  actions,
  testId,
  label = 'Location',
}: {
  segments: ReadonlyArray<ContextSegment | null | undefined | false>;
  actions?: ReactNode;
  testId?: string;
  label?: string;
}) {
  const items = segments.filter(Boolean).map(s => (typeof s === 'string' ? { label: s } : s)) as Exclude<ContextSegment, string>[];
  return (
    <div className="mw-context" data-testid={testId}>
      <nav aria-label={label}>
        <ol className="mw-crumbs">
          {items.map((s, i) => {
            const last = i === items.length - 1;
            return (
              <li key={i}>
                {s.onSelect && !last
                  ? <button type="button" className="mw-crumb" title={s.title} data-testid={s.testId} onClick={s.onSelect}>{s.label}</button>
                  : <span className="mw-crumb is-here" title={s.title} data-testid={s.testId} aria-current={last ? 'location' : undefined}>{s.label}</span>}
              </li>
            );
          })}
        </ol>
      </nav>
      {actions ? <div className="mw-context-actions">{actions}</div> : null}
    </div>
  );
}
