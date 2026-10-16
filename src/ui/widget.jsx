import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import mark from '../brand/morpheus-mark-color.svg';
import { connectHost, isCompact, payloadOf, previewsOf, viewOf } from './bridge.js';
import { COLOR, chrLabel, kindOf, selectionPayload, storyOf } from './data.js';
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
// A horizontal swipe on a phone moves between the chat and the inspector. Ignores vertical scrolls and drags
// that start on the graph stage or a scrollable strip (they pan), unless they start at the screen edge.
function useSwipe(onSwipe, enabled) {
  const ref = useRef(null);
  useEffect(() => {
    const el = ref.current;
    if (!el || !enabled) return undefined;
    let from = null;
    const down = e => {
      if (e.pointerType === 'mouse') return;
      const edge = e.clientX < 28 || e.clientX > window.innerWidth - 28;
      if (!edge && e.target.closest?.('.pg-stage,.strip,.sc-segment,.vt-track,input,textarea')) return;
      from = { x: e.clientX, y: e.clientY, t: Date.now() };
    };
    const up = e => {
      if (!from) return;
      const dx = e.clientX - from.x, dy = e.clientY - from.y, fast = Date.now() - from.t < 700;
      from = null;
      if (fast && Math.abs(dx) > 70 && Math.abs(dx) > Math.abs(dy) * 1.6) onSwipe(dx > 0 ? 'right' : 'left');
    };
    const cancel = () => { from = null; };
    el.addEventListener('pointerdown', down);
    el.addEventListener('pointerup', up);
    el.addEventListener('pointercancel', cancel);
    return () => { el.removeEventListener('pointerdown', down); el.removeEventListener('pointerup', up); el.removeEventListener('pointercancel', cancel); };
  }, [onSwipe, enabled]);
  return ref;
}
const tabOf = id => (id === 'media' || id === 'video' ? id : 'project');
// The side tab and sidebar open with no project: reopen the last one in this browser.
const last = {
  get: () => { try { return localStorage.getItem('mw-last-project'); } catch { return null; } },
  set: id => { try { localStorage.setItem('mw-last-project', id); } catch { /* storage may be blocked */ } },
};

function Library({ projects, busy, onOpen, onCreate }) {
  const [name, setName] = useState('');
  return (
    <div className="body">
      <div className="list">
        {projects.map(p => <button key={p.id} type="button" onClick={() => onOpen(p.id)}><span>{p.name}</span><small>revision {p.revision}</small></button>)}
        {!projects.length && <p className="sc-empty">No projects yet.</p>}
      </div>
      <form className="row" style={{ marginTop: 12 }} onSubmit={e => { e.preventDefault(); if (name.trim()) onCreate(name.trim()); }}>
        <label className="field" style={{ flex: 1 }}>New project<input type="text" value={name} maxLength={120} onChange={e => setName(e.target.value)} /></label>
        <button type="submit" className="sc-btn is-primary" disabled={busy || !name.trim()} style={{ alignSelf: 'flex-end', minHeight: 40 }}>Create</button>
      </form>
    </div>
  );
}

// In the chat: counts, the nodes that have images, and a way into each view.
function InlineCard({ story, previews, onOpen, onExpired }) {
  const framed = story.nodes.filter(n => !story.indexOf.has(n.key)).map(n => ({ n, a: story.primaryOf(n.key) }))
    .filter(x => x.a?.status === 'ready' && kindOf(x.a) === 'image').slice(0, 12);
  const clips = story.events.filter(e => story.stateOf.get(e.key).clip).length;
  const stats = [[story.nodes.length - story.events.length, 'nodes'], [story.events.length, story.standIn ? 'scenes and beats' : 'CHR events'],
    [story.media.length, 'media'], [clips, 'clips']];
  return (
    <div className="body inline">
      <div className="stats">{stats.map(([n, label]) => <span key={label}><b>{n}</b> {label}</span>)}</div>
      {framed.length > 0 && <div className="strip">{framed.map(({ n, a }) => (
        <button key={n.key} type="button" className="thumb" style={{ '--c': COLOR[n.category] }} onClick={() => onOpen('project', n.key)}>
          <span className="frame"><Preview asset={a} url={previews[a.asset_id]} label={n.label} onExpired={onExpired} /></span>
          <span className="label"><span className="dot" aria-hidden="true" />{n.label}</span>
        </button>
      ))}</div>}
      <div className="views">{TABS.map(([id, label]) => <button key={id} type="button" onClick={() => onOpen(id)}>{label}</button>)}</div>
    </div>
  );
}

