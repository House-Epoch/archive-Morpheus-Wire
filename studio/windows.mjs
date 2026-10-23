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
    // "None" / "-" is the reply's way of saying nothing (sometimes written as "C|None: -").
    if (value && value !== '-' && !/^none\b/i.test(value)) items[LINE_KINDS[m[1].toUpperCase()]].push(value);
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

// ---- Stage 1 noise filters (screenplay-aware, pure) ----------------------------------------------------------------

/** Compact stage 1 system prompt (kept under 200 o200k tokens; measured 117; the test asserts it). */
export const STAGE1_RULES = `List verbatim from the excerpt only, one item per line:
C|character: a proper name, a NAME IN CAPITALS, or a role/group with "the" (the tourists). Never a pronoun, adjective, age or "a guy".
D|dialogue: only the words spoken (under a NAME cue, or in quotes), copied exactly. Never description, cue or parenthetical.
P|prop: an object present or used.
L|location: a place (INT./EXT. headings, rooms). Never an object.
Nothing else. None: -`;

/** Pronoun-like words that are never characters (compared on normName). */
export const CHARACTER_STOP = new Set(['i', 'me', 'you', 'he', 'him', 'she', 'her', 'it', 'we', 'us', 'they', 'them', 'someone', 'somebody', 'everyone', 'everybody', 'nobody', 'anyone']);

const CUE_RE = /^([A-Z][A-Z0-9.'’\- ]*?)((?:\s*\([A-Z][A-Z.'’ ]*\))*)$/;
const HEADING_RE = /^(?:INT\.?\/EXT\.?|EXT\.?\/INT\.?|INT\.?|EXT\.?|I\/E\.?)[\s.]/;
const TRANSITION_RE = /^(?:FADE (?:IN|OUT|TO)\b|CUT TO\b|DISSOLVE TO\b|SMASH CUT\b|MATCH CUT\b|BLACK\b|THE END\b|CONTINUED\b)|:$/;

// Lines of the text with absolute offsets (\r excluded).
function lineSpans(text) {
  const out = [];
  let pos = 0;
  for (const raw of text.split('\n')) {
    const line = raw.replace(/\r$/, '');
    out.push({ start: pos, end: pos + line.length, line });
    pos += raw.length + 1;
  }
  return out;
}

// Cue name of a line (extension stripped) or null. Scene headings and transitions are never cues.
function cueOf(line) {
  const t = line.trim();
  if (!t || !/\p{L}/u.test(t) || HEADING_RE.test(t) || TRANSITION_RE.test(t)) return null;
  const m = t.match(CUE_RE);
  const name = m?.[1].trim();
  return name && /\p{L}/u.test(name) ? name : null;
}

// Cue lines [{i, name}]; when a FADE IN or scene heading exists, lines before it are title page and never cues.
function findCues(lines) {
  let from = lines.findIndex(l => HEADING_RE.test(l.line.trim()) || /^FADE IN\b/.test(l.line.trim()));
  if (from < 0) from = 0;
  const cues = [];
  for (let i = from; i < lines.length; i++) { const name = cueOf(lines[i].line); if (name) cues.push({ i, name }); }
  return cues;
}

/** Set of normName'd cue names (extensions like (V.O.) removed). */
export function cueNames(text) {
  return new Set(findCues(lineSpans(String(text ?? ''))).map(c => normName(c.name)));
}

/**
 * Sorted [{start,end}] char ranges that may hold dialogue: the one dialogue line after each cue (parenthetical lines
 * skipped; the cue itself excluded) plus every quoted span ("..." or curly). [] when the text has no cue and no quote.
 */
