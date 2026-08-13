import { useEffect, useState } from 'react';
import { Check, ChevronDown, XCircle } from 'lucide-react';
import type { AgentApprovalPlan } from '../types';

type Props = {
  plan: AgentApprovalPlan;
  open: boolean;
  disabled?: boolean;
  onClose: () => void;
  onAccept: () => void;
  onDecline: (reason: string) => void;
};

function itemGroups(plan: AgentApprovalPlan): Array<{ kind: string; ids: string[] }> {
  const items = plan.form?.items || [];
  if (items.length) {
    const byKind = new Map<string, string[]>();
    for (const item of items) {
      const kind = item.kind || 'item';
      const list = byKind.get(kind) || [];
      if (!list.includes(item.id)) list.push(item.id);
      byKind.set(kind, list);
    }
    return Array.from(byKind.entries()).map(([kind, ids]) => ({ kind, ids }));
  }
  const affected = plan.cost?.affected;
  if (!affected) return [];
  const groups: Array<{ kind: string; ids: string[] }> = [];
  const push = (ids: string[] | undefined, kind: string) => {
    if (ids?.length) groups.push({ kind, ids });
  };
  push(affected.entities, 'reference');
  push(affected.frames, 'frame');
  push(affected.clips, 'clip');
  push(affected.pages, 'page');
  return groups;
}

export function MorpheusAgreementForm({
  plan,
  open,
  disabled,
  onClose,
  onAccept,
  onDecline,
}: Props) {
  const [itemsOpen, setItemsOpen] = useState(false);
  const [chargesOpen, setChargesOpen] = useState(true);
  const [askingWhy, setAskingWhy] = useState(false);
  const [reason, setReason] = useState('');

  useEffect(() => {
    if (!open) {
      setAskingWhy(false);
      setReason('');
      setItemsOpen(false);
      setChargesOpen(true);
    }
  }, [open]);

  if (!open) return null;

  const form = plan.form;
  const charges = form?.charges;
  const jobCredits = charges?.jobs?.credits_billed ?? plan.cost?.credits_billed ?? 0;
  const rewriteCredits = charges?.rewrites?.credits_billed ?? 0;
  const total = charges?.total_credits_billed ?? jobCredits + rewriteCredits;
  const groups = itemGroups(plan);
  const itemCount = groups.reduce((sum, group) => sum + group.ids.length, 0);

  return (
    <div className="morpheus-agreement-backdrop" role="presentation" onClick={onClose}>
      <div
        className="morpheus-agreement-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="morpheus-agreement-title"
        data-testid="morpheus-agreement-form"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="morpheus-approval-kicker">Agreement required</div>
        <h2 id="morpheus-agreement-title" className="morpheus-approval-title">
          {form?.title || 'Agree to this work?'}
        </h2>
        <p className="morpheus-approval-summary">
          {form?.agreement ||
            'Jobs are charged as jobs. Rewrites are charged as LLM usage. Nothing runs until you say Yes.'}
        </p>
        <div className="morpheus-approval-task">{form?.task || plan.task}</div>

        <div className="morpheus-agreement-charges">
          <div className="morpheus-agreement-charge">
            <span className="morpheus-agreement-charge-label">Jobs</span>
            <span className="morpheus-agreement-charge-value">{jobCredits} {jobCredits === 1 ? 'credit' : 'credits'}</span>
          </div>
          <div className="morpheus-agreement-charge">
            <span className="morpheus-agreement-charge-label">Rewrites (LLM)</span>
            <span className="morpheus-agreement-charge-value">{rewriteCredits} {rewriteCredits === 1 ? 'credit' : 'credits'}</span>
          </div>
          <div className="morpheus-agreement-charge is-total">
            <span className="morpheus-agreement-charge-label">Total to approve</span>
            <span className="morpheus-agreement-charge-value">{total} {total === 1 ? 'credit' : 'credits'}</span>
          </div>
        </div>

        <button
          type="button"
          className="morpheus-agreement-expand"
          aria-expanded={chargesOpen}
          onClick={() => setChargesOpen((value) => !value)}
        >
          How you will be charged
          <ChevronDown size={14} className={chargesOpen ? 'is-open' : ''} />
        </button>
        {chargesOpen && (
          <ul className="morpheus-agreement-detail">
            <li>
              Jobs — media renders (plates, frames, clips, pages). Each stage is one pipeline job.
              {charges?.jobs?.lines?.length
                ? ` ${charges.jobs.lines.map((line) => `${line.label || line.stage} ×${line.count || 0}`).join(', ')}.`
                : ''}
            </li>
            <li>{charges?.rewrites?.note || 'Rewrites — agent/text LLM usage, not a media job.'}</li>
          </ul>
        )}

        <button
          type="button"
          className="morpheus-agreement-expand"
          aria-expanded={itemsOpen}
          onClick={() => setItemsOpen((value) => !value)}
        >
          Items that will change{itemCount ? ` (${itemCount})` : ''}
          <ChevronDown size={14} className={itemsOpen ? 'is-open' : ''} />
        </button>
        {itemsOpen && (
          <div className="morpheus-agreement-items" data-testid="morpheus-agreement-items">
            {groups.length === 0 ? (
              <p className="morpheus-approval-cost-note">
                Scope will be resolved on Yes — still charged only for what actually runs.
              </p>
            ) : (
              groups.map((group) => (
                <div key={group.kind} className="morpheus-agreement-item-group">
                  <div className="morpheus-agreement-item-kind">
                    {group.ids.length} {group.kind}
                    {group.ids.length === 1 ? '' : 's'}
                  </div>
                  <ul>
                    {group.ids.map((id) => (
                      <li key={`${group.kind}-${id}`}>{id}</li>
                    ))}
                  </ul>
                </div>
              ))
            )}
          </div>
        )}

        {askingWhy ? (
          <div className="morpheus-agreement-why">
            <label htmlFor="morpheus-agreement-reason">
              What didn’t fit, or what would you like instead?
            </label>
            <textarea
              id="morpheus-agreement-reason"
              data-testid="morpheus-agreement-reason"
              value={reason}
              onChange={(event) => setReason(event.target.value)}
              rows={3}
              placeholder="e.g. only change her hair, don’t redraw every frame"
            />
            <div className="morpheus-approval-actions">
              <button
                type="button"
                className="morpheus-approval-action accept"
                disabled={disabled}
                onClick={() => onDecline(reason.trim())}
              >
                Send
              </button>
              <button
                type="button"
                className="morpheus-approval-action"
                disabled={disabled}
                onClick={() => setAskingWhy(false)}
              >
                Back
              </button>
            </div>
          </div>
        ) : (
          <div className="morpheus-approval-actions">
            <button
              type="button"
              className="morpheus-approval-action accept"
              data-testid="morpheus-agreement-yes"
              disabled={disabled}
              onClick={onAccept}
            >
              <Check size={14} />
              {plan.acceptLabel || 'Yes, do this'}
            </button>
            <button
              type="button"
              className="morpheus-approval-action decline"
              data-testid="morpheus-agreement-no"
              disabled={disabled}
              onClick={() => setAskingWhy(true)}
            >
              <XCircle size={14} />
              {plan.declineLabel || 'No'}
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
