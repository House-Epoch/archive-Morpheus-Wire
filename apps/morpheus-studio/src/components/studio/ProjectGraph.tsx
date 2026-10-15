import { Fragment, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type CSSProperties, type KeyboardEvent as ReactKeyboardEvent, type MouseEvent as ReactMouseEvent, type PointerEvent as ReactPointerEvent, type ReactNode, type RefObject } from 'react';
import { ChevronDown, ChevronLeft, ChevronRight, ChevronUp, Crosshair, Eye, EyeOff, LocateFixed, Minus, Play, Plus, X } from 'lucide-react';
import { useMorpheusStore } from '../../store';
import type { SelectedItem, StoryProgress, StudioEntity, StudioGraphEdge, StudioGraphNode, StudioMoment, StudioView } from '../../types';
import { useStageRun } from '../../lib/stageRun';
import { clock, momentSeconds, timelineMoments } from './studioMedia';
import {
  DIALOGUE_TYPES, GRAPH_CATEGORIES, GRAPH_TYPE_LABEL, TIMELINE_WINDOW, agentLabel, buildVaultGraph, clampWindowStart, dialogueMoment,
  dialogueSpeaker, dialogueText, layoutStoryGraph, momentScope, momentStates, momentStory, nodeCategory, nodeNames, nodeUnderstanding,
  timelineWindow, windowStartFor, type GraphCategory, type GraphLayout, type MomentState, type PlacedNode,
} from './storyGraph';
import './projectGraph.css';

// The Project tab: Story Atom's understanding of the story as one graph, growing as it is written,
// with the moments on a timeline and the media replacing their words as it is made.

type Overlay = { kind: 'node'; id: string } | { kind: 'moment'; id: string } | { kind: 'atom' };
interface Camera { z: number; x: number; y: number }

const MIN_Z = 0.12;
const MAX_Z = 3.2;
const STATE_LABEL: Record<MomentState, string> = { written: 'Written', frame: 'Frame', rendering: 'Rendering', clip: 'Clip' };
/** At or below this graph width the controls fold into one row (projectGraph.css @container pg). */
const NARROW = 760;
const CARD_MIN = 128;
const CARD_GAP = 8;

const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));
const pad2 = (n: number) => String(n).padStart(2, '0');
const truncate = (text: string, max: number) => (text.length > max ? `${text.slice(0, max - 1).trimEnd()}…` : text);

function pointableNode(node: StudioGraphNode, name: string): SelectedItem | null {
  if (['cast', 'state', 'age'].includes(node.type)) return { type: 'cast', id: node.id, name };
  if (['loc', 'subloc'].includes(node.type)) return { type: 'location', id: node.id, name };
  if (['prop', 'mode'].includes(node.type)) return { type: 'prop', id: node.id, name };
  return null;
}

function pointableMoment(m: StudioMoment): SelectedItem | null {
  if (m.clipUrl) return { type: 'frame', id: `clip:${m.id}`, name: `Clip ${m.seq}` };
  if (m.frameUrl) return { type: 'storyboard', id: `frame:${m.id}`, name: `Frame ${m.seq}` };
  return null;
}

/** Story Atom's waves round a ring: finished in cyan, the wave being written in amber, the rest waiting. */
function ringGradient(progress: StoryProgress): string {
  const waves = progress.waves.filter((w) => w.agents.length);
  const span = 360 / Math.max(1, waves.length), gap = waves.length > 1 ? 3 : 0;
  let active = false;
  const parts: string[] = [];
  waves.forEach((w, i) => {
    const a = i * span + gap / 2, b = (i + 1) * span - gap / 2;
    const got = w.agents.filter((x) => x.done).length;
    parts.push(`transparent ${i * span}deg ${a}deg`);
    if (got === w.agents.length) parts.push(`#65d3ff ${a}deg ${b}deg`);
    else if (!active) {
      active = true;
      const m = a + ((b - a) * got) / w.agents.length;
      if (got) parts.push(`#65d3ff ${a}deg ${m}deg`);
      parts.push(`#f3bf74 ${m}deg ${b}deg`);
    } else parts.push(`rgba(215, 234, 255, 0.14) ${a}deg ${b}deg`);
    parts.push(`transparent ${b}deg ${(i + 1) * span}deg`);
  });
  return parts.length ? `conic-gradient(${parts.join(', ')})` : 'none';
}

function progressOf(progress: StoryProgress) {
  const agents = progress.waves.flatMap((w) => w.agents);
  const done = agents.filter((a) => a.done).length;
  const active = progress.waves.find((w) => w.agents.some((a) => !a.done)) ?? null;
  return { done, total: agents.length, pct: agents.length ? Math.round((done / agents.length) * 100) : 0, active,
    writing: active ? active.agents.filter((a) => !a.done).map((a) => a.label) : [] };
}

/** The kinds of node the creator has hidden on this project's graph, remembered on this computer. */
function useHiddenCategories(project: string): [Set<GraphCategory>, (next: Set<GraphCategory>) => void] {
  const key = `morpheus.graph.hidden.${project}`;
  const read = useCallback((): Set<GraphCategory> => {
    try {
      const saved = JSON.parse(localStorage.getItem(key) ?? '[]');
      const known = new Set<string>(GRAPH_CATEGORIES.map((c) => c.id));
      return new Set(Array.isArray(saved) ? saved.filter((id): id is GraphCategory => known.has(id)) : []);
    } catch { return new Set(); }
  }, [key]);
  const [hidden, setHidden] = useState<Set<GraphCategory>>(read);
  useEffect(() => { setHidden(read()); }, [read]);
  const save = useCallback((next: Set<GraphCategory>) => {
    setHidden(next);
    try { localStorage.setItem(key, JSON.stringify(Array.from(next))); } catch { /* the choice still holds for this view */ }
  }, [key]);
  return [hidden, save];
}

/** Whether the timeline is shown on this project's graph, remembered on this computer. While it is, the graph keeps to its window. */
function useTimelineShown(project: string): [boolean, (next: boolean) => void] {
  const key = `morpheus.graph.timeline.${project}`;
  const read = useCallback(() => { try { return localStorage.getItem(key) !== 'hidden'; } catch { return true; } }, [key]);
  const [shown, setShown] = useState(read);
  useEffect(() => { setShown(read()); }, [read]);
  const save = useCallback((next: boolean) => {
    setShown(next);
    try { localStorage.setItem(key, next ? 'shown' : 'hidden'); } catch { /* the choice still holds for this view */ }
  }, [key]);
  return [shown, save];
}

/** Layouts already worked out for a graph, one per set of hidden kinds and timeline window, so going back to one is instant. */
const layoutCache = new WeakMap<StudioGraphNode[], Map<string, GraphLayout>>();

/**
 * The graph laid out afresh with only the kinds that are shown and, while the timeline keeps to a window, only what its moments
 * hold, so what is left spreads into the space the rest gave up.
 */
function visibleLayout(nodes: StudioGraphNode[], edges: StudioGraphEdge[], moments: StudioMoment[], hiddenKey: string, windowIds: string[] | null): GraphLayout {
  let byHidden = layoutCache.get(nodes);
  if (!byHidden) layoutCache.set(nodes, (byHidden = new Map()));
  const key = windowIds ? `${hiddenKey}|${windowIds.join(',')}` : hiddenKey;
  const cached = byHidden.get(key);
  if (cached) return cached;
  const hidden = new Set(hiddenKey.split(',').filter(Boolean));
  const scope = windowIds ? momentScope(nodes, edges, windowIds) : null;
  const keep = nodes.filter((n) => !hidden.has(nodeCategory(n.type).id) && (!scope || scope.has(n.id)));
  const ids = new Set(keep.map((n) => n.id));
  const layout = layoutStoryGraph(keep, edges.filter((e) => ids.has(e.source) && ids.has(e.target)), moments);
  byHidden.set(key, layout);
  return layout;
}

interface Spot { x: number; y: number; size: number }
const GLIDE_MS = 640;
/** Ease in and out (the cubic), calm at both ends. */
const GLIDE_EASE = 'cubic-bezier(0.65, 0, 0.35, 1)';
const nodeTransform = (p: Spot) => `translate(${p.x - p.size / 2}px, ${p.y - p.size / 2}px)`;
/** A line's or a stack's name sits beside it; every other name sits under its node. */
const labelTransform = (p: Spot, beside: boolean) => (beside
  ? `translate(${p.x + p.size / 2}px, ${p.y}px) translateY(-50%)`
  : `translate(${p.x}px, ${p.y + p.size / 2}px) translateX(-50%)`);
