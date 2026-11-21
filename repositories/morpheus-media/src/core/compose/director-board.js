import { subtractDialogue } from '../prompts/presets.js';
import sharp from 'sharp';
import { fitText, svgText } from './text.js';
import { BOARD_MAX_FRAMES, BOARD_MIN_FRAMES } from '../execution/routes.js';

// DIRECTOR BOARD (04, 12 D3 · DIRECTOR BOARD TEMPLATE 5040×2160, exact px, 21:9). Composed by the program, never generated,
// so its text is always exact. Visible like any other media (board-policy.js): composed from the board's kept frames (1 to 6) and shown with
// its video prompt; it is also the first input of the board's video clip. Up to 4 frames: read order 1 → 2, then 3 → 4 (2×2; Nik 2026-10-31), the two columns centered in the left area (0..3544).
// Up to four 16:9 frames of 1568 × 882 (the stored 1088 × 612 frame is resized to it), a 150 px text band under each, 32 px margins and gaps.
export const BOARD = Object.freeze({
  width: 5040, height: 2160,
  frame: { w: 1568, h: 882 }, frame_x: [188, 1788], frame_y: [32, 1096], band: 150, band_pad: 12, band_text_max: 28,
  sidebar: { x: 3544, w: 1479 },
  // Cast area 1479 × 1274 at the top of the sidebar; the location top-down 1419 × 798 (16:9) under it, centered.
  cast: { x: 3544, y: 56, w: 1479, h: 1274 },
  location: { x: 3574, y: 1346, w: 1419, h: 798 },
  max_cast: 18,
});
// A board of 5 or 6 frames (a board holds 1 to 6): three columns of 1104 × 621 (16:9) in two rows, centered in the same left area,
// each with the same 150 px text band; 1 to 4 frames keep the 2 × 2 geometry above.
export const BOARD_SIX = Object.freeze({ frame: { w: 1104, h: 621 }, frame_x: [84, 1220, 2356], frame_y: [293, 1096] });
export const frameRect = (i, n = 4) => (n > 4
  ? { x: BOARD_SIX.frame_x[i % 3], y: BOARD_SIX.frame_y[Math.floor(i / 3)], width: BOARD_SIX.frame.w, height: BOARD_SIX.frame.h }
  : { x: BOARD.frame_x[i % 2], y: BOARD.frame_y[Math.floor(i / 2)], width: BOARD.frame.w, height: BOARD.frame.h });
export const bandRect = (i, n = 4) => { const f = frameRect(i, n); return { x: f.x, y: f.y + f.height, width: f.width, height: BOARD.band }; };

