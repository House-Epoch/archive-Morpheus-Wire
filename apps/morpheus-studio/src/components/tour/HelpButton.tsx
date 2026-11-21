import { useLayoutEffect, useRef } from 'react';
import './tour.css';

/** Ask the studio to replay the guided tour (LocalDesktopWorkspace listens). */
export const OPEN_TOUR_EVENT = 'morpheus:open-tour';

// Where the help button last sat, so the next one can travel from there.
let lastRect: DOMRect | null = null;

/**
 * A small red ring with a question mark that replays the guided tour. Bottom left on every screen;
 * in a project it is part of the chat composer (`docked`), on its top-right corner at half size.
 * Moving between the two, it travels from where it was to where it is.
 */
export function HelpButton({ docked = false }: { docked?: boolean }) {
  const ref = useRef<HTMLButtonElement>(null);

  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return undefined;
    const to = el.getBoundingClientRect();
    const from = lastRect;
    const still = typeof window.matchMedia === 'function' && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (from && to.width > 0 && !still && typeof el.animate === 'function'
        && (Math.abs(from.left - to.left) > 1 || Math.abs(from.top - to.top) > 1)) {
      const dx = from.left + from.width / 2 - (to.left + to.width / 2);
      const dy = from.top + from.height / 2 - (to.top + to.height / 2);
      el.animate(
        [{ transform: `translate(${dx}px, ${dy}px) scale(${from.width / to.width})` }, { transform: 'none' }],
        { duration: 600, easing: 'cubic-bezier(0.16, 1, 0.3, 1)' },
      );
    }
    if (to.width > 0) lastRect = to;
    return () => {
      const at = el.getBoundingClientRect();
      if (at.width > 0) lastRect = at;
    };
  }, []);

  return (
    <button ref={ref} type="button" className={`mw-help${docked ? ' is-docked' : ''}`}
      onClick={() => window.dispatchEvent(new Event(OPEN_TOUR_EVENT))}
      aria-label="Help: take the guided tour again" data-testid="help-button">
      <span className="mw-help-mark" aria-hidden="true">?</span>
      <span className="mw-help-tip" role="tooltip">Anytime you need help, click this button</span>
    </button>
  );
}