const besideRole = (p: PlacedNode) => p.role === 'line' || p.role === 'stack';
const lerp = (a: Spot, b: Spot, k: number): Spot => ({ x: a.x + (b.x - a.x) * k, y: a.y + (b.y - a.y) * k, size: a.size + (b.size - a.size) * k });

/**
 * When the layout changes, every node glides from where it is on screen to its new place, with its lines and its name, instead
 * of jumping. A node that was not on screen grows out of a neighbour that was; the first time, the whole graph blooms out of
 * the middle. React renders the final places; the browser animates the nodes and names there (Web Animations, so a big graph
 * stays smooth), and the lines follow them frame by frame at the same eased pace.
 */
function useGlide(worldRef: RefObject<HTMLDivElement | null>, layout: GraphLayout, originOf: (id: string, onScreen: Map<string, Spot>) => Spot | null) {
  const onScreen = useRef(new Map<string, Spot>());
  useLayoutEffect(() => {
    const world = worldRef.current;
    const target = new Map(Array.from(layout.placed, ([id, p]) => [id, { x: p.x, y: p.y, size: p.size }]));
    const before = onScreen.current;
    const still = typeof window.matchMedia === 'function' && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (!world || still || typeof world.animate !== 'function' || typeof requestAnimationFrame !== 'function') { onScreen.current = target; return; }
    const from = new Map<string, Spot>();
    for (const [id, to] of target) {
      const was = before.get(id) ?? (before.size ? originOf(id, before) : null);
      from.set(id, was ?? (before.size ? { ...to, size: to.size * 0.3 } : { x: to.x * 0.12, y: to.y * 0.12, size: to.size * 0.4 }));
    }
    const moves = (id: string) => { const a = from.get(id), b = target.get(id); return !!a && !!b && (a.x !== b.x || a.y !== b.y || a.size !== b.size); };
    const timing: KeyframeAnimationOptions = { duration: GLIDE_MS, easing: GLIDE_EASE };
    const anims: Animation[] = [];
    world.querySelectorAll<HTMLElement>('[data-node]').forEach((el) => {
      const id = el.dataset.node!;
      if (!moves(id)) return;
      const a = from.get(id)!, b = target.get(id)!;
      // The node already has its new size; it starts scaled to the size it was.
      anims.push(el.animate([
        { transform: `${nodeTransform({ ...a, size: b.size })} scale(${a.size / b.size})` },
        { transform: `${nodeTransform(b)} scale(1)` },
      ], timing));
    });
    const beside = new Set(Array.from(layout.placed.values()).filter(besideRole).map((p) => p.id));
    world.querySelectorAll<HTMLElement>('[data-label]').forEach((el) => {
      const id = el.dataset.label!;
      // A name too small to read at this zoom just moves; animating every hidden name would only cost frames.
      if (!moves(id) || (before.has(id) && getComputedStyle(el).opacity === '0')) return;
      anims.push(el.animate([{ transform: labelTransform(from.get(id)!, beside.has(id)) }, { transform: labelTransform(target.get(id)!, beside.has(id)) }], timing));
    });
    const lines = Array.from(world.querySelectorAll<SVGLineElement>('line[data-s]'));
    const pace = anims[0];
    let frame = 0;
    const draw = (first = false) => {
      const progress = pace?.effect?.getComputedTiming().progress;
      const done = !pace || (!first && (pace.playState === 'finished' || progress == null));
      const k = done ? 1 : first ? 0 : progress!;
      const cur = new Map<string, Spot>();
      for (const [id, to] of target) cur.set(id, k === 1 ? to : lerp(from.get(id)!, to, k));
      for (const line of lines) {
        const a = cur.get(line.dataset.s!), b = cur.get(line.dataset.t!);
        if (!a || !b) continue;
        line.setAttribute('x1', String(a.x)); line.setAttribute('y1', String(a.y));
        line.setAttribute('x2', String(b.x)); line.setAttribute('y2', String(b.y));
      }
      onScreen.current = cur;
      if (!done) frame = requestAnimationFrame(() => draw());
    };
    draw(true);
    return () => { cancelAnimationFrame(frame); anims.forEach((a) => a.cancel()); };
  }, [layout, worldRef, originOf]);
}

/** Nodes that joined the graph while it was on screen pulse for a while. */
function useFreshNodes(ids: string[]): Set<string> {
  const known = useRef<Set<string> | null>(null);
  const timers = useRef<number[]>([]);
  const [fresh, setFresh] = useState<Set<string>>(() => new Set());
  const key = ids.join('|');
  useEffect(() => {
    const now = new Set(key ? key.split('|') : []);
    const before = known.current;
    known.current = now;
    if (!before) return;
    const added = Array.from(now).filter((id) => !before.has(id));
    if (!added.length) return;
    setFresh((f) => new Set([...f, ...added]));
    timers.current.push(window.setTimeout(() => setFresh((f) => {
      const next = new Set(f);
      added.forEach((id) => next.delete(id));
      return next;
    }), 12000));
  }, [key]);
  useEffect(() => () => timers.current.forEach((t) => window.clearTimeout(t)), []);
  return fresh;
}

