/**
 * Right-click / ⋯ / long-press menu on a cast portrait or state thumb.
 * Same shape as the timeline clip menu.
 */
import { useCallback, useEffect, useRef } from 'react';

export type CastMenuAction = 'editor' | 'replace' | 'clear';

export type CastMenuTarget = {
  memberId: string;
  ageId: string;
  stateTag: string | null;
  hasImage: boolean;
};

interface Position {
  x: number;
  y: number;
}

interface MenuItem {
  action: CastMenuAction;
  key: string;
  label: string;
  needsImage?: boolean;
}

interface Props {
  position: Position;
  target: CastMenuTarget;
  onChoose: (action: CastMenuAction, target: CastMenuTarget) => void;
  onDismiss: () => void;
}

const ITEMS: MenuItem[] = [
  { action: 'editor', key: 'o', label: 'Character editor' },
  { action: 'replace', key: 'u', label: 'Replace image…' },
  { action: 'clear', key: 'x', label: 'Clear image', needsImage: true },
];

export function CastContextMenu({ position, target, onChoose, onDismiss }: Props) {
  const ref = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const handleKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.preventDefault();
        onDismiss();
        return;
      }
      const match = ITEMS.find((item) => item.key === event.key.toLowerCase());
      if (!match) return;
      if (match.needsImage && !target.hasImage) return;
      event.preventDefault();
      event.stopPropagation();
      onChoose(match.action, target);
    };
    const handleOutside = (event: MouseEvent) => {
      if (ref.current && !ref.current.contains(event.target as Node)) onDismiss();
    };
    window.addEventListener('keydown', handleKey, true);
    window.addEventListener('mousedown', handleOutside, true);
    return () => {
      window.removeEventListener('keydown', handleKey, true);
      window.removeEventListener('mousedown', handleOutside, true);
    };
  }, [onChoose, onDismiss, target]);

  const choose = useCallback(
    (item: MenuItem) => {
      if (item.needsImage && !target.hasImage) return;
      onChoose(item.action, target);
    },
    [onChoose, target],
  );

  return (
    <div
      ref={ref}
      className="clip-context-menu"
      data-testid="cast-context-menu"
      style={{ left: position.x, top: position.y }}
    >
      {ITEMS.map((item) => {
        const disabled = Boolean(item.needsImage && !target.hasImage);
        return (
          <button
            key={item.action}
            type="button"
            className="clip-context-menu-item"
            data-testid={`cast-context-menu-${item.action}`}
            disabled={disabled}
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
