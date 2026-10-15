import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import mark from '../brand/morpheus-mark.svg';
import { connectHost, isCompact, payloadOf, viewOf } from './bridge.js';
import { COLORS, edgePath, layoutGraph } from './layout.js';
import { css } from './styles.js';

const key = () => 'ui-' + crypto.randomUUID();
const REFRESH_AFTER = new Set(['graph_node', 'update_story_node', 'link_node_media', 'run_graph_batch', 'run_link_media', 'finalize_media_upload', 'save_graph', 'generate_story_bible']);
// The inspector's views. The agent still reads world and documents through its tools.
const TABS = [['graph', 'Graph'], ['media', 'Media'], ['timeline', 'Timeline'], ['video', 'Video']];
const tabOf = id => (TABS.some(([t]) => t === id) ? id : 'graph');
// Story Atom node types that sit on the timeline, in authored order (or fields.order / fields.sequence).
const SEQUENCE = new Set(['arc', 'scene', 'cut', 'beat', 'evt', 'page', 'panel', 'frame']);
// The side tab and sidebar open with no project: reopen the last one in this browser.
const last = {
  get: () => { try { return localStorage.getItem('mw-last-project'); } catch { return null; } },
  set: id => { try { localStorage.setItem('mw-last-project', id); } catch { /* storage may be blocked */ } },
};
const isVideo = a => a.mime_type.startsWith('video/');

function Preview({ asset, url, label, controls = false }) {
  if (!asset || !url) return <span className="status">{asset ? 'Preview loading' : 'No image'}</span>;
  if (asset.mime_type.startsWith('image/')) return <img src={url} alt={label} />;
  if (isVideo(asset)) return <video src={url} muted={!controls} controls={controls} playsInline preload="metadata" aria-label={label} />;
  return <audio src={url} controls aria-label={label} />;
}

function Graph({ graph, assets, previews, selected, onSelect }) {
  const frame = useRef(null);
  const [width, setWidth] = useState(640);
  useEffect(() => {
    if (!frame.current) return;
    const observer = new ResizeObserver(([entry]) => setWidth(Math.floor(entry.contentRect.width)));
    observer.observe(frame.current);
    return () => observer.disconnect();
  }, [graph.nodes.length > 0]);
  const layout = useMemo(() => layoutGraph(graph.nodes, assets, width), [graph, assets, width]);
  if (!graph.nodes.length) return <p className="empty">No story nodes yet. Ask the agent to add characters, places and scenes.</p>;
  return (
    <div ref={frame} className="graph">
      <div style={{ position: 'relative', width: layout.width, height: layout.height }}>
        <svg width={layout.width} height={layout.height} style={{ position: 'absolute', inset: 0 }} aria-hidden="true">
          {graph.edges.map((e, i) => {
            const a = layout.placed.get(e.from_cid), b = layout.placed.get(e.to_cid);
            if (!a || !b) return null;
            const lit = selected && (e.from_cid === selected || e.to_cid === selected);
            return <path key={i} d={edgePath(a, b)} fill="none" stroke={lit ? '#f3bf74' : 'rgba(155,170,255,.32)'} strokeWidth={lit ? 2 : 1.4} />;
          })}
        </svg>
        {layout.bands.map(b => <div key={b.name} className="col" style={{ left: b.x, top: b.y + 4 }}>{b.name} · {b.count}</div>)}
        {graph.nodes.map(n => {
          const p = layout.placed.get(n.cid);
          if (!p) return null;
          const color = COLORS[n.category];
          return (
            <button key={n.cid} type="button" className={'node ' + (p.asset ? 'card' : 'pill')} aria-pressed={selected === n.cid}
              aria-label={n.label + ', ' + n.category + (p.asset ? ', with image' : '') + ', ' + n.links + ' link' + (n.links === 1 ? '' : 's')}
              style={{ left: p.x, top: p.y, width: p.w, height: p.h, borderColor: color }} onClick={() => onSelect(n.cid)}>
              {p.asset && <span className="frame"><Preview asset={p.asset} url={previews[n.media_id]} label={n.label} /></span>}
              <span className="label"><span className="dot" style={{ background: color }} />{n.label}</span>
            </button>
          );
        })}
      </div>
    </div>
  );
}

