import sharp from 'sharp';

// Stitched reference sheets (04 + 12 MEDIA WIRING: PNG, program-built, 16:9) with the PRIORITY-DROP RULE: fill the sheet
// with every image in priority order; when it gets too crowded to keep the top images at usable resolution, CUT the
// lowest-priority images first, never shrink the priority ones below that. Images keep their own ratio, laid in rows.
export const SHEET = Object.freeze({ width: 2048, height: 1152, gap: 8, min_height: 288 });
export const CAST_CAP = 9;
const fail = m => Object.assign(Error(m), { status: 400 });

// A state's look is pinned to its own time point IDs: exact IDs only (a string never matches by substring).
const pinned = s => [].concat(s.time_points ?? []).filter(t => typeof t === 'string');
const hasMedia = s => Object.values(s.images || {}).some(Boolean);
// The differences from the identity's own sheet, as a stable key. Null (no differences given) = no key = never reused.
const canon = v => (typeof v === 'string' ? v.trim().replace(/\s+/g, ' ')
  : Array.isArray(v) ? v.map(canon) : v && typeof v === 'object' ? Object.fromEntries(Object.keys(v).sort().map(k => [k, canon(v[k])])) : v);
export const differenceKey = s => (s.differences == null || s.differences === '' ? null : JSON.stringify(canon(s.differences)));
// For each state (of one identity), the index of the state whose media it uses: the first state with identical differences that
// has media (itself included), or -1 while none of that group has media yet.
function sourceIndexes(states) {
  const groups = new Map();
  states.forEach((s, i) => {
    const key = differenceKey(s);
    if (key !== null) groups.set(key, [...(groups.get(key) || []), i]);
  });
  return states.map((s, i) => {
    const key = differenceKey(s);
    const group = key === null ? [i] : groups.get(key);
    return group.find(j => hasMedia(states[j])) ?? -1;
  });
}
// Wave pricing: call this on one identity's states before pricing a state's sheet. source is the node whose media the state uses
// (its own, or a reused twin's), or null when no state of its group has media yet. A state with source !== null needs no new image.
export function reuseFor(states = []) {
  return sourceIndexes(states).map((src, i) => ({ node: states[i].node, source: src < 0 ? null : states[src].node, reuses: src >= 0 && src !== i }));
}

// The reference images an entity must carry (its resolved images at the board's time points) before its sheet can be made.
// INFERRED from the sheet designs: a cast member needs its front (cell A, the identity piece every sheet opens with); a
// location needs its top-down (always first) and its perspective icon; a prop needs its cell. Missing any one refuses the
// board (references_missing). A sub-location icon is optional: it adds a piece to the location sheet when present.
export const REQUIRED_REFERENCES = Object.freeze({ cast: ['front'], location: ['topdown', 'icon'], prop: ['cell'] });
export function missingReferences(kind, images) {
  return REQUIRED_REFERENCES[kind].filter(k => !images?.[k]);
}

// Time point resolve (04, no generation): for an entity at T, the state pinned to T, else its identity/base. A state's media is
// the reused source's when it has identical differences with another state of the same identity (reuseFor).
// A board covers up to four time points: an entity takes its look at the first of them where it appears.
export function resolveAt(entity, timePoints) {
  const at = [].concat(timePoints);
  const states = entity.states || [];
  const sources = sourceIndexes(states);
  for (const t of at) {
    const i = states.findIndex(s => pinned(s).includes(t));
    if (i < 0) continue;
    const src = sources[i] < 0 ? i : sources[i];
    return { node: states[src].node, images: states[src].images, state: true, reused: src !== i };
  }
  return { node: entity.node, images: entity.images, state: false };
}
export function resolveAllAt(entity, timePoints) {
  const at = [].concat(timePoints), seen = new Set(), out = [];
  for (const t of at) { const r = resolveAt(entity, [t]); if (!seen.has(r.node)) { seen.add(r.node); out.push(r); } }
  return out.length ? out : [resolveAt(entity, at)];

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
  const maxPieces = Math.max(1, ...billed.map(c => CAST_ORDER.length + (c.images?.rest?.length ?? 0)));
  for (let rank = 0; rank < maxPieces; rank++) {
    billed.forEach((c, b) => {
      const name = rank < CAST_ORDER.length ? CAST_ORDER[rank] : 'rest_' + (rank - CAST_ORDER.length + 1);
      const bytes = rank < CAST_ORDER.length ? c.images?.[name] : c.images?.rest?.[rank - CAST_ORDER.length];
      if (bytes) items.push({ key: c.node + ':' + name, node: c.node, bytes, priority: rank * CAST_CAP + b });
    });
  }
  return { items, dropped: cast.length > CAST_CAP ? [...cast].sort((a, b) => (a.billing ?? 999) - (b.billing ?? 999)).slice(CAST_CAP).map(c => c.node) : [] };
}
export async function castSheet(cast) {
  if (!Array.isArray(cast) || !cast.length) throw fail('invalid_sheet');
  // No blank cast entry ever reaches a sheet (a sheet with an empty cell would be stored as the storyboard's reference).
  const blank = cast.filter(c => missingReferences('cast', c.images).length).map(c => c.node);
  if (blank.length) throw Object.assign(fail('references_missing'), { details: { entities: blank.map(node => ({ node, kind: 'cast', missing: ['front'] })) } });
  const { items, dropped } = castItems(cast);
  return { ...(await render(items)), kind: 'cast', dropped_cast: dropped };
}

