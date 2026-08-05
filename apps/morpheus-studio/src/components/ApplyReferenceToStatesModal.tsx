// ApplyReferenceToStatesModal — after an operator drops one reference image on
// a cast (or prop), offer to occupy that entity's other states with the same
// image.
//
// One photograph of an actor is the same person in every wardrobe state of an
// age branch. Before this, each state had to be uploaded individually, and any
// state the operator stopped short of rendered a generated interpretation of
// someone whose photograph was already on file — the whole point of supplying
// one being that the pipeline should not invent them.
//
// Scope is ONE age branch. A cast's age branches are different physiologies of
// the same person, so a photo of them at 40 is not a reference for their
// teenage plate; offering to apply across branches would quietly undo the
// distinction the age nodes exist to make.

import { useEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { Check, Image as ImageIcon, X } from 'lucide-react';

import type { StateApplyCandidate } from './applyReferenceToStates';

interface Props {
  entityName: string;
  /** What the drop itself targeted, for the "already applied to" line. */
  primaryLabel: string;
  /** Age branch being offered, '' when the entity has no first-class ages. */
  branchLabel: string;
  candidates: StateApplyCandidate[];
  previewUrl: string | null;
  busy?: boolean;
  onApply: (tags: string[]) => void;
  onSkip: () => void;
}

export function ApplyReferenceToStatesModal({
  entityName,
  primaryLabel,
  branchLabel,
  candidates,
  previewUrl,
  busy = false,
  onApply,
  onSkip,
}: Props) {
  // Empty states start ticked; a state that already has an image does not,
  // because silently replacing work the operator (or a completed render)
  // already produced is not a default anyone asked for. They stay tickable.
  const [selected, setSelected] = useState<Set<string>>(
    () => new Set(candidates.filter((item) => !item.hasImage).map((item) => item.tag)),
  );

  const emptyCandidates = useMemo(() => candidates.filter((item) => !item.hasImage), [candidates]);
  const occupiedCount = candidates.length - emptyCandidates.length;
  const replacingCount = useMemo(
    () => candidates.filter((item) => item.hasImage && selected.has(item.tag)).length,
    [candidates, selected],
  );

  const toggle = (tag: string) => {
    setSelected((current) => {
      const next = new Set(current);
      if (next.has(tag)) next.delete(tag);
      else next.add(tag);
      return next;
    });
  };

  // The portal renders outside the panel's focus order, so without this the
  // keyboard stays on whatever was behind it and Escape does nothing — the
  // modal appears over a drop the operator has already committed to.
  const applyRef = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    applyRef.current?.focus();
    const onKeyDown = (event: KeyboardEvent) => {
      // Escape is "just the card I dropped on", matching the header's X.
      if (event.key === 'Escape' && !busy) onSkip();
    };
    document.addEventListener('keydown', onKeyDown);
    return () => document.removeEventListener('keydown', onKeyDown);
  }, [busy, onSkip]);

  const modal = (
    <div className="edit-media-modal-backdrop" data-testid="apply-reference-backdrop">
      <div
        className="edit-media-modal apply-reference-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="apply-reference-title"
      >
        <div className="edit-media-modal-header">
          <span className="edit-media-modal-title" id="apply-reference-title">
            Apply this reference to {entityName}'s states
          </span>
          <button
            type="button"
            className="edit-media-modal-close"
            onClick={onSkip}
            disabled={busy}
            aria-label="Apply to the dropped card only"
          >
            <X size={16} />
          </button>
        </div>

        <div className="edit-media-modal-body apply-reference-body">
          <div className="apply-reference-preview">
            {previewUrl ? (
              <img src={previewUrl} alt="" className="apply-reference-preview-image" />
            ) : (
              <div className="apply-reference-preview-empty"><ImageIcon size={20} /></div>
            )}
            <div className="apply-reference-preview-caption">
              Applied to <strong>{primaryLabel}</strong>
              {branchLabel ? <> · branch <strong>{branchLabel}</strong></> : null}
            </div>
          </div>

          <div className="apply-reference-list" data-testid="apply-reference-list">
            {candidates.map((candidate) => (
              <label
                key={candidate.tag}
                className={`apply-reference-row${candidate.hasImage ? ' apply-reference-row-occupied' : ''}`}
              >
                <input
                  type="checkbox"
                  checked={selected.has(candidate.tag)}
                  onChange={() => toggle(candidate.tag)}
                  disabled={busy}
                  data-testid={`apply-reference-check-${candidate.tag}`}
                />
                <span className="apply-reference-row-label">{candidate.label}</span>
                {candidate.hasImage ? (
                  <span className="apply-reference-row-note">has image — replaces it</span>
                ) : null}
              </label>
            ))}
          </div>

          <div className="apply-reference-bulk">
            <button
              type="button"
              className="apply-reference-bulk-button"
              onClick={() => setSelected(new Set(emptyCandidates.map((item) => item.tag)))}
              disabled={busy || emptyCandidates.length === 0}
              data-testid="apply-reference-select-empty"
            >Select empty ({emptyCandidates.length})</button>
            <button
              type="button"
              className="apply-reference-bulk-button"
              onClick={() => setSelected(new Set(candidates.map((item) => item.tag)))}
              disabled={busy || candidates.length === 0}
              data-testid="apply-reference-select-all"
            >Select all ({candidates.length})</button>
            <button
              type="button"
              className="apply-reference-bulk-button"
              onClick={() => setSelected(new Set())}
              disabled={busy || selected.size === 0}
              data-testid="apply-reference-clear"
            >Clear</button>
          </div>
        </div>

        <div className="edit-media-modal-footer">
          <span className="edit-media-reference-submit-summary">
            <Check size={13} />
            {selected.size} of {candidates.length} selected
            {/* Replacement is the one outcome worth naming before the click:
                it is the only irreversible-looking part, and the superseded
                file being versioned aside is not visible from here. */}
            {replacingCount > 0 ? ` · ${replacingCount} replacing` : ''}
            {occupiedCount > 0 && replacingCount === 0 ? ` · ${occupiedCount} already have images` : ''}
          </span>
          <button
            type="button"
            className="edit-media-modal-cancel"
            onClick={onSkip}
            disabled={busy}
            data-testid="apply-reference-skip"
          >Just this one</button>
          <button
            type="button"
            ref={applyRef}
            className="edit-media-modal-apply"
            onClick={() => onApply(Array.from(selected))}
            disabled={busy || selected.size === 0}
            data-testid="apply-reference-apply"
          >{busy ? 'Applying...' : `Apply to ${selected.size}`}</button>
        </div>
      </div>
    </div>
  );

  return createPortal(modal, document.body);
}
