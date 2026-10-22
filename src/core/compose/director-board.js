import sharp from 'sharp';
import { fitText, svgText } from './text.js';

// DIRECTOR BOARD (04, 12 D3 · DIRECTOR BOARD TEMPLATE 5040×2160, exact px, 21:9). Composed by the program, never generated,
// so its text is always exact. Internal only: the person sees the six frames, never this board; it is the first input of the
// board's video clip. Read order 1 → 2 → 3, then 4 → 5 → 6.
export const BOARD = Object.freeze({
  width: 5040, height: 2160,
  frame: { w: 1088, h: 612 }, frame_x: [56, 1200, 2344], frame_y: [56, 1108], band: 420,
  sidebar: { x: 3544, w: 1479 },
  // Cast area 1479 × 1274 at the top of the sidebar; the location top-down 1419 × 798 (16:9) under it, centered.
  cast: { x: 3544, y: 56, w: 1479, h: 1274 },
  location: { x: 3574, y: 1346, w: 1419, h: 798 },
  max_cast: 18,
});
export const frameRect = i => ({ x: BOARD.frame_x[i % 3], y: BOARD.frame_y[Math.floor(i / 3)], width: BOARD.frame.w, height: BOARD.frame.h });
export const bandRect = i => { const f = frameRect(i); return { x: f.x, y: f.y + f.height, width: f.width, height: BOARD.band }; };

const r = (x, y, width, height) => ({ x, y, width, height });
const GAP = 3;
// Sidebar cast tiers (12 SIDEBAR CAST TIERS, board decisions in 11): the program picks the layout from how many cast are in
// the board, billing order left → right, top → bottom. Rects are relative to the cast area.
//   1      OPTION 2 (LOCKED): A B C across (391×696 · 391×696 · 695²), D eyes 1479×386, E head trio ~490×190 each
//   2      two stacked full sheets 1132×637
//   3–5    one vertical column card per cast (front+back, icon, eyes, head trio), 491 / 367 / 293 wide, centered vertically
//   6      2×3 full sheets 738×415
//   7–9    front + back (A + B) 234×416 in a 6 × 3 slot grid, 3 px gaps
//   10–18  front only, one slot each; empty slots stay empty
export function castSidebarLayout(n) {
  const out = [];
  const put = (cast, piece, rect) => out.push({ cast, piece, ...rect });
  if (n <= 0) return out;
  if (n === 1) {
    put(0, 'front', r(0, 0, 391, 696)); put(0, 'back', r(392, 0, 391, 696)); put(0, 'icon', r(784, 0, 695, 695));
    put(0, 'eyes', r(0, 697, 1479, 386));
    [0, 494, 988].forEach((x, k) => put(0, 'strip_' + (k + 1), r(x, 1084, 490, 190)));
  } else if (n === 2) {
    put(0, 'sheet', r(173, 0, 1132, 637)); put(1, 'sheet', r(173, 637, 1132, 637));
  } else if (n <= 5) {
    const w = { 3: 491, 4: 367, 5: 293 }[n];
    const fw = Math.floor((w - GAP) / 2), fh = Math.round(fw * 16 / 9), eh = Math.round(w * 197 / 752);
    const h = fh + GAP + w + GAP + eh + GAP + eh, total = n * w + (n - 1) * GAP;
    const x0 = Math.floor((BOARD.cast.w - total) / 2), y0 = Math.floor((BOARD.cast.h - h) / 2);
    for (let c = 0; c < n; c++) {
      const x = x0 + c * (w + GAP);
      put(c, 'front', r(x, y0, fw, fh)); put(c, 'back', r(x + fw + GAP, y0, fw, fh));
      put(c, 'icon', r(x, y0 + fh + GAP, w, w));
      put(c, 'eyes', r(x, y0 + fh + GAP + w + GAP, w, eh));
      put(c, 'strip', r(x, y0 + fh + GAP + w + GAP + eh + GAP, w, eh));
    }
  } else if (n === 6) {
    const y0 = Math.floor((BOARD.cast.h - (3 * 415 + 2 * GAP)) / 2);
    for (let c = 0; c < 6; c++) put(c, 'sheet', r((c % 2) * (738 + GAP), y0 + Math.floor(c / 2) * (415 + GAP), 738, 415));
  } else {
    // 18 slots of 234 × 416 (9:16), 6 across × 3 down, 3 px gaps, centered: 7–9 cast take two (A + B), 10–18 one (A).
    const x0 = Math.floor((BOARD.cast.w - (6 * 234 + 5 * GAP)) / 2), y0 = Math.floor((BOARD.cast.h - (3 * 416 + 2 * GAP)) / 2);
    const slot = s => r(x0 + (s % 6) * (234 + GAP), y0 + Math.floor(s / 6) * (416 + GAP), 234, 416);
    const shown = Math.min(n, BOARD.max_cast);
    for (let c = 0; c < shown; c++) {
      if (n <= 9) { put(c, 'front', slot(2 * c)); put(c, 'back', slot(2 * c + 1)); } else put(c, 'front', slot(c));
    }
  }
  return out;
}

