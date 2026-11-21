import type { ReactNode } from 'react';

/** Layer 3 Primitive: Card/section surface with optional header and compact spacing. */
export function Surface({
  title,
  actions,
  children,
  testId,
}: {
  title?: string;
  actions?: ReactNode;
  children: ReactNode;
  testId?: string;
}) {
  return (
    <section className="st-approve" data-testid={testId}>
      {title || actions ? (
        <div className="st-card-head">
          {title ? <strong>{title}</strong> : <span />}
          {actions}
        </div>
      ) : null}
      {children}
    </section>
  );
}

export function Separator() {
  return <hr style={{ border: 0, borderTop: '1px solid var(--mw-border-quiet)', margin: 0 }} />;
}
