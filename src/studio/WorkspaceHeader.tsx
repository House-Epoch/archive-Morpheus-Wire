import { useEffect, useRef, useState } from 'react';

export type HeaderConversation = { id: string; title: string; workspace_id: string | null; output?: string | null; aspect_ratio?: string | null; media_style?: string | null; style_label?: string | null; scope_label?: string | null };

const OUTPUT_LABELS: Record<string, string> = { film: 'Film', trailer: 'Trailer', social: 'Social', comic: 'Comic', music_video: 'Music video' };
// A look id (media_style_ink_wash) in plain words (Ink wash).
const lookLabel = (value?: string | null) => {
  const words = value ? value.replace(/^media_style_/, '').replace(/[_-]+/g, ' ').trim() : '';
  return words ? words[0].toUpperCase() + words.slice(1) : null;
};
/** A conversation's name: its workspace title once one is set, else its own title (the first chat of a project is "First conversation"). */
export const conversationName = (c: HeaderConversation) => (c.title === 'Legacy conversation' ? 'First conversation' : c.title);

type Setting = { key: string; label: string; value: string | null; set: string; change: string };
/** The workspace settings, each set or not, with what the composer offers to send for each (the person's own words, editable). */
export function workspaceSettings(c: HeaderConversation | null): Setting[] {
  const output = c?.output ? OUTPUT_LABELS[c.output] ?? c.output : null;
  return [
    { key: 'scope', label: 'Scope', value: c?.scope_label || null, set: "Let's set the scope.", change: 'Change the scope.' },
    { key: 'aspect', label: 'Aspect ratio', value: c?.aspect_ratio ?? null, set: "Let's set the aspect ratio.", change: 'Change the aspect ratio.' },
    { key: 'style', label: 'Style', value: lookLabel(c?.media_style) ?? c?.style_label ?? null, set: "Let's set the style.", change: 'Change the style.' },
    { key: 'output', label: 'Output', value: output, set: "Let's choose the output: a film, a trailer or a comic.", change: 'Change the output.' },
  ];
}
// A menu row's second line: what that conversation's workspace holds, in plain words.
const summary = (c: HeaderConversation) => workspaceSettings(c).filter(s => s.value).map(s => s.value).join(', ') || 'No settings yet';

type Props = {
  projectName: string;
  conversations: HeaderConversation[];
  activeId: string;
  switchable: boolean;
  disabled: boolean;
  onSelect: (id: string) => void;
  onNew: () => void;
  onAsk: (text: string) => void;
};

/**
 * The chat's header (EJ 2026-10-25): the project, then the conversation as a menu (each conversation is one workspace on the same
 * story and graph), and under it the workspace slate: scope, aspect ratio, style and output. A setting that lands lights the tab
 * underline and glows once, so the person sees it set; any cell puts a request for that setting in the composer.
 */
export function WorkspaceHeader({ projectName, conversations, activeId, switchable, disabled, onSelect, onNew, onAsk }: Props) {
  const active = conversations.find(c => c.id === activeId) ?? null;
  const [open, setOpen] = useState(false);
  const wrap = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLDivElement>(null);
  const settings = workspaceSettings(active);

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
                <span className="st-ws-item-text"><b>{conversationName(c)}</b><small>{summary(c)}</small></span>
                {c.id === activeId ? <svg className="st-ws-tick" viewBox="0 0 24 24" aria-hidden="true"><path d="m5 12 5 5 9-10" /></svg> : null}
              </button>
            ))}
            <button type="button" role="menuitem" className="st-ws-new" data-testid="studio-new-conversation-open" onClick={() => { setOpen(false); onNew(); }}>
              <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 5v14M5 12h14" /></svg>New conversation
            </button>
          </div>
        ) : null}
      </div>
      <ul className="st-ws-slate" aria-label="Workspace settings" data-testid="studio-workspace-settings">
        {settings.map(s => (
          <li key={s.key}>
            <button type="button" className={'st-ws-cell' + (s.value ? ' is-set' : '') + (fresh.includes(s.key) ? ' is-fresh' : '')} disabled={disabled}
              aria-label={s.value ? `${s.label}: ${s.value}. Ask to change it` : `${s.label}: not set. Ask to set it`}
              onClick={() => onAsk(s.value ? s.change : s.set)}>
              <span className="st-ws-label">{s.label}</span>
              <span className="st-ws-value">{s.value ?? 'Not set'}</span>
            </button>
          </li>
        ))}
      </ul>
    </header>
  );
}
