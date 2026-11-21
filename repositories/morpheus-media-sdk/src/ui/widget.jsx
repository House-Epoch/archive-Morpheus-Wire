import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import mark from '../brand/morpheus-mark-gradient.svg';
import { connectHost, isCompact, payloadOf, previewsOf, viewOf } from './bridge.js';
import { COLOR, chrLabel, keyOf, kindOf, selectionPayload, storyOf } from './data.js';
import { Library } from './library.jsx';
import { MediaView } from './media.jsx';
import { Icon, Preview } from './parts.jsx';
import { ProjectView } from './project.jsx';
import { css } from './styles.js';
import { VideoView } from './video.jsx';

const key = () => 'ui-' + crypto.randomUUID();
const REFRESH_AFTER = new Set(['graph_node', 'update_story_node', 'link_node_media', 'run_graph_batch', 'run_link_media', 'finalize_media_upload', 'save_graph', 'generate_story_bible']);
// The inspector's three views. Older tool results name graph, timeline, world or documents: they open Project.
const TABS = [['project', 'Project'], ['media', 'Media'], ['video', 'Video']];
// The panel beside the host's chat: half (drawers float over the view) or extended (drawers dock beside it).
// Extended by default when the host gives the panel 1100px or more. Remembered in this browser.
const panel = {
  get: () => { try { return localStorage.getItem('mw-panel'); } catch { return null; } },
  set: v => { try { localStorage.setItem('mw-panel', v); } catch { /* storage may be blocked */ } },
};
const tabOf = id => (id === 'media' || id === 'video' ? id : 'project');
// The side tab and sidebar open with no project: reopen the last one in this browser.
const last = {
  get: () => { try { return localStorage.getItem('mw-last-project'); } catch { return null; } },
  set: id => { try { localStorage.setItem('mw-last-project', id); } catch { /* storage may be blocked */ } },
};

// In the chat: the graph with its scope bar, as the showcase of the project and of each change. After a change, a bar
// says what changed against the previous graph revision, with Undo (asks the chat to restore it) and Keep.
function InlineCard({ story, diff, onUndo, onKeep, onOpen, onProjects, children }) {
  return (
    <div className="inline-bare">
      <div className="inline-top">
        {/* A conversation is dedicated to one project: no way back to the library from the chat card; the full plugin
            page keeps its Projects button. */}
        <b>{story.project?.name || 'Untitled'}</b>
        <span className="spacer" />
        <button type="button" className="inline-link" onClick={() => onOpen('project')}>Open<Icon name="expand" size={13} /></button>
      </div>
      {diff ? <DiffBar diff={diff} onUndo={onUndo} onKeep={onKeep} /> : null}
      {story.nodes.length ? <div className="inline-graph">{children}</div>
        : <p className="faint inline-empty">Nothing in this project yet. Talk through the story in the chat; the graph builds here as it does.</p>}
    </div>
  );
}

// What a change did to the graph, against the previous revision, with Undo (asks the chat to restore it) and Keep.
function DiffBar({ diff, onUndo, onKeep }) {
  return (
    <div className="diff-bar" role="status">
      <span className="mono">Graph r{diff.from} → r{diff.to}</span>
      {diff.added.size ? <span className="is-added">+{diff.added.size} added</span> : null}
      {diff.changed.size ? <span className="is-changed">{diff.changed.size} changed</span> : null}
      {diff.removed.length ? <span className="is-removed" title={diff.removed.map(r => r.label).join(', ')}>−{diff.removed.length} removed</span> : null}
      {!diff.added.size && !diff.changed.size && !diff.removed.length ? <span className="faint">No node changes</span> : null}
      <span className="spacer" />
      {onUndo ? <button type="button" className="sc-btn" onClick={onUndo}>Undo</button> : null}
      <button type="button" className="sc-btn" onClick={onKeep}>Keep</button>
    </div>
  );
}