// The text band under a frame: dialogue (speaker and line), the verbatim source of that time point, the time point.
export function bandParagraphs(tp) {
  return [
    ...(tp.dialogue || []).map(d => (d.speaker ? String(d.speaker).toUpperCase() + ': ' : '') + '"' + d.line + '"'),
    tp.verbatim ? 'SOURCE (verbatim, this time point): ' + tp.verbatim : '',
    'time point ' + tp.time_point + ' · 5 s',
  ].filter(Boolean);
}

const piece = async (cast, name) => {
  const im = cast.images || {};
  if (name.startsWith('strip_')) {
    // The head trio strip, cut in three for E1 · E2 · E3.
    if (!im.strip) return null;
    const m = await sharp(im.strip).metadata(), k = Number(name.slice(6)) - 1, w = Math.floor(m.width / 3);
    return sharp(im.strip).extract({ left: k * w, top: 0, width: w, height: m.height }).png().toBuffer();
  }
  return im[name] || null;
};
const fitInto = (bytes, w, h) => sharp(bytes).resize(w, h, { fit: 'contain', background: '#fff' }).png().toBuffer();

// frames: up to six { image (any size, upscaled to 1088×612), time_point, verbatim, dialogue:[{speaker, line}] } in board
// order. cast: [{ node, name, images: { front, back, icon, eyes, strip, sheet } }] in billing order. location: top-down bytes.
export async function composeDirectorBoard({ frames, cast = [], location = null }) {
  if (!Array.isArray(frames) || !frames.length || frames.length > 6) throw Object.assign(Error('invalid_board'), { status: 400 });
  const layers = [];
  let svg = '<svg xmlns="http://www.w3.org/2000/svg" width="' + BOARD.width + '" height="' + BOARD.height + '">';
  for (const [i, f] of frames.entries()) {
    const fr = frameRect(i), band = bandRect(i);
    if (f.image) layers.push({ input: await sharp(f.image).resize(fr.width, fr.height, { fit: 'fill' }).png().toBuffer(), left: fr.x, top: fr.y });
    svg += '<rect x="' + fr.x + '" y="' + fr.y + '" width="64" height="64" fill="#000"/>' + svgText({ font_size: 44, lines: [String(i + 1)] }, { x: fr.x, y: fr.y, width: 64, height: 64, color: '#fff', weight: 'bold' });
    const inner = { x: band.x + 12, y: band.y + 12, width: band.width - 24, height: band.height - 24 };
    svg += svgText(fitText(bandParagraphs(f), { width: inner.width, height: inner.height, max: 40 }), { ...inner, align: 'left' });
  }
  svg += '</svg>';
  const shown = cast.slice(0, BOARD.max_cast);
  for (const p of castSidebarLayout(shown.length)) {
    const bytes = await piece(shown[p.cast], p.piece);
    if (bytes) layers.push({ input: await fitInto(bytes, p.width, p.height), left: BOARD.cast.x + p.x, top: BOARD.cast.y + p.y });
  }
  if (location) layers.push({ input: await fitInto(location, BOARD.location.w, BOARD.location.h), left: BOARD.location.x, top: BOARD.location.y });
  layers.push({ input: Buffer.from(svg), left: 0, top: 0 });
  const bytes = await sharp({ create: { width: BOARD.width, height: BOARD.height, channels: 3, background: '#fff' } }).composite(layers).png().toBuffer();
  return { bytes, mime_type: 'image/png', width: BOARD.width, height: BOARD.height, frames: frames.length, cast: shown.map(c => c.node), dropped_cast: cast.slice(BOARD.max_cast).map(c => c.node) };
}
