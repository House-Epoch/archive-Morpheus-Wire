import { useCallback, useEffect, useLayoutEffect, useRef, useState, type FormEvent, type KeyboardEvent, type ReactNode } from 'react';
import { studio, type StudioProject } from './api';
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
  const [error, setError] = useState('');
  const [loadFailed, setLoadFailed] = useState(false);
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

  const load = useCallback(() => {
    setLoadFailed(false);
    studio<{ projects?: StudioProject[] }>(token, '/projects')
      .then(r => setProjects(r.projects ?? [])).catch(() => setLoadFailed(true));
  }, [token]);
  useEffect(() => { load(); }, [load]);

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
      .catch(err => { setError(err.message); setBusy(false); });
  };

  const patch = (id: string, body: { name?: string | null; archived?: boolean }) => {
    setSaving(true); setError('');
    return studio<StudioProject>(token, '/projects/' + encodeURIComponent(id), { method: 'PATCH', body: JSON.stringify(body) })
      .then(updated => { setProjects(all => (all ?? []).map(p => p.project_id === id ? { ...p, ...updated } : p)); return true; })
      .catch(err => { setError(err.message); return false; })
      .finally(() => setSaving(false));
  };

  const q = query.trim().toLowerCase();
  const archivedCount = (projects ?? []).filter(p => p.archived).length;
  const shown = (projects ?? []).filter(p => (showArchived || !p.archived) && (!q || p.name.toLowerCase().includes(q)));
  return (
    <div className="st-shelf-page" data-testid="studio-shelf">
      <div className="st-shelf-head">
        <h1>PROJECTS</h1>
        <div className="st-shelf-tools">
          <label className="st-search"><span className="cc-sr">Find a project</span>
            <input type="search" placeholder="Find a project" value={query} onChange={e => setQuery(e.target.value)} /></label>
          {archivedCount > 0 ? (
            <label className="st-shelf-archived">
              <input type="checkbox" checked={showArchived} onChange={e => setShowArchived(e.target.checked)} data-testid="shelf-show-archived" />
              Show archived ({archivedCount})
            </label>
          ) : null}
          {projects !== null && !projects.length ? null : <button type="button" className="splash-button" onClick={() => setNaming(true)} data-testid="studio-new">New project</button>}
        </div>
      </div>
      {error ? <p role="alert" className="splash-error">{error}</p> : null}
      <section className="st-case" aria-label="Your projects" aria-busy={projects === null && !loadFailed} ref={caseRef}>
        {projects === null && !loadFailed ? (
          <>
            <p className="cc-sr" role="status">Loading projects…</p>
            <div className="st-row" aria-hidden="true">
              {[0, 1, 2].map(i => <div className="st-item" key={i}><div className="st-cover-wrap"><div className="st-tape st-skel" /></div></div>)}
            </div>
          </>
        ) : loadFailed ? (
          <div className="st-empty st-empty-shelf" data-testid="shelf-error">
            <strong>Couldn't load your projects.</strong>
            <p>Check your connection and try again.</p>
            <button type="button" className="splash-button" onClick={load}>Try again</button>
          </div>
        ) : projects !== null && !projects.length && !naming ? (
          <div className="st-empty st-empty-shelf">
            <strong>No projects yet</strong>
            <p>Start a project to see it here.</p>
            <button type="button" className="splash-button" onClick={() => setNaming(true)}>New project</button>
          </div>
        ) : projects !== null && projects.length && !shown.length && !naming ? (
          <p className="st-empty-line">{q ? <>No projects match “{query.trim()}” <button type="button" className="st-clear" onClick={() => setQuery('')}>Clear search</button></> : 'No projects to show.'}</p>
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
