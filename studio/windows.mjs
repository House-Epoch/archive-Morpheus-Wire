// Pure helpers for the pregraph's stage 1 (no network): 25-token windows over the source, the mapping from windows back
// to Story Atom's 25-word time points, the reply line format and the dialogue check.
//
// WINDOW -> TIME POINT RULE. Every item a window's reply names is located verbatim in that window's text, and goes to
// the time point(s) its exact character span overlaps:
//   - dialogue goes ONLY to the time point where its span starts (one owner, never duplicated across a boundary);
//   - characters, props and locations go to every time point their span overlaps; one that cannot be located verbatim
//     falls back to every time point the window overlaps;
//   - a time point's single location is the earliest located one; a time point with none keeps the previous time
//     point's location (continuity).
import { encode, decode } from 'gpt-tokenizer/encoding/o200k_base';

/** Story Atom's name normalisation: NFKC, trimmed, whitespace collapsed, lowercase. */
export const normName = s => String(s ?? '').normalize('NFKC').trim().replace(/\s+/g, ' ').toLowerCase();

/** Token count of a text (o200k_base). */
export const countTokens = text => encode(text).length;

/**
 * Cuts text into consecutive windows of at most `size` o200k_base tokens, each with its exact char offsets. A boundary
 * that would split a multi-byte character is moved so every window is valid text. Whitespace-only windows are dropped
 * from the result (the cut itself covers the text exactly).
 */
export function cutWindows(text, size = 25) {
  const tokens = encode(text);
  const all = [];
  let i = 0, pos = 0;
  while (i < tokens.length) {
    const top = Math.min(i + size, tokens.length);
    let b = top, s = decode(tokens.slice(i, b));
    // A clean window decodes to exactly the text at pos; a split character shows as U+FFFD and fails this.
    while (!text.startsWith(s, pos) && b > i + 1) { b--; s = decode(tokens.slice(i, b)); }
    if (!text.startsWith(s, pos)) {
      b = top + 1; s = decode(tokens.slice(i, b));
      while (!text.startsWith(s, pos) && b < tokens.length) { b++; s = decode(tokens.slice(i, b)); }
    }
    all.push({ start: pos, end: pos + s.length, text: s, tokens: b - i });
    pos += s.length; i = b;
  }
  if (all.map(w => w.text).join('') !== text) throw new Error('windows do not cover the text exactly');
  return all.filter(w => w.text.trim()).map((w, index) => ({ index, start: w.start, end: w.end, text: w.text }));
}

/** The char span of every whitespace-separated word, as Story Atom counts words. */
export function wordSpans(text) {
  return [...text.matchAll(/\S+/g)].map(m => ({ start: m.index, end: m.index + m[0].length }));
}

/**
 * Each time point's [start, end) char range in the text, from its source_span word indices (inclusive, 0-based, as
 * Story Atom cuts 25 words). `tps` is [{time_point, source_span:{word_start, word_end}}] in story order and must
 * cover every word of the text.
 */
export function timePointRanges(text, tps) {
  const spans = wordSpans(text);
  const total = tps.reduce((n, t) => n + (t.source_span.word_end - t.source_span.word_start + 1), 0);
  if (total !== spans.length) throw new Error(`text has ${spans.length} words but the time points cover ${total}`);
  let at = 0;
  return tps.map(t => {
    const first = spans[at], last = spans[at + (t.source_span.word_end - t.source_span.word_start)];
    at += t.source_span.word_end - t.source_span.word_start + 1;
    return { time_point: t.time_point, start: first.start, end: last.end };
  });
}

/** The absolute char span of an exact substring of the window (first occurrence at or after `from`), else null. */
export function locate(item, window, from = 0) {
  const s = String(item ?? '');
  if (!s) return null;
  const at = window.text.indexOf(s, from);
  return at < 0 ? null : { start: window.start + at, end: window.start + at + s.length };
}

/** Time point ids whose range overlaps [spanStart, spanEnd), in story order. */
export function assign(spanStart, spanEnd, tpRanges) {
  return tpRanges.filter(r => spanStart < r.end && spanEnd > r.start).map(r => r.time_point);
}