export function ProjectTab({ studio }: { studio: StudioView }) {
  const running = useStageRun();
  const { nodes, edges, entityById } = useMemo(() => buildVaultGraph(studio), [studio]);
  const names = useMemo(() => nodeNames(studio, nodes, entityById), [studio, nodes, entityById]);
  const [hidden, setHidden] = useHiddenCategories(studio.brief.name);
  const hiddenKey = Array.from(hidden).sort().join(',');
  // Every moment in story order, as the timeline lays them out.
  const order = useMemo(() => {
    const seqOf = new Map(studio.moments.map((m, i) => [m.id, i]));
    return nodes.filter((n) => n.type === 'chr').map((n) => n.id)
      .sort((a, b) => (seqOf.get(a) ?? 1e6) - (seqOf.get(b) ?? 1e6) || (a < b ? -1 : a > b ? 1 : 0));
  }, [nodes, studio.moments]);
  // With more moments than fit in one window, the timeline steps through them a window at a time, and while it is shown
  // the graph keeps to what the moments in the window hold; hidden, or with the story hidden, the whole graph is back.
  const [timelineShown, setTimelineShown] = useTimelineShown(studio.brief.name);
  const [windowAt, setWindowAt] = useState(0);
  const windowed = order.length > TIMELINE_WINDOW && !hidden.has('story');
  const focused = windowed && timelineShown;
  const win = useMemo(() => timelineWindow(order, windowAt), [order, windowAt]);
  const windowKey = focused ? win.ids.join(',') : '';
  const layout = useMemo(() => visibleLayout(nodes, edges, studio.moments, hiddenKey, windowKey ? windowKey.split(',') : null),
    [nodes, edges, studio.moments, hiddenKey, windowKey]);
  const byId = useMemo(() => new Map(nodes.map((n) => [n.id, n])), [nodes]);
  const adjacency = useMemo(() => {
    const out = new Map<string, Set<string>>();
    for (const e of edges) {
      (out.get(e.source) ?? out.set(e.source, new Set()).get(e.source)!).add(e.target);
      (out.get(e.target) ?? out.set(e.target, new Set()).get(e.target)!).add(e.source);
    }
    return out;
  }, [edges]);
  const momentById = useMemo(() => new Map(studio.moments.map((m) => [m.id, m])), [studio.moments]);
  const states = useMemo(() => momentStates(studio.moments, running === 'video'), [studio.moments, running]);
  const fresh = useFreshNodes(useMemo(() => nodes.map((n) => n.id), [nodes]));
  const progress = studio.storyProgress?.running && studio.storyProgress.waves.length ? studio.storyProgress : null;

  const [overlay, setOverlay] = useState<Overlay | null>(null);
  const [hover, setHover] = useState<string | null>(null);
  const [filter, setFilter] = useState<GraphCategory | 'all'>('all');

  const stageRef = useRef<HTMLElement>(null);
  const worldRef = useRef<HTMLDivElement>(null);
  const zoomRef = useRef<HTMLSpanElement>(null);
  const cam = useRef<Camera>({ z: 0.9, x: 0, y: 0 });
  const shownZ = useRef(0.9);
  const touched = useRef(false);
  const drag = useRef<{ id: number; sx: number; sy: number; ox: number; oy: number; moved: boolean; button: number } | null>(null);
  const flyTimer = useRef(0);

  // The camera lives outside React: panning and zooming restyle one element instead of re-rendering the graph.
  const apply = useCallback((fly: boolean) => {
    const world = worldRef.current, stage = stageRef.current;
    if (!world || !stage) return;
    const { z, x, y } = cam.current;
    // Names are sized for the zoom the camera ends at; while it flies a long way in or out they fade, then come back sized right.
    const rescale = fly && Math.abs(Math.log(z / shownZ.current)) > 0.12;
    shownZ.current = z;
    world.classList.toggle('is-flying', fly);
    // A camera that moves at once (a drag, the wheel, a refit on resize) ends any flight, and the names come straight back.
    if (!fly) stage.classList.remove('is-rescaling');
    else if (rescale) stage.classList.add('is-rescaling');
    window.clearTimeout(flyTimer.current);
    if (fly) flyTimer.current = window.setTimeout(() => { world.classList.remove('is-flying'); stage.classList.remove('is-rescaling'); }, 480);
    world.style.transform = `translate(${x}px, ${y}px) scale(${z})`;
    // Labels and lines divide by this to stay one size on screen at any zoom.
    stage.style.setProperty('--pg-z', String(z));
    stage.style.setProperty('--pg-k', String(clamp(z, MIN_Z, 2.2)));
    const grid = clamp(28 * z, 14, 64);
    stage.style.backgroundSize = `${grid}px ${grid}px`;
    stage.style.backgroundPosition = `calc(50% + ${(x % grid).toFixed(1)}px) calc(50% + ${(y % grid).toFixed(1)}px)`;
    if (zoomRef.current) zoomRef.current.textContent = `${Math.round(z * 100)}%`;
  }, []);

  // A node coming back grows out of a neighbour already on screen.
  const originOf = useCallback((id: string, onScreen: Map<string, Spot>): Spot | null => {
    for (const other of adjacency.get(id) ?? []) {
      const at = onScreen.get(other);
      if (at) return { x: at.x, y: at.y, size: 4 };
    }
    return null;
  }, [adjacency]);
  useGlide(worldRef, layout, originOf);

  const fit = useCallback((fly: boolean, b: GraphLayout['bounds'] = layout.bounds, maxZ = 1.15) => {
    const stage = stageRef.current;
    if (!stage) return;
    const { width, height } = stage.getBoundingClientRect();
    if (!width || !height) return;
    // Leave room for the controls: a panel on the left, or one row along the bottom when the graph is narrow.
    const narrow = width <= NARROW;
    const filters = stage.querySelector('.pg-filters')?.getBoundingClientRect();
    // The timeline's title keeps its size on screen however far out the camera is, so it gets room of its own.
    const left = (narrow ? 16 : 172) + (b === layout.bounds && layout.timeline ? 64 : 0), right = 24, bottom = narrow ? 76 : 24;
    const top = filters ? filters.bottom - stage.getBoundingClientRect().top + 12 : 64;
    const z = clamp(Math.min((width - left - right) / (b.maxX - b.minX), (height - top - bottom) / (b.maxY - b.minY)), MIN_Z, maxZ);
    cam.current = { z, x: (left - right) / 2 - ((b.minX + b.maxX) / 2) * z, y: (top - bottom) / 2 - ((b.minY + b.maxY) / 2) * z };
    apply(fly);
  }, [apply, layout.bounds, layout.timeline]);

  // Fit the whole story until the creator moves the camera; as the graph grows it eases out to show it all.
  const fitted = useRef(false);
  useLayoutEffect(() => {
    if (touched.current) return;
    fit(fitted.current);
    fitted.current = true;
  }, [fit]);
  useEffect(() => {
    const stage = stageRef.current;
    if (!stage || typeof ResizeObserver === 'undefined') return;
    const ro = new ResizeObserver(() => { if (!touched.current) fit(false); });
    ro.observe(stage);
    return () => ro.disconnect();
  }, [fit]);

  const move = useCallback((next: Camera, fly: boolean) => {
    touched.current = true;
    cam.current = { z: clamp(next.z, MIN_Z, MAX_Z), x: next.x, y: next.y };
    apply(fly);
  }, [apply]);
  const zoomBy = (f: number) => {
    const { z, x, y } = cam.current, z2 = clamp(z * f, MIN_Z, MAX_Z), k = z2 / z;
    move({ z: z2, x: x * k, y: y * k }, true);
  };
  const panBy = (dx: number, dy: number) => move({ ...cam.current, x: cam.current.x + dx, y: cam.current.y + dy }, true);
  // Hiding the timeline brings the whole graph back; showing it keeps the graph to its window again.
  const showTimeline = useCallback((on: boolean) => { touched.current = false; setTimelineShown(on); }, [setTimelineShown]);
  // Moving the window lays the graph out for its moments, and the camera fits them.
  const scrollWindow = useCallback((start: number) => {
    touched.current = false;
    setWindowAt(clampWindowStart(order.length, start));
  }, [order.length]);

  // A filter zooms to what it isolates; dialogue brings the moments it is said in along with it.
  const fitCategory = (cat: GraphCategory | 'all') => {
    if (cat === 'all') { touched.current = false; fit(true); return; }
    const ids = nodes.filter((n) => nodeCategory(n.type).id === cat).map((n) => n.id);
    if (cat === 'dialogue') {
      for (const id of [...ids]) adjacency.get(id)?.forEach((x) => { if (byId.get(x)?.type === 'chr') ids.push(x); });
    }
    const placed = ids.map((id) => layout.placed.get(id)).filter((p): p is NonNullable<typeof p> => !!p);
    // Lines read along the timeline; one with no moment (beside its speaker) does not pull the view away from them.
    const onTimeline = placed.filter((p) => p.role === 'line' || p.role === 'moment');
    const pts = cat === 'dialogue' && onTimeline.some((p) => p.role === 'line') ? onTimeline : placed;
    if (!pts.length) return;
    const b = {
      minX: Math.min(...pts.map((p) => p.x - p.size / 2)) - 60, maxX: Math.max(...pts.map((p) => p.x + p.size / 2)) + (cat === 'dialogue' ? 200 : 60),
      minY: Math.min(...pts.map((p) => p.y - p.size / 2)) - 40, maxY: Math.max(...pts.map((p) => p.y + p.size / 2)) + 40,
    };
    touched.current = true;
    fit(true, b, 1.6);
  };

  const focus = useCallback((id: string) => {
    const p = layout.placed.get(id), stage = stageRef.current;
    if (!p || !stage) return;
    const w = stage.getBoundingClientRect().width;
    const shift = w > NARROW ? -(Math.min(400, w - 32) + 16) / 2 : 0;
    const z = Math.max(cam.current.z, 1.3);
    move({ z, x: shift - p.x * z, y: -p.y * z }, true);
  }, [layout.placed, move]);

  const open = useCallback((id: string) => {
    const n = byId.get(id);
    if (!n) return;
    setOverlay(n.type === 'chr' ? { kind: 'moment', id } : { kind: 'node', id });
    setHover(null);
    // A moment outside the window brings the window to it.
    if (n.type === 'chr' && focused && !win.ids.includes(id)) scrollWindow(windowStartFor(order, id, win.start));
    else focus(id);
  }, [byId, focus, focused, win, order, scrollWindow]);

  // The wheel zooms the graph, never the page, and only where the pointer is.
  useEffect(() => {
    const stage = stageRef.current;
    if (!stage) return;
    const onWheel = (e: WheelEvent) => {
      const t = e.target as Element;
      if (t.closest('[data-scroll]')) return;
      e.preventDefault();
      if (t.closest('[data-ui]')) return;
      const r = stage.getBoundingClientRect();
      const px = e.clientX - r.left - r.width / 2, py = e.clientY - r.top - r.height / 2;
      const dy = e.deltaMode === 1 ? e.deltaY * 16 : e.deltaMode === 2 ? e.deltaY * r.height : e.deltaY;
      const { z, x, y } = cam.current, z2 = clamp(z * Math.exp(-dy * 0.0015), MIN_Z, MAX_Z), k = z2 / z;
      move({ z: z2, x: px - (px - x) * k, y: py - (py - y) * k }, false);
    };
    stage.addEventListener('wheel', onWheel, { passive: false });
    return () => stage.removeEventListener('wheel', onWheel);
  }, [move]);

  useEffect(() => {
    if (!overlay) return;
    const onKey = (e: globalThis.KeyboardEvent) => { if (e.key === 'Escape') setOverlay(null); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [overlay]);

  const onPointerDown = (e: ReactPointerEvent<HTMLElement>) => {
    const t = e.target as Element;
    if (t.closest('[data-ui]')) return;
    if (e.button === 1 || (e.button === 0 && !t.closest('[data-node]'))) {
      e.preventDefault();
      drag.current = { id: e.pointerId, sx: e.clientX, sy: e.clientY, ox: cam.current.x, oy: cam.current.y, moved: false, button: e.button };
      try { e.currentTarget.setPointerCapture?.(e.pointerId); } catch { /* a pointer the browser no longer tracks still pans */ }
      e.currentTarget.classList.add('is-dragging');
    }
  };
  const onPointerMove = (e: ReactPointerEvent<HTMLElement>) => {
    const d = drag.current;
    if (!d || d.id !== e.pointerId) return;
    const dx = e.clientX - d.sx, dy = e.clientY - d.sy;
    if (!d.moved && Math.abs(dx) + Math.abs(dy) < 4) return;
    d.moved = true;
    move({ ...cam.current, x: d.ox + dx, y: d.oy + dy }, false);
  };
  const onPointerUp = (e: ReactPointerEvent<HTMLElement>) => {
    const d = drag.current;
    if (!d || d.id !== e.pointerId) return;
    drag.current = null;
    e.currentTarget.classList.remove('is-dragging');
    if (!d.moved && d.button === 0) setOverlay(null);
  };
  // A middle-button press would start the browser's autoscroll; here it pans the graph.
  const onMouseDown = (e: ReactMouseEvent<HTMLElement>) => { if (e.button === 1) e.preventDefault(); };
  const onKeyDown = (e: ReactKeyboardEvent<HTMLElement>) => {
    if (e.target !== e.currentTarget) return;
    const step = 90;
    const keys: Record<string, () => void> = {
      ArrowLeft: () => panBy(step, 0), ArrowRight: () => panBy(-step, 0), ArrowUp: () => panBy(0, step), ArrowDown: () => panBy(0, -step),
      '+': () => zoomBy(1.25), '=': () => zoomBy(1.25), '-': () => zoomBy(0.8), '0': () => { touched.current = false; fit(true); },
      ...(focused ? { PageUp: () => scrollWindow(win.start - TIMELINE_WINDOW), PageDown: () => scrollWindow(win.start + TIMELINE_WINDOW) } : {}),
    };
    if (keys[e.key]) { e.preventDefault(); keys[e.key](); }
  };

  const active = overlay && overlay.kind !== 'atom' ? overlay.id : hover;
  const hood = active ? adjacency.get(active) ?? new Set<string>() : null;
  const categories = GRAPH_CATEGORIES.filter((c) => nodes.some((n) => c.types.includes(n.type)));
  // A filter that isolates a handful of nodes names them all, whatever the zoom.
  const isolatedFew = filter !== 'all' && !active && nodes.filter((n) => nodeCategory(n.type).id === filter).length <= 40;
  // A hidden kind leaves the graph with every line that touches it; the rest is laid out again, glides into the space it
  // gave up, and the camera fits the new shape.
  const toggleHidden = (cat: GraphCategory | 'all') => {
    const all = categories.map((c) => c.id);
    const next = new Set(hidden);
    if (cat === 'all') {
      if (all.every((id) => hidden.has(id))) all.forEach((id) => next.delete(id));
      else all.forEach((id) => next.add(id));
    } else if (next.has(cat)) next.delete(cat);
    else next.add(cat);
    touched.current = false;
    setHidden(next);
    if (filter !== 'all' && next.has(filter)) setFilter('all');
    if (overlay && overlay.kind !== 'atom' && next.has(nodeCategory(byId.get(overlay.id)?.type ?? '').id)) setOverlay(null);
  };
  const dimmed = (id: string, type: string) => (active ? id !== active && !hood!.has(id) : filter !== 'all' && nodeCategory(type).id !== filter);

  return (
    <div className="pg" data-testid="project-graph">
      <section
        ref={stageRef}
        className="pg-stage"
        aria-label={`Story knowledge graph. Drag or middle-click to move, wheel to zoom, arrow keys to pan${focused ? ', Page Up and Page Down to step the timeline' : ''}.`}
        tabIndex={0}
        data-testid="project-graph-stage"
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onPointerCancel={onPointerUp}
        onMouseDown={onMouseDown}
        onAuxClick={(e) => e.preventDefault()}
        onKeyDown={onKeyDown}
      >
        <div ref={worldRef} className="pg-world">
          <svg className="pg-edges" aria-hidden="true" width="1" height="1">
            {edges.map((e) => {
              const a = layout.placed.get(e.source), b = layout.placed.get(e.target);
              if (!a || !b) return null;
              const lit = !!active && (e.source === active || e.target === active);
              const faint = active ? !lit : filter !== 'all' && nodeCategory(byId.get(e.source)!.type).id !== filter && nodeCategory(byId.get(e.target)!.type).id !== filter;
              // A line from a node to what it hangs off takes the owner's colour, so each group reads as one.
              const owner = a.parent === b.id ? b.id : b.parent === a.id ? a.id : null;
              const kin = !lit && !faint && owner ? nodeCategory(byId.get(owner)!.type).color : undefined;
              const color = lit ? nodeCategory(byId.get(active!)!.type).color : kin;
              return <line key={`${e.source}>${e.target}`} data-s={e.source} data-t={e.target} x1={a.x} y1={a.y} x2={b.x} y2={b.y}
                className={lit ? 'is-lit' : faint ? 'is-faint' : kin ? 'is-kin' : undefined} style={color ? { stroke: color } : undefined} />;
            })}
          </svg>
          {layout.timeline ? <TimelineAxis layout={layout} order={order} studio={studio} momentById={momentById} states={states} dim={!!active && byId.get(active)?.type !== 'chr'} /> : null}
          {nodes.map((n) => {
            const p = layout.placed.get(n.id);
            if (!p) return null;
            const cat = nodeCategory(n.type);
            const moment = n.type === 'chr' ? momentById.get(n.id) : undefined;
            const img = n.type === 'chr' ? moment?.frameUrl ?? null : p.role === 'center' || p.role === 'hub' ? n.imageUrl ?? null : null;
            const dim = dimmed(n.id, n.type);
            const selected = overlay && overlay.kind !== 'atom' && overlay.id === n.id;
            const name = names.get(n.id) ?? n.id;
            // A node is named once the zoom makes it big enough to read, hubs and the synopsis well before the rest
            // (projectGraph.css); the hovered node and whatever is lit or isolated are always named.
            const named = hover === n.id || (!!active && !dim) || (isolatedFew && !dim);
            const reads = p.size * (p.role === 'center' ? 2.4 : p.role === 'hub' ? 1.6 : 1);
            return (
              <Fragment key={n.id}>
                <button
                  type="button"
                  data-node={n.id}
                  data-x={Math.round(p.x)}
                  data-y={Math.round(p.y)}
                  data-testid="graph-node"
                  className={`pg-node is-${p.role}${img ? ' has-img' : ''}${dim ? ' is-dim' : ''}${selected ? ' is-selected' : ''}${fresh.has(n.id) ? ' is-fresh' : ''}${moment ? ` is-${states.get(n.id)}` : ''}`}
                  style={{ transform: nodeTransform(p), width: p.size, height: p.size, '--c': cat.color } as CSSProperties}
                  aria-label={`${GRAPH_TYPE_LABEL[n.type] ?? n.type}: ${name}`}
                  onClick={() => open(n.id)}
                  onMouseEnter={() => setHover(n.id)}
                  onMouseLeave={() => setHover((h) => (h === n.id ? null : h))}
                >
                  {img ? <img src={img} alt="" draggable={false} /> : moment ? <span>{pad2(moment.seq)}</span> : p.role === 'line' ? <span aria-hidden="true">”</span> : null}
                </button>
                <span data-label={n.id} className={`pg-label is-${p.role}${named ? ' is-named' : ''}${dim ? ' is-dim' : ''}`} aria-hidden="true"
                  style={{ transform: labelTransform(p, besideRole(p)), '--s': reads } as CSSProperties}>
                  {truncate(name, p.role === 'moment' || p.role === 'line' ? 30 : 36)}
                </span>
              </Fragment>
            );
          })}
        </div>

        {!nodes.length ? (
          <p className="pg-empty">The graph grows here as Story Atom writes the world, the people, the places and the story.</p>
        ) : null}

        {categories.length > 1 ? (
          <div className="pg-filters" role="group" aria-label="Show on the graph" data-ui>
            {[{ id: 'all' as const, label: 'Everything', color: '#a4b5c8' }, ...categories].map((c) => {
              const off = c.id === 'all' ? categories.every((x) => hidden.has(x.id)) : hidden.has(c.id);
              return (
                <span key={c.id} className={`pg-pill${filter === c.id ? ' is-on' : ''}${off ? ' is-hidden' : ''}`}
                  style={{ '--c': c.color } as CSSProperties} data-testid="graph-filter">
                  <button type="button" className="pg-pick" aria-pressed={filter === c.id} disabled={off}
                    onClick={() => { setFilter(c.id); setOverlay(null); fitCategory(c.id); }}>
                    <i aria-hidden="true" />{c.label}
                  </button>
                  <button type="button" className="pg-eye" aria-pressed={!off} title={off ? `Show ${c.label.toLowerCase()}` : `Hide ${c.label.toLowerCase()}`}
                    aria-label={`${off ? 'Show' : 'Hide'} ${c.id === 'all' ? 'everything' : c.label.toLowerCase()} on the graph`}
                    onClick={() => toggleHidden(c.id)}>
                    {off ? <EyeOff size={14} aria-hidden="true" /> : <Eye size={14} aria-hidden="true" />}
                  </button>
                </span>
              );
            })}
          </div>
        ) : null}

        {progress ? <StoryAtomRing progress={progress} onOpen={() => setOverlay({ kind: 'atom' })} /> : null}

        <div className="pg-hud" role="group" aria-label="Graph navigation" data-ui>
          <div className="pg-pad">
            <span />
            <button type="button" aria-label="Pan up" onClick={() => panBy(0, 140)}><ChevronUp size={18} /></button>
            <span />
            <button type="button" aria-label="Pan left" onClick={() => panBy(140, 0)}><ChevronLeft size={18} /></button>
            <button type="button" className="is-fit" aria-label="Fit the whole graph" onClick={() => { touched.current = false; fit(true); }}><LocateFixed size={18} /></button>
            <button type="button" aria-label="Pan right" onClick={() => panBy(-140, 0)}><ChevronRight size={18} /></button>
            <span />
            <button type="button" aria-label="Pan down" onClick={() => panBy(0, -140)}><ChevronDown size={18} /></button>
            <span />
          </div>
          <div className="pg-zoom">
            <button type="button" aria-label="Zoom out" onClick={() => zoomBy(0.8)}><Minus size={18} /></button>
            <span ref={zoomRef} aria-live="polite" data-testid="graph-zoom">90%</span>
            <button type="button" aria-label="Zoom in" onClick={() => zoomBy(1.25)}><Plus size={18} /></button>
          </div>
          <p>Wheel to zoom. Drag or middle-click to move.</p>
        </div>

        {overlay ? (
          <GraphOverlay
            overlay={overlay}
            studio={studio}
            nodes={nodes}
            byId={byId}
            names={names}
            adjacency={adjacency}
            entityById={entityById}
            momentById={momentById}
            states={states}
            order={order}
            progress={studio.storyProgress ?? null}
            below={!!progress}
            onOpen={open}
            onClose={() => setOverlay(null)}
          />
        ) : null}
      </section>

      <MomentStrip studio={studio} states={states} selectedId={overlay?.kind === 'moment' ? overlay.id : null} onOpen={open}
        nav={windowed ? { order, start: win.start, shown: timelineShown, onScroll: scrollWindow, onShow: showTimeline } : null} />
    </div>
  );
}

function TimelineAxis({ layout, order, studio, momentById, states, dim }: {
  layout: GraphLayout; order: string[]; studio: StudioView; momentById: Map<string, StudioMoment>; states: Map<string, MomentState>; dim: boolean;
}) {
  const t = layout.timeline!;
  // A window of the timeline keeps the times the whole film gives its moments.
  const all = order.length ? order : t.ids;
  const fallback = studio.brief.durationSec && all.length ? studio.brief.durationSec / all.length : 5;
  const secondsOf = (id: string) => momentById.get(id)?.clipSec ?? fallback;
  const first = Math.max(0, all.indexOf(t.ids[0]));
  const before = all.slice(0, first).reduce((a, id) => a + secondsOf(id), 0);
  const starts = t.ids.map(secondsOf).reduce<number[]>((acc, s, i) => [...acc, (acc[i] ?? 0) + s], [before]);
  return (
    <div className={`pg-axis${dim ? ' is-dim' : ''}`} aria-hidden="true" data-testid="graph-timeline">
      <span className="pg-axis-title" style={{ left: t.x0, top: t.axisY }}>Timeline</span>
      {t.ids.map((id, i) => (
        <span key={id} className={`pg-axis-seg is-${states.get(id) ?? 'written'}`} style={{ left: t.x0 + i * t.slot, top: t.axisY, width: t.slot }} />
      ))}
      {starts.map((s, i) => (
        <Fragment key={i}>
          <span className="pg-axis-tick" style={{ left: t.x0 + i * t.slot, top: t.axisY }} />
          <span className="pg-axis-time" style={{ left: t.x0 + i * t.slot, top: t.axisY }}>{clock(s)}</span>
        </Fragment>
      ))}
    </div>
  );
}

function StoryAtomRing({ progress, onOpen }: { progress: StoryProgress; onOpen: () => void }) {
  const p = progressOf(progress);
  const note = p.active ? `Wave ${p.active.wave} · ${p.writing[0] ?? ''}${p.writing.length > 1 ? ` +${p.writing.length - 1}` : ''}` : 'Finishing';
  return (
    <div className="pg-atom" data-ui data-testid="story-progress">
      <div className="pg-atom-note">
        <b><i aria-hidden="true" />Story Atom</b>
        <span>{note}</span>
      </div>
      <button type="button" className="pg-ring" onClick={onOpen} aria-label={`Story Atom is ${p.pct}% through. Open its progress.`}
        style={{ '--ring': ringGradient(progress) } as CSSProperties}>
        <span className="pg-ring-track" aria-hidden="true" />
        <span className="pg-ring-pct">{p.pct}%</span>
      </button>
    </div>
  );
}

function GraphOverlay(props: {
  overlay: Overlay; studio: StudioView; nodes: StudioGraphNode[]; byId: Map<string, StudioGraphNode>; names: Map<string, string>;
  adjacency: Map<string, Set<string>>; entityById: Map<string, StudioEntity>; momentById: Map<string, StudioMoment>;
  states: Map<string, MomentState>; order: string[]; progress: StoryProgress | null; below: boolean;
  onOpen: (id: string) => void; onClose: () => void;
}) {
  const { overlay, below, onClose } = props;
  let head: { color: string; kind: string; meta: string; title: string };
  let body: ReactNode;
  let foot: ReactNode = null;
  if (overlay.kind === 'atom') {
    const p = props.progress ? progressOf(props.progress) : null;
    head = { color: '#65d3ff', kind: 'Story Atom', meta: p ? `${p.done} of ${p.total} agents` : '',
      title: props.progress?.running && p?.active ? `Writing wave ${p.active.wave}` : 'The story is written' };
    body = props.progress ? <AtomBody progress={props.progress} /> : null;
  } else if (overlay.kind === 'moment') {
    const view = momentView(props, overlay.id);
    head = view.head; body = view.body; foot = view.foot;
  } else {
    const view = nodeView(props, overlay.id);
    head = view.head; body = view.body; foot = view.foot;
  }
  return (
    <aside className={`pg-overlay${below ? ' is-below' : ''}`} role="dialog" aria-label={head.title} data-ui data-testid="graph-overlay">
      <header className="pg-ov-head">
        <div>
          <p className="pg-ov-badges">
            <span className="pg-ov-kind" style={{ '--c': head.color } as CSSProperties}><i aria-hidden="true" />{head.kind}</span>
            {head.meta ? <span className="pg-ov-meta">{head.meta}</span> : null}
          </p>
          <h2>{head.title}</h2>
        </div>
        <button type="button" className="pg-icon" aria-label="Close" onClick={onClose}><X size={18} /></button>
      </header>
      <div className="pg-ov-body" data-scroll key={overlay.kind === 'atom' ? 'atom' : overlay.id}>{body}</div>
      {foot ? <footer className="pg-ov-foot">{foot}</footer> : null}
    </aside>
  );
}

type OverlayProps = Parameters<typeof GraphOverlay>[0];

function Chips({ ids, props, testId, limit = 12 }: { ids: string[]; props: OverlayProps; testId?: string; limit?: number }) {
  const [all, setAll] = useState(false);
  const shown = all ? ids : ids.slice(0, limit);
  return (
    <div className="pg-chips" data-testid={testId}>
      {shown.map((id) => {
        const n = props.byId.get(id);
        if (!n) return null;
        return (
          <button key={id} type="button" className="pg-chip" style={{ '--c': nodeCategory(n.type).color } as CSSProperties} onClick={() => props.onOpen(id)}>
            <i aria-hidden="true" />{truncate(props.names.get(id) ?? id, 48)}
          </button>
        );
      })}
      {ids.length > shown.length ? (
        <button type="button" className="pg-chip is-more" onClick={() => setAll(true)}>Show all {ids.length}</button>
      ) : null}
    </div>
  );
}

function PointButton({ item }: { item: SelectedItem }) {
  const toggle = useMorpheusStore((s) => s.toggleItemSelection);
  const selected = useMorpheusStore((s) => s.selectedItems);
  const on = (Array.isArray(selected) ? selected : []).some((i) => i.id === item.id);
  return (
    <button type="button" className={`pg-point${on ? ' is-on' : ''}`} aria-pressed={on} onClick={() => toggle(item, true)}>
      <Crosshair size={15} aria-hidden="true" />
      {on ? 'The director is looking at this' : 'Point the director at this'}
    </button>
  );
}

/** The lines said in a moment, in the order they are said. */
function momentLines(props: OverlayProps, chrId: string): StudioGraphNode[] {
  const chrs = props.nodes.filter((n) => n.type === 'chr');
  return props.nodes.filter((n) => DIALOGUE_TYPES.includes(n.type) && dialogueMoment(n, chrs) === chrId)
    .sort((a, b) => Number(a.fields?.seq ?? 0) - Number(b.fields?.seq ?? 0) || a.id.localeCompare(b.id));
}

function speakerName(props: OverlayProps, line: StudioGraphNode): string {
  const sp = dialogueSpeaker(line);
  return (sp.id && props.names.get(sp.id)) || sp.name || 'Unattributed';
}

/** A line of dialogue: the words, who says them, to whom, and when. */
function lineView(props: OverlayProps, id: string) {
  const n = props.byId.get(id)!;
  const chrs = props.nodes.filter((x) => x.type === 'chr');
  const when = dialogueMoment(n, chrs);
  const m = when ? props.momentById.get(when) : undefined;
  const sp = dialogueSpeaker(n);
  const to = (Array.isArray(n.fields?.addressee) ? (n.fields.addressee as unknown[]) : []).filter((x): x is string => typeof x === 'string' && props.byId.has(x));
  const { facets } = nodeUnderstanding(n, props.names, 5);
  const by = agentLabel(n.authoredBy);
  return {
    head: { color: nodeCategory(n.type).color, kind: GRAPH_TYPE_LABEL[n.type] ?? 'Dialogue',
      meta: [m ? `Moment ${pad2(m.seq)}` : '', `Wave ${n.wave}`, by].filter(Boolean).join(' · '), title: speakerName(props, n) },
    body: (
      <>
        <blockquote className="pg-quote" data-testid="graph-overlay-line">{dialogueText(n)}</blockquote>
        <section>
          <h3>Who says it</h3>
          {sp.id && props.byId.has(sp.id) ? <Chips ids={[sp.id]} props={props} /> : <p>{sp.name || 'The source does not say.'}</p>}
        </section>
        {to.length ? <section><h3>To</h3><Chips ids={to} props={props} /></section> : null}
        {when ? (
          <section>
            <h3>When</h3>
            <button type="button" className="pg-when" onClick={() => props.onOpen(when)}>
              <span className="pg-tile">{m?.frameUrl ? <img src={m.frameUrl} alt="" /> : null}<span>{pad2(m?.seq ?? 0)}</span></span>
              <span>{props.names.get(when)}</span>
            </button>
          </section>
        ) : null}
        {facets.map((f) => <section key={f.key}><h3>{f.label}</h3><p>{f.text}</p></section>)}
      </>
    ),
    foot: null,
  };
}

function nodeView(props: OverlayProps, id: string) {
  const n = props.byId.get(id)!;
  if (DIALOGUE_TYPES.includes(n.type)) return lineView(props, id);
  const cat = nodeCategory(n.type);
  const name = props.names.get(id) ?? id;
  const entity = props.entityById.get(id);
  const { summary, facets } = nodeUnderstanding(n, props.names);
  const near = Array.from(props.adjacency.get(id) ?? []).map((x) => props.byId.get(x)).filter((x): x is StudioGraphNode => !!x);
  const seq = (x: StudioGraphNode) => props.momentById.get(x.id)?.seq ?? 1e6;
  const moments = near.filter((x) => x.type === 'chr').sort((a, b) => seq(a) - seq(b));
  const catOrder = GRAPH_CATEGORIES.map((c) => c.id);
  const links = near.filter((x) => x.type !== 'chr')
    .sort((a, b) => catOrder.indexOf(nodeCategory(a.type).id) - catOrder.indexOf(nodeCategory(b.type).id)
      || (props.names.get(a.id) ?? '').localeCompare(props.names.get(b.id) ?? ''));
  const gallery = [n.imageUrl ?? entity?.imageUrl, ...(entity?.variants ?? []).map((v) => v.imageUrl)]
    .filter((u, i, all): u is string => !!u && all.indexOf(u) === i);
  const point = pointableNode(n, name);
  const by = agentLabel(n.authoredBy);
  return {
    head: { color: cat.color, kind: GRAPH_TYPE_LABEL[n.type] ?? n.type, meta: [`Wave ${n.wave}`, by].filter(Boolean).join(' · '), title: name },
    body: (
      <>
        {gallery.length ? (
          <div className="pg-gallery">
            <img src={gallery[0]} alt={name} />
            {gallery.length > 1 ? <div>{gallery.slice(1, 7).map((u) => <img key={u} src={u} alt="" />)}</div> : null}
          </div>
        ) : null}
        <section>
          <h3>What Story Atom understands</h3>
          <p className="pg-lead" data-testid="graph-overlay-summary">{summary || 'Story Atom has named this but not described it yet.'}</p>
        </section>
        {facets.map((f) => (
          <section key={f.key}>
            <h3>{f.label}</h3>
            <p>{f.text}</p>
          </section>
        ))}
        {moments.length ? (
          <section>
            <h3>In these moments</h3>
            <div className="pg-tiles">
              {moments.map((x) => {
                const m = props.momentById.get(x.id);
                return (
                  <button key={x.id} type="button" className="pg-tile" aria-label={`Open moment ${m?.seq ?? ''}: ${props.names.get(x.id) ?? ''}`} onClick={() => props.onOpen(x.id)}>
                    {m?.frameUrl ? <img src={m.frameUrl} alt="" /> : null}
                    <span>{pad2(m?.seq ?? 0)}</span>
                  </button>
                );
              })}
            </div>
          </section>
        ) : null}
        {links.length ? (
          <section>
            <h3>Explore from here</h3>
            <Chips ids={links.map((x) => x.id)} props={props} testId="graph-overlay-links" />
          </section>
        ) : null}
      </>
    ),
    foot: point ? <PointButton item={point} /> : null,
  };
}

function momentView(props: OverlayProps, id: string) {
  const m = props.momentById.get(id);
  const n = props.byId.get(id)!;
  const state = props.states.get(id) ?? 'written';
  const order = props.order.length ? props.order : props.studio.moments.map((x) => x.id);
  const i = order.indexOf(id);
  const seconds = momentSeconds(props.studio, props.studio.moments);
  const at = props.studio.moments.findIndex((x) => x.id === id);
  const start = seconds.slice(0, Math.max(0, at)).reduce((a, b) => a + b, 0);
  const story = momentStory(id, props.nodes, props.names);
  const who = Array.from(new Set([...(m?.castIds ?? []), ...(m?.locationIds ?? []),
    ...Array.from(props.adjacency.get(id) ?? []).filter((x) => ['cast', 'loc', 'subloc', 'prop', 'mode', 'xtr', 'crd'].includes(props.byId.get(x)?.type ?? ''))]))
    .filter((x) => props.byId.has(x));
  const seq = m?.seq ?? i + 1;
  const point = m ? pointableMoment(m) : null;
  const lines = momentLines(props, id);
  return {
    head: { color: nodeCategory('chr').color, kind: `Moment ${pad2(seq)}`,
      meta: `${clock(start)}–${clock(start + (seconds[at] ?? 0))} · ${STATE_LABEL[state]}`, title: props.names.get(id) ?? n.title },
    body: (
      <>
        <div className={`pg-media is-${state}`}>
          {m?.clipUrl ? <video src={m.clipUrl} poster={m.frameUrl ?? undefined} controls preload="metadata" />
            : m?.frameUrl ? <img src={m.frameUrl} alt={`Frame for moment ${seq}`} />
            : state === 'rendering' ? <span>Rendering the clip</span>
            : <span className="is-empty">No frame yet. These words stand in for the moment until its frame, then its clip, lands.</span>}
        </div>
        {point ? <PointButton item={point} /> : null}
        {story.why ? <section><h3>Why it is here</h3><p>{story.why}</p></section> : null}
        {story.feel ? <section><h3>What the audience feels</h3><p>{story.feel}</p></section> : null}
        {story.motion ? <section><h3>How it moves</h3><p>{story.motion}</p></section> : null}
        {lines.length ? (
          <section data-testid="graph-overlay-dialogue">
            <h3>Dialogue</h3>
            {lines.map((l) => (
              <button key={l.id} type="button" className="pg-line" onClick={() => props.onOpen(l.id)}>
                <b>{speakerName(props, l)}</b><span>{dialogueText(l)}</span>
              </button>
            ))}
          </section>
        ) : null}
        {who.length ? <section><h3>Who and where</h3><Chips ids={who} props={props} /></section> : null}
      </>
    ),
    foot: (
      <div className="pg-steps">
        <button type="button" disabled={i <= 0} onClick={() => props.onOpen(order[i - 1])}><ChevronLeft size={16} aria-hidden="true" />Previous moment</button>
        <button type="button" disabled={i < 0 || i >= order.length - 1} onClick={() => props.onOpen(order[i + 1])}>Next moment<ChevronRight size={16} aria-hidden="true" /></button>
      </div>
    ),
  };
}

function AtomBody({ progress }: { progress: StoryProgress }) {
  const p = progressOf(progress);
  return (
    <>
      <div className="pg-atom-big">
        <span className="pg-ring is-big" style={{ '--ring': ringGradient(progress) } as CSSProperties}>
          <span className="pg-ring-track" aria-hidden="true" />
          <span className="pg-ring-pct">{p.pct}%</span>
        </span>
        <p>Each agent adds its part of the story to the graph the moment it finishes. New nodes pulse when they arrive.</p>
      </div>
      {progress.error ? <p className="pg-error">{progress.error}</p> : null}
      <ol className="pg-waves">
        {progress.waves.map((w) => {
          const done = w.agents.every((a) => a.done);
          const writing = !done && w === p.active;
          return (
            <li key={w.wave} className={done ? 'is-done' : writing ? 'is-writing' : 'is-waiting'}>
              <span className="pg-wave-name"><i aria-hidden="true" />Wave {w.wave}</span>
              <span className="pg-agents">
                {w.agents.map((a) => <span key={a.id} className={a.done ? 'is-done' : writing ? 'is-writing' : ''}>{a.label}</span>)}
              </span>
            </li>
          );
        })}
      </ol>
    </>
  );
}

interface TimelineNavProps { order: string[]; start: number; shown: boolean; onScroll: (start: number) => void; onShow: (on: boolean) => void }
/** How far apart the moments sit on the navigation bar. */
const NAV_POINT = 26;

/**
 * Every moment as a point on one bar, with the window the graph keeps to laid over it. The arrows page it, the wheel scrolls it a
 * moment at a time, a drag slides it, a click brings it to a moment, and the keys step it when the bar has focus.
 */
function TimelineNav({ order, start, states, momentById, onScroll }: TimelineNavProps & {
  states: Map<string, MomentState>; momentById: Map<string, StudioMoment>;
}) {
  const size = Math.min(TIMELINE_WINDOW, order.length);
  const last = Math.max(0, order.length - size);
  const trackRef = useRef<HTMLDivElement>(null);
  const railRef = useRef<HTMLDivElement>(null);
  const grab = useRef<{ id: number; at: number } | null>(null);
  const spun = useRef(0);
  const seq = (i: number) => momentById.get(order[i])?.seq ?? i + 1;

  // The wheel scrolls the window, never the page: one moment per notch, and a trackpad's small steps add up to one.
  useEffect(() => {
    const track = trackRef.current;
    if (!track) return;
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      const d = Math.abs(e.deltaX) > Math.abs(e.deltaY) ? e.deltaX : e.deltaY;
      // Turning the other way starts afresh.
      if (Math.sign(d) !== Math.sign(spun.current)) spun.current = 0;
      spun.current += e.deltaMode === 0 ? d : d * 40;
      const steps = Math.trunc(spun.current / 40);
      if (!steps) return;
      spun.current -= steps * 40;
      onScroll(start + steps);
    };
    track.addEventListener('wheel', onWheel, { passive: false });
    return () => track.removeEventListener('wheel', onWheel);
  }, [start, onScroll]);

  // The window stays in view on a bar too long for its space.
  useEffect(() => {
    const track = trackRef.current;
    if (!track || !track.clientWidth) return;
    const a = start * NAV_POINT, b = (start + size) * NAV_POINT;
    if (a < track.scrollLeft) track.scrollLeft = a;
    else if (b > track.scrollLeft + track.clientWidth) track.scrollLeft = b - track.clientWidth;
  }, [start, size]);

  const indexAt = (clientX: number) => {
    const rail = railRef.current!.getBoundingClientRect();
    return clamp(Math.floor((clientX - rail.left) / NAV_POINT), 0, order.length - 1);
  };
  const onPointerDown = (e: ReactPointerEvent<HTMLDivElement>) => {
    if (e.button !== 0) return;
    const i = indexAt(e.clientX);
    // A press on the window slides it from where it was caught; anywhere else brings the window there, the moment in its middle.
    const inside = i >= start && i < start + size;
    const at = inside ? i - start : Math.floor(size / 2);
    grab.current = { id: e.pointerId, at };
    try { e.currentTarget.setPointerCapture?.(e.pointerId); } catch { /* the press still moves the window */ }
    if (!inside) onScroll(i - at);
  };
  const onPointerMove = (e: ReactPointerEvent<HTMLDivElement>) => {
    const g = grab.current;
    if (!g || g.id !== e.pointerId) return;
    const next = clampWindowStart(order.length, indexAt(e.clientX) - g.at, size);
    if (next !== start) onScroll(next);
  };
  const onPointerUp = (e: ReactPointerEvent<HTMLDivElement>) => { if (grab.current?.id === e.pointerId) grab.current = null; };
  const onKeyDown = (e: ReactKeyboardEvent<HTMLDivElement>) => {
    const keys: Record<string, number> = {
      ArrowLeft: start - 1, ArrowDown: start - 1, ArrowRight: start + 1, ArrowUp: start + 1,
      PageUp: start - size, PageDown: start + size, Home: 0, End: last,
    };
    if (!(e.key in keys)) return;
    e.preventDefault();
    onScroll(keys[e.key]);
  };
  const range = `Moments ${seq(start)}–${seq(start + size - 1)} of ${order.length}`;

  return (
    <div className="pg-nav" data-testid="timeline-nav">
      <button type="button" className="pg-icon" aria-label="Earlier moments" disabled={start <= 0} onClick={() => onScroll(start - size)}><ChevronLeft size={18} /></button>
      <div ref={trackRef} className="pg-nav-track">
        <div
          ref={railRef}
          className="pg-nav-rail"
          role="slider"
          tabIndex={0}
          aria-label="Moments the graph shows"
          aria-valuemin={1}
          aria-valuemax={last + 1}
          aria-valuenow={start + 1}
          aria-valuetext={range}
          data-testid="timeline-nav-rail"
          style={{ width: order.length * NAV_POINT }}
          onPointerDown={onPointerDown}
          onPointerMove={onPointerMove}
          onPointerUp={onPointerUp}
          onPointerCancel={onPointerUp}
          onKeyDown={onKeyDown}
        >
          <span className="pg-nav-window" aria-hidden="true" style={{ left: start * NAV_POINT, width: size * NAV_POINT }} />
          {order.map((id, i) => {
            const inside = i >= start && i < start + size;
            return (
              <span key={id} className={`pg-nav-pt is-${states.get(id) ?? 'written'}${inside ? ' is-in' : ''}`} aria-hidden="true"
                data-testid="timeline-nav-point" data-moment={id} style={{ left: i * NAV_POINT, width: NAV_POINT }} title={`Moment ${seq(i)}`}>
                <i />{inside && (i === start || i === start + size - 1 || seq(i) % 5 === 0) ? <b>{pad2(seq(i))}</b> : null}
              </span>
            );
          })}
        </div>
      </div>
      <button type="button" className="pg-icon" aria-label="Later moments" disabled={start >= last} onClick={() => onScroll(start + size)}><ChevronRight size={18} /></button>
      <span className="pg-nav-range" aria-live="polite" data-testid="timeline-nav-range">{range}</span>
    </div>
  );
}

/** The film's moments as cards, a page at a time: words first, then the frame, then the clip. */
function MomentStrip({ studio, states, selectedId, onOpen, nav }: {
  studio: StudioView; states: Map<string, MomentState>; selectedId: string | null; onOpen: (id: string) => void;
  /** With more moments than one window holds: the bar that steps the graph through them, and the switch that hides it. */
  nav: TimelineNavProps | null;
}) {
  const toggle = useMorpheusStore((s) => s.toggleItemSelection);
  const pointed = useMorpheusStore((s) => s.selectedItems);
  const moments = useMemo(() => timelineMoments(studio), [studio]);
  const seconds = useMemo(() => momentSeconds(studio, moments), [studio, moments]);
  const total = seconds.reduce((a, b) => a + b, 0);
  const cardsRef = useRef<HTMLOListElement>(null);
  const [perPage, setPerPage] = useState(8);
  const [page, setPage] = useState(0);

  useLayoutEffect(() => {
    const el = cardsRef.current;
    if (!el) return;
    const measure = () => { if (el.clientWidth) setPerPage(Math.max(1, Math.floor((el.clientWidth + CARD_GAP) / (CARD_MIN + CARD_GAP)))); };
    measure();
    if (typeof ResizeObserver === 'undefined') return;
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const pages = Math.max(1, Math.ceil(moments.length / perPage));
  const selectedAt = selectedId ? moments.findIndex((m) => m.id === selectedId) : -1;
  // Opening a moment from the graph turns the strip to its page; moving the window turns it to the window's first moment,
  // unless the page already shows one of the window's moments.
  const [followed, setFollowed] = useState<string | null>(null);
  const windowFirst = nav ? nav.order[nav.start] ?? null : null;
  const [followedWindow, setFollowedWindow] = useState<string | null>(windowFirst);
  let turnTo = page;
  if (selectedId !== followed) {
    setFollowed(selectedId);
    if (selectedAt >= 0) turnTo = Math.floor(selectedAt / perPage);
  }
  if (nav && windowFirst !== followedWindow) {
    setFollowedWindow(windowFirst);
    const inWindow = new Set(nav.order.slice(nav.start, nav.start + TIMELINE_WINDOW));
    const at = moments.findIndex((m) => m.id === windowFirst);
    if (at >= 0 && !moments.slice(turnTo * perPage, turnTo * perPage + perPage).some((m) => inWindow.has(m.id))) turnTo = Math.floor(at / perPage);
  }
  if (turnTo !== page) setPage(turnTo);
  const collapsed = !!nav && !nav.shown;
  const momentById = useMemo(() => new Map(moments.map((m) => [m.id, m])), [moments]);
  const current = Math.min(page, pages - 1);
  const shown = moments.slice(current * perPage, current * perPage + perPage);
  const startOf = (i: number) => seconds.slice(0, i).reduce((a, b) => a + b, 0);
  const isPointed = (id: string) => (Array.isArray(pointed) ? pointed : []).some((p) => p.id === id);

  return (
    <section className="pg-strip" aria-label="Timeline" data-testid="project-timeline">
      <header>
        <div className="pg-strip-title">
          <h2>Timeline</h2>
          <span>{moments.length ? `${moments.length} moments · ${clock(total)}` : 'Waiting for moments'}</span>
        </div>
        {nav ? (
          <button type="button" className={`pg-strip-eye${nav.shown ? ' is-on' : ''}`} aria-pressed={nav.shown} onClick={() => nav.onShow(!nav.shown)}
            title={nav.shown ? 'Hide the timeline and show the whole graph' : 'Show the timeline and keep the graph to its moments'}>
            {nav.shown ? <Eye size={14} aria-hidden="true" /> : <EyeOff size={14} aria-hidden="true" />}{nav.shown ? 'Hide timeline' : 'Show timeline'}
          </button>
        ) : null}
        {collapsed ? <span className="pg-strip-note">Showing the whole graph</span> : null}
        <div className="pg-legend" aria-hidden="true" hidden={collapsed}>
          <span className="is-written">Written</span><span className="is-frame">Frame</span>
          <span className="is-rendering">Rendering</span><span className="is-clip">Clip</span>
        </div>
        {pages > 1 && !collapsed ? (
          <div className="pg-pager">
            <button type="button" className="pg-icon" aria-label="Previous moments" disabled={current === 0} onClick={() => setPage(current - 1)}><ChevronLeft size={18} /></button>
            <span data-testid="timeline-page">{current + 1} / {pages}</span>
            <button type="button" className="pg-icon" aria-label="Next moments" disabled={current >= pages - 1} onClick={() => setPage(current + 1)}><ChevronRight size={18} /></button>
          </div>
        ) : null}
      </header>
      {nav && !collapsed ? <TimelineNav {...nav} states={states} momentById={momentById} /> : null}
      <ol ref={cardsRef} className="pg-cards" hidden={collapsed} style={{ gridTemplateColumns: `repeat(${perPage}, minmax(0, 1fr))` }}>
        {shown.map((m) => {
          const at = moments.indexOf(m);
          const state = states.get(m.id) ?? 'written';
          const item = pointableMoment(m);
          const media = state === 'frame' || state === 'clip';
          return (
            <li key={m.id}>
              <button
                type="button"
                data-testid="moment-card"
                className={`pg-card is-${state}${selectedId === m.id ? ' is-selected' : ''}${item && isPointed(item.id) ? ' is-pointed' : ''}`}
                aria-label={`Moment ${m.seq}, ${STATE_LABEL[state]}: ${m.line}`}
                title={item ? 'Shift-click to point the director at it' : undefined}
                onClick={(e) => {
                  if (e.shiftKey && item) { e.preventDefault(); toggle(item, true); return; }
                  onOpen(m.id);
                }}
              >
                {media && m.frameUrl ? <img src={m.frameUrl} alt="" /> : null}
                <span className="pg-card-top">
                  <span className="pg-card-seq">{pad2(m.seq)} · {clock(startOf(at))}</span>
                  <span className="pg-card-state">{state === 'clip' ? <Play size={10} aria-hidden="true" /> : null}{STATE_LABEL[state]}</span>
                </span>
                {media && m.frameUrl ? <span className="pg-card-cap">{m.line}</span> : <span className="pg-card-text">{m.line}</span>}
              </button>
            </li>
          );
        })}
      </ol>
      {!moments.length ? <p className="pg-strip-empty">Moments land here as Story Atom writes the chronology. Each starts as words; its frame, then its clip, replace them as media is made.</p> : null}
    </section>
  );
}