// Node details slide out from the right. Close with ×, Escape, or a swipe to the right (touch anywhere, mouse on the grip).
function SlideOut({ node, graph, assets, previews, busy, onLink, onAsk, onSelect, onClose }) {
  const [dx, setDx] = useState(0);
  const start = useRef(null);
  useEffect(() => {
    const onKey = e => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);
  const usable = [...assets.values()].filter(a => a.status === 'ready' && !a.mime_type.startsWith('audio/'));
  const asset = node.media_id ? assets.get(node.media_id) : null;
  const linked = graph.edges.filter(e => e.from_cid === node.cid || e.to_cid === node.cid)
    .map(e => ({ type: e.type, other: graph.nodes.find(n => n.cid === (e.from_cid === node.cid ? e.to_cid : e.from_cid)) })).filter(l => l.other);
  const begin = e => { if (e.pointerType !== 'mouse' || e.target.closest('.grip')) { start.current = e.clientX; e.currentTarget.setPointerCapture?.(e.pointerId); } };
  const end = () => { if (start.current === null) return; if (dx > 80) onClose(); start.current = null; setDx(0); };
  return (
    <aside className="slideout" role="dialog" aria-label={'Details for ' + node.label}
      style={dx ? { transform: `translateX(${dx}px)`, transition: 'none' } : undefined}
      onPointerDown={begin} onPointerMove={e => { if (start.current !== null) setDx(Math.max(0, e.clientX - start.current)); }} onPointerUp={end} onPointerCancel={end}>
      <div className="grip" aria-hidden="true" />
      <div className="row" style={{ justifyContent: 'space-between', flexWrap: 'nowrap' }}>
        <h3>{node.label}</h3>
        <button type="button" className="icon" aria-label="Close details" onClick={onClose}>×</button>
      </div>
      <span className="chip" style={{ alignSelf: 'flex-start', borderColor: COLORS[node.category] }}>{node.type} · {node.category}</span>
      {asset && <div className="frame big"><Preview asset={asset} url={previews[asset.asset_id]} label={node.label} controls /></div>}
      {node.summary && <p>{node.summary}</p>}
      <dl className="kv"><dt>cid</dt><dd>{node.cid}</dd><dt>Links</dt><dd>{node.links}</dd>{node.wave !== null && <><dt>Wave</dt><dd>{node.wave}</dd></>}</dl>
      {linked.length > 0 && <div className="linked">{linked.map((l, i) => (
        <button key={i} type="button" onClick={() => onSelect(l.other.cid)}><span className="dot" style={{ background: COLORS[l.other.category] }} />{l.other.label}<small>{l.type}</small></button>
      ))}</div>}
      <label className="field">Image or video in this node's frame
        <select value={node.media_id || ''} disabled={busy} onChange={e => onLink(node.cid, e.target.value || null)}>
          <option value="">None</option>
          {usable.map(a => <option key={a.asset_id} value={a.asset_id}>{a.metadata?.name || a.mime_type + ' · ' + a.asset_id.slice(0, 8)}</option>)}
        </select>
      </label>
      <button type="button" onClick={() => onAsk(node)}>Ask the agent about this</button>
    </aside>
  );
}

function Timeline({ graph, assets, previews, selected, onSelect }) {
  const byCid = useMemo(() => new Map(graph.nodes.map(n => [n.cid, n])), [graph]);
  const around = useMemo(() => {
    const m = new Map();
    for (const e of graph.edges) for (const [a, b] of [[e.from_cid, e.to_cid], [e.to_cid, e.from_cid]]) m.set(a, [...(m.get(a) || []), b]);
    return m;
  }, [graph]);
  const items = graph.nodes.map((n, i) => ({ n, i })).filter(({ n }) => SEQUENCE.has(n.type))
    .sort((a, b) => (a.n.order ?? Infinity) - (b.n.order ?? Infinity) || a.i - b.i).map(({ n }) => n);
  if (!items.length) return <p className="empty">No scenes or beats yet. Ask the agent to outline the story.</p>;
  return (
    <ol className="timeline">
      {items.map((n, i) => {
        const cast = [...new Set(around.get(n.cid) || [])].map(c => byCid.get(c)).filter(x => x && ['Characters', 'Places', 'Props'].includes(x.category));
        const asset = n.media_id ? assets.get(n.media_id) : null;
        return (
          <li key={n.cid}>
            <button type="button" className="beat" aria-pressed={selected === n.cid} onClick={() => onSelect(n.cid)}>
              <span className="step">{i + 1}</span>
              {asset && <span className="frame"><Preview asset={asset} url={previews[asset.asset_id]} label={n.label} /></span>}
              <span className="beat-text">
                <b>{n.label}</b>
                <small>{n.type}{n.summary ? ' · ' + n.summary : ''}</small>
                {cast.length > 0 && <span className="with">{cast.map(c => <span key={c.cid} className="chip" style={{ borderColor: COLORS[c.category] }}>{c.label}</span>)}</span>}
              </span>
            </button>
          </li>
        );
      })}
    </ol>
  );
}

function Uploader({ label, accept, note, busy, onUpload }) {
  const input = useRef(null);
  return (
    <div className="row" style={{ marginBottom: 10 }}>
      <button type="button" className="primary" disabled={busy} onClick={() => input.current?.click()}>{label}</button>
      <input ref={input} type="file" hidden accept={accept} onChange={e => { const f = e.target.files?.[0]; e.target.value = ''; if (f) onUpload(f); }} />
      <span className="status">{note}</span>
    </div>
  );
}

function Media({ media, previews, graph, busy, onUpload, onSelect }) {
  const shownOn = new Map();
  for (const n of graph.nodes) if (n.media_id) shownOn.set(n.media_id, [...(shownOn.get(n.media_id) || []), n]);
  return (
    <>
      <Uploader label="Upload media" note="Images, video and audio up to 50 MB." busy={busy} onUpload={onUpload}
        accept="image/png,image/jpeg,image/webp,video/mp4,video/webm,audio/mpeg,audio/wav,audio/ogg" />
      {media.length ? <div className="grid">{media.map(a => {
        const nodes = shownOn.get(a.asset_id) || [];
        return (
          <button key={a.asset_id} type="button" className="tile" disabled={!nodes.length} onClick={() => onSelect(nodes[0].cid)}>
            <span className="frame"><Preview asset={a.status === 'ready' ? a : null} url={previews[a.asset_id]} label={a.metadata?.name || a.mime_type} /></span>
            <span className="meta"><b>{nodes.length ? nodes.map(n => n.label).join(', ') : 'Not on a node'}</b>{a.mime_type} · {a.status}</span>
          </button>
        );
      })}</div> : <p className="empty">No media yet.</p>}
    </>
  );
}

function Video({ media, previews, graph, busy, onUpload, onSelect }) {
  const videos = media.filter(isVideo);
  const [current, setCurrent] = useState(null);
  const shown = videos.find(v => v.asset_id === current) || videos[0];
  const nodesOf = id => graph.nodes.filter(n => n.media_id === id);
  return (
    <>
      <Uploader label="Upload video" accept="video/mp4,video/webm" note="MP4 or WebM up to 50 MB." busy={busy} onUpload={onUpload} />
      {shown ? <>
        <div className="player">
          {shown.status === 'ready' && previews[shown.asset_id]
            ? <video key={shown.asset_id} src={previews[shown.asset_id]} controls playsInline preload="metadata" aria-label={shown.metadata?.name || 'Video'} />
            : <span className="status">{shown.status === 'ready' ? 'Preview loading' : 'Still processing'}</span>}
        </div>
        <div className="row" style={{ margin: '8px 0 12px' }}>
          <span className="status">{shown.metadata?.name || shown.mime_type}</span>
          {nodesOf(shown.asset_id).map(n => <button key={n.cid} type="button" className="chip-button" onClick={() => onSelect(n.cid)}>{n.label}</button>)}
        </div>
        {videos.length > 1 && <div className="grid">{videos.map(v => (
          <button key={v.asset_id} type="button" className="tile" aria-pressed={v === shown} onClick={() => setCurrent(v.asset_id)}>
            <span className="frame"><Preview asset={v.status === 'ready' ? v : null} url={previews[v.asset_id]} label={v.metadata?.name || 'Video'} /></span>
            <span className="meta"><b>{v.metadata?.name || 'Video'}</b>{nodesOf(v.asset_id).map(n => n.label).join(', ') || 'Not on a node'}</span>
          </button>
        ))}</div>}
      </> : <p className="empty">No video yet. Upload one, or ask the agent to make one with Runway or Higgsfield.</p>}
    </>
  );
}

function Library({ projects, busy, onOpen, onCreate }) {
  const [name, setName] = useState('');
  return (
    <div className="body">
      <div className="list">
        {projects.map(p => <button key={p.id} type="button" onClick={() => onOpen(p.id)}><span>{p.name}</span><small>revision {p.revision}</small></button>)}
        {!projects.length && <p className="empty">No projects yet.</p>}
      </div>
      <form className="row" style={{ marginTop: 12 }} onSubmit={e => { e.preventDefault(); if (name.trim()) onCreate(name.trim()); }}>
        <label className="field" style={{ flex: 1 }}>New project<input type="text" value={name} maxLength={120} onChange={e => setName(e.target.value)} /></label>
        <button type="submit" className="primary" disabled={busy || !name.trim()} style={{ alignSelf: 'flex-end' }}>Create</button>
      </form>
    </div>
  );
}

// In the chat: counts, the nodes that have images, and a way into each inspector view.
function InlineCard({ data, assets, previews, onOpen }) {
  const nodes = data.graph.nodes;
  const framed = nodes.filter(n => n.media_id && assets.get(n.media_id)?.status === 'ready').slice(0, 12);
  const stats = [[nodes.length, 'nodes'], [data.graph.edges.length, 'links'], [nodes.filter(n => SEQUENCE.has(n.type)).length, 'scenes'],
    [data.media.length, 'media'], [data.media.filter(isVideo).length, 'video']];
  return (
    <div className="body inline">
      <div className="stats">{stats.map(([n, label]) => <span key={label}><b>{n}</b> {label}</span>)}</div>
      {framed.length > 0 && <div className="strip">{framed.map(n => (
        <button key={n.cid} type="button" className="thumb" onClick={() => onOpen('graph', n.cid)} style={{ borderColor: COLORS[n.category] }}>
          <span className="frame"><Preview asset={assets.get(n.media_id)} url={previews[n.media_id]} label={n.label} /></span>
          <span className="label">{n.label}</span>
        </button>
      ))}</div>}
      <div className="row">{TABS.map(([id, label]) => <button key={id} type="button" onClick={() => onOpen(id)}>{label}</button>)}</div>
    </div>
  );
}

function Workspace() {
  const host = useRef(null);
  const [data, setData] = useState(null);
  const [library, setLibrary] = useState(null);
  const [previews, setPreviews] = useState({});
  const [tab, setTab] = useState('graph');
  const [selected, setSelected] = useState(null);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState('Connecting…');
  const [error, setError] = useState('');
  const [ctx, setCtx] = useState({ displayMode: 'inline', available: ['inline', 'fullscreen'] });
  const [expanded, setExpanded] = useState(false);
  const projectRef = useRef(null);
  const pending = useRef(null);
  const fetched = useRef(false);
  const autoOpened = useRef(false);
  const inspector = ctx.displayMode === 'fullscreen' || expanded;
  const inspectorRef = useRef(inspector);
  inspectorRef.current = inspector;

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
    if (isCompact(payload)) { if (host.current) fetchFull(payload); else pending.current = payload; return; }
    fetched.current = false;
    if (result._meta?.previews) setPreviews(p => ({ ...p, ...result._meta.previews }));
    if (payload?.project) {
      projectRef.current = payload.project.id;
      last.set(payload.project.id);
      setData(payload);
      setLibrary(null);
      if (view.tab) setTab(tabOf(view.tab));
      if (view.focus) setSelected(view.focus);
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

  const run = async (fn, label) => {
    if (busy || !host.current) return;
    setBusy(true); setError(''); setStatus(label || '');
    try { await fn(host.current); } catch (e) { setError(e.message || 'That did not work.'); } finally { setBusy(false); setStatus(''); }
  };

  const assets = useMemo(() => new Map((data?.media || []).map(a => [a.asset_id, a])), [data]);
  const node = data && selected ? data.graph.nodes.find(n => n.cid === selected) : null;

  const select = cid => {
    setSelected(cid);
    const n = data?.graph.nodes.find(x => x.cid === cid);
    if (n && host.current) void host.current.remember?.({ summary: 'In the Morpheus Wire workspace the person selected ' + n.label + ' (' + n.cid + ').', project_id: data.project.id, cid: n.cid });
  };
  const close = useCallback(() => setSelected(null), []);
  const open = (next, cid) => {
    setTab(next);
    if (cid) select(cid);
    setExpanded(true);
    if (ctx.displayMode !== 'fullscreen' && ctx.available.includes('fullscreen')) void host.current?.display('fullscreen')?.catch?.(() => {});
  };
  const backToChat = () => { setExpanded(false); void host.current?.display('inline')?.catch?.(() => {}); };
  const link = (cid, assetId) => run(async h => {
    const r = await h.call('link_node_media', { project_id: data.project.id, idempotency_key: key(), cid, asset_id: assetId });
    if (r.isError) throw Error(r.content?.[0]?.text);
    await refresh();
  }, 'Linking…');
  const ask = n => run(h => h.ask('In my Morpheus Wire project ' + data.project.name + ', tell me about ' + n.label + ' (' + n.cid + ') and suggest what to develop next.'));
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

  const views = { graph: Graph, media: Media, timeline: Timeline, video: Video };
  const View = views[tab];
  return (
    <div className={'shell' + (inspector ? ' inspector' : '')}>
      <style>{css}</style>
      <header className="top">
        <div className="brand">
          <img src={mark} alt="" />
          <span className="word">MORPHEUS <em>WIRE</em></span>
          {data && <span className="chip" title={data.project.name}>{data.project.name}</span>}
        </div>
        <div className="row" style={{ flexWrap: 'nowrap' }}>
          {data && inspector && <button type="button" onClick={() => run(h => h.call('open_workspace', {}).then(apply))}>Projects</button>}
          {inspector && ctx.displayMode === 'fullscreen' && ctx.available.includes('inline') && <button type="button" onClick={backToChat}>Back to chat</button>}
          {!inspector && data && <button type="button" className="primary" onClick={() => open(tab)}>Open inspector</button>}
        </div>
      </header>
      {error && <p role="alert" className="error" style={{ padding: '8px 14px 0', margin: 0 }}>{error}</p>}
      {library && <Library projects={library} busy={busy} onOpen={id => run(h => h.call('open_workspace', { project_id: id }).then(apply), 'Opening…')}
        onCreate={name => run(async h => { const r = await h.call('create_project', { idempotency_key: key(), name }); if (r.isError) throw Error(r.content?.[0]?.text); await refresh(payloadOf(r)?.id); }, 'Creating…')} />}
      {data && !inspector && <InlineCard data={data} assets={assets} previews={previews} onOpen={open} />}
      {data && inspector && <>
        <div className="tabs" role="tablist" aria-label="Inspector">
          {TABS.map(([id, label]) => <button key={id} type="button" role="tab" aria-selected={tab === id} onClick={() => setTab(id)}>{label}</button>)}
        </div>
        <div className={'stage' + (node ? ' has-drawer' : '')}>
          <div className="body" role="tabpanel">
            <View graph={data.graph} media={data.media} assets={assets} previews={previews} selected={selected} busy={busy} onSelect={select} onUpload={upload} />
          </div>
          {node && <SlideOut key={node.cid} node={node} graph={data.graph} assets={assets} previews={previews} busy={busy} onLink={link} onAsk={ask} onSelect={select} onClose={close} />}
        </div>
      </>}
      {(status || busy) && <p role="status" className="status" style={{ padding: '0 14px 12px', margin: 0 }}>{status || 'Working…'}</p>}
    </div>
  );
}

createRoot(document.getElementById('root')).render(<Workspace />);
