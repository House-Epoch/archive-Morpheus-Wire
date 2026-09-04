import { useEffect, useState } from 'react';
import { Check, ChevronDown, X, XCircle } from 'lucide-react';
import { useMorpheusStore } from '../store';
import type { AgentApprovalPlan } from '../types';

type Props = {
  plan: AgentApprovalPlan;
  open: boolean;
  disabled?: boolean;
  onClose: () => void;
  onAccept: () => void;
  onDecline: (reason: string) => void;
};

type Group = { kind: string; ids: string[] };

type Thumb = { id: string; label: string; url: string | null };

/** Plain words for the kinds the runtime quotes. */
const KIND_WORDS: Record<string, [string, string]> = {
  frame: ['image', 'images'],
  panel: ['panel', 'panels'],
  page: ['page', 'pages'],
  clip: ['video clip', 'video clips'],
  reference: ['character or set look', 'character and set looks'],
  entity: ['character or set look', 'character and set looks'],
  picture: ['image', 'images'],
};

function kindWord(kind: string, count: number): string {
  const words = KIND_WORDS[kind] || [kind, `${kind}s`];
  return count === 1 ? words[0] : words[1];
}

function itemGroups(plan: AgentApprovalPlan): Group[] {
  const items = plan.form?.items || [];
  if (items.length) {
    const byKind = new Map<string, string[]>();
    const seen = new Set<string>();
    for (const item of items) {
      // One picture is one row, whatever kind a tool filed it under.
      if (seen.has(item.id)) continue;
      seen.add(item.id);
      const kind = item.kind === 'picture' ? (item.id.startsWith('panel_') ? 'panel' : 'frame') : item.kind || 'item';
      const list = byKind.get(kind) || [];
      list.push(item.id);
      byKind.set(kind, list);
    }
    return Array.from(byKind.entries()).map(([kind, ids]) => ({ kind, ids }));
  }
  const affected = plan.cost?.affected;
  if (!affected) return [];
  const groups: Group[] = [];
  const push = (ids: string[] | undefined, kind: string) => {
    if (ids?.length) groups.push({ kind, ids });
  };
  push(affected.entities, 'reference');
  push(affected.frames, 'frame');
  push(affected.clips, 'clip');
  push(affected.pages, 'page');
  return groups;
}

/** A short human label for a frame id like frame_scene_0003_0001. */
function frameLabel(id: string, index: number): string {
  const match = id.match(/scene_(\d+)_(\d+)/);
  if (match) return `Scene ${Number(match[1])}, shot ${Number(match[2])}`;
  const plain = id.match(/(?:frame|panel)_(\d+)/);
  if (plain) return `Shot ${Number(plain[1])}`;
  return `Item ${index + 1}`;
}

/**
 * Resolve every quoted item to the picture the user already sees in the
 * Studio, so the form shows what will change instead of raw ids.
 */
function useThumbs(groups: Group[]): Map<string, Thumb[]> {
  const storyboardFrames = useMorpheusStore((state) => state.storyboardFrames);
  const timelineFrames = useMorpheusStore((state) => state.timelineFrames);
  const comicPages = useMorpheusStore((state) => state.comicPages);
  const entities = useMorpheusStore((state) => state.entities);

  const byId = new Map<string, { url: string | null; name?: string }>();
  for (const frame of storyboardFrames) {
    byId.set(frame.id, { url: frame.thumbnailUrl || frame.imageUrl || null });
  }
  for (const frame of timelineFrames) {
    if (!byId.has(frame.id)) byId.set(frame.id, { url: frame.thumbnailUrl || frame.imageUrl || null });
  }
  for (const page of comicPages) {
    byId.set(page.id, { url: page.thumbnailUrl || page.imageUrl || null, name: `Page ${page.number}` });
  }
  for (const entity of entities) {
    byId.set(entity.id, { url: entity.thumbnailUrl || entity.imageUrl || null, name: entity.name });
  }

  const result = new Map<string, Thumb[]>();
  for (const group of groups) {
    result.set(
      group.kind,
      group.ids.map((id, index) => {
        const known = byId.get(id);
        return {
          id,
          label: known?.name || frameLabel(id, index),
          url: known?.url || null,
        };
      }),
    );
  }
  return result;
}

