// ClipContextMenu — appears at the timeline item click position with
// single-letter shortcuts scoped to the menu-open state only.

import { useCallback, useEffect, useMemo, useRef } from 'react';

export type ClipMenuVariant = 'frame' | 'clip';
export type ClipMenuAction =
  | 'edit'
  | 'regenerate'
  | 'upload_frame'
  | 'revert'
  | 'history'
  | 'extend_clip'
  | 'add_frame_after'
  | 'transition_after';

interface Position {
  x: number;
  y: number;
}

export interface ClipShotOption {
  id: string;
  label: string;
  imageUrl?: string;
  thumbnailUrl?: string;
  status?: string;
  selected?: boolean;
}

interface MenuItem {
  action: ClipMenuAction;
  key: string;
  label: string;
  needsRevisions?: boolean;
  disabled?: boolean;
  title?: string;
}

interface Props {
  position: Position;
  frameId: string;
  hasRevisions: boolean;          // only show Revert when revisions exist
  variant?: ClipMenuVariant;
  canTransitionAfter?: boolean;
  shotOptions?: ClipShotOption[];
  onShotChoose?: (frameId: string) => void;
  onChoose: (action: ClipMenuAction) => void;
  onDismiss: () => void;
}

const FRAME_ITEMS: MenuItem[] = [
  { action: 'edit',         key: 'e', label: 'Edit'         },
  { action: 'regenerate',   key: 'g', label: 'Regenerate'   },
  { action: 'upload_frame', key: 'u', label: 'Upload frame' },
  { action: 'revert',       key: 'r', label: 'Revert', needsRevisions: true },
  { action: 'history',      key: 'h', label: 'History...'   },
];

const clipItems = (canTransitionAfter: boolean): MenuItem[] => [
  { action: 'extend_clip',      key: 'e', label: 'Extend clip' },
  { action: 'add_frame_after',  key: 'f', label: 'Add frame after' },
  {
    action: 'transition_after',
    key: 't',
    label: 'Transition to next',
    disabled: !canTransitionAfter,
    title: canTransitionAfter ? undefined : 'Requires another video clip after this one',
  },
];

export function ClipContextMenu({
  position,
  frameId,
  hasRevisions,
  variant = 'frame',
  canTransitionAfter = false,
  shotOptions = [],
  onShotChoose,
  onChoose,
  onDismiss,
}: Props) {
  const ref = useRef<HTMLDivElement | null>(null);
  const items = useMemo(
    () => (variant === 'clip' ? clipItems(canTransitionAfter) : FRAME_ITEMS),
    [canTransitionAfter, variant],
  );

  useEffect(() => {
    const handleKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') { e.preventDefault(); onDismiss(); return; }
      const match = items.find((item) => item.key === e.key.toLowerCase());
      if (!match) return;
      if (match.disabled || (match.needsRevisions && !hasRevisions)) return;
      e.preventDefault();
      e.stopPropagation();
      onChoose(match.action);
    };
    const handleOutside = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) onDismiss();
    };
    window.addEventListener('keydown', handleKey, true);
    window.addEventListener('mousedown', handleOutside, true);
    return () => {
      window.removeEventListener('keydown', handleKey, true);
      window.removeEventListener('mousedown', handleOutside, true);
    };
  }, [hasRevisions, items, onChoose, onDismiss]);

  const choose = useCallback(
    (item: MenuItem) => {
      if (item.disabled || (item.needsRevisions && !hasRevisions)) return;
      const { action } = item;
      onChoose(action);
    },
    [hasRevisions, onChoose],
  );

  // Open upward — anchor the menu's bottom at the click point so it
  // grows toward the top of the screen. Avoids clipping under the
  // timeline at the bottom of the viewport.
  const viewportHeight = typeof window !== 'undefined' ? window.innerHeight : 0;
  return (
    <div
      ref={ref}
      className="clip-context-menu opens-upward"
      data-testid="clip-context-menu"
      data-frame-id={frameId}
      data-variant={variant}
      style={{ left: position.x, bottom: Math.max(0, viewportHeight - position.y) }}
    >
      {items.map((item) => {
        const disabled = item.disabled || (item.needsRevisions && !hasRevisions);
        return (
          <button
            key={item.action}
            type="button"
            className="clip-context-menu-item"
            data-testid={`clip-context-menu-${item.action}`}
            disabled={disabled}
            title={item.title}
            onClick={() => choose(item)}
          >
            <span className="clip-context-menu-key">{item.key.toUpperCase()}</span>
            <span className="clip-context-menu-label">{item.label}</span>
          </button>
        );
      })}
      {variant === 'frame' && shotOptions.length > 1 && onShotChoose ? (
        <div className="clip-context-menu-shot-options" data-testid="clip-context-menu-shot-options">
          <div className="clip-context-menu-shot-options-title">Additional shots</div>
          <div className="clip-context-menu-shot-options-grid">
            {shotOptions.map((option, index) => {
              const imageUrl = option.thumbnailUrl || option.imageUrl;
              const isReady = option.status === 'complete' || option.status === 'approved' || Boolean(imageUrl);
              return (
                <button
                  key={option.id}
                  type="button"
                  className={`clip-context-menu-shot-option ${option.selected ? 'is-selected' : ''} ${isReady ? 'is-ready' : 'is-pending'}`.trim()}
                  data-testid={`clip-context-menu-shot-option-${option.id}`}
                  title={option.label}
                  aria-label={`Use ${option.label}`}
                  aria-pressed={option.selected}
                  disabled={!isReady}
                  onClick={() => onShotChoose(option.id)}
                >
                  {imageUrl ? (
                    <img src={imageUrl} alt="" loading="lazy" />
                  ) : (
                    <span className="clip-context-menu-shot-option-placeholder">{index + 1}</span>
                  )}
                  <span className="clip-context-menu-shot-option-label">{index + 1}</span>
                </button>
              );
            })}
          </div>
        </div>
      ) : null}
    </div>
  );
}
