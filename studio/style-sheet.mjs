// The style reference sheet (EJ 2026-10-26; morpheus-media-style and the earlier style moodboard): one look across six cells in a
// 16:9 grid, stamped through the middle on the diagonal with large yellow STYLE REFERENCE text on a black band, so no model takes it
// for content. Every later picture borrows its palette, light and texture from it.
import sharp from 'sharp';

export const SHEET_SIZE = { width: 1920, height: 1080 };
const COLS = 3, ROWS = 2, CELLS = COLS * ROWS, GAP = 8;

/** The band and its text, corner to corner through the middle of a width x height sheet (an SVG overlay). */
export function styleBand(width, height) {
  const angle = -Math.atan2(height, width) * 180 / Math.PI;
  const band = Math.round(height * 0.16), font = Math.round(band * 0.6);
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}"><g transform="rotate(${angle.toFixed(2)} ${width / 2} ${height / 2})">`
    + `<rect x="${-width}" y="${height / 2 - band / 2}" width="${width * 3}" height="${band}" fill="#000"/>`
    + `<text x="${width / 2}" y="${height / 2}" text-anchor="middle" dominant-baseline="central" font-family="Arial,DejaVu Sans,sans-serif" `
    + `font-size="${font}" font-weight="bold" letter-spacing="${Math.round(font * 0.06)}" fill="#ffd400">STYLE REFERENCE</text></g></svg>`;
}

// The grid for the pictures there are, so none is repeated (loop 8: one style picture filled all six cells): 1 full, 2 side by side,
// 3 in a row, 4 as 2x2, 5 or more as 3x2 (the sixth cell repeats the first only when there are five).
const GRID = n => (n <= 1 ? [1, 1] : n === 2 ? [2, 1] : n === 3 ? [3, 1] : n === 4 ? [2, 2] : [COLS, ROWS]);

/**
 * Up to six cells from the given pictures (the first is the chosen one), each cropped to its cell around what draws the eye, then
 * the band. Returns a PNG.
 */
export async function composeStyleSheet(pictures, { width = SHEET_SIZE.width, height = SHEET_SIZE.height } = {}) {
  const given = (pictures ?? []).filter(b => b && b.length).slice(0, CELLS);
  if (!given.length) throw new Error('no_pictures');
  const [cols, rows] = GRID(given.length);
  const cw = Math.floor((width - GAP * (cols + 1)) / cols), ch = Math.floor((height - GAP * (rows + 1)) / rows);
  const cells = await Promise.all(Array.from({ length: cols * rows }, async (_, i) => ({
    input: await sharp(given[i % given.length]).rotate().resize(cw, ch, { fit: 'cover', position: sharp.strategy.attention }).png().toBuffer(),
    left: GAP + (i % cols) * (cw + GAP),
    top: GAP + Math.floor(i / cols) * (ch + GAP),
  })));
  return sharp({ create: { width, height, channels: 3, background: '#0b0b0b' } })
    .composite([...cells, { input: Buffer.from(styleBand(width, height)), left: 0, top: 0 }])
    .png().toBuffer();
}
