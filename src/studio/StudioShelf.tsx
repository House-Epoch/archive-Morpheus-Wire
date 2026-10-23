import { useEffect, useState, type FormEvent, type KeyboardEvent } from 'react';
import { studio, type StudioProject } from './api';

/** One project's 2:3 cover, delivered from Morpheus Wire; until it has one, its title stands in. */
function Cover({ token, project }: { token: string; project: StudioProject }) {
  const [src, setSrc] = useState<string | null>(null);
  useEffect(() => {
    setSrc(null);
    if (!project.cover_media_id) return;
    let live = true;
    studio<{ url: string | null }>(token, '/projects/' + encodeURIComponent(project.project_id) + '/cover')
      .then(r => { if (live) setSrc(r.url && /^https:\/\//.test(r.url) ? r.url : null); }).catch(() => undefined);
    return () => { live = false; };
  }, [token, project.project_id, project.cover_media_id]);
  return src ? <img src={src} alt="" loading="lazy" /> : <span className="st-standin">{project.name}</span>;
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

/** Project select: every project is a tape on a glass shelf, its name on a label on the shelf edge. */
export function StudioShelf({ token, onOpen }: { token: string; onOpen: (id: string) => void }) {
  const [projects, setProjects] = useState<StudioProject[] | null>(null);
  const [error, setError] = useState('');
  const [query, setQuery] = useState('');
  const [naming, setNaming] = useState(false);
  const [name, setName] = useState('');
  const [busy, setBusy] = useState(false);
  const [showArchived, setShowArchived] = useState(false);
  const [menu, setMenu] = useState<string | null>(null);
  const [renaming, setRenaming] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    studio<{ projects?: StudioProject[] }>(token, '/projects')
      .then(r => setProjects(r.projects ?? [])).catch(e => setError(e.message));
  }, [token]);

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
        <div>
          <h1>STUDIO</h1>
          <p>Pick a tape.</p>
        </div>
        <div className="st-shelf-tools">
          <label className="st-search"><span className="cc-sr">Find a project</span>
            <input type="search" placeholder="Find a project" value={query} onChange={e => setQuery(e.target.value)} /></label>
          <label className="st-shelf-archived">
            <input type="checkbox" checked={showArchived} onChange={e => setShowArchived(e.target.checked)} data-testid="shelf-show-archived" />
            Show archived ({archivedCount})
          </label>
          <button type="button" className="splash-button" onClick={() => setNaming(true)} data-testid="studio-new">New project</button>
        </div>
      </div>
      {error ? <p role="alert" className="splash-error">{error}</p> : null}
      {projects === null && !error ? <p role="status" className="splash-hint">Reading your projects…</p> : null}
      <section className="st-case" aria-label="Your projects">
        <div className="st-row">
          <div className="st-item">
            {naming ? (
              <form className="st-tape st-new is-form" onSubmit={create}>
                <label htmlFor="st-new-name">Name</label>
                <input id="st-new-name" autoFocus maxLength={120} value={name} onChange={e => setName(e.target.value)} placeholder="Untitled" />
                <button type="submit" className="splash-button" disabled={busy || !name.trim()}>{busy ? 'Creating…' : 'Create'}</button>
                <button type="button" className="splash-link" onClick={() => setNaming(false)} disabled={busy}>Cancel</button>
              </form>
            ) : (
              <button type="button" className="st-tape st-new" onClick={() => setNaming(true)}>
                <span aria-hidden="true">+</span>New blank project
              </button>
            )}
            <div className="st-label is-empty" aria-hidden="true" />
          </div>
          {shown.map(p => (
            <div className={'st-item' + (p.archived ? ' is-archived' : '')} key={p.project_id}>
              <button type="button" className="st-tape" onClick={() => onOpen(p.project_id)} aria-label={'Open ' + p.name + (p.archived ? ' (archived)' : '')} data-testid={'tape-' + p.project_id}>
                <Cover token={token} project={p} />
                <span className="st-gloss" aria-hidden="true" />
              </button>
              <div className={'st-label' + (renaming === p.project_id ? '' : ' has-options')} data-menu-root>
                {renaming === p.project_id ? (
                  <RenameForm project={p} busy={saving} onCancel={() => setRenaming(null)}
                    onSave={n => { void patch(p.project_id, { name: n }).then(ok => { if (ok) setRenaming(null); }); }} />
                ) : (
                  <>
                    <strong title={p.name}>{p.name}{p.archived ? <span className="st-tag">Archived</span> : null}</strong>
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
          ))}
        </div>
      </section>
    </div>
  );
}
