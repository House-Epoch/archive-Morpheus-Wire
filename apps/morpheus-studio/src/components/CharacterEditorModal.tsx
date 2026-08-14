/**
 * Character editor — one person, all plates, Story Atom state details.
 * Drag a library tile onto a slot to occupy it. Clear unoccupies.
 */
import { useEffect, useMemo, useState } from 'react';
import { createPortal } from 'react-dom';
import { Image as ImageIcon, X } from 'lucide-react';

import { useOverlayLock } from '../hooks/useOverlayLock';
import type { CastStateVariant, Entity } from '../types';
import { CAST_BASE_AGE_PAGE_ID, type CastAgePage } from './castAgePages';

export type EditorSlotKind = 'base' | 'state';

export interface EditorSlot {
  kind: EditorSlotKind;
  ageId: string;
  stateTag: string | null;
  label: string;
  imageUrl: string | null;
  description?: string | null;
}

interface Props {
  member: Entity;
  agePages: CastAgePage[];
  initialAgeId: string;
  initialStateTag: string | null;
  onClose: () => void;
  onReplace: (ageId: string, stateTag: string | null) => void;
  onClear: (ageId: string, stateTag: string | null) => void;
  onPlace: (source: EditorSlot, dest: EditorSlot) => void;
}

function variantLabel(variant: CastStateVariant): string {
  const raw = String(variant.stateTag || variant.tag || '')
    .replace(/^.*:/, '')
    .replace(/_/g, ' ')
    .replace(/^state\s+/i, '')
    .trim();
  const withoutName = raw.replace(/^[a-z]+\s+/i, '').trim();
  return withoutName || raw || variant.tag;
}

