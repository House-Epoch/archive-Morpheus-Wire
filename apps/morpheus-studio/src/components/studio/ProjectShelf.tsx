import { useCallback, useEffect, useMemo, useRef, useState, type KeyboardEvent as ReactKeyboardEvent } from 'react';
import {
  ArrowDownAZ, ArrowRight, ArrowUpDown, Check, ChevronDown, Clock, FileText, FolderOpen, Image as ImageIcon, Music, Play, Plus,
  Search, Shapes, TrendingUp, Video, X, type LucideIcon,
} from 'lucide-react';
import { MEDIA_STYLES, type Project } from '../../types';
import { projectFromSnapshot } from '../../store';

type SortKey = 'recent' | 'name' | 'type' | 'progress';

const SCOPE_LABEL: Record<string, string> = {
  film: 'Film', short_story: 'Short film', short_film: 'Short film', comic: 'Comic', trailer: 'Trailer',
  music_video: 'Music video', commercial: 'Commercial',
};

function typeLabel(project: Project) {
  const scope = project.projectScope;
  return SCOPE_LABEL[String(scope)] ?? 'Project';
}

function posterFor(project: Project): string {
  if (project.coverImageUrl) return project.coverImageUrl;
  const style = MEDIA_STYLES.find((s) => s.id === project.mediaStyle);
  return style?.thumbnailUrl && ['/media-styles/claymation.jpg', '/media-styles/2d_animation.jpg', '/media-styles/western_comic.jpg'].indexOf(style.thumbnailUrl) < 0
    ? style.thumbnailUrl : '/media-styles/live_clear.jpg';
}

function openedAt(project: Project) {
  return new Date(project.lastOpenedAt || project.updatedAt || 0).getTime();
}

