import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { useMorpheusStore } from '../../store';
import type { StudioGraphEdge, StudioGraphNode, StudioMoment, StudioView } from '../../types';
import { Showcase } from './Showcase';
import {
  NODE_SIZE, TIMELINE_WINDOW, buildVaultGraph, clampWindowStart, degreeSize, layoutStoryGraph, momentScope, nodeCategory, nodeNames, nodeUnderstanding,
  timelineWindow, windowStartFor, type GraphLayout,
} from './storyGraph';

const moment = (n: number, extra: Partial<StudioMoment> = {}): StudioMoment => ({
  id: `chr_${String(n).padStart(4, '0')}`, seq: n, line: `The Keeper does thing ${n}`, inCut: false, locationIds: ['loc_rocks'], castIds: ['cast_keeper'],
  frameUrl: null, clipUrl: null, clipSec: null, dialogue: [], ...extra,
});
// jsdom has no PointerEvent; a mouse event with a pointer id stands in for it.
if (typeof window.PointerEvent === 'undefined') {
  class FakePointerEvent extends MouseEvent {
    pointerId: number;
    constructor(type: string, init: PointerEventInit = {}) { super(type, init); this.pointerId = init.pointerId ?? 0; }
  }
  vi.stubGlobal('PointerEvent', FakePointerEvent);
}
/** A press and release on the timeline bar's point `i` (jsdom puts the bar at x = 0; points sit 26px apart). */
let pointer = 100;
const openPoint = (i: number) => {
  const rail = screen.getByTestId('timeline-nav-rail');
  const id = pointer++;
  fireEvent.pointerDown(rail, { button: 0, pointerId: id, clientX: i * 26 + 5 });
  fireEvent.pointerUp(rail, { pointerId: id, clientX: i * 26 + 5 });
};
const node = (id: string, type: string, fields: Record<string, unknown>, wave = '2', title = ''): StudioGraphNode => ({
  id, wave, type, title: title || id, authoredBy: `${type}_agent`, scope: 'trailer', fields, body: '',
});

const studio: StudioView = {
  brief: { name: 'Lighthouse Bottle', scope: 'trailer', style: 'live_clear', aspect: '16:9', premise: 'A keeper finds a bottle.', synopsis: '', logline: '', look: '', durationSec: 8, coverUrl: null },
  cast: [{ id: 'cast_keeper', name: 'The Old Keeper', description: 'Stooped and patient.', imageUrl: '/api/projects/p/file/cast/keeper.png', source: null, moments: [1, 2] }],
  locations: [{ id: 'loc_rocks', name: 'the black rocks', description: 'Wet basalt.', imageUrl: null, source: null, moments: [1, 2], tourUrl: null }],
  props: [{ id: 'prop_bottle', name: 'the glowing bottle', description: 'Sea-green glass.', imageUrl: null, source: null, moments: [2] }],
  moments: [
    moment(1, { frameUrl: '/api/projects/p/file/frames/f1.png', clipUrl: '/api/projects/p/file/clips/c1.mp4', clipSec: 1,
      dialogue: [{ speaker: 'The Old Keeper', text: 'Who left you here?' }] }),
    moment(2, { frameUrl: '/api/projects/p/file/frames/f2.png' }),
    moment(3),
  ],
  authoredGraph: [
    node('syn_main', 'syn', { premise: 'An old keeper finds a glowing bottle in the surf and lets himself wonder.' }, '1', 'Synopsis'),
    node('cast_keeper', 'cast', { disposition: 'Patient, austere and observant.', contradiction: 'Hardened by isolation, yet open to wonder.' }, '2', 'Character'),
    node('age_keeper_elder', 'age', { band: 'elder', build: 'Broad-shouldered with a forward stoop and heavy hands.' }),
    node('thm_wonder', 'thm', { name: 'wonder pierces solitude', statement: 'A life of routine cannot keep cast_keeper from wonder.' }, '2.7'),
    node('rel_0001', 'rel', { from: 'cast_keeper', to: 'loc_rocks', type: 'residence', statement: 'The keeper lives above the rocks.' }, '3'),
    node('chr_0002', 'chr', { line: 'surf reveals prop_bottle', grain_check: 'The hook: the tide gives up something warm.' }, '3'),
    node('vw_0002', 'vw', { chr_id: 'chr_0002', tension: 'Will the sea take it back before anyone sees?' }, '3.5'),
    node('chr_0003', 'chr', { line: 'cast_keeper turns away', extent: ['r0016', 'r0018'] }, '3'),
    node('dlgx_chr_0002_0001', 'dlgx', { chr_id: 'chr_0002', seq: 1, speaker: 'cast_keeper', addressee: [], text: 'Not tonight, sea.',
      delivery: 'Low and dry, almost to himself, eyes on the water.' }, '3.2'),
    node('dlg_0001', 'dlg', { speaker_gap: { expression: 'The narrator' }, line: 'Some lights are meant to be kept.', extent: [17, 17], mode: 'narration' }, '2.5'),
  ],
  storyProgress: { running: true, status: 'running', error: '', waves: [
    { wave: '1', agents: [{ id: 'synopsis_agent', label: 'Synopsis', done: true }] },
    { wave: '3.5', agents: [{ id: 'viewer_agent', label: 'Viewer', done: true }, { id: 'movement_action_agent', label: 'Movement', done: false }] },
  ] },
  audio: [], finalCut: null, activity: [], references: [], comicPages: [],
};