/** The time point whose range holds a position; a position in the gap between two points belongs to the next one. */
export function ownerAt(pos, tpRanges) {
  return (tpRanges.find(r => pos < r.end) ?? tpRanges.at(-1))?.time_point;
}

/** Dialogue strings that are exact substrings of the window text are kept untouched; the rest are rejected. */
export function checkDialogue(strings, windowText) {
  const kept = [], rejected = [];
  for (const s of strings) {
    if (typeof s === 'string' && s.trim() && windowText.includes(s)) { if (!kept.includes(s)) kept.push(s); }
    else rejected.push(s);
  }
  return { kept, rejected };
}

const LINE_KINDS = { C: 'characters', D: 'dialogue', P: 'props', L: 'locations' };
/** Parses the stage 1 line format (C|, D|, P|, L|; "-" for none) into item lists. Anything else is ignored. */
export function parseReply(text) {
  const items = { characters: [], dialogue: [], props: [], locations: [] };
  for (const raw of String(text ?? '').replace(/```[a-z]*/gi, '').split(/\r?\n/)) {
    const m = raw.match(/^\s*(?:[-*]\s+)?([CDPL])\s*\|\s*(.*)$/i);
    if (!m) continue;
    const value = m[2].trim();
    if (value && value !== '-') items[LINE_KINDS[m[1].toUpperCase()]].push(value);
  }
  return items;
}

/**
 * Merges the stage 1 windows into one record per time point:
 * {time_point, location, cast[], props[], dialogue[], new_locations[]} following the window->time point rule above.
 * `only` limits the output to a set of time point ids (windows are still read whole); `previous` is the location
 * carried into the first output point. `windows` entries carry {start, end, text, items, error?}; failed windows contribute nothing.
 */
export function mergeWindows(windows, tpRanges, { only = null, previous = null } = {}) {
  const wanted = only ? tpRanges.filter(r => only.has(r.time_point)) : tpRanges;
  const per = new Map(wanted.map(r => [r.time_point, { time_point: r.time_point, found: [], cast: [], props: [], dialogue: [] }]));
  const put = (list, tp, name, pos) => {
    const rec = per.get(tp);
    if (!rec) return;
    const key = normName(name);
    if (!rec[list].some(x => normName(x.name) === key)) rec[list].push({ name, pos });
  };
  for (const w of windows) {
    if (!w || w.error) continue;
    const covers = assign(w.start, w.end, tpRanges);
    const where = (name, kind) => {
      for (const ci of [false, true]) {
        const text = ci ? w.text.toLowerCase() : w.text, needle = ci ? name.toLowerCase() : name;
        let at = text.indexOf(needle), found = false;
        while (at >= 0) {
          found = true;
          const s = w.start + at;
          for (const tp of assign(s, s + name.length, tpRanges)) {
            if (kind === 'locations') put('found', tp, name, s);
            else put(kind === 'characters' ? 'cast' : 'props', tp, name, s);
          }
          at = text.indexOf(needle, at + name.length);
        }
        if (found) return;
      }
      for (const tp of covers) {
        if (kind === 'locations') put('found', tp, name, w.start);
        else put(kind === 'characters' ? 'cast' : 'props', tp, name, w.start);
      }
    };
    for (const n of w.items.characters) where(n, 'characters');
    for (const n of w.items.props) where(n, 'props');
    for (const n of w.items.locations) where(n, 'locations');
    // Dialogue kept by the window check is an exact substring; its owner is the time point where it starts.
    for (const d of w.items.dialogue) {
      const at = w.text.indexOf(d);
      if (at < 0) continue;
      const rec = per.get(ownerAt(w.start + at, tpRanges));
      if (rec && !rec.dialogue.some(x => x.name === d)) rec.dialogue.push({ name: d, pos: w.start + at });
    }
  }
  return wanted.map(r => {
    const rec = per.get(r.time_point);
    const byPos = list => list.sort((a, b) => a.pos - b.pos).map(x => x.name);
    const location = rec.found.length ? byPos(rec.found)[0] : previous;
    previous = location ?? previous;
    return { time_point: r.time_point, location, locations: byPos(rec.found), cast: byPos(rec.cast), props: byPos(rec.props), dialogue: byPos(rec.dialogue) };
  });
}