function Workspace() {
  const host = useRef(null);
  const [data, setData] = useState(null);
  const [library, setLibrary] = useState(null);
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
      last.set(payload.project.id);
      setData(payload);
      setLibrary(null);
      if (view.tab) setTab(tabOf(view.tab));
      if (view.focus) focus.current = view.focus;
    } else if (payload?.projects) {
      setLibrary(payload.projects);
      setData(null);
      // From the side tab or sidebar (no project given), go straight back to the last project, or the only one.
      const again = payload.projects.find(p => p.id === last.get()) || (payload.projects.length === 1 ? payload.projects[0] : null);
      if (again && inspectorRef.current && !autoOpened.current && host.current) {
        autoOpened.current = true;
        void host.current.call('open_workspace', { project_id: again.id }).then(r => applyRef.current(r));
      }
    } else if (REFRESH_AFTER.has(view.tool)) {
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
    if (!story || !host.current?.select || (!selection && !sent.current)) return undefined;
    const timer = setTimeout(() => {
      sent.current = Boolean(selection);
      void Promise.resolve(host.current.select(selectionPayload(story, selection, win))).catch(() => {});
    }, 250);
    return () => clearTimeout(timer);
  }, [selection, win?.start_chr_index, win?.total_chr, story]);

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

  const counts = story ? { media: story.media.length, video: story.events.filter(e => story.stateOf.get(e.key).clip).length } : {};
  const chip = selection && story ? (() => {
    const n = selection.key ? story.byKey.get(selection.key) : null;
    const index = n ? story.indexOf.get(n.key) : undefined;
    return {
      name: n ? (index !== undefined ? chrLabel(index + 1) + ' · ' + n.label : n.label) : selection.label || 'Media',
      id: n ? n.cid + (selection.asset_id ? ' · asset ' + selection.asset_id.slice(0, 8) : '') : 'asset ' + selection.asset_id.slice(0, 8),
      color: index !== undefined ? '#ff7eb6' : n ? COLOR[n.category] : '#65d3ff',
    };
  })() : null;
  const shared = { story, previews, selection, onSelect: setSelection, onClear: clear, onExpired: expired, half };
  const canChat = ctx.displayMode !== 'inline' && ctx.available.includes('inline');
  const swipeRef = useSwipe(useCallback(dir => {
    if (dir === 'right' && inspectorRef.current) backToChat();
    else if (dir === 'left' && !inspectorRef.current && story) open(tab);
  }, [story, tab, ctx]), phone && Boolean(story));

  return (
    <div ref={swipeRef} style={{ paddingTop: ctx.insets?.top || 0, paddingBottom: ctx.insets?.bottom || 0, paddingLeft: ctx.insets?.left || 0, paddingRight: ctx.insets?.right || 0 }} className={'shell' + (inspector ? ' inspector' : '') + (half ? ' is-half' : '') + (phone ? ' is-phone' : '')}>
      <style>{css}</style>
      <header className="top">
        <div className="brand">
          <img src={mark} alt="Morpheus Wire" />
          <span className="word">Morpheus<em>Wire</em></span>
          {data && <><span className="crumb-sep" aria-hidden="true">/</span><span className="crumb" title={data.project.name}>{data.project.name}</span></>}
        </div>
        {story && inspector && (
          <nav className="sc-tabs" role="tablist" aria-label="Inspector views">
            {TABS.map(([id, label]) => (
              <button key={id} type="button" role="tab" aria-selected={tab === id} onClick={() => setTab(id)}>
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
        {data && inspector && <button type="button" className="sc-btn" onClick={() => run(h => h.call('open_workspace', {}).then(apply))}>Projects</button>}
        {inspector && !phone && (
          <div className="panel-ctl" role="group" aria-label="Panel size">
            <button type="button" className="round" aria-label="Minimize the inspector" title="Minimize" onClick={minimize}><Icon name="minus" size={16} /></button>
            <button type="button" className="round" aria-pressed={half} aria-label="Half panel" title="Half panel" onClick={() => setPanel('half')}><Icon name="half" size={16} /></button>
            <button type="button" className="round" aria-pressed={!half} aria-label="Extended panel" title="Extended panel" onClick={() => setPanel('extended')}><Icon name="expand" size={16} /></button>
          </div>
        )}
        {inspector && canChat && <button type="button" className="sc-btn" onClick={backToChat}><span className="long">Back to chat</span><span className="short">Chat</span></button>}
        {!inspector && data && <button type="button" className="sc-btn is-primary" onClick={() => open(tab)}>Open inspector</button>}
      </header>
      {error && <p role="alert" className="error">{error}</p>}
      {library && <Library projects={library} busy={busy} onOpen={id => run(h => h.call('open_workspace', { project_id: id }).then(apply), 'Opening…')}
        onCreate={name => run(async h => { const r = await h.call('create_project', { idempotency_key: key(), name }); if (r.isError) throw Error(r.content?.[0]?.text); await refresh(payloadOf(r)?.id); }, 'Creating…')} />}
      {story && !inspector && <InlineCard story={story} previews={previews} onOpen={open} onExpired={expired} />}
      {story && phone && <button type="button" className={'edge ' + (inspector ? 'to-chat' : 'to-inspector')} aria-label={inspector ? 'Swipe right to the chat' : 'Swipe left to the inspector'}
        onClick={() => (inspector ? backToChat() : open(tab))}><Icon name={inspector ? 'right' : 'left'} size={14} /></button>}
      {story && inspector && (
        <div className="stage-wrap" role="tabpanel" aria-label={TABS.find(([id]) => id === tab)[1]}>
          {tab === 'project' && <ProjectView {...shared} host={host.current} start={start} setStart={setStart} anchor={anchor} onAnchored={() => setAnchor(null)} onWindow={setWin} />}
          {tab === 'media' && <MediaView {...shared} onShowNode={showNode} busy={busy} onUpload={upload} />}
          {tab === 'video' && <VideoView {...shared} onShowNode={showNode} />}
        </div>
      )}
      {(status || busy) && <p role="status" className="status" style={{ padding: '0 14px 12px', margin: 0 }}>{status || 'Working…'}</p>}
    </div>
  );
}

createRoot(document.getElementById('root')).render(<Workspace />);
