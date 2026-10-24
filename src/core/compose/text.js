// Text for program-built images (shot layout sheet, director board). Deterministic: a monospace face, so a line's width is
// known from its length, and the largest size that fits is found by search. Less text = bigger print, more text = smaller,
// never below the floor (04 Storyboard: floor 6 px). Text that still does not fit at the floor is cut with an ellipsis and
// reported as overflow, never shrunk further.
export const FONT = "'DejaVu Sans Mono', Consolas, 'Courier New', monospace";
export const CHAR_WIDTH = 0.6, LINE_HEIGHT = 1.25, TEXT_FLOOR = 6;

const escape = s => String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&apos;' }[c]));
const clean = s => String(s ?? '').replace(/[\x00-\x1f]+/g, ' ').replace(/\s+/g, ' ').trim();

// Word wrap at a column count; a word longer than a line is broken.
export function wrap(text, columns) {
  const lines = [];
  let line = '';
  for (let word of clean(text).split(' ').filter(Boolean)) {
    while (word.length > columns) {
      if (line) { lines.push(line); line = ''; }
      lines.push(word.slice(0, columns)); word = word.slice(columns);
    }
    if (!word) continue;
    if (!line) line = word;
    else if (line.length + 1 + word.length <= columns) line += ' ' + word;
    else { lines.push(line); line = word; }
  }
  if (line) lines.push(line);
  return lines;
}

const layoutAt = (paragraphs, size, width) => {
  const columns = Math.max(1, Math.floor(width / (size * CHAR_WIDTH)));
  return paragraphs.flatMap(p => wrap(p, columns));
};

// The largest whole-pixel size (max down to floor) at which every paragraph fits the box.
export function fitText(paragraphs, { width, height, max = 96, floor = TEXT_FLOOR }) {
  const paras = paragraphs.map(clean).filter(Boolean);
  if (!paras.length) return { font_size: max, lines: [], overflow: false };
  for (let size = Math.max(floor, Math.floor(max)); size >= floor; size--) {
    const lines = layoutAt(paras, size, width);
    if (lines.length * size * LINE_HEIGHT <= height) return { font_size: size, lines, overflow: false };
  }
  const lines = layoutAt(paras, floor, width);
  const keep = Math.max(1, Math.floor(height / (floor * LINE_HEIGHT)));
  const cut = lines.slice(0, keep);
  const columns = Math.max(1, Math.floor(width / (floor * CHAR_WIDTH)));
  cut[cut.length - 1] = cut[cut.length - 1].slice(0, Math.max(0, columns - 1)) + '…';
  return { font_size: floor, lines: cut, overflow: true };
}

// SVG <text> for a fitted block inside a box: centered both ways, or left/top aligned.
export function svgText(fit, { x, y, width, height, align = 'center', color = '#000', weight = 'normal' }) {
  if (!fit.lines.length) return '';
  const lh = fit.font_size * LINE_HEIGHT;
  const top = align === 'center' ? y + (height - fit.lines.length * lh) / 2 : y;
  const anchor = align === 'center' ? 'middle' : 'start';
  const tx = align === 'center' ? x + width / 2 : x;
  return fit.lines.map((line, i) => '<text x="' + tx.toFixed(1) + '" y="' + (top + i * lh + fit.font_size).toFixed(1) + '" font-family="' + escape(FONT) +
    '" font-size="' + fit.font_size + '" font-weight="' + weight + '" fill="' + color + '" text-anchor="' + anchor + '" xml:space="preserve">' + escape(line) + '</text>').join('');
}