export function MorpheusAgreementForm({
  plan,
  open,
  disabled,
  onClose,
  onAccept,
  onDecline,
}: Props) {
  const [itemsOpen, setItemsOpen] = useState(true);
  const [chargesOpen, setChargesOpen] = useState(false);
  const [askingWhy, setAskingWhy] = useState(false);
  const [reason, setReason] = useState('');
  const [wasOpen, setWasOpen] = useState(open);
  if (open !== wasOpen) {
    setWasOpen(open);
    if (!open) {
      setAskingWhy(false);
      setReason('');
      setItemsOpen(true);
      setChargesOpen(false);
    }
  }

  // Escape closes the form the same way the X and the backdrop do. The
  // request stays in the chat card, so closing never loses the quote.
  useEffect(() => {
    if (!open) return undefined;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.preventDefault();
        onClose();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, onClose]);

  const groups = itemGroups(plan);
  const thumbs = useThumbs(groups);

  if (!open) return null;

  const form = plan.form;
  const charges = form?.charges;
  const jobCredits = charges?.jobs?.credits_billed ?? plan.cost?.credits_billed ?? 0;
  const mediaDisplay = charges?.jobs?.display || (jobCredits ? `about ${jobCredits} credits` : 'estimated at today’s rates');
  const llmDisplay = charges?.rewrites?.display || 'billed as used';
  const totalDisplay = charges?.display_total || `${mediaDisplay} + writing`;
  const itemCount = groups.reduce((sum, group) => sum + group.ids.length, 0);
  const orderWords = groups
    .map((group) => `${group.ids.length} ${kindWord(group.kind, group.ids.length)}`)
    .join(', ');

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
        <button
          type="button"
          className="morpheus-agreement-close"
          aria-label="Close"
          data-testid="morpheus-agreement-close"
          onClick={onClose}
        >
          <X size={16} />
        </button>
        <div className="morpheus-approval-kicker">Your approval is needed</div>
        <h2 id="morpheus-agreement-title" className="morpheus-approval-title">
          {form?.title || 'Approve this change?'}
        </h2>
        <p className="morpheus-approval-summary">
          {form?.agreement ||
            'Here is what Morpheus will change and what it will cost. The cost is an estimate; you see the final total when the work is done.'}
        </p>
        <div className="morpheus-approval-task">{form?.task || plan.task}</div>

        <div className="morpheus-agreement-charges">
          <div className="morpheus-agreement-charge">
            <span className="morpheus-agreement-charge-label">
              Pictures and video{orderWords ? ` (${orderWords})` : ''}
            </span>
            <span className="morpheus-agreement-charge-value">{mediaDisplay}</span>
          </div>
          <div className="morpheus-agreement-charge">
            <span className="morpheus-agreement-charge-label">Writing help</span>
            <span className="morpheus-agreement-charge-value">{llmDisplay}</span>
          </div>
          <div className="morpheus-agreement-charge is-total">
            <span className="morpheus-agreement-charge-label">Estimated total</span>
            <span className="morpheus-agreement-charge-value">{totalDisplay}</span>
          </div>
        </div>

        <button
          type="button"
          className="morpheus-agreement-expand"
          aria-expanded={itemsOpen}
          onClick={() => setItemsOpen((value) => !value)}
        >
          What will change{itemCount ? ` (${itemCount})` : ''}
          <ChevronDown size={14} className={itemsOpen ? 'is-open' : ''} />
        </button>
        {itemsOpen && (
          <div className="morpheus-agreement-items" data-testid="morpheus-agreement-items">
            {groups.length === 0 ? (
              <p className="morpheus-approval-cost-note">
                Morpheus will work out the exact items once you say yes. You only pay for what actually runs.
              </p>
            ) : (
              groups.map((group) => {
                const list = thumbs.get(group.kind) || [];
                return (
                  <div key={group.kind} className="morpheus-agreement-item-group">
                    <div className="morpheus-agreement-item-kind">
                      {group.ids.length} {kindWord(group.kind, group.ids.length)}
                    </div>
                    <ul className="morpheus-agreement-thumbs">
                      {list.map((thumb) => (
                        <li
                          key={`${group.kind}-${thumb.id}`}
                          className="morpheus-agreement-thumb"
                          title={thumb.id}
                          data-testid="morpheus-agreement-thumb"
                        >
                          {thumb.url ? (
                            <img src={thumb.url} alt={thumb.label} loading="lazy" />
                          ) : (
                            <div className="morpheus-agreement-thumb-empty" aria-hidden="true">
                              No preview yet
                            </div>
                          )}
                          <span className="morpheus-agreement-thumb-label">{thumb.label}</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                );
              })
            )}
          </div>
        )}

        <button
          type="button"
          className="morpheus-agreement-expand"
          aria-expanded={chargesOpen}
          onClick={() => setChargesOpen((value) => !value)}
        >
          How the cost works
          <ChevronDown size={14} className={chargesOpen ? 'is-open' : ''} />
        </button>
        {chargesOpen && (
          <ul className="morpheus-agreement-detail">
            <li>
              Pictures and video are priced at today’s rates for
              {charges?.jobs?.order ? ` ${charges.jobs.order}` : ' this order'}
              {charges?.jobs?.lines?.length
                ? ` (${charges.jobs.lines.map((line) => `${line.label || line.stage} ×${line.count || 0}`).join(', ')})`
                : ''}
              . This is the most it can cost, not the final bill.
            </li>
            <li>{charges?.rewrites?.note || 'Writing help is billed for what is used. The final total shows when the work is done.'}</li>
          </ul>
        )}

        {askingWhy ? (
          <div className="morpheus-agreement-why">
            <label htmlFor="morpheus-agreement-reason">
              What would you like instead?
            </label>
            <textarea
              id="morpheus-agreement-reason"
              data-testid="morpheus-agreement-reason"
              value={reason}
              onChange={(event) => setReason(event.target.value)}
              rows={3}
              placeholder="For example: only change her hair, keep everything else"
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
              {plan.acceptLabel || 'Yes, go ahead'}
            </button>
            <button
              type="button"
              className="morpheus-approval-action decline"
              data-testid="morpheus-agreement-no"
              disabled={disabled}
              onClick={() => setAskingWhy(true)}
            >
              <XCircle size={14} />
              {plan.declineLabel || 'No, not this'}
            </button>
            <button
              type="button"
              className="morpheus-approval-action"
              data-testid="morpheus-agreement-later"
              onClick={onClose}
            >
              Decide later
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
