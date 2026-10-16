import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { payloadOf } from './bridge.js';
import { CATEGORIES, COLOR, TYPE_LABEL, chrLabel, chrWindow, keyOf, kindOf, nodeDetail } from './data.js';
import { NARROW_SLOT, SLOT, boundsOf, layoutWindow, newMemo } from './layout.js';
import { Drawer, Icon, PointButton, Preview, ROLE_COLOR, STATE_COLOR, assetName, fieldText, pad2, roleLabel, useSize } from './parts.jsx';

const CHR_COLOR = '#ff7eb6';
const PEOPLE_PLACES = new Set(['Characters', 'Places', 'Props']);
const truncate = (s, n) => (s && s.length > n ? s.slice(0, n - 1) + '…' : s);
// The scope: how many CHR events are in view. 5 by default, up to 30; the zoom bar rises slowly, then sharply at the top.
export const SPAN_MIN = 5, SPAN_MAX = 30;
const DIALOGUE_ROW = 34;
const spanAt = v => Math.round(SPAN_MIN + (SPAN_MAX - SPAN_MIN) * Math.pow(Math.max(0, Math.min(1, v)), 2.6));
const valueOf = span => Math.pow((span - SPAN_MIN) / (SPAN_MAX - SPAN_MIN), 1 / 2.6);
const clampStart = (total, span, at) => Math.max(0, Math.min(at, Math.max(0, total - span)));

// Coalescent layering. The window's nodes are folded together until they fit the space the graph has: owned nodes
// into their owners first (a sublocation into its location, a prop mode into its prop), then story and world nodes
// into the cast, place or prop they touch most, and dialogue (dlg, dlgx) last, only when space still runs out. Cast,
// places and props are never folded into each other: one node per entity is as far as it goes. A node grows with how often it occurs in view (its own CHR events plus
// everything folded into it) and keeps the thumbnail of whichever of its members occurs most.
const FOLD_ORDER = [['owned'], ['Story'], ['World'], ['Dialogue']];
function coalesce(win, story, cap) {
  const nodes = new Map(win.nodes.map(n => {
    const k = keyOf(n.cid, n.scope);
    return [k, { ...n, key: k, weight: n.window_chr_cids.length || 0.5, chr: new Set(n.window_chr_cids), members: 1, best: { w: n.window_chr_cids.length, thumb: n.primary_thumbnail_asset_id } }];
  }));
  const into = new Map();
  const root = k => { while (into.has(k)) k = into.get(k); return k; };
  const links = () => {
    const m = new Map();
    for (const e of win.edges) {
      const a = root(keyOf(e.from.cid, e.from.scope)), b = root(keyOf(e.to.cid, e.to.scope));
      if (a === b) continue;
      for (const [p, q] of [[a, b], [b, a]]) { if (!m.has(p)) m.set(p, new Map()); m.get(p).set(q, (m.get(p).get(q) || 0) + 1); }
    }
    return m;
  };
  const fold = (k, parent) => {
    const c = nodes.get(k), p = nodes.get(parent);
    if (!c || !p || k === parent) return;
    for (const cid of c.chr) p.chr.add(cid);
    p.weight += c.weight; p.members += c.members;
    if (c.best.thumb && (!p.best.thumb || c.best.w > p.best.w)) p.best = c.best;
    nodes.delete(k); into.set(k, parent);
  };
  for (const [stage] of FOLD_ORDER) {
    if (nodes.size <= cap) break;
    if (stage === 'owned') {
      for (const n of [...nodes.values()]) {
        const owner = [...(story.owners.get(n.key) || [])].map(root).find(o => nodes.has(o));
        if (owner) fold(n.key, owner);
      }
      continue;
    }
    const m = links();
    const victims = [...nodes.values()].filter(n => n.category === stage).sort((a, b) => a.weight - b.weight);
    for (const n of victims) {
      if (nodes.size <= cap) break;
      const near = [...(m.get(n.key) || new Map())].filter(([q]) => nodes.has(q) && PEOPLE_PLACES.has(nodes.get(q).category))
        .sort((a, b) => b[1] - a[1] || nodes.get(b[0]).weight - nodes.get(a[0]).weight);
      if (near.length) fold(n.key, near[0][0]);
    }
  }
  const out = [...nodes.values()].map(n => ({
    ...n, window_chr_cids: [...n.chr], primary_thumbnail_asset_id: n.best.thumb || n.primary_thumbnail_asset_id,
    size: Math.round(Math.min(104, 34 + Math.sqrt(n.weight) * 12)),
  }));
  const seen = new Set();
  const edges = [];
  for (const e of win.edges) {
    const a = root(keyOf(e.from.cid, e.from.scope)), b = root(keyOf(e.to.cid, e.to.scope));
    const id = a < b ? a + '|' + b : b + '|' + a;
    if (a === b || seen.has(id)) continue;
    seen.add(id);
    edges.push({ ...e, from: nodes.get(a) ? { cid: nodes.get(a).cid, scope: nodes.get(a).scope } : e.from, to: nodes.get(b) ? { cid: nodes.get(b).cid, scope: nodes.get(b).scope } : e.to});
  }
  return { ...win, nodes: out, edges, folded: win.nodes.length - out.length };
}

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

