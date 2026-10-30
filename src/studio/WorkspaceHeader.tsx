import { useEffect, useRef, useState } from 'react';
import { workspaceSettings, workspaceSummary, type HeaderConversation } from './workspace-settings';

export type { HeaderConversation } from './workspace-settings';
/** A conversation's name: its workspace title once one is set, else its own title (the first chat of a project is "First conversation"). */
export const conversationName = (c: HeaderConversation) => (c.title === 'Legacy conversation' ? 'First conversation' : c.title);

/** The style reference sheet as the Studio delivers it (GET /studio-api/projects/:id/style-reference): a short-lived link and the look in words. */
export type StyleReference = { url: string | null; style_line: string | null };
type Sheet = { state: 'loading' } | { state: 'ready'; ref: StyleReference } | { state: 'failed' };

type Props = {
  projectName: string;
  conversations: HeaderConversation[];
  activeId: string;
  switchable: boolean;
  disabled: boolean;
  onSelect: (id: string) => void;
  onNew: () => void;
  onAsk: (text: string) => void;
  loadStyleReference: () => Promise<StyleReference>;
};

/**
 * The chat's header (EJ 2026-10-25): the project, then the conversation as a menu (each conversation is one workspace on the same
 * story and graph), and under it the workspace slate: scope, aspect ratio, style and output. A setting that lands lights the tab
 * underline and glows once, so the person sees it set; any cell puts a request for that setting in the composer. Once a style
 * reference sheet is set, the Style cell opens it (the 16:9 sheet and the look in words) with Change the style under it (Nik 2026-10-30).
 */
