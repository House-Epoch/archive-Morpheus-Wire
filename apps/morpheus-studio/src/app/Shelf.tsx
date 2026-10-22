import { useMemo, useRef, useState } from 'react';
import { engine, type Project } from '../lib/engine';

const ago = (iso: string | null) => {
  if (!iso) return 'never opened';
  const s = (Date.now() - Date.parse(iso)) / 1000;
  return s < 90 ? 'just now' : s < 5400 ? `${Math.round(s / 60)}m ago` : s < 129600 ? `${Math.round(s / 3600)}h ago` : `${Math.round(s / 86400)}d ago`;
};

/** Home: the most recent project featured, then every project on the shelf, plus New project. */
export function Shelf({ projects, root, onOpen, onCreated }: { projects: Project[]; root: string; onOpen: (p: Project) => void; onCreated: (p: Project) => void }) {
  const [q, setQ] = useState('');
  const [creating, setCreating] = useState(false);
  const shown = useMemo(() => projects.filter(p => p.name.toLowerCase().includes(q.toLowerCase())), [projects, q]);
  const feature = projects[0];
  return (
    <div className="mw-shelf">
      {feature ? (
        <section className="mw-feature">
          <div className="mw-feature-text">
            <div className="mw-kicker">{feature.kind}<i />{feature.sa_project_id ? 'In production' : 'Needs a source'}</div>
            <h1>{feature.name}</h1>
            <p className="mw-muted">{feature.sources?.length ? `Source: ${feature.sources.at(-1)!.file.replace(/^source[\\/]/, '')}` : 'Add a script or story to start.'}</p>
            <div className="mw-meta"><span>{ago(feature.opened_at || feature.created_at)}</span></div>
            <div className="mw-actions"><button className="mw-btn mw-btn-primary" onClick={() => onOpen(feature)}>Open</button></div>
          </div>
          <Poster p={feature} large />
        </section>
      ) : (
        <section className="mw-feature mw-feature-empty">
          <div className="mw-feature-text">
            <div className="mw-kicker">Morpheus Wire<i />Local</div>
            <h1>Story to screen, on this computer.</h1>
            <p className="mw-muted">Start a project from a script, a treatment or a song. Everything stays in its project folder.</p>
            <div className="mw-actions"><button className="mw-btn mw-btn-primary" onClick={() => setCreating(true)}>New project</button></div>
          </div>
        </section>
      )}
      <div className="mw-shelf-tools">
        <h2>Projects <span className="mw-count">{projects.length}</span></h2>
        <input className="mw-search" placeholder="Search projects" value={q} onChange={e => setQ(e.target.value)} />
      </div>
      <div className="mw-posters">
        <button className="mw-new" onClick={() => setCreating(true)}><span>+</span>New project</button>
        {shown.map(p => (
          <button key={p.id} className="mw-poster-item" onClick={() => onOpen(p)}>
            <Poster p={p} />
            <div className="mw-caption"><b>{p.name}</b><span>{p.kind} · {ago(p.opened_at || p.created_at)}</span></div>
          </button>
        ))}
      </div>
      {root && <p className="mw-root mw-muted">Projects live in {root}</p>}
      {creating && <NewProject onClose={() => setCreating(false)} onCreated={p => { setCreating(false); onCreated(p); }} />}
    </div>
  );
}

function Poster({ p, large }: { p: Project; large?: boolean }) {
  return (
    <div className={'mw-poster' + (large ? ' is-large' : '')}>
      <span className="mw-badge"><i className="mw-dot" />{p.sa_project_id ? 'In progress' : 'New'}</span>
      <b>{p.name}</b>
    </div>
  );
}

/** Name + kind + the source file. The file is copied into the project folder and Story Atom extracts its text. */
function NewProject({ onClose, onCreated }: { onClose: () => void; onCreated: (p: Project) => void }) {
  const [name, setName] = useState('');
  const [kind, setKind] = useState('film');
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');
  const input = useRef<HTMLInputElement>(null);
  const create = async () => {
    setError('');
    try {
      setBusy('Creating the project folder…');
      const p = await engine.createProject(name.trim() || file?.name.replace(/\.[^.]+$/, '').replace(/[_-]+/g, ' ') || 'Untitled', kind);
      if (file) { setBusy('Opening…'); await engine.openProject(p.id); setBusy('Reading the source…'); await engine.addSource(p.id, file); }
      onCreated(p);
    } catch (e: any) { setError(e.message); setBusy(''); }
  };
  return (
    <div className="mw-modal-back" onClick={onClose}>
      <div className="mw-modal" onClick={e => e.stopPropagation()} role="dialog" aria-label="New project">
        <h3>New project</h3>
        <label>Name<input autoFocus value={name} placeholder={file?.name.replace(/\.[^.]+$/, '') || 'Untitled'} onChange={e => setName(e.target.value)} /></label>
        <label>Kind<select value={kind} onChange={e => setKind(e.target.value)}>
          <option value="film">Film</option><option value="short film">Short film</option><option value="music video">Music video</option><option value="series">Series</option>
        </select></label>
        <div className="mw-drop" onClick={() => input.current?.click()} onDragOver={e => e.preventDefault()} onDrop={e => { e.preventDefault(); const f = e.dataTransfer.files[0]; if (f) setFile(f); }}>
          {file ? <><b>{file.name}</b><span>{(file.size / 1024).toFixed(0)} KB · click to change</span></> : <><b>Add a source</b><span>Script, treatment or song: PDF, Word, Final Draft, text or audio</span></>}
          <input ref={input} type="file" hidden onChange={e => setFile(e.target.files?.[0] ?? null)} />
        </div>
        {error && <p className="mw-error">{error}</p>}
        <div className="mw-actions">
          <button className="mw-btn" onClick={onClose} disabled={!!busy}>Cancel</button>
          <button className="mw-btn mw-btn-primary" onClick={create} disabled={!!busy}>{busy || 'Create'}</button>
        </div>
      </div>
    </div>
  );
}
