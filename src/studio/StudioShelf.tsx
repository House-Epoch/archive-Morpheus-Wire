import { useEffect, useState, type FormEvent } from 'react';
import { callTool } from './api';

type Project = { project_id: string; name: string; cover_media_id: string | null };

/** The first https address in a tool's answer: where a delivered file can be fetched. */
const firstUrl = (value: unknown): string | null => {
  if (typeof value === 'string') return /^https:\/\//.test(value) ? value : null;
  if (value && typeof value === 'object') for (const v of Object.values(value)) { const u = firstUrl(v); if (u) return u; }
  return null;
};

/** One project's 2:3 cover, delivered from Morpheus Wire; until it has one, its title stands in. */
function Cover({ token, project }: { token: string; project: Project }) {
  const [src, setSrc] = useState<string | null>(null);
  useEffect(() => {
    if (!project.cover_media_id) return;
    let live = true;
    callTool(token, 'sdk', 'get_media_delivery', { media_id: project.cover_media_id })
      .then(r => { if (live) setSrc(firstUrl(r.data) ?? firstUrl(r.meta)); }).catch(() => undefined);
    return () => { live = false; };
  }, [token, project.cover_media_id]);
  return src ? <img src={src} alt="" loading="lazy" /> : <span className="st-standin">{project.name}</span>;
}

/** Project select: every project is a tape on a glass shelf, its name on a label on the shelf edge. */
export function StudioShelf({ token, onOpen }: { token: string; onOpen: (id: string) => void }) {
  const [projects, setProjects] = useState<Project[] | null>(null);
  const [error, setError] = useState('');
  const [query, setQuery] = useState('');
  const [naming, setNaming] = useState(false);
  const [name, setName] = useState('');
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    callTool<{ projects: Project[] }>(token, 'sa', 'story_atom_projects', { action: 'list' })
      .then(r => setProjects(r.data.projects ?? [])).catch(e => setError(e.message));
  }, [token]);

  const create = (e: FormEvent) => {
    e.preventDefault();
    setBusy(true); setError('');
    callTool<{ project_id?: string }>(token, 'sa', 'story_atom_projects', { action: 'create', name: name.trim() })
      .then(r => { if (!r.data.project_id) throw Error('The project was not created.'); onOpen(r.data.project_id); })
      .catch(err => { setError(err.message); setBusy(false); });
  };

  const q = query.trim().toLowerCase();
  const shown = (projects ?? []).filter(p => !q || p.name.toLowerCase().includes(q));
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
            <div className="st-item" key={p.project_id}>
              <button type="button" className="st-tape" onClick={() => onOpen(p.project_id)} aria-label={'Open ' + p.name} data-testid={'tape-' + p.project_id}>
                <Cover token={token} project={p} />
                <span className="st-gloss" aria-hidden="true" />
              </button>
              <div className="st-label"><strong>{p.name}</strong></div>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
