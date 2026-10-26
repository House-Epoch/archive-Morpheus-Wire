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

/**
 * Six cells from the given pictures (the first is the chosen one; fewer than six are repeated in order), each cropped to its cell
 * around what draws the eye, then the band. Returns a PNG.
 */
export async function composeStyleSheet(pictures, { width = SHEET_SIZE.width, height = SHEET_SIZE.height } = {}) {
  const given = (pictures ?? []).filter(b => b && b.length);
  if (!given.length) throw new Error('no_pictures');
  const cw = Math.floor((width - GAP * (COLS + 1)) / COLS), ch = Math.floor((height - GAP * (ROWS + 1)) / ROWS);
  const cells = await Promise.all(Array.from({ length: CELLS }, async (_, i) => ({
    input: await sharp(given[i % given.length]).rotate().resize(cw, ch, { fit: 'cover', position: sharp.strategy.attention }).png().toBuffer(),
    left: GAP + (i % COLS) * (cw + GAP),
    top: GAP + Math.floor(i / COLS) * (ch + GAP),
  })));
  return sharp({ create: { width, height, channels: 3, background: '#0b0b0b' } })
    .composite([...cells, { input: Buffer.from(styleBand(width, height)), left: 0, top: 0 }])
    .png().toBuffer();
}