// The graph document at this revision and the one before, read back in pages and compared node by node.
async function readGraph(host, projectId, revision) {
  let text = '', offset = 0;
  for (let i = 0; i < 40; i++) {
    const r = await host.call('read_document', { project_id: projectId, path: 'graph/project_graph.json', revision, offset, limit: 64 });
    const page = payloadOf(r);
    if (r?.isError || typeof page?.content !== 'string') return null;
    text += page.content;
    offset += page.content.length;
    if (!page.content.length || offset >= (page.total_characters ?? offset)) break;
  }
  return JSON.parse(text);
}
async function graphDiff(host, data, revision) {
  const [before, after] = await Promise.all([readGraph(host, data.project.id, revision - 1), readGraph(host, data.project.id, revision)]);
  if (!before || !after) return null;
  const k = n => (n.scope ? n.scope + '|' : '') + n.cid;
  const edgesOf = g => { const m = new Map(); for (const e of g.edges || []) { const f = e.from_cid || e.from?.cid || e.from; if (!m.has(f)) m.set(f, []); m.get(f).push(JSON.stringify(e)); } for (const l of m.values()) l.sort(); return m; };
  const eb = edgesOf(before), ea = edgesOf(after);
  const sig = (n, edges) => JSON.stringify({ t: n.type, f: n.fields ?? null, b: n.body ?? null, e: edges.get(n.cid) || [] });
  const was = new Map((before.nodes || []).map(n => [k(n), n]));
  const now = new Map((after.nodes || []).map(n => [k(n), n]));
  const added = new Set(), changed = new Set(), removed = [];
  for (const [key, n] of now) { const o = was.get(key); if (!o) added.add(keyOf(n.cid, n.scope)); else if (sig(o, eb) !== sig(n, ea)) changed.add(keyOf(n.cid, n.scope)); }
  for (const [key, o] of was) if (!now.has(key)) removed.push({ key, label: o.fields?.name || o.fields?.title || o.label || o.cid });
  return { from: revision - 1, to: revision, added, changed, removed };
}

// The graph over any view on a phone: snaps up from the bottom; flick the handle down, tap outside or close to put it away.
function GraphSheet({ children, onClose }) {
  const [dy, setDy] = useState(0);
  const from = useRef(null);
  const down = e => { from.current = { y: e.clientY, t: Date.now() }; e.currentTarget.setPointerCapture?.(e.pointerId); };
  const move = e => { if (from.current) setDy(Math.max(0, e.clientY - from.current.y)); };
  const up = e => {
    if (!from.current) return;
    const d = e.clientY - from.current.y, fast = d / Math.max(1, Date.now() - from.current.t) > 0.5;
    from.current = null;
    if (d > 90 || (fast && d > 30)) onClose(); else setDy(0);
  };
  return (
    <div className="sheet-scrim" onClick={e => { if (e.target === e.currentTarget) onClose(); }}>
      <section className="sheet" role="dialog" aria-label="Story graph" style={{ transform: dy ? 'translateY(' + dy + 'px)' : undefined }}>
        <div className="sheet-grab" onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={() => { from.current = null; setDy(0); }}>
          <span aria-hidden="true" /><b>Story graph</b>
          <button type="button" className="round" aria-label="Close the graph" onPointerDown={e => e.stopPropagation()} onClick={onClose}><Icon name="x" size={16} /></button>
        </div>
        <div className="sheet-body">{children}</div>
      </section>
    </div>
  );
}

