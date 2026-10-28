import sharp from 'sharp';
import { fitText, svgText } from './text.js';
import { GUIDE_LINE, guideBytes } from './guides.js';
import { subtractDialogue } from '../prompts/presets.js';

// Program-built layout sheets (04 Storyboard + Comic page, 12 MEDIA WIRING BOARD · 6 TIME POINTS). Image 1 of a storyboard
// generation, the CELL GUIDE: white with black lines, cells known, each cell holding its number, that time point's verbatim
// evidence source text (EJ, 2026-10-26: it pins each scene to its cell) and its graph details, centered and auto-fit (less text =
// bigger print, floor 6 px). The grid sets the generation's resolution and cell boxes, so the dissection is clean. A storyboard and a
// frame redo are written on the shared guide of guides.js (the same grid bytes for every project); a comic page on the panel grid
// guide of its panel count.
export const SHOT_LAYOUT = Object.freeze({ cols: 3, rows: 2, width: 3024, height: 1296 });
// Redo one frame, B REGENERATE: the same treatment for ONE cell, 16:9, at the size a dissected frame has.
export const SINGLE_LAYOUT = Object.freeze({ cols: 1, rows: 1, width: 1008, height: 567 });
// A comic page's panel layout sheet: 2:3, cells in reading order, fewer panels when there are fewer time points.
export const PANEL_PAGE = Object.freeze({ width: 1024, height: 1536 });
const LINE = GUIDE_LINE, PAD = 0.08;

const list = v => (Array.isArray(v) ? v : v ? [v] : []).map(x => String(x).trim()).filter(Boolean);
// A time point's cell, one paragraph each (TIME POINT form, 01 §5): number, location, time of day, cast, props, action, verbatim source.
// Dialogue rides in the prompt only.
export function cellParagraphs(tp, number) {
  const act = tp.action ? (subtractDialogue(tp.action, tp.dialogue) || String(tp.action).trim()) : '';
  const src = tp.source ? (subtractDialogue(tp.source, tp.dialogue) || String(tp.source).trim()) : '';
  return [
    number + (tp.time_point ? ' · ' + tp.time_point : ''),
    tp.location ? 'LOCATION: ' + tp.location : '',
    tp.time_of_day ? 'TIME OF DAY: ' + tp.time_of_day : '',
    list(tp.cast).length ? 'CAST: ' + list(tp.cast).join(', ') : '',
    list(tp.props).length ? 'PROPS: ' + list(tp.props).join(', ') : '',
    act ? 'ACTION: ' + act : '',
    // Last, so a crowded cell loses the end of the source, never the action (blind audit).
    src ? 'SOURCE: ' + src : '',
  ].filter(Boolean);
}

// The geometry and fitted text of every cell, before any pixels: what the tests and the board read.
export function layoutCells(timePoints, { cols, rows, width, height }) {
  const cw = width / cols, ch = height / rows;
  return Array.from({ length: cols * rows }, (_, i) => {
    const x = Math.round((i % cols) * cw), y = Math.round(Math.floor(i / cols) * ch);
    const w = Math.round(((i % cols) + 1) * cw) - x, h = Math.round((Math.floor(i / cols) + 1) * ch) - y;
    const tp = timePoints[i];
    const inner = { width: w * (1 - 2 * PAD), height: h * (1 - 2 * PAD) };
    const fit = tp ? fitText(cellParagraphs(tp, i + 1), { ...inner, max: Math.floor(h / 6) }) : null;
    return { index: i, x, y, width: w, height: h, time_point: tp?.time_point ?? null, ...(fit ? { font_size: fit.font_size, lines: fit.lines, overflow: fit.overflow } : {}) };
  });
}

export async function layoutSheet(timePoints, grid, guide = null) {
  if (!Array.isArray(timePoints) || !timePoints.length || timePoints.length > grid.cols * grid.rows) throw Object.assign(Error('invalid_layout'), { status: 400 });
  const cells = layoutCells(timePoints, grid);
  let text = '';
  for (const c of cells) if (c.lines) text += svgText({ font_size: c.font_size, lines: c.lines }, { x: c.x + c.width * PAD, y: c.y + c.height * PAD, width: c.width * (1 - 2 * PAD), height: c.height * (1 - 2 * PAD) });
  const open = '<svg xmlns="http://www.w3.org/2000/svg" width="' + grid.width + '" height="' + grid.height + '">';
  let bytes;
  if (guide) bytes = await sharp(await guideBytes(guide)).composite([{ input: Buffer.from(open + text + '</svg>'), top: 0, left: 0 }]).png().toBuffer();
  else {
    let svg = open + '<rect width="100%" height="100%" fill="#fff"/>';
    for (const c of cells) svg += '<rect x="' + (c.x + LINE / 2) + '" y="' + (c.y + LINE / 2) + '" width="' + (c.width - LINE) + '" height="' + (c.height - LINE) + '" fill="none" stroke="#000" stroke-width="' + LINE + '"/>';
    bytes = await sharp(Buffer.from(svg + text + '</svg>')).png().toBuffer();
  }
  return { bytes, mime_type: 'image/png', width: grid.width, height: grid.height, cells };
}

export const shotLayoutSheet = timePoints => layoutSheet(timePoints, SHOT_LAYOUT, 'storyboard_grid');
export const singleCellSheet = timePoint => layoutSheet([timePoint], SINGLE_LAYOUT, 'storyboard_single');
export const panelGrid = n => (n <= 1 ? { cols: 1, rows: 1 } : { cols: 2, rows: Math.ceil(n / 2) });
export const panelLayoutSheet = timePoints => { const g = panelGrid(timePoints.length); return layoutSheet(timePoints, { ...PANEL_PAGE, ...g }, 'comic_page_' + g.cols * g.rows); };