function relative(time: number) {
  if (!time) return '';
  const minutes = Math.round((Date.now() - time) / 60000);
  if (minutes < 2) return 'just now';
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours}h ago`;
  const days = Math.round(hours / 24);
  return days < 30 ? `${days}d ago` : new Date(time).toLocaleDateString();
}

function Poster({ project, className }: { project: Project; className?: string }) {
  const src = posterFor(project);
  // A poster that fails to load falls back to style art until the project's poster changes.
  const [failed, setFailed] = useState<string | null>(null);
  return <img className={className} src={failed === src ? '/media-styles/live_clear.jpg' : src} alt="" loading="lazy" onError={() => setFailed(src)} />;
}

export interface NewProjectRequest {
  name: string;
  brief: string;
  parentDir: string | null;
  files: File[];
  cover: File | null;
}

function FileKindIcon({ name }: { name: string }) {
  const ext = name.split('.').pop()?.toLowerCase() ?? '';
  if (['png', 'jpg', 'jpeg', 'webp', 'gif'].includes(ext)) return <ImageIcon size={14} aria-hidden="true" />;
  if (['mp3', 'wav', 'm4a', 'flac', 'aac', 'ogg'].includes(ext)) return <Music size={14} aria-hidden="true" />;
  if (['mp4', 'mov', 'webm', 'mkv'].includes(ext)) return <Video size={14} aria-hidden="true" />;
  return <FileText size={14} aria-hidden="true" />;
}

function NewProjectDialog({
  onClose,
  onCreate,
  defaultDir,
  busy,
  error,
}: {
  onClose: () => void;
  onCreate: (request: NewProjectRequest) => void;
  defaultDir: string | null;
  busy: boolean;
  error: string | null;
}) {
  const [name, setName] = useState('');
  const [brief, setBrief] = useState('');
  const [chosenDir, setParentDir] = useState<string | null>(null);
  const parentDir = chosenDir ?? defaultDir;
  const [files, setFiles] = useState<File[]>([]);
  const [cover, setCover] = useState<File | null>(null);
  const coverPreview = useMemo(() => (cover ? URL.createObjectURL(cover) : null), [cover]);
  const [dropActive, setDropActive] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);
  const coverRef = useRef<HTMLInputElement>(null);
  const nameRef = useRef<HTMLInputElement>(null);

  useEffect(() => { nameRef.current?.focus(); }, []);
  useEffect(() => {
    if (!coverPreview) return;
    return () => URL.revokeObjectURL(coverPreview);
  }, [coverPreview]);
  useEffect(() => {
    const esc = (e: KeyboardEvent) => { if (e.key === 'Escape' && !busy) onClose(); };
    window.addEventListener('keydown', esc);
    return () => window.removeEventListener('keydown', esc);
  }, [busy, onClose]);

  const chooseFolder = async () => {
    const dir = await window.electronAPI?.selectDirectory();
    if (dir) setParentDir(dir);
  };
  const slug = (name.trim() || 'untitled').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '') || 'untitled';
  const sep = parentDir && parentDir.includes('\\') ? '\\' : '/';

  return (
    <div className="studio-dialog-backdrop" role="presentation" onMouseDown={(e) => { if (e.target === e.currentTarget && !busy) onClose(); }}>
      <form
        className="studio-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="np-title"
        data-testid="new-project-dialog"
        onSubmit={(e) => { e.preventDefault(); if (!busy) onCreate({ name: name.trim(), brief, parentDir, files, cover }); }}
      >
        <div className="studio-dialog-head">
          <h1 id="np-title">New project</h1>
          <button type="button" className="studio-icon-btn" aria-label="Close" onClick={onClose} disabled={busy}><X size={18} /></button>
        </div>

        <div className="studio-np-row">
          <button type="button" className="studio-np-cover" aria-label="Add a cover image" onClick={() => coverRef.current?.click()}>
            {coverPreview ? <img src={coverPreview} alt="Cover preview" /> : <><ImageIcon size={20} aria-hidden="true" /><span>Cover<br />2:3</span></>}
          </button>
          <input ref={coverRef} type="file" accept="image/*" hidden data-testid="np-cover-input" onChange={(e) => { setCover(e.target.files?.[0] ?? null); e.target.value = ''; }} />
          <div className="studio-np-fields">
            <label className="studio-field">
              <span>Name</span>
              <input ref={nameRef} type="text" value={name} placeholder="Untitled — or let the director name it" onChange={(e) => setName(e.target.value)} data-testid="np-name" />
            </label>
            <div className="studio-field">
              <span>Saved to</span>
              <div className="studio-np-path">
                <code title={parentDir ?? ''}>{parentDir ? `${parentDir}${sep}${slug}` : 'Default projects folder'}</code>
                <button type="button" className="studio-btn-ghost" onClick={() => void chooseFolder()}>Change</button>
              </div>
            </div>
          </div>
        </div>

        <label className="studio-field">
          <span>What are we making? <em>— optional, becomes your first message</em></span>
          <textarea rows={3} value={brief} onChange={(e) => setBrief(e.target.value)}
            placeholder="A neon-noir music video for my track — two runaways, one stolen signal…" data-testid="np-brief" />
        </label>

        <div
          className={`studio-np-drop${dropActive ? ' is-active' : ''}`}
          onDragOver={(e) => { e.preventDefault(); e.stopPropagation(); setDropActive(true); }}
          onDragLeave={() => setDropActive(false)}
          onDrop={(e) => {
            e.preventDefault(); e.stopPropagation(); setDropActive(false);
            const dropped = Array.from(e.dataTransfer.files);
            setFiles((list) => [...list, ...dropped]);
          }}
        >
          {files.length ? (
            <div className="studio-composer-chips">
              {files.map((file, i) => (
                <span key={`${file.name}-${i}`} className="studio-file-chip">
                  <FileKindIcon name={file.name} />{file.name}
                  <button type="button" aria-label={`Remove ${file.name}`} onClick={() => setFiles((list) => list.filter((_, j) => j !== i))}><X size={12} /></button>
                </span>
              ))}
            </div>
          ) : null}
          <p>Drop a track, script, sketches or photos — or <button type="button" className="studio-link" onClick={() => fileRef.current?.click()}>browse</button></p>
          <input ref={fileRef} type="file" multiple hidden data-testid="np-files-input" onChange={(e) => {
            // Read the FileList now: clearing the input empties it before a deferred updater runs.
            const picked = Array.from(e.target.files ?? []);
            setFiles((list) => [...list, ...picked]);
            e.target.value = '';
          }} />
        </div>

        {error ? <p className="studio-form-error" role="alert">{error}</p> : null}

        <div className="studio-dialog-actions">
          <button type="button" className="studio-btn-ghost is-lg" onClick={onClose} disabled={busy}>Cancel</button>
          <button type="submit" className="studio-btn-primary is-lg" disabled={busy} data-testid="np-create">
            {busy ? 'Creating…' : <>Create and start chatting <ArrowRight size={16} aria-hidden="true" /></>}
          </button>
        </div>
      </form>
    </div>
  );
}

const SORT_OPTIONS: { key: SortKey; label: string; Icon: LucideIcon }[] = [
  { key: 'recent', label: 'Recently opened', Icon: Clock },
  { key: 'name', label: 'Name A–Z', Icon: ArrowDownAZ },
  { key: 'type', label: 'Type', Icon: Shapes },
  { key: 'progress', label: 'Furthest along', Icon: TrendingUp },
];

/** The shelf's sort control: a button that opens a listbox popover (arrows, Home/End, Enter, Escape). */
function SortMenu({ value, onChange }: { value: SortKey; onChange: (key: SortKey) => void }) {
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const rootRef = useRef<HTMLDivElement>(null);
  const buttonRef = useRef<HTMLButtonElement>(null);
  const listRef = useRef<HTMLUListElement>(null);
  const current = SORT_OPTIONS.find((o) => o.key === value) ?? SORT_OPTIONS[0];

  useEffect(() => {
    if (!open) return;
    listRef.current?.focus();
    const away = (e: PointerEvent) => { if (!rootRef.current?.contains(e.target as Node)) setOpen(false); };
    document.addEventListener('pointerdown', away);
    return () => document.removeEventListener('pointerdown', away);
  }, [open]);

  const show = () => { setActive(Math.max(0, SORT_OPTIONS.findIndex((o) => o.key === value))); setOpen(true); };
  const choose = (key: SortKey) => { onChange(key); setOpen(false); buttonRef.current?.focus(); };
  const onKey = (e: ReactKeyboardEvent<HTMLUListElement>) => {
    const last = SORT_OPTIONS.length - 1;
    if (e.key === 'ArrowDown') { e.preventDefault(); setActive((i) => (i >= last ? 0 : i + 1)); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); setActive((i) => (i <= 0 ? last : i - 1)); }
    else if (e.key === 'Home') { e.preventDefault(); setActive(0); }
    else if (e.key === 'End') { e.preventDefault(); setActive(last); }
    else if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); choose(SORT_OPTIONS[active].key); }
    else if (e.key === 'Escape') { e.preventDefault(); setOpen(false); buttonRef.current?.focus(); }
    else if (e.key === 'Tab') setOpen(false);
  };

  return (
    <div className="studio-sort" ref={rootRef}>
      <button ref={buttonRef} type="button" className="studio-sort-button" aria-haspopup="listbox" aria-expanded={open}
        aria-label={`Sort projects: ${current.label}`} data-testid="shelf-sort"
        onClick={() => (open ? setOpen(false) : show())}
        onKeyDown={(e) => { if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); show(); } }}>
        <ArrowUpDown size={15} aria-hidden="true" />
        <span>{current.label}</span>
        <ChevronDown size={14} className="studio-sort-caret" aria-hidden="true" />
      </button>
      {open ? (
        <ul ref={listRef} className="studio-sort-menu" role="listbox" tabIndex={-1} aria-label="Sort projects"
          aria-activedescendant={`shelf-sort-${SORT_OPTIONS[active].key}`} onKeyDown={onKey}>
          <li className="studio-sort-menu-label" role="presentation">Sort by</li>
          {SORT_OPTIONS.map(({ key, label, Icon }, index) => (
            <li key={key} id={`shelf-sort-${key}`} role="option" aria-selected={key === value}
              className={`studio-sort-option${index === active ? ' is-active' : ''}`} data-testid={`shelf-sort-${key}`}
              onPointerEnter={() => setActive(index)} onClick={() => choose(key)}>
              <Icon size={15} aria-hidden="true" />
              {label}
              <Check size={15} className="studio-sort-check" aria-hidden="true" />
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}

export function ProjectShelf({
  onOpen,
  onCreate,
  creating,
  createError,
  showNew,
  setShowNew,
}: {
  onOpen: (project: Project) => void;
  onCreate: (request: NewProjectRequest) => void;
  creating: boolean;
  createError: string | null;
  showNew: boolean;
  setShowNew: (open: boolean) => void;
}) {
  const [projects, setProjects] = useState<Project[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [query, setQuery] = useState('');
  const [sort, setSort] = useState<SortKey>('recent');
  const [defaultDir, setDefaultDir] = useState<string | null>(null);

  const load = useCallback(async () => {
    const api = window.electronAPI;
    if (!api?.listLocalProjects) { setLoadError('The local project catalog is unavailable.'); setProjects([]); return; }
    try {
      const list = await api.listLocalProjects();
      setProjects((Array.isArray(list) ? list : []).map(projectFromSnapshot));
      setLoadError(null);
    } catch (error) {
      setLoadError(error instanceof Error ? error.message : 'Projects could not be read.');
      setProjects([]);
    }
  }, []);

  // Loading starts after mount; the results arrive asynchronously.
  useEffect(() => { queueMicrotask(() => void load()); }, [load]);
  useEffect(() => {
    void window.electronAPI?.getSettings().then((s) => setDefaultDir(s?.workspace?.defaultProjectsDir || null)).catch(() => undefined);
  }, []);

  const sorted = useMemo(() => {
    const q = query.trim().toLowerCase();
    const list = (projects ?? []).filter((p) => !q || `${p.name} ${typeLabel(p)} ${p.description || ''}`.toLowerCase().includes(q));
    const by: Record<SortKey, (a: Project, b: Project) => number> = {
      recent: (a, b) => openedAt(b) - openedAt(a),
      name: (a, b) => a.name.localeCompare(b.name),
      type: (a, b) => typeLabel(a).localeCompare(typeLabel(b)) || a.name.localeCompare(b.name),
      progress: (a, b) => (b.progress || 0) - (a.progress || 0),
    };
    return list.sort(by[sort]);
  }, [projects, query, sort]);

  const live = sorted.filter((p) => p.status !== 'complete');
  const done = sorted.filter((p) => p.status === 'complete');
  const featured = (projects ?? []).find((p) => p.id === selectedId) ?? [...(projects ?? [])].sort((a, b) => openedAt(b) - openedAt(a))[0] ?? null;

  const shelf = (title: string, items: Project[], withNew: boolean) => (
    <section className="studio-shelf" aria-label={title} key={title}>
      <h2>{title} <span>{items.length}</span></h2>
      <div className="studio-shelf-scroll">
        <div className="studio-shelf-ledge" aria-hidden="true" />
        <div className="studio-shelf-row">
          {withNew ? (
            <div className="studio-shelf-item">
              <button type="button" className="studio-shelf-new" onClick={() => setShowNew(true)} data-testid="shelf-new-project">
                <span><Plus size={22} aria-hidden="true" /></span>New project
              </button>
            </div>
          ) : null}
          {items.map((project) => {
            const selected = featured?.id === project.id;
            return (
              <div className="studio-shelf-item" key={project.id}>
                <button type="button" className={`studio-poster${selected ? ' is-selected' : ''}`} aria-pressed={selected} aria-label={project.name}
                  onClick={() => setSelectedId(project.id)} onDoubleClick={() => onOpen(project)} data-testid={`shelf-poster-${project.id}`}>
                  <Poster project={project} />
                  {project.status !== 'complete' ? (
                    <span className="studio-poster-badge"><span className="studio-dot is-info" aria-hidden="true" />In progress</span>
                  ) : null}
                  {!project.coverImageUrl ? <span className="studio-poster-title">{project.name}</span> : null}
                </button>
                <div className="studio-shelf-caption">
                  <strong>{project.name}</strong>
                  <span>{typeLabel(project)} · {project.status === 'complete' ? 'Finished' : `${project.progress || 0}%`}</span>
                </div>
              </div>
            );
          })}
        </div>
      </div>
    </section>
  );

  return (
    <div className="studio-home" data-testid="project-shelf">
      {featured ? (
        <section className="studio-feature" aria-label="Selected project" data-testid="shelf-feature">
          <Poster project={featured} className="studio-feature-backdrop" />
          <div className="studio-feature-scrim" aria-hidden="true" />
          <div className="studio-feature-inner">
            <div className="studio-feature-text">
              <div className="studio-feature-kicker">
                <span>{typeLabel(featured)}</span><i aria-hidden="true" />
                <span>{featured.status === 'complete' ? 'Finished' : 'In production'}</span>
              </div>
              <h1>{featured.name}</h1>
              {featured.description ? <p>{featured.description}</p> : null}
              <div className="studio-feature-meta">
                <span className="studio-progress" aria-hidden="true"><span style={{ width: `${Math.max(2, featured.progress || 0)}%` }} /></span>
                <span>{featured.progress || 0}%</span>
                {openedAt(featured) ? <span className="studio-faint">· {relative(openedAt(featured))}</span> : null}
              </div>
              <div className="studio-feature-actions">
                <button type="button" className="studio-btn-primary is-lg" onClick={() => onOpen(featured)} data-testid="shelf-open"><Play size={16} aria-hidden="true" />Open</button>
                {featured.localPath ? (
                  <button type="button" className="studio-btn-ghost is-lg" onClick={() => void window.electronAPI?.openInExplorer(featured.localPath!)}><FolderOpen size={16} aria-hidden="true" />Show in folder</button>
                ) : null}
              </div>
            </div>
            <Poster project={featured} className="studio-feature-poster" />
          </div>
        </section>
      ) : null}

      <div className="studio-home-body">
        <div className="studio-home-tools">
          <label className="studio-search">
            <Search size={15} aria-hidden="true" />
            <span className="sr-only">Search projects</span>
            <input type="search" placeholder="Search projects" value={query} onChange={(e) => setQuery(e.target.value)} data-testid="shelf-search" />
          </label>
          <SortMenu value={sort} onChange={setSort} />
        </div>

        {projects === null ? <p className="studio-faint" role="status">Reading your projects…</p> : null}
        {loadError ? <p className="studio-form-error" role="alert">{loadError}</p> : null}
        {projects !== null ? shelf('In production', live, true) : null}
        {done.length ? shelf('Finished', done, false) : null}
        {projects !== null && query && !live.length && !done.length ? <p className="studio-faint">Nothing matches “{query}”.</p> : null}
      </div>

      {showNew ? (
        <NewProjectDialog onClose={() => setShowNew(false)} onCreate={onCreate} defaultDir={defaultDir} busy={creating} error={createError} />
      ) : null}
    </div>
  );
}