export function dialogueRegions(text) {
  text = String(text ?? '');
  const lines = lineSpans(text), regions = [];
  for (const c of findCues(lines)) {
    let j = c.i + 1;
    while (j < lines.length && (!lines[j].line.trim() || /^\s*\(.*\)\s*$/.test(lines[j].line))) j++;
    const l = lines[j];
    if (!l || cueOf(l.line) || HEADING_RE.test(l.line.trim())) continue;
    const lead = l.line.length - l.line.trimStart().length;
    regions.push({ start: l.start + lead, end: l.start + l.line.trimEnd().length });
  }
  for (const m of text.matchAll(/"[^"\n]+"|“[^”\n]+”/g)) regions.push({ start: m.index, end: m.index + m[0].length });
  regions.sort((a, b) => a.start - b.start || a.end - b.end);
  const merged = [];
  for (const r of regions) {
    const last = merged.at(-1);
    if (last && r.start < last.end) last.end = Math.max(last.end, r.end); else merged.push({ ...r });
  }
  return merged;
}

/*
 * CHARACTER RULE. Keep a cue name (any item whose normName is a cue and that has an upper-case letter; a lower-case
 * "customer" is description even when CUSTOMER is a cue). Otherwise drop: no letter; starts with a digit; a CHARACTER_STOP word;
 * starts with a/an/some/another/any; starts lower-case and ends in a lone capital letter ("school-fundraiser T");
 * no capital letter and not starting with "the " ("customer", "boyishly handsome"); a single capitalised first word
 * followed only by lower-case words (2+ words, not "the ...") ("Boyishly handsome"). Keep the rest: "the tourists",
 * ALL CAPS, one capitalised word ("Julie"), anything with a capital in a later word ("Rosa Vega").
 */
function keepCharacter(s, cues) {
  s = s.trim();
  const n = normName(s);
  if (!/\p{L}/u.test(s)) return false;
  if (cues.has(n) && /\p{Lu}/u.test(s)) return true;
  if (/^\d/.test(s) || CHARACTER_STOP.has(n)) return false;
  if (/^(?:a|an|some|another|any)\s/i.test(s)) return false;
  if (/^the\s+\S/i.test(s)) return true;
  const words = s.split(/\s+/);
  if (/^\p{Ll}/u.test(s) && /^\p{Lu}$/u.test(words.at(-1))) return false;
  if (!/\p{Lu}/u.test(s)) return false;
  if (s === s.toUpperCase()) return true;
  const caps = (s.match(/\p{Lu}/gu) ?? []).length;
  if (words.length >= 2 && caps === 1 && /^\p{Lu}/u.test(s)) return false;
  return true;
}

/**
 * Filters parseReply output for one window. `window` = {start,end,text} with absolute offsets into the text `regions`
 * were computed on. Dialogue must be an exact substring of the window whose absolute span lies inside one region
 * (when regions is non-empty) and must not be a cue line or a parenthetical. Returns {items, dropped}.
 */
export function filterStage1(items, window, { regions = [], cues = new Set() } = {}) {
  const dropped = { dialogue: [], characters: [], props: [], locations: [] };
  const out = { characters: [], dialogue: [], props: [], locations: [] };
  const hasLetter = s => /\p{L}/u.test(String(s ?? ''));
  const split = (list, key, keep) => { for (const s of list ?? []) (keep(s) ? out[key] : dropped[key]).push(s); };
  const inRegion = (a, b) => !regions.length || regions.some(r => a >= r.start && b <= r.end);
  split(items?.dialogue, 'dialogue', s => {
    if (typeof s !== 'string' || !s.trim() || /^\s*\(.*\)\s*$/.test(s) || cues.has(normName(s.replace(/\s*\([^)]*\)\s*$/, '')))) return false;
    if (out.dialogue.includes(s)) return false;
    for (let at = window.text.indexOf(s); at >= 0; at = window.text.indexOf(s, at + 1)) {
      if (inRegion(window.start + at, window.start + at + s.length)) return true;
    }
    return false;
  });
  split(items?.characters, 'characters', s => keepCharacter(String(s ?? ''), cues));
  split(items?.props, 'props', hasLetter);
  split(items?.locations, 'locations', s => hasLetter(s) && !/^(?:a|an)\s/i.test(String(s).trim()));
  return { items: out, dropped };
}

/**
 * Where the story body starts: the first scene heading or FADE IN line of a screenplay (the title page above it names
 * authors and drafts, never characters, props or dialogue); 0 when the text has neither.
 */
export function bodyStart(text) {
  const lines = lineSpans(String(text ?? ''));
  const first = lines.find(l => HEADING_RE.test(l.line.trim()) || /^FADE IN\b/.test(l.line.trim()));
  return first ? first.start : 0;
}
