import { useEffect, useState, type FormEvent } from 'react';
import { Archive, ArrowRight, Clock3, FolderOpen, Loader2, Plus, RotateCcw, ScanSearch } from 'lucide-react';
import { Wordmark } from './components/MorpheusLogo';
import './App.css';
import './DesktopApp.css';

export interface DesktopProject {
  id: string;
  name?: string;
  path: string;
  createdAt?: string;
  eventCount?: number;
  storage?: string;
  unavailable?: boolean;
  error?: string;
}
export interface DesktopDiagnostics {
  projectId: string;
  databaseIntegrity: string;
  schemaVersion: number;
  manifestValid: boolean;
  checkedObjectCount: number;
  invalidObjects: string[];
  recentEvents: Array<{ sequence: number; occurred_at: string; kind: string; correlation_id: string }>;
}
export interface DesktopSession {
  user: { id: string; email: string | null };
  verifiedAt: string;
  online: true;
}
export interface DesktopBackupReceipt {
  projectId: string;
  path: string;
  objectCount: number;
  format: string;
}
export interface DesktopWorkPaths {
  root: string;
  projects: string;
  assets: string;
  backups: string;
}
export interface DesktopBridge {
  signIn(input: { email: string; password: string }): Promise<DesktopSession>;
  restoreSession(): Promise<DesktopSession | null>;
  signOut(): Promise<{ signedOut: true }>;
  workPaths(): Promise<DesktopWorkPaths>;
  chooseDirectory(): Promise<string | null>;
  chooseFile(): Promise<string | null>;
  listProjects(): Promise<DesktopProject[]>;
  createProject(input: { name: string; parent: string }): Promise<DesktopProject>;
  registerExisting(path: string): Promise<DesktopProject>;
  openProject(projectId: string): Promise<DesktopProject>;
  diagnostics(projectId: string): Promise<DesktopDiagnostics>;
  backupProject(projectId: string): Promise<DesktopBackupReceipt | null>;
  restoreProject(): Promise<DesktopProject | null>;
  importAsset(input: { projectId: string; importId: string; path: string }): Promise<{
    importId: string; sha256: string; byteCount: number; alreadyImported: boolean;
  }>;
}
declare global { interface Window { morpheusDesktop?: DesktopBridge } }
const desktop = window.morpheusDesktop;

function CoverPlaceholder({ name, portrait = false }: { name: string; portrait?: boolean }) {
  return <div className={`directory-project-cover-placeholder ${portrait ? 'directory-feature-cover-placeholder directory-feature-portrait-image' : ''}`}
    role="img" aria-label={`${name} cover art coming soon`}>
    <div className="directory-project-cover-placeholder-inner"><span>Cover art</span><strong>Coming soon</strong></div>
  </div>;
}

function projectDate(value?: string) {
  if (!value) return 'on this device';
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? 'on this device' : new Intl.DateTimeFormat('en-US', { month: 'short', day: 'numeric' }).format(date);
}

function isVerifiedSession(value: unknown): value is DesktopSession {
  const session = value as Partial<DesktopSession> | null;
  return session?.online === true && typeof session.user?.id === 'string' && session.user.id.length > 0 &&
    (session.user.email === null || typeof session.user.email === 'string') && typeof session.verifiedAt === 'string';
}

