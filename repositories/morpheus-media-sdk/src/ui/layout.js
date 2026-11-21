// Project graph layout for one CHR window. One horizontal story axis: every CHR event sits on it at its project-wide
// index, so the axis never moves as the window slides. Every other node sits in its category's band above the axis,
// at the mean position of its CHR events in the window (context nodes, which have none, at the mean of their
// neighbours). A node therefore stays put while the window slides and glides one step when one of its events enters
// or leaves. Rows inside a band, and how many rows each band has used, are remembered for the session, so nothing
// jumps between rows or bands.
import { keyOf } from './data.js';

// World px between adjacent CHR events: wide panels, and a tighter axis for a narrow side panel so ten events fit
// without shrinking the nodes to dots. Each spacing keeps its own row memory.
export const SLOT = 132;
export const NARROW_SLOT = 76;
const ROW_H = 78;
const BAND_GAP = 30;
const MIN_DX = 118;
// Top to bottom; dialogue and story sit nearest the axis they hang off.
const BANDS = ['World', 'Places', 'Props', 'Characters', 'Story', 'Dialogue'];

export const axisX = (index, slot = SLOT) => index * slot;
// A node's size is how linked it is, like the desktop graph.
export const sizeOf = links => Math.round(Math.min(58, 22 + Math.sqrt(links || 0) * 6));
export const newMemo = () => ({ rows: new Map(), bandRows: new Map() });

export function layoutWindow(win, memo, slot = SLOT) {
  const axisX = index => index * slot;
  const placed = new Map();
  const indexOf = new Map(win.chr_events.map(e => [e.cid, e.index]));
  for (const e of win.chr_events) placed.set(keyOf(e.cid, e.scope), { x: axisX(e.index), y: 0, size: 30, chr: true });

  const neighbours = new Map();
  for (const e of win.edges) {
    const a = keyOf(e.from.cid, e.from.scope), b = keyOf(e.to.cid, e.to.scope);
    for (const [p, q] of [[a, b], [b, a]]) { if (!neighbours.has(p)) neighbours.set(p, []); neighbours.get(p).push(q); }
  }
  const mean = xs => xs.reduce((s, v) => s + v, 0) / xs.length;
  const centre = axisX(win.window.start_chr_index + (Math.min(win.window.limit, win.chr_events.length) - 1) / 2);
  const xOf = new Map();
  for (const n of win.nodes) {
    const idx = n.window_chr_cids.map(c => indexOf.get(c)).filter(i => i !== undefined);
    if (idx.length) xOf.set(keyOf(n.cid, n.scope), mean(idx.map(axisX)));
  }
  // No chronology yet: entities spread across the width, a slot apart.
  if (!win.chr_events.length) win.nodes.forEach((n, i) => xOf.set(keyOf(n.cid, n.scope), (i - (win.nodes.length - 1) / 2) * slot));
  for (const n of win.nodes) {
    const k = keyOf(n.cid, n.scope);
    if (xOf.has(k)) continue;
    const near = (neighbours.get(k) || []).map(q => xOf.get(q)).filter(v => v !== undefined);
    xOf.set(k, near.length ? mean(near) : centre);
  }

  // Rows: nodes that already have a row keep it unless it collides; the rest take the lowest free row.
  const byBand = new Map(BANDS.map(b => [b, []]));
  for (const n of win.nodes) (byBand.get(n.category) || byBand.get('World')).push(n);
  const rowOf = new Map();
  for (const [band, members] of byBand) {
    const taken = [];
    const fits = (row, x) => !(taken[row] || []).some(t => Math.abs(t - x) < MIN_DX);
    const take = (row, x) => { (taken[row] = taken[row] || []).push(x); };
    const order = members.map(n => ({ k: keyOf(n.cid, n.scope), x: xOf.get(keyOf(n.cid, n.scope)) }))
      .sort((a, b) => (memo.rows.has(b.k) - memo.rows.has(a.k)) || a.x - b.x || (a.k < b.k ? -1 : 1));
    for (const { k, x } of order) {
      let row = memo.rows.get(k);
      if (row === undefined || !fits(row, x)) { row = 0; while (!fits(row, x)) row++; }
      take(row, x);
      rowOf.set(k, row);
      memo.rows.set(k, row);
    }
    memo.bandRows.set(band, Math.max(memo.bandRows.get(band) || 0, taken.length));
  }
  // Bands stack upward from the axis, each as tall as the most rows it has ever needed.
  let floor = -ROW_H * 0.9;
  const bandFloor = new Map();
  for (const band of [...BANDS].reverse()) {
    bandFloor.set(band, floor);
    const rows = memo.bandRows.get(band) || 0;
    if (rows) floor -= rows * ROW_H + BAND_GAP;
  }
  for (const n of win.nodes) {
    const k = keyOf(n.cid, n.scope);
    const band = bandFloor.has(n.category) ? n.category : 'World';
    placed.set(k, { x: xOf.get(k), y: bandFloor.get(band) - rowOf.get(k) * ROW_H, size: n.size || sizeOf(n.links), chr: false });
  }
  return placed;
}

// What the camera frames for a window: the window's stretch of axis and every placed node.
export function boundsOf(win, placed, slot = SLOT) {
  const start = win.window.start_chr_index, last = start + Math.max(1, Math.min(win.window.limit, win.chr_events.length)) - 1;
  let x0 = start * slot - slot * 0.6, x1 = last * slot + slot * 0.6, y0 = -80, y1 = 70;
  for (const p of placed.values()) {
    x0 = Math.min(x0, p.x - p.size); x1 = Math.max(x1, p.x + p.size);
    y0 = Math.min(y0, p.y - p.size / 2 - 16); y1 = Math.max(y1, p.y + p.size / 2 + 28);
  }
  return { x0, x1, y0, y1 };
}

// The camera that fits bounds into a w×h viewport, leaving room for the controls along the edges.
export function fit(bounds, w, h, pad = { top: 64, right: 24, bottom: 24, left: 24 }) {
  const aw = Math.max(80, w - pad.left - pad.right), ah = Math.max(80, h - pad.top - pad.bottom);
  const z = Math.max(0.12, Math.min(1.3, aw / (bounds.x1 - bounds.x0), ah / (bounds.y1 - bounds.y0)));
  return { z, x: pad.left + aw / 2 - ((bounds.x0 + bounds.x1) / 2) * z, y: pad.top + ah / 2 - ((bounds.y0 + bounds.y1) / 2) * z };
}
