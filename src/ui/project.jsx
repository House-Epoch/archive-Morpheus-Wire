import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { payloadOf } from './bridge.js';
import { CATEGORIES, COLOR, TYPE_LABEL, WINDOW, chrLabel, chrWindow, keyOf, kindOf, nodeDetail } from './data.js';
import { NARROW_SLOT, SLOT, boundsOf, fit, layoutWindow, newMemo } from './layout.js';
import { Drawer, Icon, PointButton, Preview, ROLE_COLOR, STATE_COLOR, STATE_LABEL, assetName, fieldText, pad2, roleLabel, useSize } from './parts.jsx';

const CHR_COLOR = '#ff7eb6';
const PEOPLE_PLACES = new Set(['Characters', 'Places', 'Props']);
const truncate = (s, n) => (s && s.length > n ? s.slice(0, n - 1) + '…' : s);
const clampStart = (story, at) => Math.max(0, Math.min(at, Math.max(0, story.events.length - WINDOW)));

// Canonical fields come from query_graph when the host lets the inspector call it; cached per graph revision.
const fieldCache = new Map();
function useFields(host, story, node) {
  const id = node && story.project ? story.project.id + '|' + story.revision + '|' + node.cid : null;
  const [, redraw] = useState(0);
  useEffect(() => {
    if (!id || !host || fieldCache.has(id)) return undefined;
    fieldCache.set(id, undefined);
    let alive = true;
    host.call('query_graph', { project_id: story.project.id, kind: 'nodes', prefix: node.cid, limit: 20 })
      .then(r => { const row = r?.isError ? null : (payloadOf(r)?.nodes || []).find(x => x.cid === node.cid); fieldCache.set(id, row?.data ?? null); })
      .catch(() => fieldCache.set(id, null))
      .finally(() => { if (alive) redraw(n => n + 1); });
    return () => { alive = false; };
  }, [id]);
  return id ? fieldCache.get(id) : null;
}