export function CharacterEditorModal({
  member,
  agePages,
  initialAgeId,
  initialStateTag,
  onClose,
  onReplace,
  onClear,
  onPlace,
}: Props) {
  useOverlayLock('character-editor', true);
  const [ageId, setAgeId] = useState(initialAgeId || CAST_BASE_AGE_PAGE_ID);
  const [stateTag, setStateTag] = useState<string | null>(initialStateTag);
  const [dragging, setDragging] = useState<EditorSlot | null>(null);

  const agePage = agePages.find((page) => page.id === ageId) || agePages[0];
  const slots: EditorSlot[] = useMemo(() => {
    if (!agePage) return [];
    const base: EditorSlot = {
      kind: 'base',
      ageId: agePage.id,
      stateTag: null,
      label: agePage.id === CAST_BASE_AGE_PAGE_ID ? 'Identity base' : `${agePage.label} base`,
      imageUrl: agePage.imageUrl,
    };
    return [
      base,
      ...agePage.states.map((variant) => ({
        kind: 'state' as const,
        ageId: agePage.id,
        stateTag: variant.tag,
        label: variantLabel(variant),
        imageUrl: variant.imageUrl || null,
        description: variant.description,
      })),
    ];
  }, [agePage]);

  const selected =
    slots.find((slot) =>
      stateTag ? slot.stateTag === stateTag : slot.kind === 'base',
    ) || slots[0];

  const library = useMemo(() => {
    const seen = new Set<string>();
    const items: EditorSlot[] = [];
    for (const page of agePages) {
      const plates: EditorSlot[] = [
        {
          kind: 'base',
          ageId: page.id,
          stateTag: null,
          label: page.id === CAST_BASE_AGE_PAGE_ID ? member.name : page.label,
          imageUrl: page.imageUrl,
        },
        ...page.states.map((variant) => ({
          kind: 'state' as const,
          ageId: page.id,
          stateTag: variant.tag,
          label: variantLabel(variant),
          imageUrl: variant.imageUrl || null,
          description: variant.description,
        })),
      ];
      for (const plate of plates) {
        const key = `${plate.ageId}:${plate.stateTag || 'base'}:${plate.imageUrl || ''}`;
        if (!plate.imageUrl || seen.has(key)) continue;
        seen.add(key);
        items.push(plate);
      }
    }
    return items;
  }, [agePages, member.name]);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose();
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [onClose]);

  const modal = (
    <div className="edit-media-modal-backdrop" data-testid="character-editor-backdrop">
      <div
        className="edit-media-modal character-editor-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="character-editor-title"
      >
        <div className="edit-media-modal-header">
          <div className="character-editor-heading">
            <span className="edit-media-modal-title" id="character-editor-title">
              {member.name}
            </span>
            <span className="character-editor-kicker">Character editor</span>
          </div>
          <button
            type="button"
            className="edit-media-modal-close"
            onClick={onClose}
            aria-label="Close character editor"
          >
            <X size={16} />
          </button>
        </div>

        <nav className="character-editor-ages" aria-label="Ages">
          {agePages.map((page) => (
            <button
              key={page.id}
              type="button"
              className={`character-editor-age ${page.id === agePage?.id ? 'is-selected' : ''}`}
              data-testid={`character-editor-age-${page.id}`}
              onClick={() => {
                setAgeId(page.id);
                setStateTag(null);
              }}
            >
              {page.imageUrl ? <img src={page.imageUrl} alt="" /> : <span className="character-editor-empty" />}
              <span>{page.id === CAST_BASE_AGE_PAGE_ID ? 'Base' : page.label}</span>
            </button>
          ))}
        </nav>

        <div className="character-editor-body">
          <section className="character-editor-hero" aria-label={selected?.label || 'Selected plate'}>
            {selected?.imageUrl ? (
              <img src={selected.imageUrl} alt={selected.label} />
            ) : (
              <div className="character-editor-hero-empty">
                <ImageIcon size={18} />
                <span>Empty slot — generate or drop an image</span>
              </div>
            )}
          </section>
          <aside className="character-editor-inspector">
            <dl className="character-editor-details">
              <div>
                <dt>Slot</dt>
                <dd>{selected?.label || '—'}</dd>
              </div>
              <div>
                <dt>Source</dt>
                <dd>{selected?.imageUrl ? 'Occupied' : 'Empty — next generate uses the parent still'}</dd>
              </div>
              {selected?.description ? (
                <div className="character-editor-story-atom">
                  <dt>Story Atom</dt>
                  <dd>{selected.description}</dd>
                </div>
              ) : null}
            </dl>
            <div className="character-editor-plate-actions">
              <button type="button" className="btn-secondary" onClick={() => selected && onReplace(selected.ageId, selected.stateTag)}>
                Replace
              </button>
              <button
                type="button"
                className="btn-secondary"
                disabled={!selected?.imageUrl}
                onClick={() => selected && onClear(selected.ageId, selected.stateTag)}
              >
                Clear
              </button>
            </div>
          </aside>
        </div>

        <div className="character-editor-strips">
          <section className="character-editor-strip" aria-label="Slots for this age">
            <h3>This age</h3>
            <div className="character-editor-slots" role="list">
              {slots.map((slot) => (
                <button
                  key={`${slot.ageId}:${slot.stateTag || 'base'}`}
                  type="button"
                  role="listitem"
                  className={`character-editor-slot ${selected && selected.stateTag === slot.stateTag && selected.kind === slot.kind ? 'is-selected' : ''} ${dragging ? 'is-drop-target' : ''}`}
                  data-testid={`character-editor-slot-${slot.stateTag || 'base'}`}
                  onClick={() => setStateTag(slot.stateTag)}
                  onDragOver={(event) => {
                    if (!dragging) return;
                    event.preventDefault();
                  }}
                  onDrop={(event) => {
                    event.preventDefault();
                    if (dragging) onPlace(dragging, slot);
                    setDragging(null);
                  }}
                >
                  {slot.imageUrl ? <img src={slot.imageUrl} alt="" /> : <span className="character-editor-empty" />}
                  <span>{slot.label}</span>
                </button>
              ))}
            </div>
          </section>
          <section className="character-editor-strip" aria-label="Plates this person already owns">
            <h3>All plates</h3>
            <div className="character-editor-library">
              {library.length === 0 ? (
                <p className="character-editor-library-empty">No plates yet. Generate or upload one.</p>
              ) : (
                library.map((plate) => (
                  <button
                    key={`${plate.ageId}:${plate.stateTag || 'base'}`}
                    type="button"
                    className="character-editor-library-tile"
                    draggable
                    data-testid={`character-editor-library-${plate.ageId}-${plate.stateTag || 'base'}`}
                    onDragStart={() => setDragging(plate)}
                    onDragEnd={() => setDragging(null)}
                    onClick={() => {
                      setAgeId(plate.ageId);
                      setStateTag(plate.stateTag);
                    }}
                  >
                    <img src={plate.imageUrl || ''} alt="" />
                    <span>{plate.label}</span>
                  </button>
                ))
              )}
            </div>
          </section>
        </div>
      </div>
    </div>
  );

  return createPortal(modal, document.body);
}
