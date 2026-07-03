// GapContextMenu — appears on a gap-tool click between frames.
// Three actions: extend the clip to the left, add a frame at this gap,
// add a transition spanning the gap. Keyboard shortcuts (e, f, t) fire
// only while the menu is open.
//
// v1 surfaces the menu + shortcuts. Backend wiring for extend / add /
// transition lands in slice E-4 — the onChoose callback receives the
// chosen action and the parent (TimelineBar) decides what to do
// (currently shows a "coming soon" toast for all three).

import { useCallback, useEffect, useRef } from 'react';

type GapAction = 'extend' | 'add_frame' | 'upload_frame' | 'transition';

interface Position { x: number; y: number; }

interface Props {
  position: Position;
  leftFrameId: string | null;
  rightFrameId: string | null;
  onChoose: (action: GapAction) => void;
  onDismiss: () => void;
}

const ITEMS: Array<{ action: GapAction; key: string; label: string }> = [
  { action: 'extend',       key: 'e', label: 'Extend left clip' },
  { action: 'add_frame',    key: 'f', label: 'Generate frame'   },
  { action: 'upload_frame', key: 'u', label: 'Upload frame'     },
  { action: 'transition',   key: 't', label: 'Transition'       },
];


export function GapContextMenu({ position, leftFrameId, rightFrameId, onChoose, onDismiss }: Props) {
  const ref = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const handleKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') { e.preventDefault(); onDismiss(); return; }
      const match = ITEMS.find((item) => item.key === e.key.toLowerCase());
      if (!match) return;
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
  }, [onChoose, onDismiss]);

  const choose = useCallback((action: GapAction) => onChoose(action), [onChoose]);

  const gapLabel =
    leftFrameId && rightFrameId
      ? `${leftFrameId} ↔ ${rightFrameId}`
      : leftFrameId
        ? `after ${leftFrameId}`
        : rightFrameId
          ? `before ${rightFrameId}`
          : 'gap';

  // Open upward — see ClipContextMenu for rationale.
  const viewportHeight = typeof window !== 'undefined' ? window.innerHeight : 0;
  return (
    <div
      ref={ref}
      className="clip-context-menu gap-context-menu opens-upward"
      data-testid="gap-context-menu"
      data-left-frame-id={leftFrameId ?? ''}
      data-right-frame-id={rightFrameId ?? ''}
      style={{ left: position.x, bottom: Math.max(0, viewportHeight - position.y) }}
    >
      <div className="gap-context-menu-gap-label">{gapLabel}</div>
      {ITEMS.map((item) => (
        <button
          key={item.action}
          type="button"
          className="clip-context-menu-item"
          data-testid={`gap-context-menu-${item.action}`}
          onClick={() => choose(item.action)}
        >
          <span className="clip-context-menu-key">{item.key.toUpperCase()}</span>
          <span className="clip-context-menu-label">{item.label}</span>
        </button>
      ))}
    </div>
  );
}