// start / setStart (the window's first CHR index) live with the workspace, so the window survives switching views.
export function ProjectView({ story, previews, selection, onSelect, onClear, start, setStart, anchor, onAnchored, onWindow, onExpired, host, half }) {
  const rootRef = useRef(null), stageRef = useRef(null);
  const root = useSize(rootRef), stage = useSize(stageRef);
  const narrow = root.w > 0 && root.w < 760;
  const [open, setOpen] = useState(null);
  const [filter, setFilter] = useState('all');
  const [hidden, setHidden] = useState(() => new Set());
  const [hover, setHover] = useState(null);
  const slot = narrow ? NARROW_SLOT : SLOT;
  const memo = useRef({ project: null, layouts: {} });
  if (memo.current.project !== story.project?.id) memo.current = { project: story.project?.id, layouts: {} };
  const layoutMemo = memo.current.layouts[slot] || (memo.current.layouts[slot] = newMemo());

  const win = useMemo(() => chrWindow(story, { start }), [story, start]);
  const w = win.window;
  const slide = useCallback(by => setStart(clampStart(story, w.start_chr_index + by)), [story, w.start_chr_index, setStart]);
  const jump = useCallback(at => setStart(clampStart(story, at)), [story, setStart]);
  useEffect(() => { onWindow(w); }, [w.start_chr_index, w.total_chr]);

  // Another view (or the host's focus) asks to show a node: bring its first CHR event into the window and open it.
  useEffect(() => {
    if (!anchor || !story.byKey.has(anchor.key)) return;
    const at = story.indexOf.get(anchor.key) ?? story.chrOf.get(anchor.key)?.[0];
    if (at !== undefined) jump(at - 4);
    if (anchor.open) setOpen(anchor.key);
    onAnchored();
  }, [anchor]);
  useEffect(() => { if (open && !story.byKey.has(open)) setOpen(null); }, [story, open]);

  const placed = useMemo(() => layoutWindow(win, layoutMemo, slot), [win, layoutMemo, slot]);
  // Events either side of the window, so the timeline can scroll them in. From the whole graph today; once the core
  // serves windows, from the windows already loaded.
  const eventAt = useCallback(i => {
    const e = story.events[i];
    if (!e) return null;
    const m = story.stateOf.get(e.key);
    return { key: e.key, cid: e.cid, index: i, seq: i + 1, label: e.label, media_state: m.state, frame_asset_id: m.frame?.asset_id ?? null };
  }, [story]);
  const events = win.chr_events.map(e => ({ ...e, key: keyOf(e.cid, e.scope) }));
  const nodes = win.nodes.filter(n => !hidden.has(n.category)).map(n => ({ ...n, key: keyOf(n.cid, n.scope) }));
  const shown = new Set([...events.map(e => e.key), ...nodes.map(n => n.key)]);
  const edges = win.edges.map(e => ({ a: keyOf(e.from.cid, e.from.scope), b: keyOf(e.to.cid, e.to.scope) })).filter(e => shown.has(e.a) && shown.has(e.b));
  const active = open && shown.has(open) ? open : hover;
  const hood = active ? new Set([active, ...edges.flatMap(e => (e.a === active ? [e.b] : e.b === active ? [e.a] : []))]) : null;
  const dimmed = (key, category) => (hood ? !hood.has(key) : filter !== 'all' && category !== filter);
  const selKey = selection?.key ?? null;
  const kin = new Set(selKey ? story.chrOf.get(selKey) || [] : []);
  const colorOf = key => (story.indexOf.has(key) ? CHR_COLOR : COLOR[story.byKey.get(key)?.category] || '#a4b5c8');

  // The camera frames the window; moving it by hand holds it until the window slides or Fit is pressed.
  const docked = Boolean(open) && !narrow && !half && stage.w >= 900;
  const [cam, setCam] = useState({ x: 0, y: 0, z: 0.9 });
  const [flying, setFlying] = useState(false);
  const touched = useRef(false);
  const fitNow = useCallback(() => {
    if (!stage.w || !stage.h) return;
    setFlying(true);
    // Side margins leave room for the names centred under the outermost nodes.
    setCam(fit(boundsOf(win, placed, slot), stage.w, stage.h, { top: 64, right: 48 + (docked ? 432 : 0), bottom: narrow ? 72 : 24, left: narrow ? 48 : 172 }));
  }, [win, placed, slot, stage.w, stage.h, docked, narrow]);
  useEffect(() => { touched.current = false; }, [w.start_chr_index]);
  useEffect(() => { if (!touched.current) fitNow(); }, [fitNow]);
  const hold = () => { touched.current = true; setFlying(false); };
  const panBy = (dx, dy) => { touched.current = true; setFlying(true); setCam(c => ({ ...c, x: c.x + dx, y: c.y + dy })); };
  const zoomAt = (factor, px = stage.w / 2, py = stage.h / 2) => setCam(c => {
    const z = Math.max(0.3, Math.min(2.4, c.z * factor));
    return { z, x: px - ((px - c.x) * z) / c.z, y: py - ((py - c.y) * z) / c.z };
  });
  useEffect(() => {
    const el = stageRef.current;
    if (!el) return undefined;
    const onWheel = e => {
      if (e.target.closest('.pg-overlay')) return;
      e.preventDefault();
      const r = el.getBoundingClientRect();
      hold();
      zoomAt(Math.exp(-e.deltaY * 0.0015), e.clientX - r.left, e.clientY - r.top);
    };
    el.addEventListener('wheel', onWheel, { passive: false });
    return () => el.removeEventListener('wheel', onWheel);
  });
  const drag = useRef(null);
  const [dragging, setDragging] = useState(false);
  const onPointerDown = e => {
    if ((e.button !== 0 && e.button !== 1) || e.target.closest('button, select, .pg-overlay, .pg-hud, .pg-filters')) return;
    drag.current = { x: e.clientX, y: e.clientY, cam };
    e.currentTarget.setPointerCapture?.(e.pointerId);
    setDragging(true);
  };
  const onPointerMove = e => {
    const d = drag.current;
    if (!d) return;
    hold();
    setCam({ ...d.cam, x: d.cam.x + e.clientX - d.x, y: d.cam.y + e.clientY - d.y });
  };
  const onPointerUp = () => { drag.current = null; setDragging(false); };
  const onKeyDown = e => {
    if (e.target !== e.currentTarget) return;
    const step = { ArrowLeft: [80, 0], ArrowRight: [-80, 0], ArrowUp: [0, 80], ArrowDown: [0, -80] }[e.key];
    if (step) { e.preventDefault(); panBy(...step); }
  };

  const openKey = key => {
    const type = story.indexOf.has(key) ? 'chr_event' : 'node';
    onSelect({ type, key });
    setOpen(key);
    if (!story.byKey.has(key)) return;
    const index = story.indexOf.get(key) ?? story.chrOf.get(key)?.[0];
    const inWindow = index !== undefined && index >= w.start_chr_index && index < w.start_chr_index + WINDOW;
    if (index !== undefined && !shown.has(key) && !inWindow) jump(index - 4);
  };
  const toggleHidden = id => setHidden(h => {
    const next = new Set(h);
    if (id === 'all') { const all = present.map(c => c.id); if (all.every(c => next.has(c))) all.forEach(c => next.delete(c)); else all.forEach(c => next.add(c)); }
    else if (next.has(id)) next.delete(id); else next.add(id);
    if (filter !== 'all' && next.has(filter)) setFilter('all');
    return next;
  });

  const present = CATEGORIES.filter(c => win.nodes.some(n => n.category === c.id));
  const range = w.total_chr ? chrLabel(w.start_chr_index + 1) + '–' + pad2(w.start_chr_index + events.length) : '';
  const z = cam.z;
  return (
    <div ref={rootRef} className={'pg' + (narrow ? ' is-narrow' : '')}>
      <section ref={stageRef} className={'pg-stage' + (dragging ? ' is-dragging' : '')} tabIndex={0} style={{ '--pg-z': z, '--pg-k': z }}
        aria-label={'Story graph' + (range ? ' for ' + range : '') + '. Drag to move, wheel to zoom, arrow keys to pan.'}
        onPointerDown={onPointerDown} onPointerMove={onPointerMove} onPointerUp={onPointerUp} onPointerCancel={onPointerUp} onKeyDown={onKeyDown}>
        <div className={'pg-world' + (flying && !dragging ? ' is-flying' : '')} style={{ transform: `translate(${cam.x}px, ${cam.y}px) scale(${z})` }}>
          {w.total_chr > 0 ? <div className="pg-axis" style={{ left: -slot / 2, width: w.total_chr * slot, top: 0 }} /> : null}
          {events.map(e => <span key={'seg' + e.key} className="pg-axis-seg" style={{ left: e.index * slot - slot / 2 + slot * 0.1, width: slot * 0.8, top: 0, background: STATE_COLOR[e.media_state] }} />)}
          {events.length ? <span className="pg-axis-title" style={{ left: events[0].index * slot - slot / 2, top: 0 }}>Timeline</span> : null}
          <svg className="pg-edges" width="1" height="1" aria-hidden="true">
            {edges.map(e => {
              const a = placed.get(e.a), b = placed.get(e.b);
              if (!a || !b) return null;
              const lit = Boolean(active) && (e.a === active || e.b === active);
              const faint = hood ? !lit : filter !== 'all' && story.byKey.get(e.a)?.category !== filter && story.byKey.get(e.b)?.category !== filter;
              return <line key={e.a + '>' + e.b} x1={a.x} y1={a.y} x2={b.x} y2={b.y} className={lit ? 'is-lit' : faint ? 'is-faint' : undefined} style={lit ? { stroke: colorOf(active) } : undefined} />;
            })}
          </svg>
          {nodes.map(n => {
            const p = placed.get(n.key);
            if (!p) return null;
            const thumb = n.primary_thumbnail_asset_id ? story.assets.get(n.primary_thumbnail_asset_id) : null;
            const img = thumb && kindOf(thumb) === 'image' && thumb.status === 'ready' ? previews[thumb.asset_id] : null;
            const hub = p.size >= 44, line = n.type === 'dlg' || n.type === 'dlgx', dim = dimmed(n.key, n.category), sel = selKey === n.key;
            return (
              <React.Fragment key={n.key}>
                <button type="button" aria-pressed={sel} aria-label={(TYPE_LABEL[n.type] || n.type) + ': ' + n.label}
                  className={'pg-node' + (img ? ' has-img' : '') + (hub ? ' is-hub' : '') + (line ? ' is-line' : '') + (n.in_window === 'context' ? ' is-context' : '') + (sel ? ' is-selected' : '') + (dim ? ' is-dim' : '')}
                  style={{ transform: `translate(${p.x - p.size / 2}px, ${p.y - p.size / 2}px)`, width: p.size, height: p.size, '--c': COLOR[n.category] }}
                  onClick={() => openKey(n.key)} onMouseEnter={() => setHover(n.key)} onMouseLeave={() => setHover(h => (h === n.key ? null : h))}>
                  {img ? <img src={img} alt="" draggable={false} onError={() => onExpired(thumb.asset_id)} /> : line ? <span aria-hidden="true">”</span> : null}
                </button>
                <span aria-hidden="true" className={'pg-label' + (hub ? ' is-hub' : '') + (dim ? ' is-dim' : '')}
                  style={{ transform: `translate(${p.x}px, ${p.y + p.size / 2 + 4}px) translateX(-50%)` }}>{truncate(n.label, 36)}</span>
              </React.Fragment>
            );
          })}
          {events.map(e => {
            const p = placed.get(e.key);
            if (!p) return null;
            const sel = selKey === e.key;
            return (
              <button key={e.key} type="button" aria-pressed={sel} aria-label={chrLabel(e.seq) + ': ' + e.label}
                className={'pg-node is-chr' + (sel ? ' is-selected' : kin.has(e.index) ? ' is-kin' : '') + (hood && !hood.has(e.key) ? ' is-dim' : '')}
                style={{ transform: `translate(${p.x - 15}px, ${p.y - 15}px)`, width: 30, height: 30, '--c': CHR_COLOR }}
                onClick={() => openKey(e.key)} onMouseEnter={() => setHover(e.key)} onMouseLeave={() => setHover(h => (h === e.key ? null : h))}>
                <span>{pad2(e.seq)}</span>
              </button>
            );
          })}
        </div>

        {!w.total_chr ? <p className="pg-empty">No CHR events yet. Ask the agent to write the chronology; the timeline and the graph fill in as it does.</p>
          : !win.nodes.length ? <p className="pg-empty">Nothing links to {range} yet.</p> : null}

        <div className="pg-filters" role="group" aria-label="Show on the graph">
          {narrow ? (
            <span className="pg-pill is-on" style={{ '--c': filter === 'all' ? '#a4b5c8' : COLOR[filter] }}>
              <label><i aria-hidden="true" /><span className="sr">Show</span>
                <select value={filter} onChange={e => { setFilter(e.target.value); setOpen(null); }}>
                  <option value="all">Everything</option>
                  {present.map(c => <option key={c.id} value={c.id}>{c.id}</option>)}
                </select>
              </label>
            </span>
          ) : present.length > 1 ? [{ id: 'all', color: '#a4b5c8', label: 'Everything' }, ...present.map(c => ({ ...c, label: c.id }))].map(c => {
            const off = c.id === 'all' ? present.every(x => hidden.has(x.id)) : hidden.has(c.id);
            return (
              <span key={c.id} className={'pg-pill' + (filter === c.id ? ' is-on' : '') + (off ? ' is-hidden' : '')} style={{ '--c': c.color }}>
                <button type="button" className="pg-pick" aria-pressed={filter === c.id} disabled={off} onClick={() => { setFilter(c.id); setOpen(null); }}><i aria-hidden="true" />{c.label}</button>
                <button type="button" className="pg-eye" aria-pressed={!off} aria-label={(off ? 'Show ' : 'Hide ') + (c.id === 'all' ? 'everything' : c.label.toLowerCase()) + ' on the graph'}
                  onClick={() => toggleHidden(c.id)}><Icon name={off ? 'eyeOff' : 'eye'} size={14} /></button>
              </span>
            );
          }) : null}
          {w.total_chr ? <span className="pg-window">{range} · {nodes.length} {nodes.length === 1 ? 'node' : 'nodes'}</span> : null}
        </div>

        <div className="pg-hud" role="group" aria-label="Graph navigation">
          <div className="pg-pad">
            <span /><button type="button" className="is-v" aria-label="Pan up" onClick={() => panBy(0, 120)}><Icon name="up" /></button><span />
            <button type="button" aria-label="Pan left" onClick={() => panBy(120, 0)}><Icon name="left" /></button>
            <button type="button" className="is-fit" aria-label="Fit the window" onClick={() => { touched.current = false; fitNow(); }}><Icon name="fit" /></button>
            <button type="button" aria-label="Pan right" onClick={() => panBy(-120, 0)}><Icon name="right" /></button>
            <span /><button type="button" className="is-v" aria-label="Pan down" onClick={() => panBy(0, -120)}><Icon name="down" /></button><span />
          </div>
          <div className="pg-zoom">
            <button type="button" aria-label="Zoom out" onClick={() => { hold(); setFlying(true); zoomAt(0.8); }}><Icon name="minus" /></button>
            <span aria-live="polite">{Math.round(z * 100)}%</span>
            <button type="button" aria-label="Zoom in" onClick={() => { hold(); setFlying(true); zoomAt(1.25); }}><Icon name="plus" /></button>
          </div>
          <p>Wheel to zoom. Drag to move.</p>
        </div>

        {open && story.byKey.has(open) ? (
          <Detail story={story} nodeKey={open} win={w} previews={previews} selection={selection} host={host}
            onSelect={onSelect} onClear={onClear} onOpen={openKey} onClose={() => setOpen(null)} onExpired={onExpired} />
        ) : null}
      </section>

      <Timeline win={win} events={events} eventAt={eventAt} previews={previews} selIndex={selKey ? story.indexOf.get(selKey) : undefined}
        kin={kin} compact={narrow} onOpen={openKey} onSlide={slide} onJump={jump} onExpired={onExpired} />
    </div>
  );
}

