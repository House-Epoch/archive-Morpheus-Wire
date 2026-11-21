import { useEffect, useRef, useState } from 'react';

export type MenuItem = { key: string; label: string; testId: string };

const Chevron = () => <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m6 9 6 6 6-6" /></svg>;

/**
 * The account menu. Wide screens: plain text floating on the background, right of the card (the original design).
 * Phones and narrow windows: a top bar with the wordmark and a dropdown that shows the current page.
 */
export function SiteMenu({ items, page, onGo, onSignOut, stat }: {
  items: MenuItem[]; page: string; onGo: (key: string) => void; onSignOut: () => void; stat?: number | null;
}) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const active = items.find((i) => i.key === page || (i.key === 'connectors' && page === 'workspace'));

  useEffect(() => {
    if (!open) return;
    const away = (e: PointerEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
    const escape = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false); };
    document.addEventListener('pointerdown', away);
    document.addEventListener('keydown', escape);
    return () => { document.removeEventListener('pointerdown', away); document.removeEventListener('keydown', escape); };
  }, [open]);

  const go = (key: string) => { setOpen(false); onGo(key); };
  const isOn = (key: string) => active?.key === key;

  return (
    <>
      <aside className="splash-aside" data-testid="aside">
        {stat !== undefined ? (
          <div className="splash-aside-stat" data-testid="team-users">
            <small>People signed up</small>
            <span>{stat === null ? '—' : stat.toLocaleString()}</span>
          </div>
        ) : null}
        <nav aria-label="Account">
          {items.map((i) => (
            <button key={i.key} type="button" className={isOn(i.key) ? 'is-on' : ''} aria-current={isOn(i.key) ? 'page' : undefined} onClick={() => go(i.key)} data-testid={i.testId}>{i.label}</button>
          ))}
          <button type="button" onClick={onSignOut} data-testid="signout">Sign out</button>
        </nav>
      </aside>
      <header className="mobile-bar">
        <span className="mobile-bar-mark">MORPHEUS <em>WIRE</em></span>
        <div className="mobile-menu" ref={box}>
          <button type="button" aria-expanded={open} aria-controls="mobile-menu-list" onClick={() => setOpen((o) => !o)} data-testid="mobile-menu">
            {active?.label ?? 'Menu'} <Chevron />
          </button>
          {open ? (
            <nav id="mobile-menu-list" className="mobile-menu-list" aria-label="Account">
              {stat !== undefined ? <p className="mobile-menu-stat"><b>{stat === null ? '—' : stat.toLocaleString()}</b> people signed up</p> : null}
              {items.map((i) => (
                <button key={i.key} type="button" className={isOn(i.key) ? 'is-on' : ''} aria-current={isOn(i.key) ? 'page' : undefined} onClick={() => go(i.key)}>{i.label}</button>
              ))}
              <button type="button" className="is-quiet" onClick={() => { setOpen(false); onSignOut(); }}>Sign out</button>
            </nav>
          ) : null}
        </div>
      </header>
    </>
  );
}
