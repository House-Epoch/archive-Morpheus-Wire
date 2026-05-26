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
    </div>
  );
}
