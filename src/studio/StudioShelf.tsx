import { useCallback, useEffect, useLayoutEffect, useRef, useState, type FormEvent, type KeyboardEvent, type ReactNode } from 'react';
import { refOf, studio, type StudioProject } from './api';
import { Countdown, RefNote } from './ChatMessage';
import './shelf.css';

/** Optional fields the project data may carry; read defensively because the type does not promise them. */
function extra(p: StudioProject, keys: string[]): unknown {
  const r = p as unknown as Record<string, unknown>;
  for (const k of keys) if (r[k] !== undefined && r[k] !== null && r[k] !== '') return r[k];
  return undefined;
}
/** A direct https cover or latest-image address already present in the project data, if any. */
function directCover(p: StudioProject): string | null {
  const v = extra(p, ['cover_url', 'latest_image_url', 'image_url', 'thumbnail_url']);
  return typeof v === 'string' && /^https:\/\//.test(v) ? v : null;
}
/** One project's 2:3 cover, delivered from Morpheus Wire; until it has one, its title stands in. */
function Cover({ token, project }: { token: string; project: StudioProject }) {
  const direct = directCover(project);
  const [src, setSrc] = useState<string | null>(direct);
  useEffect(() => {
    setSrc(direct);
    if (direct || !project.cover_media_id) return;
    let live = true;
    studio<{ url: string | null }>(token, '/projects/' + encodeURIComponent(project.project_id) + '/cover')
      .then(r => { if (live) setSrc(r.url && /^https:\/\//.test(r.url) ? r.url : null); }).catch(() => undefined);
    return () => { live = false; };
  }, [token, project.project_id, project.cover_media_id, direct]);
  const title = <span className="st-cover-title">{project.name}</span>;
  return src
    ? <><img src={src} alt="" loading="lazy" /><span className="st-cover-strip" aria-hidden="true">{title}</span></>
    : <span className="st-standin" aria-hidden="true" style={{ background: tint(project.project_id + '|' + project.name) }}>{title}</span>;
}

/** A dark, desaturated gradient whose hue comes from a well-mixed hash of the project's name and id. */
function tint(key: string): string {
  let h = 2166136261;
  for (const c of key) h = Math.imul(h ^ c.charCodeAt(0), 16777619) >>> 0;
  h ^= h >>> 16; h = Math.imul(h, 2246822507) >>> 0; h ^= h >>> 13; h = Math.imul(h, 3266489909) >>> 0; h ^= h >>> 16;
  const hue = (h >>> 0) % 360;
  const spread = 20 + ((h >>> 9) % 40);
  return `radial-gradient(80% 60% at 30% 25%, hsl(${hue} 50% 26%) 0%, hsl(${(hue + spread) % 360} 44% 16%) 60%, hsl(${hue} 40% 10%) 100%)`;
}
type SortKey = 'added' | 'opened' | 'az' | 'za';
const SORTS: { value: SortKey; label: string }[] = [
  { value: 'added', label: 'Recently added' }, { value: 'opened', label: 'Recently opened' },
  { value: 'az', label: 'Name A–Z' }, { value: 'za', label: 'Name Z–A' },
];
const SORT_KEY = 'studio.shelf.sort';
function readSort(): SortKey {
  try { const v = localStorage.getItem(SORT_KEY); return SORTS.some(s => s.value === v) ? v as SortKey : 'added'; } catch { return 'added'; }
}
/** Ranks every project by how recently it was added (higher = newer), tolerating missing backend fields. */
function addedOrder(all: StudioProject[]): Map<string, number> {
  const idx = new Map(all.map((p, i) => [p.project_id, i]));
  const stamp = (p: StudioProject) => (p.created_at ? Date.parse(p.created_at) : NaN);
  const ranked = all.every(p => typeof p.added_rank === 'number');
  const dated = all.every(p => !Number.isNaN(stamp(p)));
  const sorted = [...all].sort((a, b) =>
    ranked ? (b.added_rank as number) - (a.added_rank as number)
      : dated ? (stamp(b) - stamp(a)) || (idx.get(b.project_id)! - idx.get(a.project_id)!)
        : idx.get(b.project_id)! - idx.get(a.project_id)!);
  return new Map(sorted.map((p, i) => [p.project_id, i]));
}
function sortProjects(list: StudioProject[], all: StudioProject[], sort: SortKey): StudioProject[] {
  const order = addedOrder(all);
  const added = (a: StudioProject, b: StudioProject) => (order.get(a.project_id) ?? 0) - (order.get(b.project_id) ?? 0);
  const opened = (p: StudioProject) => (p.opened_at ? Date.parse(p.opened_at) : NaN);
  const name = (a: StudioProject, b: StudioProject) => a.name.localeCompare(b.name, undefined, { numeric: true, sensitivity: 'base' });
  return [...list].sort((a, b) => {
    if (sort === 'az') return name(a, b) || added(a, b);
    if (sort === 'za') return name(b, a) || added(a, b);
    if (sort === 'opened') {
      const oa = opened(a), ob = opened(b);
      if (!Number.isNaN(oa) && !Number.isNaN(ob)) return (ob - oa) || added(a, b);
      if (!Number.isNaN(oa)) return -1;
      if (!Number.isNaN(ob)) return 1;
    }
    return added(a, b);
  });
}
/** A quiet "Sort <value>" trigger with a small opaque menu; keyboard operable. */
function SortControl({ value, onChange, disabled }: { value: SortKey; onChange: (v: SortKey) => void; disabled?: boolean }) {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const items = useRef<(HTMLButtonElement | null)[]>([]);
  const current = SORTS.find(s => s.value === value) ?? SORTS[0];
  useEffect(() => {
    if (!open) return;
    items.current[SORTS.findIndex(s => s.value === value)]?.focus();
    const away = (e: MouseEvent) => { if (!root.current?.contains(e.target as Node)) setOpen(false); };
    document.addEventListener('mousedown', away);
    return () => document.removeEventListener('mousedown', away);
  }, [open, value]);
  const close = () => { setOpen(false); trigger.current?.focus(); };
  const triggerKey = (e: KeyboardEvent) => { if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); setOpen(true); } };
  const menuKey = (e: KeyboardEvent) => {
    const i = items.current.findIndex(el => el === document.activeElement);
    const go = (n: number) => { e.preventDefault(); items.current[(n + SORTS.length) % SORTS.length]?.focus(); };
    if (e.key === 'ArrowDown') go(i + 1);
    else if (e.key === 'ArrowUp') go(i - 1);
    else if (e.key === 'Home') go(0);
    else if (e.key === 'End') go(SORTS.length - 1);
    else if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close(); }
    else if (e.key === 'Tab') setOpen(false);
  };
  return (
    <div className="st-sort" ref={root}>
      <button type="button" ref={trigger} className="st-sort-btn" aria-haspopup="menu" aria-expanded={open} disabled={disabled} data-testid="shelf-sort"
        onClick={() => setOpen(o => !o)} onKeyDown={triggerKey}>
        <span className="st-sort-label">Sort</span><span className="st-sort-value">{current.label}</span>
        <svg className="st-sort-chev" width="10" height="10" viewBox="0 0 10 10" aria-hidden="true"><path d="M2 3.5 5 6.5 8 3.5" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round" /></svg>
      </button>
      {open ? (
        <div className="st-sort-menu" role="menu" aria-label="Sort projects" onKeyDown={menuKey}>
          {SORTS.map((s, i) => (
            <button type="button" key={s.value} role="menuitemradio" aria-checked={s.value === value} ref={el => { items.current[i] = el; }}
              data-testid={'shelf-sort-' + s.value} onClick={() => { onChange(s.value); close(); }}>
              <span className="st-sort-check" aria-hidden="true">{s.value === value ? '✓' : ''}</span>{s.label}
            </button>
          ))}
        </div>
      ) : null}
    </div>
  );
}
/** A tape's label while it is being renamed: Save, Cancel, Escape, or back to the original name. */
function RenameForm({ project, busy, onSave, onCancel }: { project: StudioProject; busy: boolean; onSave: (name: string | null) => void; onCancel: () => void }) {
  const [value, setValue] = useState(project.name);
  const submit = (e: FormEvent) => { e.preventDefault(); if (value.trim()) onSave(value.trim()); };
  const key = (e: KeyboardEvent) => { if (e.key === 'Escape') { e.stopPropagation(); onCancel(); } };
  return (
    <form className="st-rename" onSubmit={submit} onKeyDown={key}>
      <input autoFocus maxLength={120} value={value} onChange={e => setValue(e.target.value)} aria-label={'New name for ' + project.name} data-testid={'tape-rename-input-' + project.project_id} />
      <div className="st-rename-row">
        <button type="submit" disabled={busy || !value.trim()}>Save</button>
        <button type="button" onClick={onCancel} disabled={busy}>Cancel</button>
        {project.source_name && project.name !== project.source_name ? <button type="button" onClick={() => onSave(null)} disabled={busy}>Use original name</button> : null}
      </div>
    </form>
  );
}