// LOCATION SHEET (one location per board), treated like the cast sheet (EJ, 2026-10-26): 1 main perspective (icon) · 2+ sub-location
// perspectives by connection count · the dollhouse top-down LAST, the lowest priority, so crowding cuts it first. A state at T
// replaces the base.
export function locationItems(location) {
  const subs = [...(location.sublocations || [])].sort((a, b) => (b.connections ?? 0) - (a.connections ?? 0) || String(a.node).localeCompare(String(b.node)));
  return [location.icon ? { key: location.node + ':icon', bytes: location.icon } : null]
    .concat(subs.filter(s => s.icon).map(s => ({ key: s.node + ':icon', bytes: s.icon })))
    .concat(location.topdown ? [{ key: location.node + ':topdown', bytes: location.topdown }] : [])
    .filter(Boolean).map((it, priority) => ({ ...it, priority }));
}
export async function locationSheet(location) {
  const items = locationItems(location);
  if (!items.length) throw fail('invalid_sheet');
  const rendered = await render(items);
  // Maximize the top-down view inside its available space when placed last so there is no unused canvas space.
  const topKey = location.node + ':topdown';
  const topItem = items.find(it => it.key === topKey);
  const topPlaced = rendered.placed.find(p => p.key === topKey);
  if (topItem && topPlaced) {
    const meta = await sharp(topItem.bytes, { failOn: 'error', limitInputPixels: 80_000_000 }).metadata();
    if (meta.width && meta.height) {
      const others = rendered.placed.filter(p => p.key !== topKey);
      const sameRowRight = others.some(p => p.y === topPlaced.y && p.x > topPlaced.x);
      let best = { x: topPlaced.x, y: topPlaced.y, width: topPlaced.width, height: topPlaced.height, area: topPlaced.width * topPlaced.height };
      let moveOthers = null;

      if (!sameRowRight) {
        const maxW = SHEET.width - SHEET.gap - topPlaced.x;
        const maxH = SHEET.height - SHEET.gap - topPlaced.y;
        const scale = Math.min(maxW / meta.width, maxH / meta.height);
        const w = Math.min(maxW, Math.round(meta.width * scale));
        const h = Math.min(maxH, Math.round(meta.height * scale));
        if (w * h > best.area) best = { x: topPlaced.x, y: topPlaced.y, width: w, height: h, area: w * h };
      }

      if (others.length >= 1 && others.length <= 4) {
        const rows = others.length;
        const maxColH = Math.floor((SHEET.height - SHEET.gap * (rows + 1)) / rows);
        const capH = rows === 1 ? 420 : 560;
        const iconH = Math.max(SHEET.min_height, Math.min(capH, maxColH));
        const totalColH = rows * iconH + (rows - 1) * SHEET.gap;
        const startY = Math.round((SHEET.height - totalColH) / 2);
        const colPlaced = [];
        let colW = 0;
        for (let i = 0; i < others.length; i++) {
          const op = others[i];
          const w = Math.round(iconH * (op.width / op.height));
          colW = Math.max(colW, w);
          colPlaced.push({ key: op.key, x: SHEET.gap, y: startY + i * (iconH + SHEET.gap), width: w, height: iconH });
        }
        const candX = SHEET.gap + colW + SHEET.gap;
        const maxW = SHEET.width - SHEET.gap - candX;
        const maxH = SHEET.height - 2 * SHEET.gap;
        if (maxW > 0 && maxH > 0) {
          const scale = Math.min(maxW / meta.width, maxH / meta.height);
          const w = Math.min(maxW, Math.round(meta.width * scale));
          const h = Math.min(maxH, Math.round(meta.height * scale));
          if (w * h > best.area) {
            best = { x: candX, y: Math.round((SHEET.height - h) / 2), width: w, height: h, area: w * h };
            moveOthers = colPlaced;
          }
        }
      }

      if (best.area > topPlaced.width * topPlaced.height) {
        if (moveOthers) {
          for (const mp of moveOthers) {
            const target = rendered.placed.find(p => p.key === mp.key);
            if (target) Object.assign(target, mp);
          }
        }
        topPlaced.x = best.x;
        topPlaced.y = best.y;
        topPlaced.width = best.width;
        topPlaced.height = best.height;
        const layers = [];
        for (const p of rendered.placed) {
          const src = items.find(it => it.key === p.key);
          layers.push({ input: await sharp(src.bytes).resize(p.width, p.height, { fit: 'contain', background: '#fff' }).png().toBuffer(), left: p.x, top: p.y });
        }
        rendered.bytes = await sharp({ create: { width: SHEET.width, height: SHEET.height, channels: 3, background: '#fff' } }).composite(layers).png().toBuffer();
      }
    }
  }
  return { ...rendered, kind: 'location' };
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
