import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import mark from '../brand/morpheus-mark.svg';
import { connectHost, payloadOf, viewOf } from './bridge.js';
import { COLORS, edgePath, layoutGraph } from './layout.js';
import { css } from './styles.js';

const key = () => 'ui-' + crypto.randomUUID();
const REFRESH_AFTER = new Set(['graph_node', 'update_story_node', 'link_node_media', 'run_graph_batch', 'run_link_media', 'finalize_media_upload', 'save_graph', 'generate_story_bible']);
const TABS = [['graph', 'Graph'], ['world', 'World'], ['media', 'Media'], ['documents', 'Documents']];

function Preview({ asset, url, label }) {
  if (!asset || !url) return <span className="status">{asset ? 'Preview loading' : 'No image'}</span>;
  if (asset.mime_type.startsWith('image/')) return <img src={url} alt={label} />;
  if (asset.mime_type.startsWith('video/')) return <video src={url} muted preload="metadata" aria-label={label} />;
  return <audio src={url} controls aria-label={label} />;
}

function Graph({ graph, assets, previews, selected, onSelect, full }) {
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
    <div ref={frame} className={'graph' + (full ? ' full' : '')}>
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

function NodeDrawer({ node, assets, previews, busy, onLink, onAsk }) {
  const usable = [...assets.values()].filter(a => a.status === 'ready' && !a.mime_type.startsWith('audio/'));
  const asset = node.media_id ? assets.get(node.media_id) : null;
  return (
    <section className="drawer" aria-label={'Details for ' + node.label}>
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <h3>{node.label}</h3>
        <span className="chip">{node.type} · {node.category}</span>
      </div>
      {asset && <div className="frame" style={{ height: 180 }}><Preview asset={asset} url={previews[asset.asset_id]} label={node.label} /></div>}
      {node.summary && <p>{node.summary}</p>}
      <dl className="kv"><dt>cid</dt><dd>{node.cid}</dd><dt>Links</dt><dd>{node.links}</dd>{node.wave !== null && <><dt>Wave</dt><dd>{node.wave}</dd></>}</dl>
      <div className="row">
        <label className="field" style={{ flex: 1, minWidth: 180 }}>Image in this node's frame
          <select value={node.media_id || ''} disabled={busy} onChange={e => onLink(node.cid, e.target.value || null)}>
            <option value="">None</option>
            {usable.map(a => <option key={a.asset_id} value={a.asset_id}>{a.metadata?.name || a.mime_type + ' · ' + a.asset_id.slice(0, 8)}</option>)}
          </select>
        </label>
        <button type="button" onClick={() => onAsk(node)}>Ask the agent about this</button>
      </div>
    </section>
  );
}

function World({ graph, assets, previews, onSelect }) {
  const group = types => graph.nodes.filter(n => types.includes(n.type));
  const sections = [['Cast', ['cast']], ['Places', ['loc', 'subloc']], ['Props', ['prop']]];
  return (
    <div className="world">
      {sections.map(([title, types]) => {
        const items = group(types);
        return (
          <section key={title} aria-label={title}>
            <h4>{title} · {items.length}</h4>
            {items.length ? <div className="grid">{items.map(n => (
              <button key={n.cid} type="button" className="tile" style={{ padding: 0 }} onClick={() => onSelect(n.cid)}>
                <span className="frame"><Preview asset={n.media_id ? assets.get(n.media_id) : null} url={previews[n.media_id]} label={n.label} /></span>
                <span className="meta"><b>{n.label}</b>{n.cid}</span>
              </button>
            ))}</div> : <p className="status">None yet.</p>}
          </section>
        );
      })}
    </div>
  );
}

function Media({ media, previews, graph, busy, onUpload }) {
  const shownOn = new Map();
  for (const n of graph.nodes) if (n.media_id) shownOn.set(n.media_id, [...(shownOn.get(n.media_id) || []), n.label]);
  const input = useRef(null);
  return (
    <>
      <div className="row" style={{ marginBottom: 10 }}>
        <button type="button" className="primary" disabled={busy} onClick={() => input.current?.click()}>Upload media</button>
        <input ref={input} type="file" hidden accept="image/png,image/jpeg,image/webp,video/mp4,video/webm,audio/mpeg,audio/wav,audio/ogg" onChange={e => { const f = e.target.files?.[0]; e.target.value = ''; if (f) onUpload(f); }} />
        <span className="status">Images and video up to 50 MB.</span>
      </div>
      {media.length ? <div className="grid">{media.map(a => (
        <div key={a.asset_id} className="tile">
          <span className="frame"><Preview asset={a.status === 'ready' ? a : null} url={previews[a.asset_id]} label={a.metadata?.name || a.mime_type} /></span>
          <span className="meta"><b>{shownOn.has(a.asset_id) ? shownOn.get(a.asset_id).join(', ') : 'Not on a node'}</b>{a.mime_type} · {a.status}</span>
        </div>
      ))}</div> : <p className="empty">No media yet.</p>}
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

function Workspace() {
  const host = useRef(null);
  const [data, setData] = useState(null);
  const [library, setLibrary] = useState(null);
  const [previews, setPreviews] = useState({});
  const [tab, setTab] = useState('graph');
  const [selected, setSelected] = useState(null);
  const [doc, setDoc] = useState(null);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState('Connecting…');
  const [error, setError] = useState('');
  const [full, setFull] = useState(false);
  const projectRef = useRef(null);

  const refresh = useCallback(async (projectId = projectRef.current) => {
    if (!projectId || !host.current) return;
    apply(await host.current.call('open_workspace', { project_id: projectId }));
  }, []);

  const apply = useCallback(result => {
    if (!result) return;
    if (result.isError) { setError(result.content?.[0]?.text || 'That did not work.'); return; }
    const payload = payloadOf(result), view = viewOf(result);
    if (result._meta?.previews) setPreviews(p => ({ ...p, ...result._meta.previews }));
    if (payload?.project) {
      projectRef.current = payload.project.id;
      setData(payload);
      setLibrary(null);
      if (view.tab && TABS.some(([id]) => id === view.tab)) setTab(view.tab);
      if (view.focus) setSelected(view.focus);
    } else if (payload?.projects) {
      setLibrary(payload.projects);
      setData(null);
    } else if (view.tool === 'read_document' && payload) {
      setDoc(payload);
    } else if (REFRESH_AFTER.has(view.tool)) {
      void refresh(view.project_id || projectRef.current);
    }
    setStatus('');
  }, [refresh]);

  useEffect(() => {
    let alive = true;
    connectHost(r => { if (alive) apply(r); }).then(h => { host.current = h; setStatus(s => (s === 'Connecting…' ? 'Waiting for the workspace…' : s)); })
      .catch(e => setError(e.message));
    return () => { alive = false; };
  }, [apply]);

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
  const openDoc = path => run(async h => {
    const r = await h.call('read_document', { project_id: data.project.id, path, limit: 64 });
    if (r.isError) throw Error(r.content?.[0]?.text);
    setDoc(payloadOf(r));
  });

  return (
    <div className="shell">
      <style>{css}</style>
      <header className="top">
        <div className="brand">
          <img src={mark} alt="" />
          <span className="word">MORPHEUS <em>WIRE</em></span>
          {data && <span className="chip" title={data.project.name}>{data.project.name}</span>}
        </div>
        <div className="row">
          {data && <button type="button" onClick={() => run(h => h.call('open_workspace', {}).then(apply))}>Projects</button>}
          <button type="button" className="icon" aria-label="Open the workspace full screen" onClick={() => { setFull(true); void host.current?.fullscreen(); }}>
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true"><path d="M15 3h6v6M9 21H3v-6M21 3l-7 7M3 21l7-7" /></svg>
          </button>
        </div>
      </header>
      {error && <p role="alert" className="error" style={{ padding: '8px 14px 0', margin: 0 }}>{error}</p>}
      {library && <Library projects={library} busy={busy} onOpen={id => run(h => h.call('open_workspace', { project_id: id }).then(apply), 'Opening…')}
        onCreate={name => run(async h => { const r = await h.call('create_project', { idempotency_key: key(), name }); if (r.isError) throw Error(r.content?.[0]?.text); await refresh(payloadOf(r)?.id); }, 'Creating…')} />}
      {data && <>
        <div className="tabs" role="tablist" aria-label="Workspace">
          {TABS.map(([id, label]) => <button key={id} type="button" role="tab" aria-selected={tab === id} onClick={() => setTab(id)}>{label}</button>)}
        </div>
        <div className="body" role="tabpanel">
          {tab === 'graph' && <>
            <Graph graph={data.graph} assets={assets} previews={previews} selected={selected} onSelect={select} full={full} />
            {node && <NodeDrawer node={node} assets={assets} previews={previews} busy={busy} onLink={link} onAsk={ask} />}
          </>}
          {tab === 'world' && <World graph={data.graph} assets={assets} previews={previews} onSelect={cid => { select(cid); setTab('graph'); }} />}
          {tab === 'media' && <Media media={data.media} previews={previews} graph={data.graph} busy={busy} onUpload={upload} />}
          {tab === 'documents' && <>
            <div className="list">{data.documents.map(d => <button key={d.path} type="button" onClick={() => openDoc(d.path)}><span>{d.path}</span><small>revision {d.revision}</small></button>)}</div>
            {doc && <section className="drawer" aria-label={doc.path}><h3>{doc.path}</h3><pre>{doc.content}</pre></section>}
          </>}
        </div>
      </>}
      {(status || busy) && <p role="status" className="status" style={{ padding: '0 14px 12px', margin: 0 }}>{status || 'Working…'}</p>}
    </div>
  );
}

createRoot(document.getElementById('root')).render(<Workspace />);