export function DesktopApp() {
  const [session, setSession] = useState<DesktopSession | null | undefined>(undefined);
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [authBusy, setAuthBusy] = useState(false);
  const [authError, setAuthError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    if (!desktop) {
      setSession(null);
      setAuthError('The desktop account bridge is unavailable. Restart Studio.');
      return () => { active = false; };
    }
    desktop.restoreSession().then((restored) => {
      if (!active) return;
      if (restored !== null && !isVerifiedSession(restored)) throw new Error('The account server returned an invalid session');
      setSession(restored);
    }).catch((reason) => {
      if (active) { setSession(null); setAuthError(`Account verification is unavailable: ${String(reason)}`); }
    });
    return () => { active = false; };
  }, []);

  async function signIn(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!desktop || authBusy || !email.trim() || !password) return;
    setAuthBusy(true); setAuthError(null);
    let secret = password;
    setPassword('');
    try {
      const request = desktop.signIn({ email: email.trim(), password: secret });
      secret = '';
      const verified = await request;
      if (!isVerifiedSession(verified)) throw new Error('The account server returned an invalid session');
      setSession(verified);
      setEmail('');
    } catch (reason) { setAuthError(String(reason)); }
    finally { secret = ''; setAuthBusy(false); }
  }

  async function signOut() {
    if (!desktop || authBusy) return;
    setAuthBusy(true); setAuthError(null);
    try { await desktop.signOut(); }
    catch (reason) { setAuthError(`Sign-out could not be confirmed: ${String(reason)}`); }
    finally { setSession(null); setPassword(''); setAuthBusy(false); }
  }

  if (session === undefined) return <div className="desktop-studio desktop-access-screen" role="status">
    <div className="access-card glass-panel">Verifying your account…</div>
  </div>;

  if (!session) return <div className="desktop-studio desktop-access-screen">
    <nav className="navigation desktop-navigation" aria-label="Studio navigation">
      <div className="nav-side nav-side-left"><div className="nav-brand"><Wordmark size={36} tagline="Dream · Prompt · See" /></div></div>
      <div className="nav-center"><div className="nav-runtime-pill">Account access</div></div>
      <div className="nav-actions" />
    </nav>
    <main className="access-waitlist desktop-access-content">
      <section className="access-card glass-panel" aria-labelledby="desktop-sign-in-title">
        <div className="access-card-header">
          <p className="access-eyebrow">Access</p>
          <h2 id="desktop-sign-in-title">Sign in to Studio</h2>
          <p className="access-card-copy">Verify your account online to open projects on this computer.</p>
        </div>
        {authError && <div className="access-inline-alert" role="alert">{authError}</div>}
        <form className="access-form" onSubmit={(event) => void signIn(event)}>
          <label className="access-field"><span>Email address</span>
            <input className="input-field" type="email" autoComplete="email" value={email}
              onChange={(event) => setEmail(event.target.value)} required disabled={authBusy} /></label>
          <label className="access-field"><span>Password</span>
            <input className="input-field" type="password" autoComplete="current-password" value={password}
              onChange={(event) => setPassword(event.target.value)} required disabled={authBusy} /></label>
          <button className="btn-accent access-submit" type="submit" disabled={authBusy || !email.trim() || !password}>
            {authBusy ? 'Signing you in…' : 'Sign in'}</button>
        </form>
        <p className="desktop-access-note">Account and wallet settings remain on the hosted site. Project data stays in local folders.</p>
      </section>
    </main>
  </div>;

  return <DesktopProjectDirectory session={session} onSignOut={() => void signOut()} authBusy={authBusy} />;
}