describe('story graph layout', () => {
  const { nodes, edges, entityById } = buildVaultGraph(studio);
  const layout = layoutStoryGraph(nodes, edges, studio.moments);

  it('lays every moment out on one straight timeline, evenly spaced, in story order, under the rest of the graph', () => {
    const t = layout.timeline!;
    expect(t.ids).toEqual(['chr_0001', 'chr_0002', 'chr_0003']);
    const placed = t.ids.map((id) => layout.placed.get(id)!);
    expect(new Set(placed.map((p) => p.y)).size).toBe(1);
    expect(placed[1].x - placed[0].x).toBeCloseTo(placed[2].x - placed[1].x);
    const others = Array.from(layout.placed.values()).filter((p) => p.role !== 'moment' && p.role !== 'stack');
    expect(Math.max(...others.map((p) => p.y))).toBeLessThan(placed[0].y);
  });

  it('keeps what belongs to a moment over it and what belongs to a character beside them', () => {
    expect(layout.placed.get('vw_0002')!.x).toBe(layout.placed.get('chr_0002')!.x);
    const keeper = layout.placed.get('cast_keeper')!, elder = layout.placed.get('age_keeper_elder')!;
    expect(Math.hypot(elder.x - keeper.x, elder.y - keeper.y)).toBeLessThan(160);
    expect(layout.placed.get('syn_main')).toMatchObject({ x: 0, y: 0, role: 'center' });
  });

  it('names nodes the way the creator knows them and explains them in sentences', () => {
    const names = nodeNames(studio, nodes, entityById);
    expect(names.get('cast_keeper')).toBe('The Old Keeper');
    expect(names.get('chr_0002')).toBe('The Keeper does thing 2');
    expect(names.get('rel_0001')).toBe('The Old Keeper and the black rocks · residence');
    expect(names.get('age_keeper_elder')).toBe('The Old Keeper, elder');
    const thm = nodeUnderstanding(nodes.find((n) => n.id === 'thm_wonder')!, names);
    expect(thm.summary).toBe('A life of routine cannot keep the Old Keeper from wonder.');
    const cast = nodeUnderstanding(nodes.find((n) => n.id === 'cast_keeper')!, names);
    expect(cast.summary).toBe('Patient, austere and observant.');
    expect(cast.facets.map((f) => f.label)).toEqual(['Contradiction']);
  });
});

