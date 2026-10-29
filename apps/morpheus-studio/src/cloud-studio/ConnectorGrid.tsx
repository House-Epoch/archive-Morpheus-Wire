import { useEffect, useRef, type ReactNode } from 'react';
import { createPortal } from 'react-dom';

/** One connector: the company's mark, its name, and a single button that reads Connect or Connected. */
export function Tile({ name, logo, on, busy = false, onOpen, testId }: {
  name: string; logo: string | null; on: boolean; busy?: boolean; onOpen: () => void; testId: string;
}) {
  return (
    <div className={'cc-tile' + (on ? ' is-on' : '')} data-testid={testId}>
      <span className="cc-logo" aria-hidden="true">{logo ? <img src={logo} alt="" /> : name.slice(0, 2)}</span>
      <span className="cc-tile-name">{name}</span>
      <button type="button" className={on ? 'cc-tile-btn is-on' : 'splash-button cc-tile-btn'} aria-haspopup="dialog" disabled={busy}
        onClick={onOpen} data-testid={(on ? 'connected-' : 'connect-') + testId.replace(/^(host|provider)-/, '')}>
        {on ? <><i aria-hidden="true" />Connected</> : 'Connect'}
      </button>
      <small className="cc-tile-state">{on ? 'Connected' : 'Not connected'}</small>
    </div>
  );
}

/** The setup pop-up a tile opens: its mark, what to do, and the button that goes straight to the right page. */
export function SetupDialog({ title, logo, status, onClose, children }: {
  title: string; logo: string | null; status?: ReactNode; onClose: () => void; children: ReactNode;
}) {
  const box = useRef<HTMLDivElement>(null);
  // Callers pass a new onClose each render; read it through a ref so focus is set once, on open.
  const close = useRef(onClose);
  close.current = onClose;
  useEffect(() => {
    const opener = document.activeElement as HTMLElement | null;
    const focusable = () => Array.from(box.current?.querySelectorAll<HTMLElement>('a[href],button:not([disabled]),input:not([disabled]),[tabindex]:not([tabindex="-1"])') ?? []);
    // First action first (the close button sits last in reading order only visually, so skip it when there is another).
    const first = focusable().find(el => !el.classList.contains('cc-close')) ?? focusable()[0];
    (first ?? box.current)?.focus();
    // Escape closes; Tab stays inside the dialog.
    const keys = (e: KeyboardEvent) => {
      if (e.key === 'Escape') { close.current(); return; }
      if (e.key !== 'Tab') return;
      const els = focusable();
      if (!els.length) return;
      const at = els.indexOf(document.activeElement as HTMLElement);
      if (e.shiftKey && at <= 0) { e.preventDefault(); els[els.length - 1].focus(); }
      else if (!e.shiftKey && at === els.length - 1) { e.preventDefault(); els[0].focus(); }
    };
    document.addEventListener('keydown', keys);
    return () => { document.removeEventListener('keydown', keys); if (opener && document.contains(opener)) opener.focus(); };
  }, []);
  // On the body: the splash card animates with a transform, which would pin a fixed backdrop inside the card.
  return createPortal(
    <div className="cc-backdrop" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="cc-dialog" role="dialog" aria-modal="true" aria-labelledby="cc-dialog-title" tabIndex={-1} ref={box} data-testid="setup-dialog">
        <div className="cc-dialog-head">
          <span className="cc-logo is-small" aria-hidden="true">{logo ? <img src={logo} alt="" /> : title.slice(0, 2)}</span>
          <div className="cc-dialog-title">
            <h3 id="cc-dialog-title">{title}</h3>
            {status}
          </div>
          <button type="button" className="cc-close" aria-label="Close" onClick={onClose}>
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18" /></svg>
          </button>
        </div>
        {children}
      </div>
    </div>,
    document.body,
  );
}