/** Project select: every project is a tape on a glass shelf, its title set on the cover. */
export function StudioShelf({ token, onOpen }: { token: string; onOpen: (id: string) => void }) {
  const [projects, setProjects] = useState<StudioProject[] | null>(null);
  const [error, setErr] = useState('');
  const [errorRef, setErrorRef] = useState<string | null>(null);
  // Every error on the shelf goes through here, so a ref never outlives the message it belongs to.
  const setError = (text: string, ref?: string | null) => { setErr(text); setErrorRef(ref ?? null); };
  const [loadFailed, setLoadFailed] = useState(false);
  const [loadRef, setLoadRef] = useState<string | null>(null);
  const [retrying, setRetrying] = useState(false);
  const [failures, setFailures] = useState(0);
  const [retryAt, setRetryAt] = useState<number | null>(null);
  const [cols, setCols] = useState(0);
  const caseRef = useRef<HTMLElement>(null);
  const [query, setQuery] = useState('');
  const [naming, setNaming] = useState(false);
  const [name, setName] = useState('');
  const [busy, setBusy] = useState(false);
  const [showArchived, setShowArchived] = useState(false);
  const [menu, setMenu] = useState<string | null>(null);
  const [renaming, setRenaming] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [sort, setSort] = useState<SortKey>(readSort);

  const load = useCallback(() => {
    setRetrying(true);
    studio<{ projects?: StudioProject[] }>(token, '/projects')
      .then(r => { setProjects(r.projects ?? []); setLoadFailed(false); setLoadRef(null); setFailures(0); })
      .catch(e => { setLoadFailed(true); setLoadRef(refOf(e)); setFailures(n => n + 1); })
      .finally(() => setRetrying(false));
  }, [token]);
  useEffect(() => { load(); }, [load]);
  // After a failed load, try again on its own: 3 s, then doubling to 30 s. A manual try pauses the wait.
  useEffect(() => {
    if (!failures || retrying) { setRetryAt(null); return; }
    const wait = Math.min(3000 * 2 ** (failures - 1), 30000);
    setRetryAt(Date.now() + wait);
    const t = setTimeout(load, wait);
    return () => clearTimeout(t);
  }, [failures, retrying, load]);

  // Planks are drawn per row, so rows are chunked by the number of columns the grid really has.
  useLayoutEffect(() => {
    const el = caseRef.current;
    if (!el) return;
    const measure = () => {
      const row = el.querySelector('.st-row');
      if (!row) return;
      const n = getComputedStyle(row).gridTemplateColumns.split(' ').filter(Boolean).length;
      if (n > 0) setCols(c => c === n ? c : n);
    };
    measure();
    if (typeof ResizeObserver === 'undefined') return;
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  });

  useEffect(() => {
    if (!menu) return;
    const away = (e: MouseEvent) => { if (!(e.target as Element | null)?.closest('[data-menu-root]')) setMenu(null); };
    const esc = (e: globalThis.KeyboardEvent) => { if (e.key === 'Escape') setMenu(null); };
    document.addEventListener('mousedown', away);
    document.addEventListener('keydown', esc);
    return () => { document.removeEventListener('mousedown', away); document.removeEventListener('keydown', esc); };
  }, [menu]);

  const create = (e: FormEvent) => {
    e.preventDefault();
    setBusy(true); setError('');
    studio<{ project_id?: string }>(token, '/projects', { method: 'POST', body: JSON.stringify({ name: name.trim() }) })
      .then(r => { if (!r.project_id) throw Error('The project was not created.'); onOpen(r.project_id); })
      .catch(err => { setError(err.message, refOf(err)); setBusy(false); });
  };

  const patch = (id: string, body: { name?: string | null; archived?: boolean }) => {
    setSaving(true); setError('');
    return studio<StudioProject>(token, '/projects/' + encodeURIComponent(id), { method: 'PATCH', body: JSON.stringify(body) })
      .then(updated => { setProjects(all => (all ?? []).map(p => p.project_id === id ? { ...p, ...updated } : p)); return true; })
      .catch(err => { setError(err.message, refOf(err)); return false; })
      .finally(() => setSaving(false));
  };

  const q = query.trim().toLowerCase();
  const archivedCount = (projects ?? []).filter(p => p.archived).length;
  const shown = sortProjects((projects ?? []).filter(p => (showArchived || !p.archived) && (!q || p.name.toLowerCase().includes(q))), projects ?? [], sort);
  const chooseSort = (v: SortKey) => { setSort(v); try { localStorage.setItem(SORT_KEY, v); } catch { /* storage unavailable */ } };
  const loading = projects === null && !loadFailed;
  const hasTools = loading || loadFailed || (projects !== null && projects.length > 0 && !loadFailed);
  return (
    <div className="st-shelf-page" data-testid="studio-shelf">
      <div className="st-shelf-head">
        <h1>PROJECTS</h1>
        {hasTools ? (
          <div className="st-shelf-tools">
            <SortControl value={sort} onChange={chooseSort} disabled={loading || loadFailed} />
            <label className="st-search"><span className="cc-sr">Find a project</span>
              <input type="search" placeholder="Find a project" value={query} disabled={loading || loadFailed} onChange={e => setQuery(e.target.value)} /></label>
            {archivedCount > 0 ? (
              <button type="button" className="st-shelf-archived" aria-pressed={showArchived} onClick={() => setShowArchived(v => !v)} data-testid="shelf-show-archived">
                {showArchived ? 'Hide' : 'Show'} archived ({archivedCount})
              </button>
            ) : null}
          </div>
        ) : null}
        {projects !== null && !projects.length && !loadFailed ? null : <button type="button" className="splash-button st-shelf-new" disabled={loadFailed} onClick={() => setNaming(true)} data-testid="studio-new">New project</button>}
      </div>
      {error ? <p role="alert" className="splash-error">{error}{errorRef ? <>{' '}<RefNote code={errorRef} /></> : null}</p> : null}
      <section className="st-case" aria-label="Your projects" aria-busy={projects === null && !loadFailed} ref={caseRef}>
        {projects === null && !loadFailed ? (
          <>
            <p className="cc-sr" role="status">Loading projects…</p>
            <div className="st-row" aria-hidden="true">
              {Array.from({ length: cols > 0 ? cols : 3 }, (_, i) => <div className="st-item" key={i}><div className="st-cover-wrap"><div className="st-tape st-skel" /></div></div>)}
              <span className="st-plank" aria-hidden="true" />
            </div>
            <p className="st-loading-line" aria-hidden="true">Loading projects…</p>
          </>
        ) : loadFailed ? (
          <div className="st-empty st-empty-shelf" data-testid="shelf-error" role="alert">
            <strong>Couldn't load your projects</strong>
            <p>Your projects are safe. Check your connection and try again.</p>
            {loadRef ? <RefNote code={loadRef} /> : null}
            {retrying ? <p className="st-retry-line"><span className="st-spin" aria-hidden="true" />Trying…</p>
              : retryAt ? <Countdown at={retryAt} /> : null}
            <button type="button" className="cc-btn-quiet" disabled={retrying} onClick={() => { setFailures(0); load(); }}>Try again</button>
          </div>
        ) : projects !== null && !projects.length && !naming ? (
          <div className="st-empty st-empty-shelf">
            <strong>No projects yet</strong>
            <p>A project holds one story: its script, graph, video and comic.</p>
            <button type="button" className="splash-button" onClick={() => setNaming(true)}>New project</button>
          </div>
        ) : projects !== null && projects.length && !shown.length && !naming ? (
          <div className="st-empty st-empty-shelf" data-testid="shelf-no-results">
            {q ? (
              <>
                <strong>No projects match “{query.trim()}”</strong>
                <p>Try a different name.</p>
                <button type="button" className="splash-button" onClick={() => setQuery('')}>Clear search</button>
              </>
            ) : (
              <>
                <strong>No projects to show</strong>
                <p>Archived projects are hidden.</p>
                <button type="button" className="splash-button" onClick={() => setShowArchived(true)}>Show archived</button>
              </>
            )}
          </div>
        ) : null}
        {projects !== null && !loadFailed ? (() => {
          const cells: ReactNode[] = [];
          if (naming) cells.push(
            <div className="st-item" key="new">
              <div className="st-cover-wrap">
                <form className="st-tape st-new is-form" onSubmit={create}>
                  <label htmlFor="st-new-name">Name</label>
                  <input id="st-new-name" autoFocus maxLength={120} value={name} onChange={e => setName(e.target.value)} placeholder="Untitled" />
                  <button type="submit" className="splash-button" disabled={busy || !name.trim()}>{busy ? 'Creating…' : 'Create'}</button>
                  <button type="button" className="splash-link" onClick={() => setNaming(false)} disabled={busy}>Cancel</button>
                </form>
              </div>
            </div>
          );
          for (const p of shown) cells.push(
            <div className={'st-item' + (p.archived ? ' is-archived' : '')} key={p.project_id}>
              <div className="st-cover-wrap" data-menu-root>
                <button type="button" className="st-tape" title={p.name} onClick={() => onOpen(p.project_id)} aria-label={'Open ' + p.name + (p.archived ? ' (archived)' : '')} data-testid={'tape-' + p.project_id}>
                  <Cover token={token} project={p} />
                  <span className="st-gloss" aria-hidden="true" />
                </button>
                {p.archived ? <span className="st-tag" aria-hidden="true">Archived</span> : null}
                {renaming === p.project_id ? (
                  <RenameForm project={p} busy={saving} onCancel={() => setRenaming(null)}
                    onSave={n => { void patch(p.project_id, { name: n }).then(ok => { if (ok) setRenaming(null); }); }} />
                ) : (
                  <>
                    <button type="button" className="st-label-btn" aria-label={'Options for ' + p.name} aria-haspopup="menu" aria-expanded={menu === p.project_id}
                      onClick={() => setMenu(m => m === p.project_id ? null : p.project_id)} data-testid={'tape-options-' + p.project_id}>⋯</button>
                    {menu === p.project_id ? (
                      <div className="st-menu" role="menu">
                        <button type="button" role="menuitem" autoFocus data-testid={'tape-rename-' + p.project_id} onClick={() => { setMenu(null); setRenaming(p.project_id); }}>Rename</button>
                        <button type="button" role="menuitem" data-testid={'tape-archive-' + p.project_id} onClick={() => { setMenu(null); void patch(p.project_id, { archived: !p.archived }); }}>{p.archived ? 'Unarchive' : 'Archive'}</button>
                      </div>
                    ) : null}
                  </>
                )}
              </div>
            </div>
          );
          const size = cols > 0 ? cols : Math.max(cells.length, 1);
          const rows: ReactNode[][] = [];
          for (let i = 0; i < cells.length; i += size) rows.push(cells.slice(i, i + size));
          return rows.map((r, i) => <div className="st-row" key={i}>{r}<span className="st-plank" aria-hidden="true" /></div>);
        })() : null}
      </section>
    </div>
  );
}
