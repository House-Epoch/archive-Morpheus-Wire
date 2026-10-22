import sharp from 'sharp';

// Stitched reference sheets (04 + 12 MEDIA WIRING: PNG, program-built, 16:9) with the PRIORITY-DROP RULE: fill the sheet
// with every image in priority order; when it gets too crowded to keep the top images at usable resolution, CUT the
// lowest-priority images first, never shrink the priority ones below that. Images keep their own ratio, laid in rows.
export const SHEET = Object.freeze({ width: 2048, height: 1152, gap: 8, min_height: 288 });
export const CAST_CAP = 9;
const fail = m => Object.assign(Error(m), { status: 400 });

// Time point resolve (04, no generation): for an entity at T, the state whose time points include T, else its identity/base.
// A board covers up to six time points: an entity takes its look at the first of them where it appears.
export function resolveAt(entity, timePoints) {
  const at = [].concat(timePoints);
  for (const t of at) {
    const state = (entity.states || []).find(s => (s.time_points || []).includes(t));
    if (state) return { node: state.node, images: state.images, state: true };
  }
  return { node: entity.node, images: entity.images, state: false };
}

// Rows of one height for every image; the tallest rows that hold all of them. None fits at the floor height: cut the
// lowest priority and try again. items: [{ width, height, priority }] in display order (priority: 0 = most important).
export function priorityPack(items, { width = SHEET.width, height = SHEET.height, gap = SHEET.gap, min_height = SHEET.min_height } = {}) {
  let kept = items.map((it, index) => ({ ...it, index }));
  const cut = [];
  for (;;) {
    for (let rows = 1; ; rows++) {
      const h = Math.floor((height - gap * (rows + 1)) / rows);
      if (h < min_height || !kept.length) break;
      const placed = [];
      let row = 0, x = gap, ok = true;
      for (const it of kept) {
        const w = Math.min(width - 2 * gap, Math.round(h * it.width / it.height));
        if (x + w > width - gap) { row++; x = gap; }
        if (row >= rows) { ok = false; break; }
        placed.push({ index: it.index, x, y: gap + row * (h + gap), width: w, height: h });
        x += w + gap;
      }
      if (ok) return { placed, cut: cut.sort((a, b) => a - b), row_height: h, rows };
    }
    if (!kept.length) return { placed: [], cut: cut.sort((a, b) => a - b), row_height: 0, rows: 0 };
    const lowest = kept.reduce((low, it) => (it.priority > low.priority || (it.priority === low.priority && it.index > low.index) ? it : low));
    cut.push(lowest.index);
    kept = kept.filter(it => it !== lowest);
  }
}

async function render(images, { background = '#fff' } = {}) {
  const sized = [];
  for (const im of images) {
    const meta = await sharp(im.bytes, { failOn: 'error', limitInputPixels: 80_000_000 }).metadata();
    if (!meta.width || !meta.height) throw fail('invalid_image');
    sized.push({ ...im, width: meta.width, height: meta.height });
  }
  const pack = priorityPack(sized);
  const layers = [];
  for (const p of pack.placed) {
    const src = sized[p.index];
    layers.push({ input: await sharp(src.bytes).resize(p.width, p.height, { fit: 'contain', background }).png().toBuffer(), left: p.x, top: p.y });
  }
  const bytes = await sharp({ create: { width: SHEET.width, height: SHEET.height, channels: 3, background } }).composite(layers).png().toBuffer();
  const manifest = pack.placed.map(p => ({ key: sized[p.index].key, x: p.x, y: p.y, width: p.width, height: p.height }));
  return { bytes, mime_type: 'image/png', width: SHEET.width, height: SHEET.height, placed: manifest, cut: pack.cut.map(i => sized[i].key) };
}

// CAST SHEET: only the cast appearing in the board's time points, billing order, at most 9 (beyond that the lowest
// billing is dropped first). Per person, images in this order: front, back, portrait (icon), back of head, eyes, then the
// rest. Priority runs across people by that order (every front before any back …), so crowding cuts the rest, then the
// eyes, and so on, lowest billing first: the same logic as the board's sidebar tiers.
export const CAST_ORDER = Object.freeze(['front', 'back', 'icon', 'back_of_head', 'eyes']);
export function castItems(cast) {
  const billed = [...cast].sort((a, b) => (a.billing ?? 999) - (b.billing ?? 999) || String(a.node).localeCompare(String(b.node))).slice(0, CAST_CAP);
  const items = [];
  billed.forEach((c, b) => {
    const pieces = [...CAST_ORDER.map(name => [name, c.images?.[name]]), ...(c.images?.rest || []).map((img, k) => ['rest_' + (k + 1), img])].filter(([, img]) => img);
    pieces.forEach(([name, bytes], rank) => items.push({ key: c.node + ':' + name, node: c.node, bytes, priority: rank * CAST_CAP + b }));
  });
  return { items, dropped: cast.length > CAST_CAP ? [...cast].sort((a, b) => (a.billing ?? 999) - (b.billing ?? 999)).slice(CAST_CAP).map(c => c.node) : [] };
}
export async function castSheet(cast) {
  if (!Array.isArray(cast) || !cast.length) throw fail('invalid_sheet');
  const { items, dropped } = castItems(cast);
  return { ...(await render(items)), kind: 'cast', dropped_cast: dropped };
}

// LOCATION SHEET (one location per board): 1 dollhouse top-down, always first · 2 main perspective (icon) · 3+ sub-location
// perspectives by connection count (fewest appearances = lowest priority = cut first). A state at T replaces the base.
export function locationItems(location) {
  const subs = [...(location.sublocations || [])].sort((a, b) => (b.connections ?? 0) - (a.connections ?? 0) || String(a.node).localeCompare(String(b.node)));
  return [['topdown', location.topdown], ['icon', location.icon]].filter(([, b]) => b).map(([name, bytes]) => ({ key: location.node + ':' + name, bytes }))
    .concat(subs.filter(s => s.icon).map(s => ({ key: s.node + ':icon', bytes: s.icon })))
    .map((it, priority) => ({ ...it, priority }));
}
export async function locationSheet(location) {
  const items = locationItems(location);
  if (!items.length) throw fail('invalid_sheet');
  return { ...(await render(items)), kind: 'location' };
}

// PROP SHEET: the resolved state cell of each prop at T, ordered by connection count, lowest cut first.
export function propItems(props) {
  return [...props].sort((a, b) => (b.connections ?? 0) - (a.connections ?? 0) || String(a.node).localeCompare(String(b.node)))
    .filter(p => p.cell).map((p, priority) => ({ key: p.node, bytes: p.cell, priority }));
}
export async function propSheet(props) {
  const items = propItems(props || []);
  if (!items.length) throw fail('invalid_sheet');
  return { ...(await render(items)), kind: 'prop' };
}
