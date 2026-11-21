import React, { useEffect, useState, useRef, lazy, Suspense } from "react";
import { createRoot } from "react-dom/client";
import type { Session } from "@supabase/supabase-js";
import { api, ApiError, supabase } from './client';
import { AuthPanel } from './AuthPanel';
import { StoryCoverMenu } from './StoryCover';
import { AccountPanels } from './AccountPanels';
import {SourceUploads} from './SourceUploads';
import {SourceReader,type ReadableSource} from './SourceReader';
import {ProjectDeletionPanel} from './ProjectDeletionPanel';
const SpatialPanel=lazy(()=>import('./SpatialPanel').then(m=>({default:m.SpatialPanel})));
const OutputPanel=lazy(()=>import('./SpatialPanel').then(m=>({default:m.OutputPanel})));
import {
  ArrowLeft,
  ArrowUpRight,
  BookOpen,
  Box,
  Clapperboard,
  FolderOpen,
  Layers,
  LogOut,
  Plus,
  Search,
  Wallet,
  X,
  Check,
  FileText,
  Archive,
  Settings,
  ChevronRight,
  LoaderCircle,
  Bell, Link2, Shield, Sparkles, Gift,
} from "lucide-react";
import "./style.css";
import { BiblePanel } from "./BiblePanel";