describe('the graph as a map', () => {
  // Three characters, each with nine things only they link to, tied to the synopsis and to each other.
  const nodes: StudioGraphNode[] = [node('syn_main', 'syn', {}, '1')];
  const edges: StudioGraphEdge[] = [];
  const hubs = ['cast_ada', 'cast_bo', 'cast_cy'];
  for (const c of hubs) {
    nodes.push(node(c, 'cast', {}));
    edges.push({ source: 'syn_main', target: c, type: 'anchors' });
    for (let i = 0; i < 9; i++) {
      nodes.push(node(`ke_${c.slice(5)}_${i}`, 'ke', {}, '3'));
      edges.push({ source: c, target: `ke_${c.slice(5)}_${i}`, type: 'related_to' });
    }
  }
  edges.push({ source: 'cast_ada', target: 'cast_bo', type: 'related_to' }, { source: 'cast_bo', target: 'cast_cy', type: 'related_to' });
  const layout = layoutStoryGraph(nodes, edges, []);
  const at = (id: string) => layout.placed.get(id)!;
  const dist = (a: { x: number; y: number }, b: { x: number; y: number }) => Math.hypot(a.x - b.x, a.y - b.y);
  const positions = (l: GraphLayout) => Array.from(l.placed.values()).map((p) => `${p.id}@${p.x},${p.y},${p.size}`).sort();

  it('sizes a node by how many links it has, growing with the square root, between a floor and a ceiling', () => {
    expect(degreeSize(0)).toBe(NODE_SIZE.min);
    expect(degreeSize(100000)).toBe(NODE_SIZE.max);
    for (let d = 1; d < 120; d++) expect(degreeSize(d)).toBeGreaterThanOrEqual(degreeSize(d - 1));
    expect(degreeSize(16) - degreeSize(4)).toBe(degreeSize(64) - degreeSize(16) - 12);
    expect(at('cast_bo')).toMatchObject({ degree: 12, size: degreeSize(12), role: 'hub' });
    expect(at('ke_bo_0')).toMatchObject({ degree: 1, size: degreeSize(1), role: 'satellite' });
    expect(at('cast_bo').size).toBeGreaterThan(at('cast_ada').size);
  });

  it('settles the same graph to the same picture, whatever order it arrives in, without chance', () => {
    const random = vi.spyOn(Math, 'random');
    const again = layoutStoryGraph(nodes, edges, []);
    const shuffled = layoutStoryGraph([...nodes].reverse(), [...edges].reverse(), []);
    expect(random).not.toHaveBeenCalled();
    random.mockRestore();
    expect(positions(again)).toEqual(positions(layout));
    expect(positions(shuffled)).toEqual(positions(layout));
  });

  it('pulls the most linked nodes in together and lets the least linked reach out round their own hub', () => {
    const leaves = nodes.filter((n) => n.type === 'ke').map((n) => at(n.id));
    const mean = (xs: number[]) => xs.reduce((a, b) => a + b, 0) / xs.length;
    const origin = { x: 0, y: 0 };
    expect(mean(hubs.map((h) => dist(at(h), origin)))).toBeLessThan(mean(leaves.map((p) => dist(p, origin))));
    // Characters of about the same weight each head their own cluster, even though they are linked.
    for (const h of hubs) expect(at(h)).toMatchObject({ cluster: h, parent: null });
    for (const leaf of leaves) expect(leaf).toMatchObject({ cluster: `cast_${leaf.id.split('_')[1]}`, parent: `cast_${leaf.id.split('_')[1]}` });
    // Each character's own things gather round it, nearer to it than to any other character.
    for (const h of hubs) {
      const mine = leaves.filter((p) => p.cluster === h);
      const middle = { x: mean(mine.map((p) => p.x)), y: mean(mine.map((p) => p.y)) };
      for (const other of hubs.filter((o) => o !== h)) expect(dist(middle, at(h))).toBeLessThan(dist(middle, at(other)));
      expect(mean(mine.map((p) => dist(p, at(h))))).toBeLessThan(Math.min(...hubs.filter((o) => o !== h).map((o) => mean(mine.map((p) => dist(p, at(o)))))));
    }
    // Nothing overlaps.
    const all = Array.from(layout.placed.values());
    for (let i = 0; i < all.length; i++) {
      for (let j = i + 1; j < all.length; j++) expect(dist(all[i], all[j])).toBeGreaterThanOrEqual((all[i].size + all[j].size) / 2);
    }
  });

  it('lays out again with only what is shown, so the rest spreads into the space a hidden kind gave up', () => {
    const { nodes: full, edges: links } = buildVaultGraph(studio);
    const keep = full.filter((n) => nodeCategory(n.type).id !== 'dialogue');
    const ids = new Set(keep.map((n) => n.id));
    const whole = layoutStoryGraph(full, links, studio.moments);
    const shown = layoutStoryGraph(keep, links.filter((e) => ids.has(e.source) && ids.has(e.target)), studio.moments);
    expect(shown.placed.size).toBe(keep.length);
    expect(Array.from(shown.placed.keys()).some((id) => !ids.has(id))).toBe(false);
    // With no lines stacked over the moments what is left over each closes up, and the rest moves and resizes to its new links.
    expect(Array.from(shown.placed.values()).some((p) => p.role === 'line')).toBe(false);
    expect(shown.placed.get('vw_0002')!.y - shown.timeline!.y).toBeGreaterThan(whole.placed.get('vw_0002')!.y - whole.timeline!.y);
    expect(shown.placed.get('cast_keeper')!.degree).toBeLessThan(whole.placed.get('cast_keeper')!.degree);
    expect(shown.placed.get('cast_keeper')!.size).toBeLessThan(whole.placed.get('cast_keeper')!.size);
  });
});

