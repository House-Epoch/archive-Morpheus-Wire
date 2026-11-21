import { useState } from 'react';

export type ConflictSuggestedPatch = {
  operation: 'patch' | 'replace' | 'remove' | 'add';
  cardId: string;
  facet: string;
  suggestedValueHint?: unknown;
};

export type ConflictWhereToFix = {
  primaryCardId: string;
  primaryCardType: string;
  primaryFacet: string;
  conflictingCardId?: string;
  conflictingCardType?: string;
  conflictingFacet?: string;
};

export type ConflictAlertItem = {
  contract: 'contract.conflict_alert/1' | 'story.advisory_notice/1';
  alertId?: string;
  noticeId?: string;
  projectId: string;
  origin: 'checker' | 'engine' | 'model';
  blocking: false;
  code: string;
  message: string;
  whereToFix: ConflictWhereToFix;
  howToFix: string;
  suggestedPatches: ConflictSuggestedPatch[];
};

type Props = {
  alert: ConflictAlertItem;
  onNavigateToFix?: (where: ConflictWhereToFix) => void;
  onApplyPatch?: (patch: ConflictSuggestedPatch, alert: ConflictAlertItem) => void | Promise<void>;
  onDismiss?: (id: string) => void;
};

/**
 * Gentle non-blocking conflict alert card (`contract.conflict_alert/1`).
 * Prominently highlights **Where to fix** and **How to fix** with partial repair actions.
 */
export function ConflictAlertCard({ alert, onNavigateToFix, onApplyPatch, onDismiss }: Props) {
  const [detailsOpen, setDetailsOpen] = useState(false);
  const [applying, setApplying] = useState(false);
  const id = alert.alertId ?? alert.noticeId ?? alert.code;
  const primaryPatch = alert.suggestedPatches[0] ?? null;

  const apply = async (patch: ConflictSuggestedPatch) => {
    if (!onApplyPatch || applying) return;
    setApplying(true);
    try {
      await onApplyPatch(patch, alert);
    } finally {
      setApplying(false);
    }
  };

  return (
    <article
      className="st-approve"
      role="status"
      aria-label={`Advisory notice: ${alert.code}`}
      data-testid={`conflict-alert-${id}`}
      style={{ display: 'grid', gap: 8, padding: 12, borderRadius: 10 }}
    >
      <div className="st-card-head" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
        <strong>Needs attention</strong>
        <span style={{ fontSize: 12, opacity: 0.8 }}>Non-blocking · {alert.origin}</span>
      </div>

      <p style={{ margin: 0 }}>{alert.message}</p>

      <div data-testid="conflict-where-to-fix" style={{ fontSize: 13 }}>
        <strong>Where to fix:</strong>{' '}
        <span>
          {alert.whereToFix.primaryCardType} ({alert.whereToFix.primaryCardId}) · facet{' '}
          <code>{alert.whereToFix.primaryFacet}</code>
        </span>
        {alert.whereToFix.conflictingCardId ? (
          <span>
            {' '}
            vs. {alert.whereToFix.conflictingCardType ?? 'card'} ({alert.whereToFix.conflictingCardId}
            {alert.whereToFix.conflictingFacet ? ` · ${alert.whereToFix.conflictingFacet}` : ''})
          </span>
        ) : null}
      </div>

      <div data-testid="conflict-how-to-fix" style={{ fontSize: 13 }}>
        <strong>How to fix:</strong> <span>{alert.howToFix}</span>
      </div>

      <div className="cc-actions" style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
        {onNavigateToFix ? (
          <button
            type="button"
            className="cc-btn-quiet"
            data-testid="conflict-open-where"
            onClick={() => onNavigateToFix(alert.whereToFix)}
          >
            Go to {alert.whereToFix.primaryCardType}
          </button>
        ) : null}
        {primaryPatch && onApplyPatch ? (
          <button
            type="button"
            className="splash-button"
            disabled={applying}
            data-testid="conflict-apply-how"
            onClick={() => void apply(primaryPatch)}
          >
            {applying ? 'Applying…' : `Apply ${primaryPatch.operation} on ${primaryPatch.facet}`}
          </button>
        ) : null}
        <button
          type="button"
          className="cc-btn-quiet"
          aria-expanded={detailsOpen}
          data-testid="conflict-details-toggle"
          onClick={() => setDetailsOpen((o) => !o)}
        >
          {detailsOpen ? 'Hide details' : 'Details'}
        </button>
        {onDismiss ? (
          <button
            type="button"
            className="cc-btn-quiet"
            data-testid="conflict-dismiss"
            onClick={() => onDismiss(id)}
          >
            Dismiss
          </button>
        ) : null}
      </div>

      {detailsOpen ? (
        <div data-testid="conflict-details" style={{ fontSize: 12, opacity: 0.85 }}>
          <div>Code: {alert.code}</div>
          <div>Suggested patches: {alert.suggestedPatches.length}</div>
        </div>
      ) : null}
    </article>
  );
}