function Workspace() {
  const host = useRef(null);
  const [data, setData] = useState(null);
  const [library, setLibrary] = useState(null);
  // The project this conversation is tied to: the last one opened here, until cleared or another is opened.
  const [bound, setBound] = useState(null);
  const [previews, setPreviews] = useState({});
  const [tab, setTab] = useState('project');
  // What the person last clicked: { type: node | chr_event | media, key?, asset_id?, label? }. Pinned until cleared.
  const [selection, setSelection] = useState(null);
  const [start, setStart] = useState(0);
  const [win, setWin] = useState(null);
  const [anchor, setAnchor] = useState(null);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState('Connecting…');
  const [error, setError] = useState('');
  const [ctx, setCtx] = useState({ displayMode: 'inline', available: ['inline', 'fullscreen'] });
  const [expanded, setExpanded] = useState(false);
  // After a change to the graph: what changed against the previous graph revision ({ from, to, added, changed, removed }).
  const [diff, setDiff] = useState(null);
  const diffNext = useRef(false);
  const [width, setWidth] = useState(() => window.innerWidth);
  const [panelMode, setPanelMode] = useState(() => panel.get());
  useEffect(() => { const on = () => setWidth(window.innerWidth); window.addEventListener('resize', on); return () => window.removeEventListener('resize', on); }, []);
  // A phone is a narrow, touch-first screen; a narrow desktop panel keeps its mouse controls.
  const phone = width <= 640 && window.matchMedia?.('(pointer: coarse)').matches;
  const half = !phone && (panelMode ? panelMode === 'half' : width < 1100);
  const setPanel = v => { setPanelMode(v); panel.set(v); };
  const projectRef = useRef(null);
  const pending = useRef(null);
  const fetched = useRef(false);
  const autoOpened = useRef(false);
  const focus = useRef(null);
  const inspector = ctx.displayMode === 'fullscreen' || expanded;
  const inspectorRef = useRef(inspector);
  inspectorRef.current = inspector;
  const story = useMemo(() => (data ? storyOf(data) : null), [data]);

  const applyRef = useRef(null);
  const fetchFull = useCallback(payload => {
    // structuredContent alone is the compact summary; ask once for the full result, which carries _meta.
    if (fetched.current) { setError('ChatGPT did not pass the workspace data. Reopen Morpheus Wire.'); return; }
    fetched.current = true;
    void host.current.call('open_workspace', payload.project ? { project_id: payload.project.id } : {}).then(r => applyRef.current(r)).catch(e => setError(e.message));
  }, []);

  const apply = useCallback(result => {
    if (!result) return;
    if (result.isError) { setError(result.content?.[0]?.text || 'That did not work.'); return; }
    const payload = payloadOf(result), view = viewOf(result);
    // A read made with known_revision that found nothing new.
    if (payload?.not_modified) { setStatus(''); return; }
    if (isCompact(payload)) { if (host.current) fetchFull(payload); else pending.current = payload; return; }
    fetched.current = false;
    const signed = previewsOf(result);
    if (signed) setPreviews(p => ({ ...p, ...signed }));
    if (payload?.project) {
      if (projectRef.current !== payload.project.id) { setSelection(null); setStart(0); }
      projectRef.current = payload.project.id;
      setBound({ id: payload.project.id, name: payload.project.name });
      last.set(payload.project.id);
      setData(payload);
      setLibrary(null);
      if (view.tab) setTab(tabOf(view.tab));
      if (view.focus) focus.current = view.focus;
    } else if (payload?.projects) {
      setLibrary(payload.projects);
      setData(null);
    } else if (REFRESH_AFTER.has(view.tool)) {
      diffNext.current = true;
      void refresh(view.project_id || projectRef.current);
    }
    setStatus('');
  }, [fetchFull]);
  applyRef.current = apply;

  const refresh = useCallback(async (projectId = projectRef.current) => {
    if (!projectId || !host.current) return;
    applyRef.current(await host.current.call('open_workspace', { project_id: projectId }));
  }, []);

  useEffect(() => {
    let alive = true;
    connectHost(r => { if (alive) applyRef.current(r); }, c => { if (alive) setCtx(c); })
      .then(h => {
        host.current = h;
        if (pending.current) { fetchFull(pending.current); pending.current = null; }
        setStatus(s => (s === 'Connecting…' ? 'Waiting for the workspace…' : s));
      })
      .catch(e => setError(e.message));
    return () => { alive = false; };
  }, [fetchFull]);

  // Keep the already-designed graph, node drawers, thumbnails and chronology current
  // when ChatGPT executes multiple graph writes without remounting this SDK panel.
  const refreshingWorkspace = useRef(false);
  useEffect(() => {
    if (!story || !data?.project?.id) return undefined;
    let alive = true;
    const tick = async () => {
      if (!alive || refreshingWorkspace.current || document.visibilityState === 'hidden' || !host.current) return;
      refreshingWorkspace.current = true;
      try {
        const next = await host.current.call('open_workspace', {project_id: data.project.id});
        if (!alive || !next || next.isError) return;
        const payload = payloadOf(next);
        if (!payload?.project || payload.project.id !== data.project.id || isCompact(payload)) return;
        const oldRevision = data.project?.revision ?? data.project_revision;
        const newRevision = payload.project?.revision ?? payload.project_revision;
        const oldGraphRev = (data.documents || []).find(d=>d.path==='graph/project_graph.json')?.revision;
        const newGraphRev = (payload.documents || []).find(d=>d.path==='graph/project_graph.json')?.revision;
        if (newRevision !== oldRevision || newGraphRev !== oldGraphRev) {
          diffNext.current = true;
          applyRef.current(next);
        }
      } catch { /* an intermittent poll failure must not interrupt the conversation */ }
      finally { refreshingWorkspace.current = false; }
    };
    const timer = setInterval(tick, 10000);
    return () => {alive=false;clearInterval(timer);};
  }, [data?.project?.id, data?.project?.revision, data?.project_revision, story]);
  // The host's focus (a cid) becomes the selection and opens in Project.
  useEffect(() => {
    if (!story || !focus.current) return;
    const n = story.nodes.find(x => x.cid === focus.current);
    focus.current = null;
    if (!n) return;
    setSelection({ type: story.indexOf.has(n.key) ? 'chr_event' : 'node', key: n.key });
    setAnchor({ key: n.key, open: true });
  }, [story]);
  useEffect(() => { if (story && selection?.key && !story.byKey.has(selection.key)) setSelection(null); }, [story, selection]);

  // The selection travels to the host as model context (and widget state on the older ChatGPT bridge), and again
  // when the window slides. It is never written to the server.
  const sent = useRef(false);
  useEffect(() => {
    if (!story || !host.current?.select) return undefined;
    const timer = setTimeout(() => {
      sent.current = Boolean(selection);
      void Promise.resolve(host.current.select(selectionPayload(story, selection, win))).catch(() => {});
    }, 250);
    return () => clearTimeout(timer);
  }, [selection, win?.start_chr_index, win?.total_chr, story]);

  // With the library open, the chat learns which projects exist, so when someone arrives with an idea it can ask
  // whether to start a new project for it or continue one of these, then create or open it.
  useEffect(() => {
    if (!library || story || !host.current?.select) return undefined;
    const timer = setTimeout(() => {
      const list = library.map(p => '"' + p.name + '" (project_id ' + p.id + ')').join(', ');
      const summary = 'The Morpheus Wire project library is open with ' + library.length + ' project' + (library.length === 1 ? '' : 's') + (list ? ': ' + list : '') + '.'
        + (bound ? ' This conversation has been working on "' + (bound.name || 'a project') + '"; if the person wants to switch, open the one they pick.' : '')
        + ' If the person brings a new idea, ask whether to start a new project for it or continue one of these. For a new one, call create_project with a short name drawn from the idea, then open_workspace with its project_id; to continue, call open_workspace with the chosen project_id. Keep using that project_id for the rest of this conversation.';
      void Promise.resolve(host.current.select({ kind: 'morpheus.library/v1', projects: library.map(p => ({ id: p.id, name: p.name })), project: bound, summary })).catch(() => {});
    }, 250);
    return () => clearTimeout(timer);
  }, [library, story, bound]);

  const run = async (fn, label) => {
    if (busy || !host.current) return;
    setBusy(true); setError(''); setStatus(label || '');
    try { await fn(host.current); } catch (e) { setError(e.message || 'That did not work.'); } finally { setBusy(false); setStatus(''); }
  };

  // Signed preview URLs last five minutes: refresh one when it fails to load.
  const refreshing = useRef(new Set());
  const expired = useCallback(assetId => {
    if (!host.current || !projectRef.current || refreshing.current.has(assetId)) return;
    refreshing.current.add(assetId);
    void host.current.call('refresh_media_preview', { project_id: projectRef.current, asset_id: assetId })
      .then(r => { const url = r?._meta?.previewUrl || previewsOf(r)?.[assetId]; if (url) setPreviews(p => ({ ...p, [assetId]: url })); })
      .catch(() => {})
      .finally(() => setTimeout(() => refreshing.current.delete(assetId), 60000));
  }, []);

  // Compare the graph with its previous revision once a change has come in.
  useEffect(() => {
    if (!story || !diffNext.current || !host.current) return undefined;
    diffNext.current = false;
    const doc = (data.documents || []).find(d => d.path === 'graph/project_graph.json');
    if (!doc || doc.revision < 2) return undefined;
    let alive = true;
    void graphDiff(host.current, data, doc.revision).then(d => { if (alive && d) setDiff(d); }).catch(() => {});
    return () => { alive = false; };
  }, [story]);
  const undo = () => {
    if (!diff || !host.current?.message) return;
    void Promise.resolve(host.current.message('Undo the last graph change in "' + (data.project.name || 'this project') + '": restore graph revision ' + diff.from + ' (it is revision ' + diff.to + ' now), then show me the workspace.')).catch(() => {});
    setDiff(null);
  };
  // Untie the conversation from its project: the chat is told no project is selected.
  const unbind = () => {
    setBound(null);
    void Promise.resolve(host.current?.select?.({ kind: 'morpheus.selection/v1', project: null, selection: { type: 'none' }, pinned: false,
      summary: 'No Morpheus Wire project is selected in this conversation now. Ask which project to use before calling Morpheus Wire tools.' })).catch(() => {});
  };
  const tabKey = e => {
    const i = TABS.findIndex(([id]) => id === tab);
    const to = { ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: TABS.length - 1 }[e.key];
    if (to === undefined) return;
    e.preventDefault();
    const next = TABS[(to + TABS.length) % TABS.length][0];
    setTab(next);
    e.currentTarget.querySelector('#tab-' + next)?.focus();
  };
  const toProjects = () => run(h => h.call('open_workspace', {}).then(apply), 'Opening your projects…');

  const clear = useCallback(() => setSelection(null), []);
  const open = (next, nodeKey) => {
    setTab(next);
    if (nodeKey && story) { setSelection({ type: story.indexOf.has(nodeKey) ? 'chr_event' : 'node', key: nodeKey }); setAnchor({ key: nodeKey, open: true }); }
    setExpanded(true);
    if (ctx.displayMode !== 'fullscreen' && ctx.available.includes('fullscreen')) void host.current?.display('fullscreen')?.catch?.(() => {});
  };
  const showNode = nodeKey => {
    setTab('project');
    setSelection({ type: story.indexOf.has(nodeKey) ? 'chr_event' : 'node', key: nodeKey });
    setAnchor({ key: nodeKey, open: true });
  };
  const backToChat = () => { setExpanded(false); void host.current?.display('inline')?.catch?.(() => {}); };
  // Minimize keeps the inspector floating over the chat where the host allows it (picture in picture), else the card.
  const minimize = () => {
    if (ctx.available.includes('pip')) void host.current?.display('pip')?.catch?.(() => {});
    else backToChat();
  };
  const upload = file => run(async h => {
    const reserved = await h.call('reserve_media_upload', { project_id: data.project.id, idempotency_key: key(), filename: file.name.replace(/[^A-Za-z0-9_.-]/g, '_').replace(/^[^A-Za-z0-9]+/, 'f').slice(0, 100), mime_type: file.type, size: file.size, metadata: { name: file.name } });
    if (reserved.isError) throw Error(reserved.content?.[0]?.text);
    const capability = reserved._meta?.upload, assetId = payloadOf(reserved)?.asset_id;
    if (!capability || !assetId) throw Error('This host did not pass the upload capability to the workspace.');
    const form = new FormData();
    form.append('cacheControl', '3600');
    form.append('', file);
    const put = await fetch(capability.signedUrl, { method: 'PUT', body: form, headers: { 'x-upsert': 'false' } });
    if (!put.ok) throw Error('Upload failed (' + put.status + ').');
    const done = await h.call('finalize_media_upload', { project_id: data.project.id, idempotency_key: key(), asset_id: assetId });
    if (done.isError) throw Error(done.content?.[0]?.text);
    await refresh();
  }, 'Uploading…');

  // On a desktop the workspace lives in the host's side panel, beside the host's own chat: a new project result
  // opens it there once. Remembered per project revision, so older messages in the thread do not reopen it.
  useEffect(() => {
    if (!story || phone || inspector || !host.current || !ctx.available.includes('fullscreen')) return;
    const seen = 'mw-opened-' + data.project.id + '-' + data.project.revision;
    try { if (localStorage.getItem(seen)) return; localStorage.setItem(seen, '1'); } catch { /* storage may be blocked */ }
    open(tab);
  }, [story, phone, inspector, ctx.available]);

  const counts = story ? { media: story.media.length, video: story.events.filter(e => story.stateOf.get(e.key).clip).length } : {};
  const chip = selection && story ? (() => {
    const n = selection.key ? story.byKey.get(selection.key) : null;
    const index = n ? story.indexOf.get(n.key) : undefined;
    return {
      name: (n ? (index !== undefined ? chrLabel(index + 1) + ' · ' + n.label : n.label) : selection.label || 'Media')
        + (selection.time_ms != null ? ' @ ' + Math.floor(selection.time_ms / 60000) + ':' + String(Math.round(selection.time_ms / 1000) % 60).padStart(2, '0') : ''),
      id: n ? n.cid + (selection.asset_id ? ' · asset ' + selection.asset_id.slice(0, 8) : '') : 'asset ' + selection.asset_id.slice(0, 8),
      color: index !== undefined ? '#ff7eb6' : n ? COLOR[n.category] : '#8df0ff',
    };
  })() : null;
  // In the chat a project is just the graph, floating on the conversation: no frame, no header, no fill.
  const bare = (Boolean(story) || Boolean(library)) && !inspector;
  useEffect(() => { document.documentElement.classList.toggle('is-bare', bare); }, [bare]);
  // Floating in the chat it takes the host's light or dark, so the frame's canvas and our ink both match the conversation.
  const light = bare && ctx.theme === 'light';
  useEffect(() => {
    const el = document.documentElement;
    el.classList.toggle('is-light', light);
    el.style.colorScheme = light ? 'light' : 'dark';
  }, [light]);
  const shared = { story, previews, selection, onSelect: setSelection, onClear: clear, onExpired: expired, half, diff, bare };
  const canChat = ctx.displayMode !== 'inline' && ctx.available.includes('inline');
  const [menu, setMenu] = useState(false);
  const [map, setMap] = useState(false);
  useEffect(() => { if (!inspector) setMap(false); }, [inspector]);
  const project = story && <ProjectView {...shared} host={host.current} start={start} setStart={setStart} anchor={anchor} onAnchored={() => setAnchor(null)} onWindow={setWin} />;

  return (
    <div style={{ paddingTop: ctx.insets?.top || 0, paddingBottom: ctx.insets?.bottom || 0, paddingLeft: ctx.insets?.left || 0, paddingRight: ctx.insets?.right || 0 }} className={'shell' + (inspector ? ' inspector' : '') + (half ? ' is-half' : '') + (phone ? ' is-phone' : '')}>
      <style>{css}</style>
      {bare ? null : <header className="top">
        {data ? <button type="button" className="sc-btn lb-back" onClick={toProjects} aria-label="Back to your projects"><Icon name="left" size={14} /><span>Projects</span></button> : null}
        <div className="brand">
          <img src={mark} alt="Morpheus Wire" />
          <span className="word">Morpheus<em>Wire</em></span>
          {data && <><span className="crumb-sep" aria-hidden="true">/</span><span className="crumb" title={data.project.name}>{data.project.name}</span></>}
        </div>
        {story && inspector && (
          <nav className="sc-tabs" role="tablist" aria-label="Inspector views" onKeyDown={tabKey}>
            {TABS.map(([id, label]) => (
              <button key={id} id={'tab-' + id} type="button" role="tab" aria-selected={tab === id} aria-controls="mw-view" tabIndex={tab === id ? 0 : -1} onClick={() => setTab(id)}>
                {label}{counts[id] ? <span className="sc-count">{counts[id]}</span> : null}
              </button>
            ))}
          </nav>
        )}
        <span className="spacer" />
        {chip && inspector && (
          <div className="pin" title="The chat sees this selection as context">
            <Icon name="target" size={14} />
            <span className="pin-label">In chat context</span>
            <span className="dot" style={{ '--c': chip.color }} aria-hidden="true" />
            <span className="pin-name">{chip.name}</span>
            <span className="pin-id">{chip.id}</span>
            <button type="button" className="round" aria-label="Clear the selection" onClick={clear}><Icon name="x" size={14} /></button>
          </div>
        )}
        {inspector && data && (
          <div className="menu-wrap">
            <button type="button" className="round" aria-label="Settings" aria-expanded={menu} onClick={() => setMenu(m => !m)}><Icon name="gear" size={18} /></button>
            {menu && (
              <div className="menu" role="menu" onClick={() => setMenu(false)}>
                <button type="button" role="menuitem" onClick={() => run(h => h.call('open_workspace', {}).then(apply))}>Projects</button>
                {chip && <button type="button" role="menuitem" onClick={clear}>Clear chat context · {chip.name}</button>}
                {!phone && <>
                  <button type="button" role="menuitemradio" aria-checked={half} onClick={() => setPanel('half')}>Drawers float over the view</button>
                  <button type="button" role="menuitemradio" aria-checked={!half} onClick={() => setPanel('extended')}>Drawers dock beside the view</button>
                  <button type="button" role="menuitem" onClick={minimize}>Minimize</button>
                </>}
                {canChat && <button type="button" role="menuitem" onClick={backToChat}>Back to chat</button>}
              </div>
            )}
          </div>
        )}
        {!inspector && data && !phone && <button type="button" className="sc-btn is-primary" onClick={() => open(tab)}>Open inspector</button>}
      </header>}
      {error && <p role="alert" className="error">{error}</p>}
      {library && <Library projects={library} busy={busy} lastId={last.get()} compact={!inspector} bound={bound} onUnbind={unbind}
        onAll={() => { setExpanded(true); if (ctx.available.includes('fullscreen')) void host.current?.display('fullscreen')?.catch?.(() => {}); }}
        onOpen={id => run(h => h.call('open_workspace', { project_id: id }).then(apply), 'Opening…')}
        onCreate={name => run(async h => { const r = await h.call('create_project', { idempotency_key: key(), name }); if (r.isError) throw Error(r.content?.[0]?.text); await refresh(payloadOf(r)?.id); }, 'Creating…')} />}
      {story && !inspector && <InlineCard story={story} diff={diff} onUndo={host.current?.message ? undo : null} onKeep={() => setDiff(null)} onOpen={open} onProjects={toProjects}>{project}</InlineCard>}
      {/* Phone: the chat and the details are two faces. The book flips between them; the map opens the graph over any view. */}
      {story && phone && (
        <div className="fab" style={{ bottom: 12 + (ctx.insets?.bottom || 0) }}>
          {inspector && tab !== 'project' && <button type="button" aria-label="Show the story graph" onClick={() => setMap(true)}><Icon name="map" size={20} /></button>}
          <button type="button" className="is-primary" aria-label={inspector ? 'Back to the chat' : 'Open the details'} onClick={() => (inspector ? backToChat() : open(tab))}><Icon name="book" size={20} /></button>
        </div>
      )}
      {map && story && <GraphSheet onClose={() => setMap(false)}>{project}</GraphSheet>}
      {story && inspector && diff ? <div className="diff-wrap"><DiffBar diff={diff} onUndo={host.current?.message ? undo : null} onKeep={() => setDiff(null)} /></div> : null}
      {story && inspector && (
        <main id="mw-view" className="stage-wrap" role="tabpanel" aria-labelledby={'tab-' + tab}>
          {tab === 'project' && !map && project}
          {tab === 'media' && <MediaView {...shared} onShowNode={showNode} busy={busy} onUpload={upload} />}
          {tab === 'video' && <VideoView {...shared} onShowNode={showNode} />}
        </main>
      )}
      {(status || busy) && <p role="status" className="status" style={{ padding: '0 14px 12px', margin: 0 }}>{status || 'Working…'}</p>}
    </div>
  );
}

createRoot(document.getElementById('root')).render(<Workspace />);