const spanStore = {
  get: () => { try { const v = Number(localStorage.getItem('mw-span')); return v >= SPAN_MIN && v <= SPAN_MAX ? v : SPAN_MIN; } catch { return SPAN_MIN; } },
  set: v => { try { localStorage.setItem('mw-span', String(v)); } catch { /* storage may be blocked */ } },
};

// The graph is always fitted to its space: no panning or zooming by hand. What is in view is set by the scope bar
// along the bottom (drag to move through the project) and the zoom bar on the right (drag up for more CHR events).
// start / setStart (the window's first CHR index) live with the workspace, so the window survives switching views.
export function ProjectView({ story, previews, selection, onSelect, onClear, start, setStart, anchor, onAnchored, onWindow, onExpired, host, half }) {
  const rootRef = useRef(null), stageRef = useRef(null);
  const root = useSize(rootRef), stage = useSize(stageRef);
  const narrow = root.w > 0 && root.w < 760;
  const [open, setOpen] = useState(null);
  const [filter, setFilter] = useState('all');
  const [hidden, setHidden] = useState(() => new Set());
  const [hover, setHover] = useState(null);
  const [span, setSpanState] = useState(spanStore.get);
  const setSpan = v => { setSpanState(v); spanStore.set(v); };
  const total = story.events.length;
  // CHR events spread across the width the stage has, so a wide scope stays readable rather than shrinking to dots.
  const fitted = stage.w ? Math.floor((stage.w - 120) / Math.max(1, Math.min(span, total))) : SLOT;
  const slot = Math.max(narrow ? 44 : 56, Math.min(narrow ? NARROW_SLOT : SLOT, fitted));
  const memo = useRef({ project: null, layouts: {} });
  if (memo.current.project !== story.project?.id) memo.current = { project: story.project?.id, layouts: {} };
  const layoutMemo = memo.current.layouts[slot + ':' + span] || (memo.current.layouts[slot + ':' + span] = newMemo());

  const raw = useMemo(() => chrWindow(story, { start: clampStart(total, span, start), limit: span }), [story, start, span, total]);
  // How many nodes the space holds before they fold together.
  const cap = stage.w && stage.h ? Math.max(6, Math.min(40, Math.floor((stage.w * stage.h) / 18000), Math.floor(stage.w / 42))) : 24;
  const win = useMemo(() => coalesce(raw, story, cap), [raw, story, cap]);
  const w = win.window;
  const jump = useCallback(at => setStart(clampStart(total, span, at)), [total, span, setStart]);
  useEffect(() => { onWindow(w); }, [w.start_chr_index, w.total_chr, w.limit]);
  useEffect(() => { if (start !== clampStart(total, span, start)) setStart(clampStart(total, span, start)); }, [span, total]);

  // Another view (or the host's focus) asks to show a node: bring its first CHR event into the window and open it.
  useEffect(() => {
    if (!anchor || !story.byKey.has(anchor.key)) return;
    const at = story.indexOf.get(anchor.key) ?? story.chrOf.get(anchor.key)?.[0];
    if (at !== undefined) jump(at - Math.floor(span / 2));
    if (anchor.open) setOpen(anchor.key);
    onAnchored();
  }, [anchor]);
  useEffect(() => { if (open && !story.byKey.has(open)) setOpen(null); }, [story, open]);

  // Dialogue reads as text stacked in story order, earliest at the top, just above the timeline; the other bands
  // lift to make room for it.
  const placed = useMemo(() => {
    const base = layoutWindow(win, layoutMemo, slot);
    const at = new Map(win.chr_events.map(e => [e.cid, e.index]));
    const lines = win.nodes.filter(n => n.category === 'Dialogue').map(n => ({ key: keyOf(n.cid, n.scope), first: Math.min(...n.window_chr_cids.map(c => at.get(c) ?? 1e9)) }))
      .filter(d => base.has(d.key)).sort((a, b) => a.first - b.first);
    if (!lines.length) return base;
    const ys = lines.map(d => base.get(d.key).y), low = Math.max(...ys), high = Math.min(...ys);
    const top = low - (lines.length - 1) * DIALOGUE_ROW;
    const lift = Math.min(0, top - high);
    const out = new Map(base);
    for (const [key, q] of base) if (!q.chr && !lines.some(d => d.key === key)) out.set(key, { ...q, y: q.y + lift });
    lines.forEach((d, i) => out.set(d.key, { ...base.get(d.key), y: top + i * DIALOGUE_ROW, dialogue: true }));
    return out;
  }, [win, layoutMemo, slot]);
  const events = win.chr_events.map(e => ({ ...e, key: keyOf(e.cid, e.scope) }));
  // Smaller nodes first, so the larger ones that absorb them draw on top.
  const nodes = win.nodes.filter(n => !hidden.has(n.category)).slice().sort((a, b) => a.size - b.size);
  const shown = new Set([...events.map(e => e.key), ...nodes.map(n => n.key)]);
  const edges = win.edges.map(e => ({ a: keyOf(e.from.cid, e.from.scope), b: keyOf(e.to.cid, e.to.scope) })).filter(e => shown.has(e.a) && shown.has(e.b));
  const active = open && shown.has(open) ? open : hover;
  const hood = active ? new Set([active, ...edges.flatMap(e => (e.a === active ? [e.b] : e.b === active ? [e.a] : []))]) : null;
  const dimmed = (key, category) => (hood ? !hood.has(key) : filter !== 'all' && category !== filter);
  const selKey = selection?.key ?? null;
  const kin = new Set(selKey ? story.chrOf.get(selKey) || [] : []);
  const colorOf = key => (story.indexOf.has(key) ? CHR_COLOR : COLOR[story.byKey.get(key)?.category] || '#aab6dc');

  // The camera always frames the window, gliding as the scope moves or grows.
  const docked = Boolean(open) && !narrow && !half && stage.w >= 900;
  // Width and height are fitted separately: positions spread to fill the stage both ways, while nodes stay round
  // and labels stay a readable size. Nodes scale with the horizontal fit, within limits.
  const pad = { top: 64, right: 40 + (docked ? 432 : 0), bottom: 64, left: narrow ? 26 : 44 };
  const b = boundsOf(win, placed, slot);
  const aw = Math.max(80, (stage.w || 800) - pad.left - pad.right), ah = Math.max(80, (stage.h || 500) - pad.top - pad.bottom);
  const zx = Math.min(1.3, aw / (b.x1 - b.x0)), zy = Math.min(1.6, ah / (b.y1 - b.y0));
  const ox = pad.left + (aw - (b.x1 - b.x0) * zx) / 2, oy = pad.top + (ah - (b.y1 - b.y0) * zy) / 2;
  const at = p => ({ x: ox + (p.x - b.x0) * zx, y: oy + (p.y - b.y0) * zy });
  const k = Math.max(0.7, Math.min(1.35, zx * 1.8));
  // Cast reads largest; everything else condenses as more dialogue is in view, so the lines have room.
  const lines = win.nodes.filter(n => n.category === 'Dialogue').length;
  const scaleOf = cat => (cat === 'Characters' ? 1.3 : 1 - Math.min(0.35, lines * 0.035));
  const axisY = (stage.h || 500) - pad.bottom - 30;

  const openKey = key => {
    const type = story.indexOf.has(key) ? 'chr_event' : 'node';
    onSelect({ type, key });
    setOpen(key);
    if (!story.byKey.has(key)) return;
    const index = story.indexOf.get(key) ?? story.chrOf.get(key)?.[0];
    const inWindow = index !== undefined && index >= w.start_chr_index && index < w.start_chr_index + w.limit;
    if (index !== undefined && !shown.has(key) && !inWindow) jump(index - Math.floor(span / 2));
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
  return (
    <div ref={rootRef} className={'pg' + (narrow ? ' is-narrow' : '')}>
      <section ref={stageRef} className="pg-stage is-fitted" style={{ '--pg-z': 1, '--pg-k': 1 }}
        aria-label={'Story graph' + (range ? ' for ' + range : '')}>
        <div className="pg-world">
          {w.total_chr > 0 ? <TimeLine left={pad.left - 24} right={(stage.w || 800) - pad.right + 24} y={axisY} step={slot * zx} start={w.start_chr_index} total={total} span={w.limit} onMove={jump} /> : null}
          <svg className="pg-edges" width="1" height="1" aria-hidden="true">
            {edges.map(e => {
              const pa = placed.get(e.a), pb = placed.get(e.b);
              if (!pa || !pb) return null;
              const a = pa.chr ? { x: at(pa).x, y: axisY } : at(pa), b = pb.chr ? { x: at(pb).x, y: axisY } : at(pb);
              const lit = Boolean(active) && (e.a === active || e.b === active);
              const faint = hood ? !lit : filter !== 'all' && story.byKey.get(e.a)?.category !== filter && story.byKey.get(e.b)?.category !== filter;
              const dlg = pa.dialogue || pb.dialogue;
              return <line key={e.a + '>' + e.b} x1={a.x} y1={a.y} x2={b.x} y2={b.y} className={[lit ? 'is-lit' : faint ? 'is-faint' : '', dlg ? 'is-dlg' : ''].join(' ').trim() || undefined} style={lit ? { stroke: colorOf(active) } : undefined} />;
            })}
          </svg>
          {nodes.map(n => {
            const q = placed.get(n.key);
            if (!q) return null;
            if (q.dialogue) {
              const sel = selKey === n.key, dim = dimmed(n.key, n.category);
              const p = at(q);
              return (
                <button key={n.key} type="button" aria-pressed={sel} aria-label={(TYPE_LABEL[n.type] || 'Dialogue') + ': ' + (n.summary || n.label)}
                  className={'pg-dlg' + (sel ? ' is-selected' : '') + (dim ? ' is-dim' : '')}
                  style={{ transform: `translate(${p.x}px, ${p.y}px) translate(-50%, -50%)` }}
                  onClick={() => openKey(n.key)} onMouseEnter={() => setHover(n.key)} onMouseLeave={() => setHover(h => (h === n.key ? null : h))}>
                  {truncate(n.summary || n.label, narrow ? 44 : 72)}{n.members > 1 ? <small> +{n.members - 1}</small> : null}
                </button>
              );
            }
            const p = { ...at(q), size: Math.round(q.size * k * scaleOf(n.category)) };
            const thumb = n.primary_thumbnail_asset_id ? story.assets.get(n.primary_thumbnail_asset_id) : null;
            const img = thumb && kindOf(thumb) === 'image' && thumb.status === 'ready' ? previews[thumb.asset_id] : null;
            const hub = p.size >= 44, line = n.type === 'dlg' || n.type === 'dlgx', dim = dimmed(n.key, n.category), sel = selKey === n.key;
            const label = n.members > 1 ? truncate(n.label, 30) + ' +' + (n.members - 1) : truncate(n.label, 36);
            return (
              <React.Fragment key={n.key}>
                <button type="button" aria-pressed={sel} aria-label={(TYPE_LABEL[n.type] || n.type) + ': ' + n.label + (n.members > 1 ? ', with ' + (n.members - 1) + ' more folded in' : '')}
                  className={'pg-node' + (img ? ' has-img' : '') + (hub ? ' is-hub' : '') + (line ? ' is-line' : '') + (n.in_window === 'context' ? ' is-context' : '') + (sel ? ' is-selected' : '') + (dim ? ' is-dim' : '') + (n.members > 1 ? ' is-folded' : '')}
                  style={{ transform: `translate(${p.x - p.size / 2}px, ${p.y - p.size / 2}px)`, width: p.size, height: p.size, '--c': COLOR[n.category] }}
                  onClick={() => openKey(n.key)} onMouseEnter={() => setHover(n.key)} onMouseLeave={() => setHover(h => (h === n.key ? null : h))}>
                  {img ? <img src={img} alt="" draggable={false} onError={() => onExpired(thumb.asset_id)} /> : line ? <span aria-hidden="true">”</span> : null}
                </button>
                {!narrow || q.size >= 46 || sel || hover === n.key ? (
                  <span aria-hidden="true" className={'pg-label' + (hub ? ' is-hub' : '') + (dim ? ' is-dim' : '')}
                    style={{ transform: `translate(${p.x}px, ${p.y + p.size / 2 + 4}px) translateX(-50%)` }}>{label}</span>
                ) : null}
              </React.Fragment>
            );
          })}
          {events.map(e => {
            const q = placed.get(e.key);
            if (!q) return null;
            const x = at(q).x;
            const sel = selKey === e.key;
            const frame = e.frame_asset_id ? previews[e.frame_asset_id] : null;
            const room = slot * zx;
            return (
              <button key={e.key} type="button" aria-pressed={sel} aria-label={chrLabel(e.seq) + ': ' + e.label}
                className={'pg-tick' + (sel ? ' is-selected' : kin.has(e.index) ? ' is-kin' : '') + (hood && !hood.has(e.key) ? ' is-dim' : '')}
                style={{ transform: `translate(${x}px, ${axisY}px)`, '--s': STATE_COLOR[e.media_state] || CHR_COLOR }}
                onClick={() => openKey(e.key)} onMouseEnter={() => setHover(e.key)} onMouseLeave={() => setHover(h => (h === e.key ? null : h))}>
                {frame && room >= 30 ? <img src={frame} alt="" draggable={false} onError={() => onExpired(e.frame_asset_id)} /> : null}
                <i aria-hidden="true" />
                {room >= 22 || sel ? <span>{pad2(e.seq)}</span> : null}
              </button>
            );
          })}
        </div>

        {!w.total_chr ? <p className="pg-empty">No CHR events yet. Ask the agent to write the chronology; the graph fills in as it does.</p>
          : !win.nodes.length ? <p className="pg-empty">Nothing links to {range} yet.</p> : null}

        <div className="pg-filters" role="group" aria-label="Show on the graph">
          {narrow ? (
            <span className="pg-pill is-on" style={{ '--c': filter === 'all' ? '#aab6dc' : COLOR[filter] }}>
              <label><i aria-hidden="true" /><span className="sr">Show</span>
                <select value={filter} onChange={e => { setFilter(e.target.value); setOpen(null); }}>
                  <option value="all">Everything</option>
                  {present.map(c => <option key={c.id} value={c.id}>{c.id}</option>)}
                </select>
              </label>
            </span>
          ) : present.length > 1 ? [{ id: 'all', color: '#aab6dc', label: 'Everything' }, ...present.map(c => ({ ...c, label: c.id }))].map(c => {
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

        {w.total_chr ? (
          <div className="pg-zoomctl" style={{ top: axisY - 52, right: pad.right }}>
            <span className="pg-zoomctl-range mono">{range} of {total}</span>
            {total > SPAN_MIN ? <ZoomSlider span={span} max={Math.min(SPAN_MAX, Math.max(SPAN_MIN, total))} onSpan={setSpan} /> : null}
          </div>
        ) : null}

        {open && story.byKey.has(open) ? (
          <Detail story={story} nodeKey={open} win={w} previews={previews} selection={selection} host={host}
            onSelect={onSelect} onClear={onClear} onOpen={openKey} onClose={() => setOpen(null)} onExpired={onExpired} />
        ) : null}
      </section>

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
  const inWindow = i => i >= win.start_chr_index && i < win.start_chr_index + win.limit;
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
          {chr.some(c => !inWindow(c.index)) ? <p className="status">Dashed: outside {chrLabel(win.start_chr_index + 1)}–{pad2(win.start_chr_index + Math.min(win.limit, win.total_chr))}. Opening one slides the window to it.</p> : null}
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

// The timeline: one thin line across the stage. The CHR events in scope sit on it as ticks; press anywhere on the
// line and drag sideways to move the scope through the project (arrows, Page keys, Home and End from the keyboard).
function TimeLine({ left, right, y, step, start, total, span, onMove }) {
  const drag = useRef(null);
  const down = e => { if (e.button !== 0 || e.target.closest('.pg-tick')) return; drag.current = { x: e.clientX, start }; e.currentTarget.setPointerCapture?.(e.pointerId); };
  const move = e => { const d = drag.current; if (d && step) onMove(d.start + Math.round((d.x - e.clientX) / step)); };
  const up = () => { drag.current = null; };
  const key = e => {
    const by = { ArrowLeft: -1, ArrowRight: 1, PageUp: -span, PageDown: span }[e.key];
    if (by) { e.preventDefault(); onMove(start + by); }
    else if (e.key === 'Home') { e.preventDefault(); onMove(0); }
    else if (e.key === 'End') { e.preventDefault(); onMove(total); }
  };
  return (
    <div className="pg-line" role="slider" tabIndex={0} aria-label="Timeline: drag to move through the project"
      aria-valuemin={1} aria-valuemax={Math.max(1, total - span + 1)} aria-valuenow={start + 1}
      style={{ left, width: Math.max(40, right - left), top: y - 18 }}
      onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={up} onKeyDown={key}>
      <span className="pg-line-bar" />
      <span className="pg-line-pos" style={{ left: (start / Math.max(1, total)) * 100 + '%', width: (Math.min(span, total) / Math.max(1, total)) * 100 + '%' }} />
    </div>
  );
}

// The zoom: a magnifier and a short slider above the timeline. Drag right for more CHR events in view (5 to 30).
function ZoomSlider({ span, max, onSpan }) {
  const ref = useRef(null);
  const drag = useRef(false);
  const set = e => { const r = ref.current.getBoundingClientRect(); onSpan(Math.min(max, spanAt((e.clientX - r.left) / r.width))); };
  const down = e => { if (e.button !== 0) return; drag.current = true; e.currentTarget.setPointerCapture?.(e.pointerId); set(e); };
  const move = e => { if (drag.current) set(e); };
  const up = () => { drag.current = false; };
  const key = e => {
    const by = { ArrowUp: 1, ArrowRight: 1, ArrowDown: -1, ArrowLeft: -1 }[e.key];
    if (by) { e.preventDefault(); onSpan(Math.max(SPAN_MIN, Math.min(max, span + by))); }
  };
  const v = valueOf(span);
  return (
    <div className="pg-zoomslider">
      <Icon name="search" size={16} />
      <div ref={ref} className="pg-zoomslider-track" role="slider" tabIndex={0} aria-label="CHR events in view"
        aria-valuemin={SPAN_MIN} aria-valuemax={max} aria-valuenow={span} aria-valuetext={span + ' CHR events in view'}
        onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={up} onKeyDown={key}>
        <span className="pg-zoomslider-fill" style={{ width: v * 100 + '%' }} />
        <span className="pg-zoomslider-thumb" style={{ left: 'calc(' + v * 100 + '% - 7px)' }} />
      </div>
      <b className="mono">{span}</b>
    </div>
  );
}
