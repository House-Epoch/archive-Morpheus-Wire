// ClipContextMenu — appears at the frame click position with single-letter
// shortcuts for per-frame actions. Letter shortcuts (e, g, r) fire only
// while the menu is open, per the original spec ("keypress handler scoped
// to menu-open state only").

import { useCallback, useEffect, useRef } from 'react';

type MenuAction = 'edit' | 'regenerate' | 'revert' | 'history';

interface Position {
  x: number;
  y: number;
}

interface Props {
  position: Position;
  frameId: string;
  hasRevisions: boolean;          // only show Revert when revisions exist
  onChoose: (action: MenuAction) => void;
  onDismiss: () => void;
}

const ITEMS: Array<{ action: MenuAction; key: string; label: string; needsRevisions: boolean }> = [
  { action: 'edit',       key: 'e', label: 'Edit',       needsRevisions: false },
  { action: 'regenerate', key: 'g', label: 'Regenerate', needsRevisions: false },
  { action: 'revert',     key: 'r', label: 'Revert',     needsRevisions: true  },
  { action: 'history',    key: 'h', label: 'History…',   needsRevisions: false },
];


export function ClipContextMenu({ position, frameId, hasRevisions, onChoose, onDismiss }: Props) {
  const ref = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const handleKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') { e.preventDefault(); onDismiss(); return; }
      const match = ITEMS.find((item) => item.key === e.key.toLowerCase());
      if (!match) return;
      if (match.needsRevisions && !hasRevisions) return;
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
  }, [hasRevisions, onChoose, onDismiss]);

  const choose = useCallback(
    (action: MenuAction) => {
      if (action === 'revert' && !hasRevisions) return;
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
      style={{ left: position.x, bottom: Math.max(0, viewportHeight - position.y) }}
    >
      {ITEMS.map((item) => {
        const disabled = item.needsRevisions && !hasRevisions;
        return (
          <button
            key={item.action}
            type="button"
            className="clip-context-menu-item"
            data-testid={`clip-context-menu-${item.action}`}
            disabled={disabled}
            onClick={() => choose(item.action)}
          >
            <span className="clip-context-menu-key">{item.key.toUpperCase()}</span>
            <span className="clip-context-menu-label">{item.label}</span>
          </button>
        );
      })}
    </div>
  );
}
