import type { ReactNode } from 'react';

/** One disclosure pattern for story, world and production detail. */
export function CollapsibleDetails({
  label = 'Details',
  children,
  className = '',
}: {
  label?: string;
  children: ReactNode;
  className?: string;
}) {
  return (
    <details className={`journey-details ${className}`.trim()}>
      <summary>{label}</summary>
      <div className="journey-details-body">{children}</div>
    </details>
  );
}