const r = (x, y, width, height) => ({ x, y, width, height });
const GAP = 3;
// Sidebar cast tiers (Figma 413:2401, sidebar cast tiers): the program picks the layout from how many cast are in the board,
// billing order left → right, top → bottom. Rects are relative to the cast area (1479 × 1274).
//   1      OPTION 2 (LOCKED): A B C across (391×696 · 391×696 · 695²), D eyes 1479×386, E head trio 490×190 each
//   2      two full sheets stacked, 1132×637 each, centered horizontally
//   3–5    one vertical column card per cast (front + back, icon, eyes, head trio), columns centered
//   6      full cast sheets in a 2 × 3 grid, 738×415 each, 3 px gaps, centered vertically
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
    for (let c = 0; c < 2; c++) put(c, 'sheet', r(Math.floor((BOARD.cast.w - 1132) / 2), c * 637, 1132, 637));
  } else if (n <= 5) {
    const W = Math.floor((BOARD.cast.w - (n - 1) * GAP) / n), fw = Math.floor((W - GAP) / 2), fh = Math.round(fw * 16 / 9);
    const eh = Math.round(W * 386 / 1479), sw = Math.floor((W - 2 * GAP) / 3), sh = Math.round(sw * 0.75);
    const cardH = fh + GAP + W + GAP + eh + GAP + sh;
    const x0 = Math.floor((BOARD.cast.w - (n * W + (n - 1) * GAP)) / 2), y0 = Math.floor((BOARD.cast.h - cardH) / 2);
    for (let c = 0; c < n; c++) {
      const x = x0 + c * (W + GAP); let y = y0;
      put(c, 'front', r(x, y, fw, fh)); put(c, 'back', r(x + fw + GAP, y, fw, fh)); y += fh + GAP;
      put(c, 'icon', r(x, y, W, W)); y += W + GAP;
      put(c, 'eyes', r(x, y, W, eh)); y += eh + GAP;
      for (let k = 0; k < 3; k++) put(c, 'strip_' + (k + 1), r(x + k * (sw + GAP), y, sw, sh));
    }
  } else if (n === 6) {
    const y0 = Math.floor((BOARD.cast.h - (3 * 415 + 2 * GAP)) / 2);
    for (let c = 0; c < n; c++) put(c, 'sheet', r((c % 2) * (738 + GAP), y0 + Math.floor(c / 2) * (415 + GAP), 738, 415));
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

// The text band under a frame: action, dialogue (speaker and line), and clean source text.
// Stripped of 'time point' and 'SOURCE (verbatim, this time point):' boilerplate per Nik directive.
export function bandParagraphs(tp) {
  const act = tp.action ? String(tp.action).trim() : '';
  const dlg = (tp.dialogue || []).map(d => (d.speaker ? String(d.speaker).toUpperCase() + ': ' : '') + '"' + d.line + '"');
  const fullSrc = tp.verbatim ? String(tp.verbatim).trim() : (tp.source ? String(tp.source).trim() : '');
  const rawSrc = (tp.dialogue || []).length ? subtractDialogue(fullSrc, tp.dialogue) : fullSrc;
  const norm = s => s.toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim();
  const said = new Set(norm(act).split(' '));
  const srcWords = norm(rawSrc).split(' ').filter(Boolean);
  const src = rawSrc && act && srcWords.filter(w => said.has(w)).length >= srcWords.length * 0.8 ? '' : rawSrc;
  return [
    act,
    ...dlg,
    src,
  ].filter(Boolean);
}

const piece = async (cast, name) => {
  const im = cast.images || {};
  if (name === 'sheet') {
    return im.sheet || im.icon || im.front || null;
  }
  if (name.startsWith('strip_')) {
    // The head trio strip, cut in three for E1 · E2 · E3.
    if (!im.strip) return null;
    const m = await sharp(im.strip).metadata(), k = Number(name.slice(6)) - 1, w = Math.floor(m.width / 3);
    return sharp(im.strip).extract({ left: k * w, top: 0, width: w, height: m.height }).png().toBuffer();
  }
  return im[name] || null;
};
const fitInto = (bytes, w, h) => sharp(bytes).resize(w, h, { fit: 'contain', background: '#fff' }).png().toBuffer();

// frames: 1 to 6 { image (any size, resized to the board frame), time_point, verbatim, dialogue:[{speaker, line}] } in board
// order. cast: [{ node, name, images: { front, back, icon, eyes, strip, sheet } }] in billing order. location: top-down bytes.
export async function composeDirectorBoard({ frames, cast = [], location = null }) {
  if (!Array.isArray(frames) || frames.length < BOARD_MIN_FRAMES || frames.length > BOARD_MAX_FRAMES) throw Object.assign(Error('invalid_board'), { status: 400 });
  const layers = [];
  let svg = '<svg xmlns="http://www.w3.org/2000/svg" width="' + BOARD.width + '" height="' + BOARD.height + '">';
  for (const [i, f] of frames.entries()) {
    const fr = frameRect(i, frames.length), band = bandRect(i, frames.length);
    if (f.image) layers.push({ input: await sharp(f.image).resize(fr.width, fr.height, { fit: 'fill' }).png().toBuffer(), left: fr.x, top: fr.y });
    svg += '<rect x="' + fr.x + '" y="' + fr.y + '" width="64" height="64" fill="#000"/>' + svgText({ font_size: 44, lines: [String(i + 1)] }, { x: fr.x, y: fr.y, width: 64, height: 64, color: '#fff', weight: 'bold' });
    const pad = BOARD.band_pad, inner = { x: band.x + pad, y: band.y + pad, width: band.width - 2 * pad, height: band.height - 2 * pad };
    svg += svgText(fitText(bandParagraphs(f), { width: inner.width, height: inner.height, max: BOARD.band_text_max }), { ...inner, align: 'left' });
  }
  svg += '</svg>';
  const shown = cast.slice(0, BOARD.max_cast);
  const castParts = castSidebarLayout(shown.length);
  let usedCastBottom = BOARD.cast.y;
  for (const p of castParts) {
    const bytes = await piece(shown[p.cast], p.piece);
    if (bytes) {
      layers.push({ input: await fitInto(bytes, p.width, p.height), left: BOARD.cast.x + p.x, top: BOARD.cast.y + p.y });
      usedCastBottom = Math.max(usedCastBottom, BOARD.cast.y + p.y + p.height);
    }
  }
  if (location) {
    const locTop = castParts.length ? Math.min(BOARD.location.y, usedCastBottom + 16) : BOARD.cast.y;
    const availH = BOARD.height - 16 - locTop;
    const locW = availH > BOARD.location.h ? BOARD.sidebar.w : BOARD.location.w;
    const locX = availH > BOARD.location.h ? BOARD.sidebar.x : BOARD.location.x;
    const locH = Math.max(BOARD.location.h, availH);
    layers.push({ input: await fitInto(location, locW, locH), left: locX, top: locTop });
  }
  layers.push({ input: Buffer.from(svg), left: 0, top: 0 });
  const bytes = await sharp({ create: { width: BOARD.width, height: BOARD.height, channels: 3, background: '#fff' } }).composite(layers).png().toBuffer();
  return { bytes, mime_type: 'image/png', width: BOARD.width, height: BOARD.height, frames: frames.length, cast: shown.map(c => c.node), dropped_cast: cast.slice(BOARD.max_cast).map(c => c.node) };
}