describe('dialogue on the graph', () => {
  const { nodes, edges, entityById } = buildVaultGraph(studio);
  const layout = layoutStoryGraph(nodes, edges, studio.moments);
  const at = (id: string) => layout.placed.get(id)!;
  const linked = (a: string, b: string) => edges.some((e) => (e.source === a && e.target === b) || (e.source === b && e.target === a));

  it('hangs every line over the moment it is said in, nearest the moment, and links it to who says it', () => {
    expect(at('dlgx_chr_0002_0001')).toMatchObject({ x: at('chr_0002').x, role: 'line' });
    expect(at('dlgx_chr_0002_0001').y).toBeGreaterThan(at('vw_0002').y);
    expect(at('dlgx_chr_0002_0001').y).toBeLessThan(at('chr_0002').y);
    expect(linked('dlgx_chr_0002_0001', 'cast_keeper')).toBe(true);
    expect(linked('dlgx_chr_0002_0001', 'chr_0002')).toBe(true);
  });

  it('places a line lifted from the source at the moment covering that stretch of the source', () => {
    expect(at('dlg_0001')).toMatchObject({ x: at('chr_0003').x, role: 'line' });
    expect(linked('dlg_0001', 'chr_0003')).toBe(true);
  });

  it('turns dialogue a moment carries into lines of its own, said by the cast member it names', () => {
    expect(at('dlgx_chr_0001_0001')).toMatchObject({ x: at('chr_0001').x, role: 'line' });
    expect(linked('dlgx_chr_0001_0001', 'cast_keeper')).toBe(true);
    const names = nodeNames(studio, nodes, entityById);
    expect(names.get('dlgx_chr_0002_0001')).toBe('The Old Keeper: “Not tonight, sea.”');
    expect(names.get('dlg_0001')).toBe('The narrator: “Some lights are meant to be kept.”');
  });
});

