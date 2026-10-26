import sharp from 'sharp';
import { fitText, svgText } from './text.js';

// Program-built layout sheets (04 Storyboard + Comic page, 12 MEDIA WIRING BOARD · 6 TIME POINTS). Image 1 of a storyboard
// generation, the CELL GUIDE: white with black lines, cells known, each cell holding its number, that time point's verbatim
// evidence source text (EJ, 2026-10-26: it pins each scene to its cell) and its graph details, centered and auto-fit (less text =
// bigger print, floor 6 px). The grid sets the generation's resolution and cell boxes, so the dissection is clean.
export const SHOT_LAYOUT = Object.freeze({ cols: 3, rows: 2, width: 3024, height: 1296 });
// Redo one frame, B REGENERATE: the same treatment for ONE cell, 16:9, at the size a dissected frame has.
export const SINGLE_LAYOUT = Object.freeze({ cols: 1, rows: 1, width: 1008, height: 567 });
// A comic page's panel layout sheet: 2:3, cells in reading order, fewer panels when there are fewer time points.
export const PANEL_PAGE = Object.freeze({ width: 1024, height: 1536 });
const LINE = 4, PAD = 0.08;

const list = v => (Array.isArray(v) ? v : v ? [v] : []).map(x => String(x).trim()).filter(Boolean);
// A time point's cell, one paragraph each (TIME POINT form, 01 §5): number, location, time of day, cast, props, action, verbatim source.
// Dialogue rides in the prompt only.
export function cellParagraphs(tp, number) {
  return [
    number + (tp.time_point ? ' · ' + tp.time_point : ''),
    tp.location ? 'LOCATION: ' + tp.location : '',
    tp.time_of_day ? 'TIME OF DAY: ' + tp.time_of_day : '',
    list(tp.cast).length ? 'CAST: ' + list(tp.cast).join(', ') : '',
    list(tp.props).length ? 'PROPS: ' + list(tp.props).join(', ') : '',
    tp.action ? 'ACTION: ' + tp.action : '',
    // Last, so a crowded cell loses the end of the source, never the action (blind audit).
    tp.source ? 'SOURCE: ' + String(tp.source).trim() : '',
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

export async function layoutSheet(timePoints, grid) {
  if (!Array.isArray(timePoints) || !timePoints.length || timePoints.length > grid.cols * grid.rows) throw Object.assign(Error('invalid_layout'), { status: 400 });
  const cells = layoutCells(timePoints, grid);
  let svg = '<svg xmlns="http://www.w3.org/2000/svg" width="' + grid.width + '" height="' + grid.height + '"><rect width="100%" height="100%" fill="#fff"/>';
  for (const c of cells) {
    svg += '<rect x="' + (c.x + LINE / 2) + '" y="' + (c.y + LINE / 2) + '" width="' + (c.width - LINE) + '" height="' + (c.height - LINE) + '" fill="none" stroke="#000" stroke-width="' + LINE + '"/>';
    if (c.lines) svg += svgText({ font_size: c.font_size, lines: c.lines }, { x: c.x + c.width * PAD, y: c.y + c.height * PAD, width: c.width * (1 - 2 * PAD), height: c.height * (1 - 2 * PAD) });
  }
  svg += '</svg>';
  const bytes = await sharp(Buffer.from(svg)).png().toBuffer();
  return { bytes, mime_type: 'image/png', width: grid.width, height: grid.height, cells };
}

export const shotLayoutSheet = timePoints => layoutSheet(timePoints, SHOT_LAYOUT);
export const singleCellSheet = timePoint => layoutSheet([timePoint], SINGLE_LAYOUT);
export const panelGrid = n => (n <= 1 ? { cols: 1, rows: 1 } : { cols: 2, rows: Math.ceil(n / 2) });
export const panelLayoutSheet = timePoints => layoutSheet(timePoints, { ...PANEL_PAGE, ...panelGrid(timePoints.length) });
