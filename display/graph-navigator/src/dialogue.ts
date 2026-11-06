// Dialogue in story order (Nik 2026-11-06). Pure rules, no Pixi or DOM, so node tests cover them.
//
// - Every line of dialogue is numbered in story order: by its time point first, then by its place among that time point's lines
//   (the number its id ends with, e.g. dialogue_time_point_0015_2 is the second line of time point 15).
// - Consecutive lines are chained by a light link, so reading the bubbles first to last follows the story.
// - A bubble is a 4:1 card with the area its tier size gives it (sizing.ts areaBox), so it reads wide and short while never
//   taking more of the screen than a character. Its text is a fixed 12 px; a line that does not fit in the lines the card holds
//   ends with an ellipsis, and the full line stays in the details panel.
import { areaBox } from './sizing.ts';

export interface DialogueLine { id: string; tp: number }

/** A line's place among its time point's lines: the number its id ends with, else none (after the numbered lines). */
export const lineSeq = (id: string) => { const m = /_(\d+)$/.exec(id); return m ? Number(m[1]) : Infinity; };

/** The lines in story order: time point, then the line's place in it, then id. Lines with no time point (tp < 0) come last. */
export function dialogueOrder<T extends DialogueLine>(lines: readonly T[]): T[] {
  const at = (t: number) => t < 0 || !Number.isFinite(t) ? Infinity : t;
  return [...lines].sort((a, b) => at(a.tp) - at(b.tp) || lineSeq(a.id) - lineSeq(b.id) || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0));
}

/** Each line's number in the story (1 = the first line spoken) and the line it follows, for the ordering link. */
export function dialogueChain<T extends DialogueLine>(lines: readonly T[]): { order: T[]; seq: Map<string, number>; prev: Map<string, string> } {
  const order = dialogueOrder(lines), seq = new Map<string, number>(), prev = new Map<string, string>();
  order.forEach((l, i) => { seq.set(l.id, i + 1); if (i) prev.set(l.id, order[i - 1].id); });
  return { order, seq, prev };
}

export const BUBBLE = {
  /** Width over height of a bubble card. */
  aspect: 4,
  /** On-screen font size of bubble text, px: the smallest size held for reading without a click. */
  font: 12,
  lineHeight: 15,
  /** Inner padding, px. */
  padX: 10, padY: 5,
  /** Most lines a card shows before the ellipsis; the bubble in focus grows to show more. */
  lines: 3, focusLines: 8,
  /** Below this inner width a bubble carries only its number: the text would be too narrow to read. */
  minTextWidth: 64,
  /** The widest a card grows to fill its slot: about 40 characters a line. */
  maxWidth: 280,
} as const;

/** A bubble card of rendered size `size`: 4:1, with the area of a circle of that radius. */
export const bubbleBox = (size: number) => areaBox(BUBBLE.aspect, size);
/** The size of a bubble card `width` px wide (the inverse of bubbleBox's width). */
export const bubbleSizeForWidth = (width: number) => Math.max(0, width) / Math.sqrt(Math.PI * BUBBLE.aspect);
/** How many lines of 12 px text a card of height `h` holds (0: only its number fits), at most BUBBLE.lines. */
export const bubbleLines = (box: { w: number; h: number }) =>
  box.w - BUBBLE.padX * 2 < BUBBLE.minTextWidth ? 0 : Math.max(0, Math.min(BUBBLE.lines, Math.floor((box.h - BUBBLE.padY * 2) / BUBBLE.lineHeight)));

export interface Card { id: string; tp: number; x: number; w: number; h: number }
/**
 * Where each bubble sits (the transcript): in story order, the lines of one time point form a column under that time point's x,
 * first line on top. A row takes as many columns as fit across the page; in it, each column sits as near its time point as it can
 * while staying after the column before it (left to right) and inside the page. Only a full row wraps, to a new row under it.
 * So reading the bubbles left to right, then top to bottom, follows the story, and no bubble ever covers another or leaves the
 * page sideways. `cards` must be in story order (dialogueOrder); `x` is the time point's position.
 */
export function flowCards(cards: readonly Card[], top: number, width: number, gap = 8, margin = 8): Map<string, { x: number; y: number }> {
  const out = new Map<string, { x: number; y: number }>();
  type Col = { tp: number; x: number; w: number; h: number; cards: Card[] };
  const cols: Col[] = [];
  for (const c of cards) {
    const last = cols[cols.length - 1];
    if (last && last.tp === c.tp) { last.cards.push(c); last.w = Math.max(last.w, c.w); last.h += gap + c.h; }
    else cols.push({ tp: c.tp, x: c.x, w: c.w, h: c.h, cards: [c] });
  }
  // rows: as many columns as fit across the page
  const rows: Col[][] = [];
  let used = Infinity;
  for (const col of cols) {
    if (used + gap + col.w > width - 2 * margin) { rows.push([col]); used = col.w; } else { rows[rows.length - 1].push(col); used += gap + col.w; }
  }
  let rowTop = top;
  for (const row of rows) {
    // forward: at its time point, or just after the column before it; back: inside the right edge, before the column after it
    const xs = row.map(c => c.x);
    for (let i = 0; i < row.length; i++) xs[i] = Math.max(xs[i], margin + row[i].w / 2, i ? xs[i - 1] + (row[i - 1].w + row[i].w) / 2 + gap : -Infinity);
    for (let i = row.length - 1; i >= 0; i--) xs[i] = Math.min(xs[i], width - margin - row[i].w / 2, i < row.length - 1 ? xs[i + 1] - (row[i + 1].w + row[i].w) / 2 - gap : Infinity);
    row.forEach((col, i) => { let y = rowTop; for (const c of col.cards) { out.set(c.id, { x: xs[i], y: y + c.h / 2 }); y += c.h + gap; } });
    rowTop += Math.max(...row.map(c => c.h)) + gap;
  }
  return out;
}

/**
 * The longest start of `text` that wraps into at most `maxLines` lines, ending with an ellipsis when cut. `lineCount` measures
 * how many lines a candidate wraps to at the bubble's width (the renderer's own text metrics).
 */
export function fitLines(text: string, maxLines: number, lineCount: (s: string) => number): string {
  const t = text.trim();
  if (lineCount(t) <= maxLines) return t;
  let lo = 0, hi = t.length;
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1;
    if (lineCount(t.slice(0, mid).trimEnd() + '…') <= maxLines) lo = mid; else hi = mid - 1;
  }
  // Cut at a word boundary when one is near, so the ellipsis follows a whole word.
  let cut = t.slice(0, lo).trimEnd();
  const space = cut.lastIndexOf(' ');
  if (space > cut.length * 0.6) cut = cut.slice(0, space).trimEnd();
  return cut.replace(/[\s,;:.—-]+$/, '') + '…';
}