export function WorkspaceHeader({ projectName, conversations, activeId, switchable, disabled, onSelect, onNew, onAsk, loadStyleReference }: Props) {
  const active = conversations.find(c => c.id === activeId) ?? null;
  const [open, setOpen] = useState(false);
  const wrap = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLDivElement>(null);
  const settings = workspaceSettings(active);
  const [sheet, setSheet] = useState<Sheet | null>(null);
  const slate = useRef<HTMLDivElement>(null);
  const styleCell = useRef<HTMLButtonElement>(null);
  const closeSheet = () => { setSheet(null); styleCell.current?.focus(); };
  const openSheet = () => {
    setSheet({ state: 'loading' });
    loadStyleReference().then(ref => setSheet(s => s && { state: 'ready', ref }), () => setSheet(s => s && { state: 'failed' }));
  };

  // A setting that goes from open to set in the same conversation glows once (motion that answers what changed).
  const seen = useRef<{ id: string; values: Record<string, string | null> }>({ id: '', values: {} });
  const [fresh, setFresh] = useState<string[]>([]);
  useEffect(() => {
    const values = Object.fromEntries(settings.map(s => [s.key, s.value]));
    const before = seen.current;
    const landed = before.id === activeId ? settings.filter(s => s.value && s.value !== before.values[s.key]).map(s => s.key) : [];
    seen.current = { id: activeId, values };
    if (!landed.length) return;
    setFresh(landed);
    const t = setTimeout(() => setFresh([]), 1800);
    return () => clearTimeout(t);
  }, [activeId, settings.map(s => s.value).join('|')]);

  useEffect(() => {
    if (!open) return;
    (menu.current?.querySelector<HTMLButtonElement>('[aria-checked="true"]') ?? menu.current?.querySelector<HTMLButtonElement>('[role="menuitemradio"]'))?.focus();
    const key = (e: KeyboardEvent) => { if (e.key === 'Escape') { setOpen(false); button.current?.focus(); } };
    const down = (e: MouseEvent) => { if (wrap.current && !wrap.current.contains(e.target as Node)) setOpen(false); };
    document.addEventListener('keydown', key);
    document.addEventListener('mousedown', down);
    return () => { document.removeEventListener('keydown', key); document.removeEventListener('mousedown', down); };
  }, [open]);
  useEffect(() => { if (disabled) setOpen(false); }, [disabled]);
  useEffect(() => {
    if (!sheet) return;
    const key = (e: KeyboardEvent) => { if (e.key === 'Escape') closeSheet(); };
    const down = (e: MouseEvent) => { if (slate.current && !slate.current.contains(e.target as Node)) setSheet(null); };
    document.addEventListener('keydown', key);
    document.addEventListener('mousedown', down);
    return () => { document.removeEventListener('keydown', key); document.removeEventListener('mousedown', down); };
  }, [Boolean(sheet)]);
  // Another conversation, or a look that is no longer a sheet, closes it.
  const hasSheet = settings.some(s => s.sheet);
  useEffect(() => { setSheet(null); }, [activeId, hasSheet]);

  const pick = (id: string) => { setOpen(false); button.current?.focus(); if (id !== activeId) onSelect(id); };
  const title = active ? conversationName(active) : 'Chat';

  return (
    <header className="st-chat-head st-ws-head">
      <div className="st-ws-crumbs" ref={wrap}>
        {projectName ? <span className="st-ws-project" title={projectName}>{projectName}</span>
          : <><span className="st-skel-name" aria-hidden="true" /><span className="st-sr-only" role="status">Loading project name</span></>}
        <span className="st-ws-sep" aria-hidden="true">/</span>
        {switchable ? (
          <button type="button" ref={button} className="st-ws-switch" aria-haspopup="menu" aria-expanded={open} disabled={disabled}
            data-testid="studio-conversation-select" title={title} onClick={() => setOpen(o => !o)}>
            <span className="st-ws-name">{title}</span>
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m6 9 6 6 6-6" /></svg>
          </button>
        ) : <span className="st-ws-switch is-static"><span className="st-ws-name">{title}</span></span>}
        {open ? (
          <div className="st-popover st-ws-menu" role="menu" aria-label="Conversations" ref={menu} data-testid="studio-conversation-menu"
            onKeyDown={e => {
              if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return;
              e.preventDefault();
              const items = Array.from(e.currentTarget.querySelectorAll<HTMLButtonElement>('[role="menuitemradio"],[role="menuitem"]'));
              const at = items.indexOf(document.activeElement as HTMLButtonElement);
              items[(at + (e.key === 'ArrowDown' ? 1 : items.length - 1)) % items.length]?.focus();
            }}>
            <p className="st-ws-menu-note">Same story and graph; each conversation keeps its own settings.</p>
            {conversations.map(c => (
              <button key={c.id} type="button" role="menuitemradio" aria-checked={c.id === activeId} className={'st-ws-item' + (c.id === activeId ? ' is-chosen' : '')}
                onClick={() => pick(c.id)}>
                <span className="st-ws-item-text"><b>{conversationName(c)}</b><small>{workspaceSummary(c)}</small></span>
                {c.id === activeId ? <svg className="st-ws-tick" viewBox="0 0 24 24" aria-hidden="true"><path d="m5 12 5 5 9-10" /></svg> : null}
              </button>
            ))}
            <button type="button" role="menuitem" className="st-ws-new" data-testid="studio-new-conversation-open" onClick={() => { setOpen(false); onNew(); }}>
              <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 5v14M5 12h14" /></svg>New conversation
            </button>
          </div>
        ) : null}
      </div>
      <div className="st-ws-slate-wrap" ref={slate}>
        <ul className="st-ws-slate" aria-label="Workspace settings" data-testid="studio-workspace-settings">
          {settings.map(s => (
            <li key={s.key}>
              <button type="button" ref={s.sheet ? styleCell : undefined} className={'st-ws-cell' + (s.value ? ' is-set' : '') + (fresh.includes(s.key) ? ' is-fresh' : '')} disabled={disabled}
                aria-label={s.sheet ? `${s.label}: ${s.value}. Show the style reference` : s.value ? `${s.label}: ${s.value}. Ask to change it` : `${s.label}: not set. Ask to set it`}
                {...(s.sheet ? { 'aria-haspopup': 'dialog' as const, 'aria-expanded': Boolean(sheet) } : {})}
                onClick={() => s.sheet ? (sheet ? closeSheet() : openSheet()) : onAsk(s.value ? s.change : s.set)}>
                <span className="st-ws-label">{s.label}</span>
                <span className="st-ws-value">{s.value ?? 'Not set'}</span>
              </button>
            </li>
          ))}
        </ul>
        {sheet ? (
          <div className="st-popover st-ws-sheet" role="dialog" aria-label="Style reference" data-testid="studio-style-reference">
            {sheet.state === 'loading' ? <div className="st-ws-sheet-frame is-loading" role="status"><span className="st-sr-only">Loading the style reference</span></div>
              : sheet.state === 'failed' ? <p className="st-ws-sheet-note">The style reference could not be loaded. Try again in a moment.</p>
              : <>
                {sheet.ref.url ? <div className="st-ws-sheet-frame"><img src={sheet.ref.url} alt="Style reference sheet" /></div>
                  : <p className="st-ws-sheet-note">The style reference sheet is not ready yet.</p>}
                {sheet.ref.style_line ? <p className="st-ws-sheet-line">{sheet.ref.style_line}</p> : null}
              </>}
            <button type="button" className="st-ws-new" onClick={() => { setSheet(null); onAsk(settings.find(s => s.sheet)?.change ?? 'Change the style.'); }}>Change the style</button>
          </div>
        ) : null}
      </div>
    </header>
  );
}