function DesktopProjectDirectory({ session, onSignOut, authBusy }: {
  session: DesktopSession; onSignOut: () => void; authBusy: boolean;
}) {
  const [projects, setProjects] = useState<DesktopProject[]>([]);
  const [workPaths, setWorkPaths] = useState<DesktopWorkPaths | null>(null);
  const [selected, setSelected] = useState<DesktopProject | null>(null);
  const [name, setName] = useState('');
  const [showCreate, setShowCreate] = useState(false);
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [diagnostics, setDiagnostics] = useState<DesktopDiagnostics | null>(null);
  const featured = selected ?? projects.find((project) => !project.unavailable) ?? null;

  useEffect(() => {
    let active = true;
    if (!desktop) { setLoading(false); setError('The local project service is unavailable.'); return; }
    Promise.all([desktop.listProjects(), desktop.workPaths()])
      .then(([items, paths]) => {
        if (active) { setProjects(items); setWorkPaths(paths); }
      })
      .catch((reason) => { if (active) setError(String(reason)); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    if (!showCreate) return;
    const dismiss = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !busy) setShowCreate(false);
    };
    window.addEventListener('keydown', dismiss);
    return () => window.removeEventListener('keydown', dismiss);
  }, [showCreate, busy]);

  async function openProject(project: DesktopProject) {
    if (!desktop || busy || project.unavailable) return;
    setBusy(true); setError(null); setStatusMessage(null);
    try {
      setSelected(await desktop.openProject(project.id));
      setDiagnostics(null);
      setProjects(await desktop.listProjects());
    } catch (reason) { setError(String(reason)); }
    finally { setBusy(false); }
  }

  async function createProject(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!desktop || busy || !name.trim()) return;
    setError(null); setStatusMessage(null);
    setBusy(true);
    try {
      const parent = await desktop.chooseDirectory();
      if (!parent) return;
      const created = await desktop.createProject({ name: name.trim(), parent });
      setSelected(await desktop.openProject(created.id));
      setProjects(await desktop.listProjects());
      setDiagnostics(null); setName(''); setShowCreate(false);
    } catch (reason) { setError(String(reason)); }
    finally { setBusy(false); }
  }

  async function addExisting() {
    if (!desktop || busy) return;
    setError(null); setStatusMessage(null);
    setBusy(true);
    try {
      const folder = await desktop.chooseDirectory();
      if (!folder) return;
      const registered = await desktop.registerExisting(folder);
      setSelected(await desktop.openProject(registered.id));
      setDiagnostics(null);
      setProjects(await desktop.listProjects());
    } catch (reason) { setError(String(reason)); }
    finally { setBusy(false); }
  }

  async function runDiagnostics() {
    if (!desktop || !selected || busy) return;
    setBusy(true); setError(null); setStatusMessage(null);
    try { setDiagnostics(await desktop.diagnostics(selected.id)); }
    catch (reason) { setError(String(reason)); }
    finally { setBusy(false); }
  }

  async function backupProject() {
    if (!desktop || !selected || busy) return;
    setBusy(true); setError(null); setStatusMessage(null);
    try {
      const backup = await desktop.backupProject(selected.id);
      if (backup) setStatusMessage(`Backup saved to ${backup.path} · ${backup.objectCount} media objects included.`);
    } catch (reason) { setError(String(reason)); }
    finally { setBusy(false); }
  }

  async function restoreProject() {
    if (!desktop || busy) return;
    setBusy(true); setError(null); setStatusMessage(null);
    try {
      const restored = await desktop.restoreProject();
      if (!restored) return;
      setSelected(await desktop.openProject(restored.id));
      setProjects(await desktop.listProjects());
      setDiagnostics(null);
      setStatusMessage(`Restored ${restored.name} to a local project folder.`);
    } catch (reason) { setError(String(reason)); }
    finally { setBusy(false); }
  }

  return <div className="desktop-studio">
    <nav className="navigation desktop-navigation" aria-label="Studio navigation">
      <div className="nav-side nav-side-left"><div className="nav-brand"><Wordmark size={36} tagline="Dream · Prompt · See" /></div></div>
      <div className="nav-center"><div className="nav-runtime-pill" title={`Verified ${session.verifiedAt}`}>
        Online · {session.user.email ?? session.user.id}</div></div>
      <div className="nav-actions"><div className="nav-actions-row">
        <button type="button" className="btn-accent nav-create-btn" data-testid="home-start-creating"
          onClick={() => { setError(null); setShowCreate(true); }} disabled={busy}>
          <Plus size={16} /><span className="nav-create-label">New project</span>
        </button>
        <button type="button" className="btn-secondary desktop-sign-out" onClick={onSignOut} disabled={authBusy || busy}>Sign out</button>
      </div></div>
    </nav>

    <main className="main-content desktop-main-content"><div className="home-screen home-directory-screen">
      <section className="project-directory is-ready">
        {error && <div className="inline-alert" role="alert" data-testid="home-action-error">{error}</div>}
        {statusMessage && <div className="desktop-operation-status" role="status">{statusMessage}</div>}
        {workPaths && <div className="desktop-work-path" data-testid="desktop-project-root">
          <span>Default work folder</span><code>{workPaths.root}</code>
          <span>Account projects</span><code>{workPaths.projects}</code>
        </div>}
        {loading ? <div className="directory-empty-state glass-panel" role="status">Loading local projects…</div> : <>
          {featured ? <div className="project-directory-top three-col">
            <button type="button" className="directory-feature-card-portrait" disabled={busy || featured.unavailable}
              onClick={() => void openProject(featured)} data-testid={`featured-project-${featured.id}`}>
              <span className="directory-feature-portrait-kicker">{selected?.id === featured.id ? 'Open on this device' : 'Recent project'}</span>
              <CoverPlaceholder name={featured.name ?? 'Project'} portrait />
              <div className="directory-feature-portrait-overlay"><h3 className="directory-feature-portrait-title">{featured.name ?? 'Unavailable project'}</h3></div>
            </button>
            <div className="directory-feature-description glass-panel">
              <span className="directory-feature-kicker">Pick up where you left off</span>
              <h2 className="directory-feature-title">{featured.name ?? 'Project unavailable'}</h2>
              <p className="directory-feature-summary" title={featured.path}>This project’s database and files are saved on this computer.</p>
              <div className="directory-feature-meta">
                <span><Clock3 size={13} /> Created {projectDate(featured.createdAt)}</span>
                <span>Local project</span>
                {selected?.id === featured.id && <span>{selected.eventCount ?? 0} events</span>}
              </div>
              <button type="button" className="directory-feature-open-cta" disabled={busy || featured.unavailable}
                onClick={() => void openProject(featured)}><ArrowRight size={14} /> Open project</button>
              {selected?.id === featured.id && <div className="desktop-project-tools">
                <button type="button" className="directory-feature-open-cta" disabled={busy}
                  onClick={() => void runDiagnostics()}><ScanSearch size={14} /> Run local diagnostics</button>
                <button type="button" className="directory-feature-open-cta" disabled={busy}
                  onClick={() => void backupProject()}><Archive size={14} /> Back up project</button>
              </div>}
              {diagnostics && selected?.id === featured.id && <div className="desktop-diagnostics" aria-label="Local diagnostics">
                <strong>{diagnostics.databaseIntegrity === 'ok' && diagnostics.manifestValid && diagnostics.invalidObjects.length === 0 ? 'Local data checks passed' : 'Local data needs attention'}</strong>
                <p>SQLite integrity: {diagnostics.databaseIntegrity} · Schema: {diagnostics.schemaVersion} · Media checked: {diagnostics.checkedObjectCount}</p>
                {diagnostics.invalidObjects.length > 0 && <p>Invalid media: {diagnostics.invalidObjects.join(', ')}</p>}
                <ul>{diagnostics.recentEvents.map((event) =>
                  <li key={event.sequence}>{event.occurred_at} · {event.kind} · {event.correlation_id}</li>)}</ul>
              </div>}
            </div>
            <aside className="directory-recent-list glass-panel">
              <span className="section-kicker">Recent projects</span>
              <ul className="directory-recent-list-items">{projects.slice(0, 4).map((project) =>
                <li key={project.id} className={`directory-recent-list-row${featured.id === project.id ? ' is-active' : ''}`}>
                  <button type="button" className="directory-recent-list-btn" disabled={busy || project.unavailable}
                    onClick={() => void openProject(project)}>
                    <span className="directory-recent-list-dot desktop-local-dot" aria-hidden="true" />
                    <span className="directory-recent-list-name">{project.name ?? 'Unavailable project'}</span>
                    <span className="directory-recent-list-meta">{project.unavailable ? 'Unavailable' : 'Local'}</span>
                  </button>
                </li>)}</ul>
            </aside>
          </div> : <div className="directory-empty-state glass-panel">
            <span className="workspace-empty-kicker">Nothing here yet</span>
            <h2>Start with an idea.</h2>
            <p>Create a project in a folder on this computer. Its SQLite database and files stay with the project.</p>
            <div className="directory-empty-actions"><button type="button" className="btn-accent"
              onClick={() => setShowCreate(true)}><Plus size={15} /> Start the first project</button></div>
          </div>}

          <section className="directory-recent-section glass-panel">
            <div className="directory-section-header">
              <span className="section-kicker">All projects</span>
              <div className="desktop-directory-actions">
                <button type="button" className="btn-secondary desktop-add-existing" disabled={busy}
                  onClick={() => void restoreProject()}><RotateCcw size={15} /> Restore backup</button>
                <button type="button" className="btn-secondary desktop-add-existing" disabled={busy}
                  onClick={() => void addExisting()}><FolderOpen size={15} /> Open existing project folder</button>
              </div>
            </div>
            {projects.length ? <div className="directory-project-grid" data-testid="home-project-page-grid">
              {projects.map((project) => <div key={project.id} className="directory-project-card-wrap">
                <button type="button" className="directory-project-card" data-testid={`project-card-${project.id}`}
                  disabled={busy || project.unavailable} onClick={() => void openProject(project)}>
                  <div className="directory-project-card-cover">
                    <span className="directory-recent-list-dot directory-project-card-progress-light desktop-local-dot" aria-hidden="true" />
                    <CoverPlaceholder name={project.name ?? 'Project'} />
                  </div>
                </button>
                <div className="directory-project-card-namebar">
                  <span className="directory-project-card-title">{project.name ?? 'Unavailable project'}</span>
                  {project.error && <span className="desktop-project-error" data-testid="project-discovery-error" role="alert">{project.error}</span>}
                </div>
              </div>)}
            </div> : <div className="directory-recent-empty"><p>No local projects on this device yet.</p></div>}
            <div className="directory-project-page-footer"><span className="directory-project-page-summary">{projects.length} projects on this device</span></div>
          </section>
        </>}
      </section>
    </div></main>

    {showCreate && <div className="modal-overlay" data-testid="create-project-modal" role="presentation"
      onClick={(event) => { if (event.target === event.currentTarget && !busy) setShowCreate(false); }}>
      <form className="modal-content create-project-modal" data-testid="create-project-dialog" role="dialog"
        aria-modal="true" aria-labelledby="desktop-create-title" onSubmit={(event) => void createProject(event)}>
        <div className="modal-header"><h3 className="modal-title" id="desktop-create-title">New project</h3>
          <p className="modal-subtitle">Name the dream first. Choose where to save its project folder.</p></div>
        {error && <div className="inline-alert" role="alert" data-testid="create-project-error">{error}</div>}
        <div className="modal-form-group"><label className="field-label" htmlFor="desktop-project-name">Project name *</label>
          <input id="desktop-project-name" type="text" className="input-field" data-testid="create-project-name"
            placeholder="e.g., The Lighthouse Dream" value={name} onChange={(event) => setName(event.target.value)}
            maxLength={120} autoFocus disabled={busy} />
          <p className="field-hint">The project database and files will be saved in the folder you choose.</p>
        </div>
        <div className="modal-actions"><button type="button" className="btn-secondary" data-testid="create-project-cancel"
          disabled={busy} onClick={() => setShowCreate(false)}>Cancel</button>
          <button type="submit" className="btn-accent" data-testid="create-project-submit" disabled={!name.trim() || busy}>
            {busy ? <><Loader2 size={14} className="btn-spinner" /> Creating…</> : 'Choose folder and create'}</button>
        </div>
      </form>
    </div>}
  </div>;
}