describe('Project tab', () => {
  // These tests look at the whole graph; the timeline's window has tests of its own.
  const showEverything = () => localStorage.setItem('morpheus.graph.scope.Lighthouse Bottle', 'all');
  beforeEach(() => { localStorage.clear(); showEverything(); useMorpheusStore.setState({ studio, selectedItems: [], comicPages: [] }); });
  afterEach(() => { cleanup(); localStorage.clear(); });

  it('is the story graph with its timeline as one bar inside it: no brief, wiki, chronology cards or moment drawer', () => {
    localStorage.clear();
    render(<Showcase />);
    expect(screen.getByTestId('project-graph')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Character: The Old Keeper' })).toBeTruthy();
    const bar = screen.getByTestId('graph-timeline');
    expect(bar.textContent).toContain('Timeline');
    // The bar is drawn over the graph, not in a panel of its own.
    expect(screen.getByTestId('project-graph-stage').contains(bar)).toBe(true);
    expect(screen.queryByTestId('project-timeline')).toBeNull();
    expect(screen.queryByTestId('moment-card')).toBeNull();
    expect(screen.queryByTestId('story-wiki')).toBeNull();
    expect(screen.queryByTestId('project-chronology')).toBeNull();
    expect(screen.queryByText(/field details/)).toBeNull();
    const points = screen.getAllByTestId('timeline-nav-point');
    expect(points.map((c) => c.className)).toEqual([
      expect.stringContaining('is-clip'), expect.stringContaining('is-frame'), expect.stringContaining('is-written')]);
    expect(points[2].getAttribute('title')).toContain('The Keeper does thing 3');
    // The moments sit in one row on the graph, in timeline order, over the bar.
    const row = ['chr_0001', 'chr_0002', 'chr_0003'].map((id) => document.querySelector(`[data-node="${id}"]`)!);
    expect(new Set(row.map((n) => n.getAttribute('data-y'))).size).toBe(1);
    expect(row.map((n) => Number(n.getAttribute('data-x')))).toEqual([...row.map((n) => Number(n.getAttribute('data-x')))].sort((a, b) => a - b));
    // Even with every moment in one window, the graph keeps to what they hold until it is asked to show everything.
    expect(screen.queryByRole('button', { name: 'Synopsis: Lighthouse Bottle' })).toBeNull();
    fireEvent.click(within(bar).getByRole('button', { name: /Show everything/ }));
    expect(screen.getByRole('button', { name: 'Synopsis: Lighthouse Bottle' })).toBeTruthy();
  });

  it('shows no timeline until the story has moments', () => {
    const bare = { ...studio, moments: [], authoredGraph: studio.authoredGraph!.filter((n) => !/chr_|^vw_|^dlg/.test(n.id)) };
    useMorpheusStore.setState({ studio: bare });
    render(<Showcase />);
    expect(screen.getByRole('button', { name: 'Synopsis: Lighthouse Bottle' })).toBeTruthy();
    expect(screen.queryByTestId('graph-timeline')).toBeNull();
    expect(screen.queryByText(/Waiting for moments/)).toBeNull();
    cleanup();
    useMorpheusStore.setState({ studio });
    render(<Showcase />);
    expect(screen.getByTestId('graph-timeline')).toBeTruthy();
  });

  it('opens a node as a card over the graph, explains it, and explores to its neighbours', () => {
    render(<Showcase />);
    fireEvent.click(screen.getByRole('button', { name: 'Character: The Old Keeper' }));
    const overlay = screen.getByTestId('graph-overlay');
    expect(within(overlay).getByRole('heading', { name: 'The Old Keeper' })).toBeTruthy();
    expect(within(overlay).getByTestId('graph-overlay-summary').textContent).toBe('Patient, austere and observant.');
    expect(overlay.textContent).toContain('Hardened by isolation, yet open to wonder.');
    fireEvent.click(within(within(overlay).getByTestId('graph-overlay-links')).getByRole('button', { name: /wonder pierces solitude/i }));
    expect(within(screen.getByTestId('graph-overlay')).getByRole('heading', { name: 'Wonder pierces solitude' })).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Close' }));
    expect(screen.queryByTestId('graph-overlay')).toBeNull();
  });

  it('opens a moment from its card with what the graph knows about it, and steps through the timeline', () => {
    render(<Showcase />);
    openPoint(1);
    const overlay = screen.getByTestId('graph-overlay');
    expect(overlay.textContent).toContain('Moment 02');
    expect(overlay.textContent).toContain('The hook: the tide gives up something warm.');
    expect(overlay.textContent).toContain('Will the sea take it back before anyone sees?');
    fireEvent.click(within(overlay).getByRole('button', { name: /Next moment/ }));
    expect(screen.getByTestId('graph-overlay').textContent).toContain('No frame yet');
  });

  it('lists the dialogue of a moment and opens a line with who says it, to whom and when', () => {
    render(<Showcase />);
    expect(screen.getByRole('button', { name: 'Dialogue' })).toBeTruthy();
    openPoint(1);
    const lines = within(screen.getByTestId('graph-overlay')).getByTestId('graph-overlay-dialogue');
    fireEvent.click(within(lines).getByRole('button', { name: /Not tonight, sea\./ }));
    const overlay = screen.getByTestId('graph-overlay');
    expect(within(overlay).getByTestId('graph-overlay-line').textContent).toBe('Not tonight, sea.');
    expect(within(overlay).getByRole('heading', { name: 'The Old Keeper' })).toBeTruthy();
    expect(overlay.textContent).toContain('Low and dry, almost to himself');
    fireEvent.click(within(overlay).getByRole('button', { name: /The Keeper does thing 2/ }));
    expect(screen.getByTestId('graph-overlay').textContent).toContain('Moment 02');
  });

  it('hides a kind of node with the eye in its pill, remembers it, and shows it again', () => {
    localStorage.clear();
    showEverything();
    render(<Showcase />);
    const isLine = (n: HTMLElement) => /^(Source dialogue|Dialogue):/.test(n.getAttribute('aria-label') ?? '');
    const before = screen.getAllByTestId('graph-node');
    const lines = before.filter(isLine).length;
    expect(lines).toBeGreaterThan(0);

    fireEvent.click(screen.getByRole('button', { name: 'Hide dialogue on the graph' }));
    expect(screen.getAllByTestId('graph-node')).toHaveLength(before.length - lines);
    expect(screen.getAllByTestId('graph-node').some(isLine)).toBe(false);
    expect(screen.getByRole('button', { name: 'Dialogue' }).hasAttribute('disabled')).toBe(true);
    expect(JSON.parse(localStorage.getItem('morpheus.graph.hidden.Lighthouse Bottle') ?? '[]')).toEqual(['dialogue']);

    cleanup();
    render(<Showcase />);
    expect(screen.getAllByTestId('graph-node')).toHaveLength(before.length - lines);
    fireEvent.click(screen.getByRole('button', { name: 'Show dialogue on the graph' }));
    expect(screen.getAllByTestId('graph-node')).toHaveLength(before.length);

    fireEvent.click(screen.getByRole('button', { name: 'Hide everything on the graph' }));
    expect(screen.queryAllByTestId('graph-node')).toHaveLength(0);
    fireEvent.click(screen.getByRole('button', { name: 'Show everything on the graph' }));
    expect(screen.getAllByTestId('graph-node')).toHaveLength(before.length);
    localStorage.clear();
  });

  it('lays the graph out again for what is left when a kind is hidden, and back exactly when it is shown', () => {
    localStorage.clear();
    showEverything();
    render(<Showcase />);
    const where = () => new Map(screen.getAllByTestId('graph-node').map((n) => [n.getAttribute('data-node'), `${n.getAttribute('data-x')},${n.getAttribute('data-y')},${(n as HTMLElement).style.width}`]));
    const first = where();
    expect(screen.getByTestId('graph-timeline')).toBeTruthy();

    // Hiding the story takes the moments, and with them the timeline; the rest is laid out afresh.
    fireEvent.click(screen.getByRole('button', { name: 'Hide story on the graph' }));
    const hidden = where();
    expect(screen.queryByTestId('graph-timeline')).toBeNull();
    expect(Array.from(hidden.keys()).every((id) => first.has(id))).toBe(true);
    expect(Array.from(hidden).filter(([id, at]) => first.get(id) !== at).length).toBeGreaterThan(hidden.size / 2);

    fireEvent.click(screen.getByRole('button', { name: 'Show story on the graph' }));
    expect(where()).toEqual(first);

    // Names fade while the camera flies a long way in or out, and come straight back once it moves without flying.
    const stage = screen.getByTestId('project-graph-stage');
    fireEvent.click(screen.getByRole('button', { name: 'Zoom in' }));
    expect(stage.classList.contains('is-rescaling')).toBe(true);
    fireEvent.wheel(stage, { deltaY: 100 });
    expect(stage.classList.contains('is-rescaling')).toBe(false);
    localStorage.clear();
  });

  it('shows Story Atom as a ring while it writes and opens its waves', () => {
    render(<Showcase />);
    const ring = within(screen.getByTestId('story-progress')).getByRole('button', { name: /Story Atom is 67% through/ });
    fireEvent.click(ring);
    const overlay = screen.getByTestId('graph-overlay');
    expect(overlay.textContent).toContain('Writing wave 3.5');
    expect(overlay.textContent).toContain('Movement');
  });

  it('hides the ring when Story Atom is not writing', () => {
    useMorpheusStore.setState({ studio: { ...studio, storyProgress: { ...studio.storyProgress!, running: false, status: 'done' } } });
    render(<Showcase />);
    expect(screen.queryByTestId('story-progress')).toBeNull();
  });

  it('zooms with the wheel without scrolling the page', () => {
    render(<Showcase />);
    const stage = screen.getByTestId('project-graph-stage');
    const notPrevented = fireEvent.wheel(stage, { deltaY: -200 });
    expect(notPrevented).toBe(false);
    expect(screen.getByTestId('graph-zoom').textContent).toBe('121%');
    fireEvent.click(screen.getByRole('button', { name: 'Zoom out' }));
    expect(screen.getByTestId('graph-zoom').textContent).toBe('97%');
  });
});

// Twelve moments: the last said by someone who appears nowhere else, with what the viewer feels over it.
const long: StudioView = {
  ...studio,
  cast: [...studio.cast, { id: 'cast_girl', name: 'The Girl', description: '', imageUrl: null, source: null, moments: [12] }],
  moments: Array.from({ length: 12 }, (_, i) => (i === 0 ? studio.moments[0]
    : moment(i + 1, i === 11 ? { castIds: [], locationIds: [], dialogue: [{ speaker: 'The Girl', text: 'Is anyone there?' }] } : {}))),
  authoredGraph: [...studio.authoredGraph!, node('vw_0012', 'vw', { chr_id: 'chr_0012', tension: 'Will the keeper answer?' }, '3.5')],
};
const chrIds = (from: number, to: number) => Array.from({ length: to - from + 1 }, (_, i) => `chr_${String(from + i).padStart(4, '0')}`);

describe('the timeline as a window', () => {
  const ids = chrIds(1, 25);

  it('holds at most ten moments and stays inside the timeline', () => {
    expect(TIMELINE_WINDOW).toBe(10);
    expect(timelineWindow(ids, 0)).toEqual({ start: 0, ids: chrIds(1, 10) });
    expect(timelineWindow(ids, 7).ids).toEqual(chrIds(8, 17));
    expect(timelineWindow(ids, 40)).toEqual({ start: 15, ids: chrIds(16, 25) });
    expect(timelineWindow(ids, -3).start).toBe(0);
    expect(timelineWindow(chrIds(1, 4), 2)).toEqual({ start: 0, ids: chrIds(1, 4) });
    expect(clampWindowStart(25, 2.6)).toBe(3);
    expect(clampWindowStart(0, 5)).toBe(0);
  });

  it('moves only as far as it must to reach a moment', () => {
    expect(windowStartFor(ids, 'chr_0005', 0)).toBe(0);
    expect(windowStartFor(ids, 'chr_0014', 0)).toBe(4);
    expect(windowStartFor(ids, 'chr_0003', 8)).toBe(2);
    expect(windowStartFor(ids, 'chr_0025', 0)).toBe(15);
    expect(windowStartFor(ids, 'chr_9999', 6)).toBe(6);
  });

  it('keeps the graph to what the moments in the window hold', () => {
    const { nodes, edges } = buildVaultGraph(long);
    const first = momentScope(nodes, edges, chrIds(1, 10));
    // The moments, who and where they are, what they reference, and what belongs to them.
    for (const id of [...chrIds(1, 10), 'cast_keeper', 'loc_rocks', 'prop_bottle', 'vw_0002', 'dlgx_chr_0002_0001', 'dlgx_chr_0001_0001', 'dlg_0001']) {
      expect(first.has(id), id).toBe(true);
    }
    // Not the moments outside it, what belongs to them, or what ties to no moment at all.
    for (const id of ['chr_0011', 'chr_0012', 'vw_0012', 'dlgx_chr_0012_0001', 'cast_girl', 'syn_main', 'thm_wonder', 'rel_0001', 'age_keeper_elder']) {
      expect(first.has(id), id).toBe(false);
    }
    const last = momentScope(nodes, edges, chrIds(3, 12));
    // Who says a line comes with it, even when the moment does not list them.
    for (const id of ['chr_0012', 'vw_0012', 'dlgx_chr_0012_0001', 'cast_girl', 'dlg_0001']) expect(last.has(id), id).toBe(true);
    // A line or a feeling that belongs to a moment outside the window stays out, however it links.
    for (const id of ['chr_0001', 'chr_0002', 'vw_0002', 'dlgx_chr_0002_0001', 'dlgx_chr_0001_0001', 'prop_bottle']) expect(last.has(id), id).toBe(false);
  });
});

describe('Project tab timeline navigation', () => {
  beforeEach(() => { localStorage.clear(); useMorpheusStore.setState({ studio: long, selectedItems: [], comicPages: [] }); });
  afterEach(() => { cleanup(); localStorage.clear(); });
  const shownIds = () => screen.getAllByTestId('graph-node').map((n) => n.getAttribute('data-node')!);
  const range = () => screen.getByTestId('timeline-nav-range').textContent;
  const rail = () => screen.getByTestId('timeline-nav-rail');
  const lineEnds = () => Array.from(document.querySelectorAll('line[data-s]')).map((l) => [l.getAttribute('data-s')!, l.getAttribute('data-t')!]);

  it('shows only what the ten moments in the window hold, lines and all, and pages to the rest', () => {
    render(<Showcase />);
    expect(range()).toBe('Moments 1–10 of 12');
    expect(screen.getAllByTestId('timeline-nav-point')).toHaveLength(12);
    const first = new Set(shownIds());
    expect(first.has('chr_0001') && first.has('cast_keeper') && first.has('vw_0002')).toBe(true);
    expect(first.has('chr_0011') || first.has('cast_girl') || first.has('syn_main')).toBe(false);
    expect(lineEnds().length).toBeGreaterThan(0);
    expect(lineEnds().every(([s, t]) => first.has(s) && first.has(t))).toBe(true);
    // The moments over the bar are the window's, in one row in timeline order, and the bar says which stretch of the film they are.
    const row = chrIds(1, 10).map((id) => document.querySelector(`[data-node="${id}"]`)!);
    expect(new Set(row.map((n) => n.getAttribute('data-y'))).size).toBe(1);
    expect(row.every((n, i) => !i || Number(n.getAttribute('data-x')) > Number(row[i - 1].getAttribute('data-x')))).toBe(true);
    expect(screen.getByTestId('graph-timeline').textContent).toContain('0:00–');

    expect(screen.getByRole('button', { name: 'Earlier moments' }).hasAttribute('disabled')).toBe(true);
    fireEvent.click(screen.getByRole('button', { name: 'Later moments' }));
    expect(range()).toBe('Moments 3–12 of 12');
    const last = new Set(shownIds());
    expect(last.has('chr_0012') && last.has('cast_girl') && last.has('vw_0012')).toBe(true);
    expect(last.has('chr_0002') || last.has('vw_0002')).toBe(false);
    expect(lineEnds().every(([s, t]) => last.has(s) && last.has(t))).toBe(true);
    expect(screen.getByRole('button', { name: 'Later moments' }).hasAttribute('disabled')).toBe(true);
  });

  it('steps with the keys, the wheel and the mouse', () => {
    render(<Showcase />);
    fireEvent.keyDown(rail(), { key: 'ArrowRight' });
    expect(range()).toBe('Moments 2–11 of 12');
    fireEvent.keyDown(rail(), { key: 'End' });
    expect(range()).toBe('Moments 3–12 of 12');
    fireEvent.keyDown(rail(), { key: 'Home' });
    expect(range()).toBe('Moments 1–10 of 12');
    fireEvent.keyDown(rail(), { key: 'PageDown' });
    expect(range()).toBe('Moments 3–12 of 12');
    fireEvent.keyDown(rail(), { key: 'ArrowLeft' });
    expect(range()).toBe('Moments 2–11 of 12');
    expect(rail().getAttribute('aria-valuenow')).toBe('2');

    fireEvent.wheel(rail().parentElement!, { deltaY: -100 });
    expect(range()).toBe('Moments 1–10 of 12');
    fireEvent.wheel(rail().parentElement!, { deltaY: 40 });
    expect(range()).toBe('Moments 2–11 of 12');

    // A press outside the window brings it to that moment; a drag on the window slides it.
    fireEvent.pointerDown(rail(), { button: 0, pointerId: 1, clientX: 5 });
    expect(range()).toBe('Moments 1–10 of 12');
    fireEvent.pointerUp(rail(), { pointerId: 1 });
    fireEvent.pointerDown(rail(), { button: 0, pointerId: 2, clientX: 4 * 26 + 5 });
    fireEvent.pointerMove(rail(), { pointerId: 2, clientX: 6 * 26 + 5 });
    expect(range()).toBe('Moments 3–12 of 12');
    fireEvent.pointerUp(rail(), { pointerId: 2 });

    // On the graph, Page Up and Page Down step it too.
    fireEvent.keyDown(screen.getByTestId('project-graph-stage'), { key: 'PageUp' });
    expect(range()).toBe('Moments 1–10 of 12');
    // The wheel on the bar moves the window, not the camera.
    const zoom = screen.getByTestId('graph-zoom').textContent;
    fireEvent.wheel(rail().parentElement!, { deltaY: 200 });
    expect(screen.getByTestId('graph-zoom').textContent).toBe(zoom);
  });

  it('opens a moment from its point on the bar, and brings the window to a moment opened outside it', () => {
    render(<Showcase />);
    openPoint(2);
    expect(screen.getByTestId('graph-overlay').textContent).toContain('Moment 03');
    expect(range()).toBe('Moments 1–10 of 12');
    expect(screen.getAllByTestId('timeline-nav-point')[2].className).toContain('is-selected');

    fireEvent.click(screen.getByRole('button', { name: 'Moment: The Keeper does thing 10' }));
    fireEvent.click(within(screen.getByTestId('graph-overlay')).getByRole('button', { name: /Next moment/ }));
    expect(screen.getByTestId('graph-overlay').textContent).toContain('Moment 11');
    expect(range()).toBe('Moments 2–11 of 12');
    expect(shownIds()).toContain('chr_0011');
    fireEvent.click(within(screen.getByTestId('graph-overlay')).getByRole('button', { name: /Previous moment/ }));
    expect(range()).toBe('Moments 2–11 of 12');
  });

  it('shows the whole graph when asked, and remembers it', () => {
    render(<Showcase />);
    const windowed = shownIds().length;
    fireEvent.click(screen.getByRole('button', { name: /Show everything/ }));
    const all = new Set(shownIds());
    expect(all.size).toBeGreaterThan(windowed);
    for (const id of ['syn_main', 'chr_0001', 'chr_0012', 'cast_girl', 'thm_wonder']) expect(all.has(id), id).toBe(true);
    // The bar stays, to step back into a window.
    expect(screen.getByTestId('graph-timeline').className).toContain('is-all');
    expect(localStorage.getItem('morpheus.graph.scope.Lighthouse Bottle')).toBe('all');

    cleanup();
    render(<Showcase />);
    expect(shownIds()).toHaveLength(all.size);
    fireEvent.click(screen.getByRole('button', { name: /Only these moments/ }));
    expect(range()).toBe('Moments 1–10 of 12');
    expect(shownIds()).toHaveLength(windowed);
  });

  it('takes the bar away with the story, and shows the whole graph', () => {
    render(<Showcase />);
    fireEvent.click(screen.getByRole('button', { name: 'Hide story on the graph' }));
    expect(screen.queryByTestId('graph-timeline')).toBeNull();
    expect(new Set(shownIds()).has('syn_main')).toBe(true);
    fireEvent.click(screen.getByRole('button', { name: 'Show story on the graph' }));
    expect(range()).toBe('Moments 1–10 of 12');
  });

});
