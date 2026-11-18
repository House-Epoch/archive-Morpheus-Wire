import { useEffect, useRef, useState } from 'react';
import { TabList } from '../../design';
import type { ProjectDestination } from './resolveProjectLocation.mjs';
import type { InvolvementMode, ProjectLocationAction } from './projectLocationState.mjs';
import './clean.css';

/**
 * The project's destinations (PLAN-022 information architecture): Overview, Story, Scenes, References, Production, Delivery.
 * Activity and Details are progressive disclosures beside them; Connections & Keys sits under account settings.
 */
export const STUDIO_TABS: ReadonlyArray<{ id: ProjectDestination; label: string }> = [
  { id: 'overview', label: 'Overview' },
  { id: 'story', label: 'Story' },
  { id: 'scenes', label: 'Scenes' },
  { id: 'references', label: 'References' },
  { id: 'production', label: 'Production' },
  { id: 'delivery', label: 'Delivery' },
];

/** The tab a destination belongs to (the activity route opens on Overview with Activity disclosed). */
export const tabOf = (destination: string): ProjectDestination =>
  (STUDIO_TABS.some(t => t.id === destination) ? destination as ProjectDestination : 'overview');

type Props = {
  destination: string;
  activityOpen: boolean;
  detailsOpen: boolean;
  vaultOpen: boolean;
  onToggleVault: () => void;
  dispatch: (action: ProjectLocationAction) => void;
};

export function StudioTabBar({ destination, activityOpen, detailsOpen, vaultOpen, onToggleVault, dispatch }: Props) {
  const active = tabOf(destination);
  const [menu, setMenu] = useState(false);
  const wrap = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!menu) return;
    const close = (e: MouseEvent) => { if (!wrap.current?.contains(e.target as Node)) setMenu(false); };
    const esc = (e: globalThis.KeyboardEvent) => { if (e.key === 'Escape') { setMenu(false); trigger.current?.focus(); } };
    document.addEventListener('mousedown', close);
    document.addEventListener('keydown', esc);
    return () => { document.removeEventListener('mousedown', close); document.removeEventListener('keydown', esc); };
  }, [menu]);
  const go = (id: ProjectDestination) => dispatch({ type: 'SELECT_DESTINATION', destination: id });
  return (
    <header className="mw-tabbar" data-testid="v2-ia-bar">
      <nav className="mw-tabnav" aria-label="Project destinations">
        <TabList items={STUDIO_TABS} value={active} onChange={go} prefix="dest-tab-" testIdPrefix="dest-tab-" label="Project destinations"
          className="st-tabs mw-tabs" controls={() => 'mw-view'} />
      </nav>
      <div className="mw-bar-tools">
        <button type="button" className={'mw-disclose' + (activityOpen ? ' is-on' : '')} aria-expanded={activityOpen} aria-controls="mw-activity"
          data-testid="v2-activity-toggle" onClick={() => dispatch({ type: 'TOGGLE_ACTIVITY' })}>Activity</button>
        <button type="button" className={'mw-disclose' + (detailsOpen ? ' is-on' : '')} aria-expanded={detailsOpen} aria-controls="mw-details"
          data-testid="v2-details-toggle" onClick={() => dispatch({ type: 'TOGGLE_DETAILS' })}>Details</button>
        <div className="mw-settings" ref={wrap}>
          <button ref={trigger} type="button" className="mw-icon-btn" aria-haspopup="menu" aria-expanded={menu} aria-label="Settings" title="Settings"
            data-testid="v2-settings-toggle" onClick={() => setMenu(m => !m)}>
            <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="3" /><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z" /></svg>
          </button>
          {menu ? (
            <div className="mw-menu" role="menu" aria-label="Settings">
              <button type="button" role="menuitemcheckbox" aria-checked={vaultOpen} className="mw-menu-item" data-testid="v2-vault-toggle"
                onClick={() => { onToggleVault(); setMenu(false); }}>
                <span>Connections &amp; Keys</span>
              </button>
            </div>
          ) : null}
        </div>
      </div>
    </header>
  );
}

const INVOLVEMENT: ReadonlyArray<{ id: InvolvementMode; label: string; tip: string }> = [
  { id: 'hands_on', label: 'Hands-on', tip: 'Manual controls open' },
  { id: 'collaborate', label: 'Collaborate', tip: 'Morpheus asks at each decision' },
  { id: 'delegate', label: 'Delegate', tip: 'Morpheus runs the steps' },
];

/** Hands-on / Collaborate / Delegate, beside the chat: creative involvement only, never authorization. */
export function InvolvementControl({ value, dispatch }: { value: InvolvementMode; dispatch: (action: ProjectLocationAction) => void }) {
  return (
    <div className="mw-seg mw-involve" role="radiogroup" aria-label="Involvement">
      {INVOLVEMENT.map(m => (
        <button key={m.id} type="button" role="radio" aria-checked={value === m.id} title={m.tip} data-testid={'involvement-' + m.id}
          className={value === m.id ? 'is-on' : ''} onClick={() => dispatch({ type: 'SET_INVOLVEMENT', involvement: m.id })}>
          {m.label}
        </button>
      ))}
    </div>
  );
}