function Chips({ items, onOpen, limit = 12 }) {
  const [all, setAll] = useState(false);
  const shown = all ? items : items.slice(0, limit);
  return (
    <div className="pg-chips">
      {shown.map(x => (
        <button key={x.key} type="button" className="pg-chip" style={{ '--c': COLOR[x.category] }} onClick={() => onOpen(x.key)}>
          <i aria-hidden="true" />{truncate(x.label, 48)}{x.edge_type ? <small>{x.edge_type.replace(/_/g, ' ')}</small> : null}
        </button>
      ))}
      {items.length > shown.length ? <button type="button" className="pg-chip is-more" onClick={() => setAll(true)}>Show all {items.length}</button> : null}
    </div>
  );
}

// The drawer for a node or a CHR event: what it is, its canonical fields, where it appears and what media hangs off it.
function Detail({ story, nodeKey, win, previews, selection, host, onSelect, onClear, onOpen, onClose, onExpired }) {
  const detail = nodeDetail(story, nodeKey);
  const fields = useFields(host, story, detail?.node);
  if (!detail) return null;
  const { node, chr, neighbors, associations } = detail;
  const index = story.indexOf.get(nodeKey);
  const isEvent = index !== undefined;
  const state = isEvent ? story.stateOf.get(nodeKey) : null;
  const hero = isEvent ? state.clip || state.frame : associations[0]?.asset || null;
  const body = typeof fields?.body === 'string' && fields.body.trim() ? fields.body : node.summary;
  const attrs = fields?.fields ? Object.entries(fields.fields).filter(([k]) => k !== 'media_id') : [];
  // Field names a person has fixed: the host cannot change them without the person's approval.
  const locked = new Set(fields?.locked || node.locked || []);
  const inWindow = i => i >= win.start_chr_index && i < win.start_chr_index + WINDOW;
  const order = id => CATEGORIES.findIndex(c => c.id === id);
  const sorted = neighbors.slice().sort((a, b) => order(a.category) - order(b.category) || a.label.localeCompare(b.label))
    .filter((x, i, all) => all.findIndex(y => y.key === x.key) === i);
  const who = isEvent ? sorted.filter(x => PEOPLE_PLACES.has(x.category)) : [];
  const rest = isEvent ? sorted.filter(x => !PEOPLE_PLACES.has(x.category)) : sorted;
  const selected = selection?.key === nodeKey;
  const type = isEvent ? 'chr_event' : 'node';
  const meta = [isEvent ? chrLabel(index + 1) : node.wave != null ? 'Wave ' + node.wave : null, node.cid, node.scope || 'shared', node.version ? 'v' + node.version : null].filter(Boolean).join(' · ');
  return (
    <Drawer kind={isEvent && node.type === 'chr' ? 'CHR event' : TYPE_LABEL[node.type] || node.type} color={isEvent ? CHR_COLOR : COLOR[node.category]}
      meta={meta} title={node.label} onClose={onClose} bodyKey={nodeKey}
      foot={<PointButton on={selected} onPoint={() => onSelect({ type, key: nodeKey })} onClear={onClear} />}>
      <div className="pg-media">
        {hero ? <Preview asset={hero} url={previews[hero.asset_id]} label={node.label} controls onExpired={onExpired} />
          : <span className="is-empty">{isEvent ? 'Written. No frame or clip yet.' : 'No image linked yet.'}</span>}
      </div>
      <section>
        <h3>Description</h3>
        <p className="pg-lead">{body || 'Story Atom has named this but not described it yet.'}</p>
      </section>
      <section>
        <h3>Canonical attributes</h3>
        <dl className="pg-kv">
          <dt>cid</dt><dd className="mono">{node.cid}</dd>
          <dt>scope</dt><dd className="mono">{node.scope || 'shared'}</dd>
          <dt>type</dt><dd className="mono">{node.type} · {TYPE_LABEL[node.type] || node.category}</dd>
          {node.wave != null ? <><dt>wave</dt><dd className="mono">{node.wave}</dd></> : null}
          {node.version != null ? <><dt>version</dt><dd className="mono">{node.version}{node.is_stale ? ' · stale' : ''}</dd></> : null}
          <dt>links</dt><dd className="mono">{story.adjacency.get(nodeKey).size}</dd>
          {attrs.map(([k, v]) => <React.Fragment key={k}><dt>{k}</dt><dd>{fieldText(v)}{locked.has(k) ? <span className="sc-tag is-amber pg-lock">Locked</span> : null}</dd></React.Fragment>)}
          {!attrs.length && locked.size ? <><dt>locked</dt><dd className="mono">{[...locked].join(', ')}</dd></> : null}
        </dl>
        {fields === undefined ? <p className="status">Loading the node's fields…</p> : null}
        {fields === null ? <p className="status">This host does not pass the node's full fields to the inspector yet.</p> : null}
      </section>
      {!isEvent && chr.length ? (
        <section>
          <h3>In these moments</h3>
          <div className="pg-tiles">
            {chr.map(c => {
              const frame = story.stateOf.get(c.key)?.frame;
              const out = !inWindow(c.index);
              return (
                <button key={c.key} type="button" className={'pg-tile' + (out ? ' is-out' : '')} onClick={() => onOpen(c.key)}
                  aria-label={'Open ' + chrLabel(c.seq) + (out ? ', outside the window' : '')}>
                  {frame && previews[frame.asset_id] ? <img src={previews[frame.asset_id]} alt="" /> : null}
                  <span>{pad2(c.seq)}</span>
                </button>
              );
            })}
          </div>
          {chr.some(c => !inWindow(c.index)) ? <p className="status">Dashed: outside {chrLabel(win.start_chr_index + 1)}–{pad2(win.start_chr_index + Math.min(WINDOW, win.total_chr))}. Opening one slides the window to it.</p> : null}
        </section>
      ) : null}
      {who.length ? <section><h3>Who and where</h3><Chips items={who} onOpen={onOpen} /></section> : null}
      <section>
        <h3>Connected references &amp; media</h3>
        {associations.length ? (
          <div className="pg-refs">
            {associations.map(a => (
              <button key={a.asset_id + a.role} type="button" aria-label={assetName(a.asset) + ', ' + a.role.replace(/_/g, ' ')}
                className={'pg-ref' + (a.is_primary_thumbnail ? ' is-primary' : '') + (selected && selection.asset_id === a.asset_id ? ' is-on' : '')}
                onClick={() => onSelect({ type, key: nodeKey, asset_id: a.asset_id })}>
                <span className="pg-ref-frame">
                  <span className="pg-ref-role" style={{ '--rc': ROLE_COLOR[a.role] }}>{roleLabel(a.role, a.association_meta)}</span>
                  {a.is_stale ? <span className="pg-ref-stale">Stale</span> : null}
                  <Preview asset={a.asset} url={previews[a.asset_id]} label={assetName(a.asset)} onExpired={onExpired} />
                </span>
                <b>{assetName(a.asset)}</b>
                <small>{a.asset.provider || (a.asset.source === 'generation' ? 'generated' : 'upload')}{a.asset.created_at ? ' · ' + a.asset.created_at.slice(0, 10) : ''}</small>
              </button>
            ))}
          </div>
        ) : <p className="status">Nothing linked yet. Ask the agent to link references or render media for {node.label}.</p>}
      </section>
      {rest.length ? <section><h3>{isEvent ? 'Also linked' : 'Explore from here'}</h3><Chips items={rest} onOpen={onOpen} /></section> : null}
    </Drawer>
  );
}

// The persistent CHR timeline. The bar is a static, solid scroller: the event points ride on it and the event tags
// above them scroll through as the window moves. Drag the bar or the tags, use a sideways wheel, the arrows or the
// keyboard; on release the window settles on the nearest event, ten at a time in view.
function Timeline({ win, events, eventAt, previews, selIndex, kin, compact, onOpen, onSlide, onJump, onExpired }) {
  const w = win.window, total = w.total_chr, start = w.start_chr_index;
  const [focus, setFocus] = useState(null);
  const stripRef = useRef(null), scrollerRef = useRef(null), wheel = useRef(0), drag = useRef(null), swallow = useRef(false);
  const slotW = useSize(scrollerRef).w / WINDOW;
  const [dx, setDx] = useState(0);
  const [dragging, setDragging] = useState(false);
  const last = start + events.length;
  const range = total ? chrLabel(start + 1) + '–' + pad2(last) + ' of ' + total : 'Waiting for CHR events';
  useEffect(() => {
    const el = stripRef.current;
    if (!el) return undefined;
    const onWheel = e => {
      const d = Math.abs(e.deltaX) > Math.abs(e.deltaY) ? e.deltaX : e.shiftKey ? e.deltaY : 0;
      if (!d) return;
      e.preventDefault();
      wheel.current += d;
      if (Math.abs(wheel.current) >= 60) { onSlide(Math.sign(wheel.current)); wheel.current = 0; }
    };
    el.addEventListener('wheel', onWheel, { passive: false });
    return () => el.removeEventListener('wheel', onWheel);
  }, [onSlide]);
  const onKeyDown = e => {
    const by = { ArrowLeft: -1, ArrowRight: 1, PageUp: -WINDOW, PageDown: WINDOW }[e.key];
    if (by) { e.preventDefault(); onSlide(by); }
    else if (e.key === 'Home') { e.preventDefault(); onJump(0); }
    else if (e.key === 'End') { e.preventDefault(); onJump(total); }
  };
  const onPointerDown = e => { if (slotW && e.button === 0 && total > WINDOW) drag.current = { x: e.clientX, id: e.pointerId, moved: false }; };
  const onPointerMove = e => {
    const d = drag.current;
    if (!d) return;
    const off = e.clientX - d.x;
    if (!d.moved && Math.abs(off) < 6) return;
    if (!d.moved) {
      d.moved = true;
      try { e.currentTarget.setPointerCapture(d.id); } catch { /* the pointer already ended */ }
      setDragging(true);
    }
    // The ends give a little, then stop.
    const min = -(Math.max(0, total - WINDOW) - start) * slotW - slotW / 3, max = start * slotW + slotW / 3;
    setDx(Math.max(min, Math.min(max, off)));
  };
  const onPointerUp = () => {
    const d = drag.current;
    drag.current = null;
    if (!d?.moved) return;
    swallow.current = true;
    const by = Math.round(-dx / slotW);
    setDragging(false);
    setDx(0);
    if (by) onSlide(by);
  };
  // Tags and points a window either side are drawn too, so they scroll in rather than appear.
  const lo = Math.max(0, start - WINDOW), hi = Math.min(total, start + 2 * WINDOW);
  const byIndex = new Map(events.map(e => [e.index, e]));
  const nearby = [];
  for (let i = lo; i < hi; i++) { const e = byIndex.get(i) || eventAt(i); if (e) nearby.push(e); }
  const rail = { transform: `translateX(${-start * slotW + dx}px)`, transition: dragging ? 'none' : undefined };
  const focused = events.find(e => e.key === focus) || events.find(e => e.index === selIndex) || events[0];
  return (
    <section ref={stripRef} className={'pg-strip' + (compact ? ' is-compact' : '')} aria-label="Timeline">
      <header>
        <div className="pg-strip-title"><h2>Timeline</h2><span>{compact && total ? pad2(start + 1) + '–' + pad2(last) + ' / ' + total : range}</span></div>
        {win.stand_in && total ? <span className="sc-tag">Scenes and beats until CHR events exist</span> : null}
        <div className="pg-legend" aria-hidden="true">
          <span className="is-written">Written</span><span className="is-frame">Frame</span><span className="is-rendering">Rendering</span><span className="is-clip">Clip</span>
        </div>
        {total > WINDOW ? (
          <div className="pg-pager">
            <button type="button" className="pg-icon" aria-label="Earlier events" disabled={!w.has_prev} onClick={e => onSlide(e.shiftKey ? -WINDOW : -1)}><Icon name="left" /></button>
            <button type="button" className="pg-icon" aria-label="Later events" disabled={!w.has_next} onClick={e => onSlide(e.shiftKey ? WINDOW : 1)}><Icon name="right" /></button>
          </div>
        ) : null}
      </header>
      {total ? (
        <div ref={scrollerRef} className={'pg-scroller' + (dragging ? ' is-dragging' : '')} role="slider" tabIndex={0}
          aria-label="Timeline position" aria-valuemin={1} aria-valuemax={Math.max(1, total - WINDOW + 1)} aria-valuenow={start + 1} aria-valuetext={range}
          onKeyDown={onKeyDown} onPointerDown={onPointerDown} onPointerMove={onPointerMove} onPointerUp={onPointerUp} onPointerCancel={onPointerUp}
          onClickCapture={e => { if (swallow.current) { swallow.current = false; e.stopPropagation(); e.preventDefault(); } }}>
          <div className="pg-rail is-tags" style={rail}>
            {slotW ? nearby.map(e => {
              const inView = e.index >= start && e.index < start + WINDOW;
              const frameUrl = e.frame_asset_id ? previews[e.frame_asset_id] : null;
              const sel = selIndex === e.index;
              return (
                <div key={e.key} className="pg-slot" style={{ left: e.index * slotW, width: slotW }}>
                  <button type="button" tabIndex={inView ? 0 : -1} aria-hidden={inView ? undefined : true} aria-pressed={sel}
                    aria-label={chrLabel(e.seq) + ', ' + STATE_LABEL[e.media_state] + ': ' + e.label}
                    className={'pg-card is-' + e.media_state + (sel ? ' is-selected' : '')}
                    onClick={() => onOpen(e.key)} onMouseEnter={() => setFocus(e.key)} onFocus={() => setFocus(e.key)}>
                    {frameUrl ? <img src={frameUrl} alt="" draggable={false} onError={() => onExpired(e.frame_asset_id)} /> : null}
                    <span className="pg-card-top"><span className="pg-card-seq">{pad2(e.seq)}</span><span className="pg-card-state">{STATE_LABEL[e.media_state]}</span></span>
                    <span className="pg-card-cap">{e.label}</span>
                  </button>
                </div>
              );
            }) : null}
          </div>
          <div className="pg-bar" aria-hidden="true">
            <div className="pg-rail" style={rail}>
              {slotW ? win.strip.slice(lo, hi).map(([i, s]) => (
                <span key={i} className={'pg-dot' + (selIndex === i ? ' is-selected' : kin.has(i) ? ' is-kin' : '')}
                  style={{ left: i * slotW + slotW / 2, '--s': STATE_COLOR[s] }} />
              )) : null}
            </div>
          </div>
        </div>
      ) : <p className="pg-strip-empty">CHR events land here as the chronology is written. Each starts as words; its frame, then its clip, follow as media is made.</p>}
      {compact && focused ? <p className="pg-caption"><b>{chrLabel(focused.seq)}</b><span>{focused.label}</span></p> : null}
    </section>
  );
}