type Project = {
  id: string;
  revision_id: string;
  name: string;
  description: string;
  status: string;
  updated_at: string;
  cover_url?: string | null;
};
type Source = ReadableSource;
type Production = { id: string; name: string; output_mode: string };
function App() {
  const [readingSource,setReadingSource]=useState<Source|null>(null);
  const [session, setSession] = useState<Session | null>(null),
    [boot, setBoot] = useState(true),
    [account, setAccount] = useState<any>(null);
  const [projects, setProjects] = useState<Project[]>([]),
    [project, setProject] = useState<Project | null>(null),
    [page, setPage] = useState("Stories"),
    [tab, setTab] = useState("Bible");
  const [sources, setSources] = useState<Source[]>([]),
    [productions, setProductions] = useState<Production[]>([]),
    [productionId, setProductionId] = useState("");
  const [error, setError] = useState(""),
    [notice, setNotice] = useState(""),
    [busy, setBusy] = useState(false),
    [loading, setLoading] = useState(false),
    [search, setSearch] = useState("");
  const [modal, setModal] = useState<
      null | "project" | "source" | "production" | "edit"
    >(null),
    [wallet, setWallet] = useState<any>(null);
  const [mode, setMode] = useState("Video");
  const [recovery, setRecovery] = useState(false);
  const [connection, setConnection] = useState('Checking connection');
  const [sort, setSort] = useState('recent');
  const [filter, setFilter] = useState('active');
  const [route, setRoute] = useState(window.location.hash);
  const [sourceOrigin, setSourceOrigin] = useState('authored');
  const sourceTextRef = useRef<HTMLTextAreaElement>(null);
  const sourceNameRef = useRef<HTMLInputElement>(null);
  useEffect(() => {setSourceOrigin('authored');}, [modal]);
  async function load() {
    setLoading(true);
    try {
      let a;
      try {
        a = await api("/account");
      } catch (e) {
        if (!(e instanceof ApiError) || e.code !== 'account_not_found') throw e;
        a = await api("/account", "POST", { display_name: "Your studio" });
      }
      const settings=await api('/account/settings');
      setAccount({...a.account,...settings.settings,permissions:settings.permissions});
      setProjects((await api("/projects")).projects);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }
  useEffect(() => {
    supabase.auth.getSession().then(({ data }) => {
      setSession(data.session);
      setBoot(false);
    });
    const { data } = supabase.auth.onAuthStateChange((event, s) => {
      if (event === 'PASSWORD_RECOVERY') setRecovery(true);
      setSession(s);
    });
    return () => data.subscription.unsubscribe();
  }, []);
  useEffect(() => {
    if (session) void load();
    else {
      setAccount(null);
      setProjects([]);
      setProject(null);
    }
  }, [session?.user.id]);
  useEffect(() => {
    const onHash = () => setRoute(window.location.hash);
    window.addEventListener('hashchange', onHash);
    fetch('/ready').then(async r => {
      const status = await r.json();
      setConnection(r.ok && status.database === 'connected' ? 'Connected' : 'Service unavailable');
    }).catch(() => setConnection('Connection interrupted'));
    return () => window.removeEventListener('hashchange', onHash);
  }, []);
  useEffect(() => {
    if (!session || !account) return;
    const parts = route.replace(/^#\/?/, '').split('/');
    if (parts[0] === 'stories' && parts[1]) {
      const next = projects.find(p => p.id === parts[1]);
      if (next) {
        if (project?.id !== next.id) void open(next, false);
        const requested = parts[2] === 'spatial' ? '3D Viewer' : parts[2] === 'video' ? 'Video' : 'Bible';
        setTab(requested);
        setPage('Stories');
      } else if (projects.length) {
        setProject(null);
        setPage('Stories');
      }
    } else if (parts[0] === 'trial' && parts[1]) {
      // A shared trial link lands on Settings with the code ready to redeem.
      sessionStorage.setItem('mw2.trial_code', parts[1].toUpperCase());
      window.location.hash = '/settings';
    } else if (parts[0] !== 'access_token=') {
      const labels: Record<string,string> = {stories:'Stories', library:'Library', wallet:'Wallet', settings:'Settings', privacy:'Privacy', legal:'Legal', notifications:'Notifications', connections:'Connections', updates:'Updates', share:'Share', admin:'Admin'};
      setPage(labels[parts[0] ?? ''] ?? 'Stories');
      setProject(null);
    }
  }, [route, session?.user.id, account?.id, projects]);
  function selectTab(next: string) {
    setTab(next);
    if (project) window.location.hash = `/stories/${project.id}/${next === '3D Viewer' ? 'spatial' : next.toLowerCase()}`;
  }
  useEffect(() => {
    if (!modal) return;
    const previous = document.activeElement as HTMLElement | null;
    function keyboard(e: KeyboardEvent) {
      if (e.key === "Escape" && !busy) {
        setModal(null);
        return;
      }
      if (e.key !== "Tab") return;
      const nodes = Array.from(
        document.querySelectorAll<HTMLElement>(
          '[role="dialog"] button:not(:disabled),[role="dialog"] input,[role="dialog"] textarea,[role="dialog"] select',
        ),
      );
      const first = nodes[0],
        last = nodes[nodes.length - 1];
      if (e.shiftKey && document.activeElement === first) {
        e.preventDefault();
        last?.focus();
      }
      if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault();
        first?.focus();
      }
    }
    document.addEventListener("keydown", keyboard);
    return () => {
      document.removeEventListener("keydown", keyboard);
      previous?.focus();
    };
  }, [modal, busy]);
  async function open(p: Project, updateRoute = true) {
    setProject(p);
    if (updateRoute) {setTab("Bible"); window.location.hash = `/stories/${p.id}/bible`;}
    setError("");
    setLoading(true);
    setSources([]);
    setProductions([]);
    try {
      const [s, pr] = await Promise.all([
        api(`/projects/${p.id}/sources`),
        api(`/projects/${p.id}/productions`),
      ]);
      setSources(s.sources);
      setProductions(pr.productions);
      setProductionId(pr.productions[0]?.id ?? "");
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }
  async function save(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    setError("");
    const form = new FormData(e.currentTarget);
    try {
      if (modal === "project") {
        const r = await api("/projects", "POST", {
          name: form.get("name"),
          description: form.get("description"),
        });
        setProjects((p) => [r.project, ...p]);
        setNotice("Story created. Add your first source to begin.");
        await open(r.project);
      }
      if (modal === "source" && project) {
        const r = await api(`/projects/${project.id}/sources`, "POST", {
          title: form.get("name"),
          authored_text: form.get("text"),
          origin: sourceOrigin,
        });
        setSources((p) => [r.source, ...p]);
        setNotice("Source saved to your story.");
      }
      if (modal === "production" && project) {
        const r = await api(`/projects/${project.id}/productions`, "POST", {
          name: form.get("name"),
          output_mode: form.get("output_mode"),
        });
        setProductions((p) => [r.production, ...p]);
        setProductionId(r.production.id);
        setNotice("Production created.");
      }
      if (modal === "edit" && project) {
        const r = await api(`/projects/${project.id}`, "PATCH", {
          name: form.get("name"),
          description: form.get("description"),
          status: form.get("status"),
          expected_revision_id: project.revision_id,
        });
        setProject(r.project);
        setProjects((p) =>
          p.map((x) => (x.id === r.project.id ? r.project : x)),
        );
        setNotice("Story settings saved.");
      }
      setModal(null);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  async function navigate(next: string) {
    window.location.hash = '/' + ({"What's New": 'updates'}[next] ?? next.toLowerCase());
    setPage(next);
    setProject(null);
    setError("");
    setNotice("");
    if (next === "Wallet") {
      setLoading(true);
      try {
        setWallet(await api("/wallet"));
      } catch (e) {
        setError((e as Error).message);
      } finally {
        setLoading(false);
      }
    }
  }
  if (boot)
    return (
      <div className="boot">
        <LoaderCircle className="spin" /> Opening your studio
      </div>
    );
  const feedback = (
    <>
      {error && (
        <div role="alert" className="feedback error">
          {error}
          <button aria-label="Dismiss error" onClick={() => setError("")}>
            <X size={16} />
          </button>
        </div>
      )}
      {notice && (
        <div role="status" className="feedback">
          <Check size={16} />
          {notice}
          <button
            aria-label="Dismiss notification"
            onClick={() => setNotice("")}
          >
            <X size={16} />
          </button>
        </div>
      )}
    </>
  );
  if (!session || recovery) return <AuthPanel recovery={recovery} onRecovered={() => {setRecovery(false); setNotice("Password updated."); window.location.hash = '/stories';}}/>;
  const visible = projects.filter(p => p.name.toLowerCase().includes(search.toLowerCase()) && (filter === 'all' || p.status === filter)).sort((a,b) => sort === 'name' ? a.name.localeCompare(b.name) : new Date(b.updated_at).getTime() - new Date(a.updated_at).getTime());
  return (
    <div className="app">
      <aside className="sidebar">
        <button className="wordmark" onClick={() => navigate("Stories")}>
          M<span>W</span>
        </button>
        <div className="studio-label">YOUR WORKSPACE</div>
        <nav>
          {[
            { name: "Stories", icon: BookOpen },
            { name: "Library", icon: Layers },
            { name: "Wallet", icon: Wallet },
            { name: "Settings", icon: Settings },
            { name: "Notifications", icon: Bell },
            { name: "Connections", icon: Link2 },
            { name: "Updates", icon: Sparkles },
            ...(account?.permissions?.promotions ? [{name:'Share',icon:Gift}] : []),
            ...(account?.permissions?.admin||account?.permissions?.operations ? [{name:'Admin',icon:Shield}] : []),
          ].map(({ name, icon: Icon }) => (
            <button
              key={name}
              aria-label={name}
              className={page === name ? "active" : ""}
              onClick={() => navigate(name)}
            >
              <Icon size={19} />
              <span>{name === 'Updates' ? "What's new" : name}</span>
              {name === "Stories" && <small>{projects.length}</small>}
            </button>
          ))}
        </nav>
        <div className="sidebar-bottom">
          <span className="preview-dot" /> Development preview
          <div className="profile">
            <div className="avatar">
              {session.user.email?.slice(0, 1).toUpperCase()}
            </div>
            <div>
              <strong>{account?.display_name ?? "Your studio"}</strong>
              <small>{session.user.email}</small>
            </div>
            <button
              aria-label="Sign out"
              onClick={() => supabase.auth.signOut()}
            >
              <LogOut size={17} />
            </button>
          </div>
        </div>
      </aside>
      <div className="main">
        <header className="topbar">
          <div>
            Workspace <ChevronRight size={14} />
            <span>{project ? project.name : page}</span>
          </div>
          <div className="global-actions"><button aria-label="Wallet and usage" className="square" onClick={()=>void navigate('Wallet')}><Wallet size={17}/></button><button aria-label="Notifications and activity" className="square" onClick={()=>void navigate('Notifications')}><Bell size={17}/></button><span className="status-chip">
            <i /> {connection}
          </span></div>
        </header>
        <main className="content">
          {feedback}
          {project ? (
            <>
              <div className="project-heading">
                <button className="back" onClick={() => navigate("Stories")}>
                  <ArrowLeft size={17} /> All stories
                </button>
                <div className="heading-row">
                  <div>
                    <p className="eyebrow">STORY WORKSPACE</p>
                    <h1>{project.name}</h1>
                    <p className="muted">
                      {project.description ||
                        "Build the world behind your story."}
                    </p>
                  </div>
                  <button
                    className="secondary"
                    onClick={() => setModal("edit")}
                  >
                    <Settings size={16} /> Story settings
                  </button>
                </div>
              </div>
              <div className="studio-toolbar">
                <div className="tabs">
                  {[
                    { name: "Bible", icon: BookOpen },
                    { name: "3D Viewer", icon: Box },
                    { name: "Video", icon: Clapperboard },
                  ].map(({ name, icon: Icon }) => (
                    <button
                      key={name}
                      className={tab === name ? "selected" : ""}
                      onClick={() => selectTab(name)}
                    >
                      <Icon size={17} />
                      {name}
                    </button>
                  ))}
                </div>
                <div className="production-select">
                  <select
                    aria-label="Production"
                    value={productionId}
                    onChange={(e) => setProductionId(e.target.value)}
                  >
                    <option value="">Select a production</option>
                    {productions.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.name}
                      </option>
                    ))}
                  </select>
                  <button
                    aria-label="Create production"
                    className="square"
                    disabled={project.status !== "active"}
                    onClick={() => setModal("production")}
                  >
                    <Plus size={17} />
                  </button>
                </div>
              </div>
              {loading ? (
                <div className="loading">
                  <LoaderCircle className="spin" /> Loading story
                </div>
              ) : tab === "Bible" ? (
                <section>
                  <div className="section-header">
                    <div>
                      <h2>
                        Story sources <span>{sources.length}</span>
                      </h2>
                      <p className="muted">
                        The original words and ideas that ground your world.
                      </p>
                    </div>
                    <button
                      className="primary"
                      disabled={project.status !== "active"}
                      onClick={() => setModal("source")}
                    >
                      <Plus size={17} /> Add source
                    </button>
                  </div>
                  {sources.length ? (
                    <div className="source-grid">
                      {sources.map((s) => (
                        <article className="source-card" key={s.id}>
                          <div className="card-kicker">
                            <FileText size={18} />
                            <span>{(s.origin??'authored').replaceAll('_',' ').toUpperCase()}</span>
                          </div>
                          <h3>{s.title}</h3>
                          <p>{s.authored_text.slice(0,420)}{s.authored_text.length>420?'…':''}</p>
                          <button className="secondary" onClick={()=>setReadingSource(s)}>Read source · {s.authored_text.length.toLocaleString()} characters</button>
                          <footer>
                            <Check size={14} /> Saved source
                          </footer>
                        </article>
                      ))}
                    </div>
                  ) : (
                    <div className="empty">
                      <FileText size={34} />
                      <h3>Give your story a starting point.</h3>
                      <p>Add a scene, a character note, or your first draft.</p>
                      <button
                        className="secondary"
                        onClick={() => setModal("source")}
                        disabled={project.status !== "active"}
                      >
                        Add your first source <ArrowUpRight size={16} />
                      </button>
                    </div>
                  )}
                  <SourceUploads projectId={project.id} api={api} readOnly={project.status!=='active'} onSourcesChanged={()=>void api(`/projects/${project.id}/sources`).then(data=>setSources(data.sources)).catch(e=>setError(e.message))}/>
                  <BiblePanel key={project.id} project={project} sources={sources} api={api}/>
                </section>
              ) : <Suspense fallback={<div className="loading">Opening the editor…</div>}>
                {tab==='3D Viewer' ? <SpatialPanel key={productionId||project.id} productionId={productionId} projectId={project.id} api={api} readOnly={project.status!=='active'}/> : <><div className="mode-switch">{['Video','Comic'].map(m=><button key={m} className={mode===m?'selected':''} onClick={()=>setMode(m)}>{m}</button>)}</div><OutputPanel key={productionId||project.id} productionId={productionId} projectId={project.id} api={api} readOnly={project.status!=='active'} mode={mode}/></>}
              </Suspense>}
            </>
          ) : page === "Stories" ? (
            <>
              <div className="heading-row">
                <div>
                  <p className="eyebrow">A SPACE FOR WHAT COMES NEXT</p>
                  <h1>Your stories.</h1>
                  <p className="muted">
                    Build worlds. Find their voices. Bring them to life.
                  </p>
                </div>
                <button className="primary" onClick={() => setModal("project")}>
                  <Plus size={18} /> New story
                </button>
              </div>
              <div className="shelf-toolbar">
                <div className="shelf-controls"><select aria-label="Filter stories" value={filter} onChange={e=>setFilter(e.target.value)}><option value="active">Active stories</option><option value="archived">Archived stories</option><option value="all">All stories</option></select><select aria-label="Sort stories" value={sort} onChange={e=>setSort(e.target.value)}><option value="recent">Recently updated</option><option value="name">Name A–Z</option></select></div>
                <label className="search">
                  <Search size={17} />
                  <input
                    aria-label="Search stories"
                    placeholder="Search your stories"
                    value={search}
                    onChange={(e) => setSearch(e.target.value)}
                  />
                </label>
              </div>
              {loading ? (
                <div className="loading">
                  <LoaderCircle className="spin" /> Loading your stories
                </div>
              ) : (
                <div className="story-grid">
                  {visible.map((p, i) => (
                    <div className="story-card-wrap" key={p.id}>
                    <StoryCoverMenu projectId={p.id} projectName={p.name} readOnly={p.status!=='active'} api={api} onChanged={()=>void api("/projects").then(r=>setProjects(r.projects)).catch(()=>{})}/>
                    <button
                      className="story-card"
                      onClick={() => open(p)}
                    >
                      {p.cover_url ? (
                        <div className="cover cover-image">
                          <img src={p.cover_url} alt="" loading="lazy" />
                          <div className="cover-title">{p.name}</div>
                          <ArrowUpRight className="cover-arrow" size={23} />
                        </div>
                      ) : (
                      <div className={`cover cover-${i % 4}`}>
                        <div className="cover-line" />
                        <span className="cover-number">
                          {String(i + 1).padStart(2, "0")}
                        </span>
                        <div className="cover-title">{p.name}</div>
                        <span className="cover-caption">
                          A WORLD IN THE MAKING
                        </span>
                        <ArrowUpRight className="cover-arrow" size={23} />
                      </div>
                      )}
                      <div className="story-meta">
                        <h3>{p.name}</h3>
                        <p>
                          {p.status === "archived" ? (
                            <>
                              <Archive size={13} /> Archived
                            </>
                          ) : (
                            <>
                              Updated{" "}
                              {new Date(p.updated_at).toLocaleDateString(
                                undefined,
                                { month: "short", day: "numeric" },
                              )}
                            </>
                          )}
                        </p>
                      </div>
                    </button>
                    </div>
                  ))}
                  {!search && (
                    <button
                      className="new-card"
                      onClick={() => setModal("project")}
                    >
                      <span>
                        <Plus size={25} />
                      </span>
                      <h3>A new beginning.</h3>
                      <p>Your next story starts here.</p>
                    </button>
                  )}
                </div>
              )}
              {search && !visible.length && (
                <div className="empty">
                  <Search size={30} />
                  <h3>No matching stories</h3>
                  <p>Try another name.</p>
                </div>
              )}
              <div className="shelf-footer">
                <span>IDEA → STORY → WORLD → FRAME</span>
                <p>Make something only you could imagine.</p>
              </div>
            </>
          ) : <><div className="account-subnav">{['Settings','Privacy','Legal'].includes(page) && ['Settings','Privacy','Legal'].map(name=><button key={name} className={page===name?'selected':''} onClick={()=>void navigate(name)}>{name==='Legal'?'Terms & policies':name}</button>)}</div><AccountPanels page={page} api={api} sessionEmail={session.user.email??''} account={account} onAccountChange={setAccount}/></>
          }
        </main>
        <footer className="bottom-bar">
          MORPHEUS WIRE <span>PRIVATE DEVELOPMENT PREVIEW</span>
          <span>Build your story, one detail at a time.</span>
        </footer>
      </div>
      {readingSource&&<SourceReader source={readingSource} close={()=>setReadingSource(null)}/>}
      {modal && (
        <div
          className="modal-shade"
          onClick={() => {
            if (!busy) setModal(null);
          }}
        >
          <section
            role="dialog"
            aria-modal="true"
            aria-labelledby="dialog-title"
            className="modal"
            onClick={(e) => e.stopPropagation()}
          >
            <header>
              <div>
                <p className="eyebrow">
                  {modal === "source"
                    ? "YOUR STORY’S FOUNDATION"
                    : "MAKE IT YOURS"}
                </p>
                <h2 id="dialog-title">
                  {modal === "project"
                    ? "Start a new story"
                    : modal === "source"
                      ? "Add a story source"
                      : modal === "edit"
                        ? "Story settings"
                        : "New production"}
                </h2>
              </div>
              <button
                className="square"
                aria-label="Close dialog"
                disabled={busy}
                onClick={() => setModal(null)}
              >
                <X size={20} />
              </button>
            </header>
            {error && (
              <p role="alert" className="error-text">
                {error}
              </p>
            )}
            <form onSubmit={save}>
              <label>
                {modal === "source" ? "Source title" : "Name"}
                <input
                  ref={sourceNameRef}
                  autoFocus
                  name="name"
                  maxLength={modal === "source" ? 200 : 120}
                  defaultValue={modal === "edit" ? project?.name : ""}
                  required
                  placeholder={
                    modal === "source"
                      ? "A scene, a note, a beginning…"
                      : "Give it a name"
                  }
                />
              </label>
              {modal === "source" ? (
                <><label className="upload-source">Import text or Markdown<input type="file" accept=".txt,.md,.markdown,.fountain,text/plain,text/markdown" onChange={async e=>{
                  const file=e.target.files?.[0]; if(!file) return;
                  if(file.size>8*1024*1024) {setError('Source files must be smaller than 8 MiB.'); return;}
                  if(!/\.(txt|md|markdown|fountain)$/i.test(file.name)) {setError('Choose a text or Markdown file.'); return;}
                  try {const text=await file.text(); if(!text.trim() || text.includes('\u0000')) throw new Error('This file does not contain readable text.');
                    if(sourceTextRef.current) sourceTextRef.current.value=text;
                    if(sourceNameRef.current && !sourceNameRef.current.value) sourceNameRef.current.value=file.name;
                    setSourceOrigin('uploaded_text'); setError('');
                  } catch(error) {setError((error as Error).message);}
                }}/><small className="muted">Text and Markdown up to 8 MiB. Review the text before saving.</small></label><label>
                  Source text
                  <textarea
                    ref={sourceTextRef}
                    name="text"
                    required
                    rows={9}
                    placeholder="Paste or write your original source here…"
                  />
                </label></>
              ) : modal === "production" ? (
                <label>
                  Output format
                  <select name="output_mode">
                    <option value="video">Video</option>
                    <option value="comic">Comic</option>
                  </select>
                </label>
              ) : (
                <label>
                  Description <span className="muted">(optional)</span>
                  <textarea
                    name="description"
                    rows={4}
                    maxLength={10000}
                    defaultValue={modal === "edit" ? project?.description : ""}
                    placeholder="What’s the story you want to tell?"
                  />
                </label>
              )}
              {modal === "edit" && (
                <label>
                  Status
                  <select name="status" defaultValue={project?.status}>
                    <option value="active">Active</option>
                    <option value="archived">Archived</option>
                  </select>
                </label>
              )}
              <footer>
                <button
                  type="button"
                  className="secondary"
                  disabled={busy}
                  onClick={() => setModal(null)}
                >
                  Cancel
                </button>
                <button className="primary" disabled={busy}>
                  {busy ? (
                    <LoaderCircle size={17} className="spin" />
                  ) : (
                    <Check size={17} />
                  )}{" "}
                  {modal === "project"
                    ? "Create story"
                    : modal === "source"
                      ? "Save source"
                      : modal === "edit"
                        ? "Save changes"
                        : "Create production"}
                </button>
              </footer>
            </form>
            {modal==='edit'&&project&&<ProjectDeletionPanel api={api} project={project} onDeleted={()=>{setModal(null);setProject(null);void load();window.location.hash='/stories';}}/>}
          </section>
        </div>
      )}
    </div>
  );
}
createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
);
