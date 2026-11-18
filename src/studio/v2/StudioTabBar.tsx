import { useEffect, useRef, useState, type KeyboardEvent } from 'react';
import type { ProjectDestination } from './resolveProjectLocation.mjs';
import type { InvolvementMode, ProjectLocationAction } from './projectLocationState.mjs';
import './clean.css';

/**
 * The project's one row of tabs (Studio IA cleanup, 2026-11-18). Each tab is a view of the project; the Morpheus chat beside it
 * runs the work. Everything that used to sit in two more rows (involvement, activity, technical details, keys) is one settings menu.
 */
export type StudioTab = Exclude<ProjectDestination, 'delivery'>;

export const STUDIO_TABS: ReadonlyArray<{ id: StudioTab; label: string; title: string }> = [
  { id: 'overview', label: 'Overview', title: 'Where the project stands and what comes next' },
  { id: 'story', label: 'Story', title: 'Scenes, beats, lines and timing' },
  { id: 'graph', label: 'Graph', title: 'The story graph' },
  { id: 'scenes', label: 'Previs', title: 'Cameras and blocking for each beat' },
  { id: 'references', label: 'Look', title: 'Cast, places, props and style' },
  { id: 'production', label: 'Output', title: 'Edit, generate and deliver an output' },
];

/** The tab a destination belongs to: Delivery lives inside Output. */
export const tabOf = (destination: string): StudioTab => (destination === 'delivery' ? 'production' : (STUDIO_TABS.some(t => t.id === destination) ? destination as StudioTab : 'overview'));

const INVOLVEMENT: ReadonlyArray<{ id: InvolvementMode; label: string; hint: string }> = [
  { id: 'delegate', label: 'Delegate', hint: 'Morpheus runs the work; manual controls stay folded away.' },
  { id: 'collaborate', label: 'Collaborate', hint: 'Morpheus runs the work and checks in at each decision.' },
  { id: 'hands_on', label: 'Hands-on', hint: 'Manual controls open on every tab.' },
];

type Props = {
  destination: string;
  involvement: InvolvementMode;
  activityOpen: boolean;
  detailsOpen: boolean;
  vaultOpen: boolean;
  onToggleVault: () => void;
  dispatch: (action: ProjectLocationAction) => void;
};

export function StudioTabBar({ destination, involvement, activityOpen, detailsOpen, vaultOpen, onToggleVault, dispatch }: Props) {
  const active = tabOf(destination);
  const row = useRef<HTMLDivElement>(null);
  const [menu, setMenu] = useState(false);
  const wrap = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!menu) return;
    const close = (e: MouseEvent) => { if (!wrap.current?.contains(e.target as Node)) setMenu(false); };
    const esc = (e: globalThis.KeyboardEvent) => { if (e.key === 'Escape') setMenu(false); };
    document.addEventListener('mousedown', close);
    document.addEventListener('keydown', esc);
    return () => { document.removeEventListener('mousedown', close); document.removeEventListener('keydown', esc); };
  }, [menu]);
  const go = (id: StudioTab) => dispatch({ type: 'SELECT_DESTINATION', destination: id });
  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    const i = STUDIO_TABS.findIndex(t => t.id === active);
    const next = e.key === 'ArrowRight' ? (i + 1) % STUDIO_TABS.length : e.key === 'ArrowLeft' ? (i - 1 + STUDIO_TABS.length) % STUDIO_TABS.length
      : e.key === 'Home' ? 0 : e.key === 'End' ? STUDIO_TABS.length - 1 : -1;
    if (next < 0) return;
    e.preventDefault();
    go(STUDIO_TABS[next].id);
    row.current?.querySelectorAll<HTMLButtonElement>('[role="tab"]')[next]?.focus();
  };
  return (
    <header className="mw-tabbar" data-testid="v2-ia-bar">
      <div ref={row} className="st-tabs mw-tabs" role="tablist" aria-label="Project views" onKeyDown={onKeyDown}>
        {STUDIO_TABS.map(t => (
          <button key={t.id} type="button" role="tab" id={'dest-tab-' + t.id} data-testid={'dest-tab-' + t.id}
            aria-selected={active === t.id} aria-controls="mw-view" tabIndex={active === t.id ? 0 : -1} title={t.title}
            onClick={() => go(t.id)}>
            {t.label}
          </button>
        ))}
      </div>
      <div className="mw-settings" ref={wrap}>
        <button type="button" className="mw-icon-btn" aria-haspopup="true" aria-expanded={menu} aria-label="Project settings" title="Project settings"
          data-testid="v2-settings-toggle" onClick={() => setMenu(m => !m)}>
          <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="3" /><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z" /></svg>
        </button>
        {menu ? (
          <div className="mw-menu" role="menu" aria-label="Project settings">
            <p className="mw-menu-label">How involved you are</p>
            <div role="radiogroup" aria-label="Creative involvement" className="mw-menu-group">
              {INVOLVEMENT.map(m => (
                <button key={m.id} type="button" role="radio" aria-checked={involvement === m.id} data-testid={'involvement-' + m.id}
                  className={'mw-menu-item' + (involvement === m.id ? ' is-on' : '')} onClick={() => dispatch({ type: 'SET_INVOLVEMENT', involvement: m.id })}>
                  <span>{m.label}</span><small>{m.hint}</small>
                </button>
              ))}
            </div>
            <hr />
            <button type="button" role="menuitemcheckbox" aria-checked={vaultOpen} className="mw-menu-item" data-testid="v2-vault-toggle" onClick={() => { onToggleVault(); setMenu(false); }}>
              <span>Connections &amp; keys</span>
            </button>
            <button type="button" role="menuitemcheckbox" aria-checked={activityOpen} className="mw-menu-item" data-testid="v2-activity-toggle" onClick={() => { dispatch({ type: 'TOGGLE_ACTIVITY' }); setMenu(false); }}>
              <span>Activity</span>
            </button>
            <button type="button" role="menuitemcheckbox" aria-checked={detailsOpen} className="mw-menu-item" data-testid="v2-details-toggle" onClick={() => { dispatch({ type: 'TOGGLE_DETAILS' }); setMenu(false); }}>
              <span>Technical details</span>
            </button>
          </div>
        ) : null}
      </div>
    </header>
  );
}
