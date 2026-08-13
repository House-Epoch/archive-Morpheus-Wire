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
// A drop on one age page offers that page's states. A drop on the identity
// base offers every state the card can show, grouped by page, so Select all
// fills what the operator ticked.
//
// The dialog asks a question and nothing more: both answers close it and the
// writes happen behind it. It used to sit there spinning through every state
// it had just been told to fill, which made choosing eight states a worse
// experience than filling them one at a time — the opposite of the point.

import { useEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { Check, Image as ImageIcon, X } from 'lucide-react';

import type { AgeBaseCandidate, StateApplyCandidate } from './applyReferenceToStates';
import { useOverlayLock } from '../hooks/useOverlayLock';

export interface ApplyReferenceChoice {
  stateTags: string[];
  ageBaseIds: string[];
}

interface Props {
  entityName: string;
  /** What the drop itself targeted, for the "already applied to" line. */
  primaryLabel: string;
  /** Age branch being offered, '' when the entity has no first-class ages. */
  branchLabel: string;
  candidates: StateApplyCandidate[];
  /** Other age plates this photograph may become the base of. */
  ageBases?: AgeBaseCandidate[];
  previewUrl: string | null;
  /**
   * Answering closes the modal and the upload continues in the background —
   * this never waits on the network, so there is no busy state to render. The
   * approve gate is what holds for the writes, not the operator.
   */
  onApply: (choice: ApplyReferenceChoice) => void;
  onSkip: () => void;
}

export function ApplyReferenceToStatesModal({
  entityName,
  primaryLabel,
  branchLabel,
  candidates,
  ageBases = [],
  previewUrl,
  onApply,
  onSkip,
}: Props) {
  // Empty states start ticked; a state that already has an image does not,
  // because silently replacing work the operator (or a completed render)
  // already produced is not a default anyone asked for. They stay tickable.
  useOverlayLock('apply-reference-to-states', true);
  const [selected, setSelected] = useState<Set<string>>(
    () => new Set(candidates.filter((item) => !item.hasImage).map((item) => item.tag)),
  );
  // Age bases start unchecked. A photo of one age is not a default for another.
  const [selectedAges, setSelectedAges] = useState<Set<string>>(() => new Set());

  const emptyCandidates = useMemo(() => candidates.filter((item) => !item.hasImage), [candidates]);
  const occupiedCount = candidates.length - emptyCandidates.length;
  const candidateGroups = useMemo(() => {
    const groups: Array<{ key: string; label: string; items: StateApplyCandidate[] }> = [];
    const indexByKey = new Map<string, number>();
    for (const item of candidates) {
      const key = item.ageTag || 'base';
      const existing = indexByKey.get(key);
      if (existing === undefined) {
        indexByKey.set(key, groups.length);
        groups.push({
          key,
          label: key === 'base' ? 'Base' : key.replace(/_/g, ' '),
          items: [item],
        });
      } else {
        groups[existing].items.push(item);
      }
    }
    return groups;
  }, [candidates]);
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

  const toggleAge = (id: string) => {
    setSelectedAges((current) => {
      const next = new Set(current);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const applyDisabled = selected.size === 0 && selectedAges.size === 0;

  // The portal renders outside the panel's focus order, so without this the
  // keyboard stays on whatever was behind it and Escape does nothing — the
  // modal appears over a drop the operator has already committed to.
  const applyRef = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    applyRef.current?.focus();
    const onKeyDown = (event: KeyboardEvent) => {
      // Escape is "just the card I dropped on", matching the header's X.
      if (event.key === 'Escape') onSkip();
    };
    document.addEventListener('keydown', onKeyDown);
    return () => document.removeEventListener('keydown', onKeyDown);
  }, [onSkip]);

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

          {ageBases.length > 0 ? (
            <div className="apply-reference-section" data-testid="apply-reference-age-bases">
              <p className="apply-reference-section-title">Set as age base</p>
              <p className="apply-reference-section-hint">
                Use this photograph as the identity plate for a life stage. Other ages stay as they are unless you tick them.
              </p>
              <div className="apply-reference-list">
                {ageBases.map((age) => (
                  <label
                    key={age.id}
                    className={`apply-reference-row${age.hasImage ? ' apply-reference-row-occupied' : ''}`}
                  >
                    <input
                      type="checkbox"
                      checked={selectedAges.has(age.id)}
                      onChange={() => toggleAge(age.id)}
                      data-testid={`apply-reference-age-${age.id}`}
                    />
                    <span className="apply-reference-row-label">{age.label}</span>
                    {age.hasImage ? (
                      <span className="apply-reference-row-note">has image — replaces it</span>
                    ) : null}
                  </label>
                ))}
              </div>
            </div>
          ) : null}

          {candidates.length > 0 ? (
            <div className="apply-reference-section" data-testid="apply-reference-list">
              <p className="apply-reference-section-title">Also fill these states</p>
              <p className="apply-reference-section-hint">
                Ticked states get this same photograph. Select all fills every state listed here.
              </p>
              <div className="apply-reference-list">
                {candidateGroups.map((group) => (
                  <div key={group.key} className="apply-reference-group">
                    {candidateGroups.length > 1 ? (
                      <p className="apply-reference-group-label">{group.label}</p>
                    ) : null}
                    {group.items.map((candidate) => (
                      <label
                        key={candidate.tag}
                        className={`apply-reference-row${candidate.hasImage ? ' apply-reference-row-occupied' : ''}`}
                      >
                        <input
                          type="checkbox"
                          checked={selected.has(candidate.tag)}
                          onChange={() => toggle(candidate.tag)}
                          data-testid={`apply-reference-check-${candidate.tag}`}
                        />
                        <span className="apply-reference-row-label">{candidate.label}</span>
                        {candidate.hasImage ? (
                          <span className="apply-reference-row-note">has image — replaces it</span>
                        ) : null}
                      </label>
                    ))}
                  </div>
                ))}
              </div>
            </div>
          ) : null}

          {candidates.length > 0 ? (
          <div className="apply-reference-bulk">
            <button
              type="button"
              className="apply-reference-bulk-button"
              onClick={() => setSelected(new Set(emptyCandidates.map((item) => item.tag)))}
              disabled={emptyCandidates.length === 0}
              data-testid="apply-reference-select-empty"
            >Select empty ({emptyCandidates.length})</button>
            <button
              type="button"
              className="apply-reference-bulk-button"
              onClick={() => setSelected(new Set(candidates.map((item) => item.tag)))}
              disabled={candidates.length === 0}
              data-testid="apply-reference-select-all"
            >Select all ({candidates.length})</button>
            <button
              type="button"
              className="apply-reference-bulk-button"
              onClick={() => setSelected(new Set())}
              disabled={selected.size === 0}
              data-testid="apply-reference-clear"
            >Clear</button>
          </div>
          ) : null}

          {/* The modal closes the moment either answer is given, so say where
              the work goes — otherwise a dismissed dialog and a card that has
              not changed yet reads as a dropped upload. */}
          <p className="apply-reference-background-note">
            Applying closes this dialog — the upload continues in the background,
            and the approve button stays locked until it lands.
          </p>
        </div>

        <div className="edit-media-modal-footer">
          <span className="edit-media-reference-submit-summary">
            <Check size={13} />
            {selected.size + selectedAges.size} selected
            {selectedAges.size > 0 ? ` · ${selectedAges.size} age base${selectedAges.size === 1 ? '' : 's'}` : ''}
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
            data-testid="apply-reference-skip"
          >Just this one</button>
          <button
            type="button"
            ref={applyRef}
            className="edit-media-modal-apply"
            onClick={() =>
              onApply({
                stateTags: Array.from(selected),
                ageBaseIds: Array.from(selectedAges),
              })
            }
            disabled={applyDisabled}
            data-testid="apply-reference-apply"
          >{applyDisabled ? 'Apply' : `Apply to ${selected.size + selectedAges.size}`}</button>
        </div>
      </div>
    </div>
  );

  return createPortal(modal, document.body);
}
