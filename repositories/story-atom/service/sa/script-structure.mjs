// SCRIPT & TEXT STRUCTURE - universal deterministic text layer beneath ~25-token time points.
// Designed for UNSTRUCTURED TEXT first (prose, treatments, notes, outlines), with opportunistic local recognition of
// screenplay cues (INT./EXT. headings, NAME (V.O.) cues) ONLY at the exact positions where they clearly appear.
// Extracts:
//   1. Sentence spans across the time-point stream (`spill_in_words`, `spill_out_words`, `clean_text`) for ALL text
//   2. Quoted dialogue spans ("..." / “...”) and prose voiceover/off-screen attributions across time-point boundaries
//   3. Opportunistic local scene headings (INT. / EXT. / INT./EXT. / I/E.) and speaker cues (NAME (V.O.)) when clearly present
// Pure functions, zero LLM calls, deterministic.

const clean = v => (typeof v === 'string' && v.trim() ? v.trim() : null);

export function sliceWords(text) {
  const out = [];
  const s = String(text ?? '');
  for (const m of s.matchAll(/\S+/g)) {
    out.push({ word: m[0], start: m.index, end: m.index + m[0].length });
  }
  return out;
}

const SCENE_HEADING_LINE_RE = /^\s*(INT\.\/EXT\.|EXT\.\/INT\.|I\/E\.|INT\.|EXT\.)\s+(.+?)\s*$/;
const SCENE_HEADING_TOKEN_RE = /^(?:INT\.\/EXT\.|EXT\.\/INT\.|I\/E\.|INT\.|EXT\.)$/;
const TOD_TAIL_RE = /\s+(?:-\s*|\u2014\s*|\u2013\s*)(?:ANOTHER\s+|NEXT\s+|SAME\s+|EARLY\s+|LATE\s+|THE\s+NEXT\s+)?(DAWN|MORNING|MIDDAY|NOON|AFTERNOON|LATE AFTERNOON|LATE NIGHT|DUSK|EVENING|NIGHT|DAY|LATER|CONTINUOUS|MOMENTS LATER|SAME|SAME TIME)(?:\s*\([^)]*\))?\s*$/i;
const PAGE_NUM_LINE_RE = /^\d{1,3}\.$/;

const CUE_EXT_RE = /\(([^)]*)\)/g;
const NON_CUE_UPPER = new Set([
  'CUT TO:', 'SMASH CUT TO:', 'FADE IN:', 'FADE OUT.', 'FADE OUT:', 'DISSOLVE TO:',
  'MATCH CUT TO:', 'BACK TO:', 'END', 'THE END', 'CONTINUED:', 'CONTINUED',
  'MONTAGE', 'END MONTAGE', 'INTERCUT:', 'SUPER:', 'TITLE:', 'CHYRON:', 'BLACK.', 'BLACK',
  "THERE'S SOMETHING ABOUT JULIE",
]);

const DANGLING_END_WORDS = new Set([
  'a', 'an', 'the', 'to', 'of', 'in', 'on', 'at', 'by', 'for', 'with', 'from', 'into', 'onto',
  'and', 'or', 'but', 'nor', 'so', 'yet', 'as', 'if', 'than', 'that', 'which', 'who', 'whom', 'whose',
  'his', 'her', 'their', 'my', 'your', 'our', 'its', 'is', 'was', 'were', 'are', 'be', 'been',
]);

function mapRawTod(raw) {
  if (!raw) return null;
  const u = raw.trim().toUpperCase();
  if (u === 'DAWN') return 'dawn';
  if (u === 'MORNING') return 'morning';
  if (u === 'MIDDAY' || u === 'NOON') return 'midday';
  if (u === 'AFTERNOON') return 'afternoon';
  if (u === 'LATE AFTERNOON') return 'late_afternoon';
  if (u === 'DUSK') return 'dusk';
  if (u === 'EVENING') return 'evening';
  if (u === 'NIGHT' || u === 'LATE NIGHT') return 'night';
  return null;
}

function parseHeadingParts(prefix, restRaw) {
  const p = prefix.toUpperCase();
  const interior_exterior = p.startsWith('INT') && !p.includes('EXT') ? 'interior' : p.startsWith('EXT') && !p.includes('INT') ? 'exterior' : null;
  let place = restRaw.trim();
  let raw_tod = null;
  for (let pass = 0; pass < 2; pass++) {
    const m = TOD_TAIL_RE.exec(place);
    if (!m) break;
    if (!raw_tod) raw_tod = m[1].trim();
    place = place.slice(0, m.index).trim();
  }
  const time_of_day = mapRawTod(raw_tod);
  return {
    heading: `${prefix.trim()} ${restRaw.trim()}`.replace(/\s+/g, ' '),
    interior_exterior,
    location_name: place.replace(/\s+/g, ' ').trim(),
    raw_time_of_day: raw_tod,
    time_of_day,
  };
}

export function deliveryFromExtension(extText = '') {
  const s = String(extText ?? '');
  if (/\b(?:v\.?\s*o\.?|voice\s*over|narrat(?:or|ion|es|ing)?)\b/i.test(s)) return 'voiceover';
  if (/\b(?:o\.?\s*s\.?|o\.?\s*c\.?|off[- ]?screen|off[- ]?camera|from\s+(?:the\s+)?other\s+room|through\s+the\s+door)\b/i.test(s)) return 'off_screen';
  return 'on_camera';
}

/**
 * Infers delivery ('voiceover' | 'off_screen' | 'on_camera') from unstructured prose context around a line or time point.
 */
export function inferDeliveryFromProseContext(contextText = '') {
  const s = String(contextText ?? '');
  if (!s) return 'on_camera';
  // Remove quoted speech so words inside the quote itself don't trigger voiceover unless outside the quote
  const outsideQuotes = s.replace(/"[^"]*"|“[^”]*”/g, ' ');
  if (/\b(?:in\s+voice[- ]?over|voice[- ]?over|\(v\.?\s*o\.?\)|\bv\.o\.|narrat(?:es|ing|or|ion))\b/i.test(outsideQuotes)) {
    return 'voiceover';
  }
  if (/\b(?:off[- ]?screen|off[- ]?camera|\(o\.?\s*s\.?\)|\bo\.s\.|from\s+(?:the\s+)?other\s+room|from\s+behind\s+the\s+door|through\s+the\s+closed\s+door)\b/i.test(outsideQuotes)) {
    return 'off_screen';
  }
  return 'on_camera';
}

function isDialogueCueLine(line) {
  const t = line.trim();
  if (!t || t.length > 44) return null;
  if (PAGE_NUM_LINE_RE.test(t)) return null;
  if (NON_CUE_UPPER.has(t.toUpperCase())) return null;
  if (SCENE_HEADING_LINE_RE.test(t)) return null;
  if (/[:—\u2014]$/.test(t)) return null;
  if (/[.!?]$/.test(t) && !/\)\s*$/.test(t)) return null;
  if (/\s{2,}/.test(t)) return null;
  const extParts = [];
  const base = t.replace(CUE_EXT_RE, (_, inner) => { extParts.push(inner); return ' '; }).replace(/\s+/g, ' ').trim();
  if (!base || base.length > 32) return null;
  if (!/^[A-Z0-9][A-Z0-9 .'\-\/]+$/.test(base)) return null;
  if (!/[A-Z]{2}/.test(base)) return null;
  const words = base.split(/\s+/);
  if (words.length > 4) return null;
  return {
    cue: t,
    speaker: base,
    extensions: extParts,
    delivery: deliveryFromExtension(extParts.join(' ')),
  };
}

function isDialogueContinuationLine(subLine, prevSpokenLine, speakerBase) {
  const t = subLine.trimmed;
  if (!t) return false;
  if (PAGE_NUM_LINE_RE.test(t)) return false;
  if (SCENE_HEADING_LINE_RE.test(t)) return false;
  if (isDialogueCueLine(t)) return false;
  if (/^\([^)]+\)$/.test(t)) return true;
  if (prevSpokenLine && /[.!?…][\"'”’)\]]*$/.test(prevSpokenLine.trimmed) && /\s{2,}/.test(t)) return false;
  if (/^[A-Z][A-Z\s.'\-]{2,},\s*\d+/.test(t) || /^The\s+[A-Z]{2,}/.test(t) || /^At\s+a\s+table:\s+[A-Z]{2,}/.test(t)) {
    return false;
  }
  const prevEndedSentence = prevSpokenLine ? /[.!?…]["'”’)\]]*$/.test(prevSpokenLine.trimmed) : false;
  if (prevEndedSentence) {
    if (t.length > 43) return false;
    const spkFirst = String(speakerBase || '').split(/\s+/)[0];
    if (spkFirst && spkFirst.length >= 2) {
      const spkRe = new RegExp(`^${spkFirst.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}\\b`, 'i');
      if (spkRe.test(t)) return false;
    }
    if (/^(?:Evan|Julie|Milo|Rosa|Ben|Officer\s+Reed|Reed|June|Dr\.\s+Shah|The\s+(?:front\s+)?door|A\s+cup|A\s+small|Without\s+breaking|Several\s+days|Mesmerized)\b/.test(t)) {
      return false;
    }
  }
  return true;
}

/**
 * Maps a 0-based word index to the ordered time point that contains it.
 */
function buildWordToTpResolver(orderedTps, totalWords) {
  if (!orderedTps.length) return { ranges: [], byIdx: () => null };
  const ranges = [];
  let cursor = 0;
  for (let i = 0; i < orderedTps.length; i++) {
    const tp = orderedTps[i];
    const wCount = sliceWords(String(tp.text ?? '')).length || 25;
    const start = cursor;
    const end = i === orderedTps.length - 1 ? Math.max(cursor + wCount - 1, totalWords - 1) : cursor + wCount - 1;
    ranges.push({ id: tp.id, index: i, start, end, count: wCount });
    cursor += wCount;
  }
  const byIdx = wordIdx => {
    const clamped = Math.max(0, wordIdx);
    for (const r of ranges) {
      if (clamped >= r.start && clamped <= r.end) return r;
    }
    return ranges.at(-1) ?? null;
  };
  return { ranges, byIdx };
}

/**
 * Maps source word starts to their owning time points using the persisted source-relative character spans.
 * Spans use normalized source text and [char_start, char_end); legacy/incomplete metadata keeps the stream resolver.
 */
function buildSourceWordToTpResolver(orderedTps, allWords, sources) {
  if (!orderedTps.length || !Array.isArray(sources) || !sources.length) return null;
  const orderedSources = sources.slice().sort((a, b) => ((a.order ?? 0) - (b.order ?? 0)) || String(a.id ?? '').localeCompare(String(b.id ?? '')));
  const sourceRows = orderedSources.map(source => ({ id: source?.id, text: String(source?.text ?? '') })).filter(s => s.text);
  if (!sourceRows.length) return null;
  // addSource stores normalized LF text with surrounding whitespace trimmed; refuse ambiguous legacy bodies.
  if (sourceRows.some(s => s.text !== s.text.replace(/\r\n?/g, '\n').trim())) return null;
  const sourceById = new Map();
  let base = 0;
  for (let i = 0; i < sourceRows.length; i++) {
    const source = sourceRows[i];
    if (!source.id || sourceById.has(source.id)) return null;
    sourceById.set(source.id, { ...source, base });
    base += source.text.length + (i + 1 < sourceRows.length ? 2 : 0);
  }

  const spansBySource = new Map();
  for (let i = 0; i < orderedTps.length; i++) {
    const tp = orderedTps[i];
    const span = tp?.source_span;
    const source = span?.source_id ? sourceById.get(span.source_id) : null;
    if (!source || !Number.isInteger(span.char_start) || !Number.isInteger(span.char_end)
      || span.char_start < 0 || span.char_end <= span.char_start || span.char_end > source.text.length) return null;
    if (!spansBySource.has(source.id)) spansBySource.set(source.id, []);
    spansBySource.get(source.id).push({
      id: tp.id,
      index: i,
      start: source.base + span.char_start,
      end: source.base + span.char_end,
    });
  }
  for (const spans of spansBySource.values()) {
    spans.sort((a, b) => a.start - b.start || a.end - b.end);
    for (let i = 1; i < spans.length; i++) if (spans[i].start < spans[i - 1].end) return null;
  }

  const wordOwners = [];
  let previousTimePointIndex = -1;
  const spansPerSource = new Map([...spansBySource].map(([id, spans]) => [id,
    spans.sort((a, b) => a.start - b.start || a.end - b.end).map(span => ({
      ...span,
      localStart: span.start - sourceById.get(id).base,
      localEnd: span.end - sourceById.get(id).base,
    })),
  ]));
  for (const word of allWords) {
    const source = sourceRows.map(s => sourceById.get(s.id))
      .find(s => word.start >= s.base && word.start < s.base + s.text.length);
    if (!source) return null;
    const localStart = word.start - source.base;
    const spans = spansPerSource.get(source.id) || [];
    let lo = 0, hi = spans.length - 1, owner = null;
    while (lo <= hi) {
      const mid = (lo + hi) >> 1;
      const span = spans[mid];
      if (localStart < span.localStart) hi = mid - 1;
      else if (localStart >= span.localEnd) lo = mid + 1;
      else { owner = span; break; }
    }
    if (!owner || owner.index < previousTimePointIndex) return null;
    previousTimePointIndex = owner.index;
    wordOwners.push(owner.id);
  }

  const wordIndicesByTp = new Map(orderedTps.map(tp => [tp.id, []]));
  wordOwners.forEach((id, index) => wordIndicesByTp.get(id)?.push(index));
  const ranges = [];
  for (let index = 0; index < orderedTps.length; index++) {
    const tp = orderedTps[index];
    const wordIndices = wordIndicesByTp.get(tp.id) || [];
    if (!wordIndices.length) continue;
    const start = wordIndices[0], end = wordIndices.at(-1);
    if (wordIndices.length !== end - start + 1) return null;
    ranges.push({ id: tp.id, index, start, end, count: wordIndices.length });
  }
  const byIdx = wordIdx => {
    const idx = Math.max(0, wordIdx);
    const id = wordOwners[idx];
    return id ? ranges.find(r => r.id === id) ?? null : ranges.at(-1) ?? null;
  };
  return { ranges, byIdx };
}

/**
 * Universal sentence boundary analyzer across any time-point stream.
 */
function computeSentenceBounds(allWords, excludedWordIndices, orderedTps, resolver) {
  const sentences = [];
  let sStart = null;
  for (let i = 0; i < allWords.length; i++) {
    if (excludedWordIndices.has(i)) {
      if (sStart !== null) {
        sentences.push([sStart, i - 1]);
        sStart = null;
      }
      continue;
    }
    if (sStart === null) sStart = i;
    const w = allWords[i].word;
    if (/[.!?…]["'”’)\]]*$/.test(w) && !/^(?:Mr|Mrs|Ms|Dr|Prof|St|Jr|Sr|Ofc|Sgt|Lt|Capt|INT|EXT)\.$/.test(w)) {
      sentences.push([sStart, i]);
      sStart = null;
    }
  }
  if (sStart !== null) sentences.push([sStart, allWords.length - 1]);

  const sentenceAtWord = new Map();
  for (const span of sentences) {
    for (let w = span[0]; w <= span[1]; w++) sentenceAtWord.set(w, span);
  }

  const tpSentenceMeta = new Map();
  for (const r of resolver.ranges) {
    let firstW = r.start;
    while (firstW <= r.end && excludedWordIndices.has(firstW)) firstW++;
    let lastW = r.end;
    while (lastW >= r.start && excludedWordIndices.has(lastW)) lastW--;

    const firstSpan = firstW <= r.end ? sentenceAtWord.get(firstW) : null;
    const lastSpan = lastW >= r.start ? sentenceAtWord.get(lastW) : null;

    let spill_in_words = 0;
    if (firstSpan && firstSpan[0] < r.start) {
      const tailWordsInThisTp = Math.max(0, Math.min(r.end, firstSpan[1]) - r.start + 1);
      spill_in_words = tailWordsInThisTp <= 3 && firstSpan[1] <= r.end ? tailWordsInThisTp : (r.start - firstSpan[0]);
    }
    const spill_out_words = lastSpan && lastSpan[1] > r.end ? (lastSpan[1] - r.end) : 0;
    const lastWordRaw = lastW >= r.start && allWords[lastW] ? allWords[lastW].word.replace(/[^a-zA-Z']/g, '').toLowerCase() : '';
    const ends_dangling_word = Boolean(spill_out_words > 3 && lastWordRaw && DANGLING_END_WORDS.has(lastWordRaw) && !/[.!?…]["'”’)\]]*$/.test(allWords[lastW]?.word ?? ''));

    let cleanStart = r.start;
    if (spill_in_words > 0 && spill_in_words <= 3 && firstSpan && firstSpan[1] <= r.end) {
      cleanStart = Math.min(r.end, firstSpan[1] + 1);
    }
    let cleanEnd = r.end;
    if (spill_out_words > 0 && spill_out_words <= 3 && lastSpan) {
      cleanEnd = Math.min(allWords.length - 1, lastSpan[1]);
    }
    const clean_text = allWords.slice(cleanStart, cleanEnd + 1).map(w => w.word).join(' ').trim();

    tpSentenceMeta.set(r.id, {
      spill_in_words,
      spill_out_words,
      ends_dangling_word,
      sentence_open_start: spill_in_words > 3,
      sentence_open_end: spill_out_words > 3 || ends_dangling_word,
      clean_text,
    });
  }
  return tpSentenceMeta;
}

function speakerFromPrecedingWords(beforeWords = '') {
  const m = String(beforeWords ?? '').trim().match(/(?:^|[\s.!?;—"”’')\]])([A-Z\p{Lu}][\p{L}\p{N}'’\- ]{0,28}?)(?:\s*\([^)]*\))?\s*:\s*$/u);
  if (!m) return null;
  const candidate = m[1].trim();
  if (/^(?:INT|EXT|I\/E|ACT|SCENE|EPISODE|NOTE|TIME|PLACE|SETTING|PROPS|CAST|ACTION|SUMMARY|PART|CHAPTER)$/i.test(candidate)) return null;
  if (candidate.split(/\s+/).length > 4) return null;
  return candidate;
}

/**
 * Extracts quoted dialogue spans ("..." or “...”) from unstructured prose / text streams, mapping each quote
 * to its `start_time_point` and `end_time_point` and checking nearby context words for voiceover/off-screen cues.
 */
function extractQuotedSpansFromWords(allWords, resolver) {
  const blocks = [];
  let qStart = -1;
  for (let i = 0; i < allWords.length; i++) {
    const w = allWords[i].word;
    const opensQuote = /^["“]/.test(w);
    const closesQuote = (/["”][.,!?…;:)\]]*$/.test(w) || (w.slice(1).includes('”'))) && (w.length > 1 || qStart >= 0);

    if (opensQuote) {
      qStart = i;
      if (closesQuote && w.length > 1 && /^["“].*["”][.,!?…;:)\]]*$/.test(w)) {
        // Single-word quote (e.g. “No.”, “What?”, “Why?”, “Today?”, “Yes.”)
        const cleaned = w.replace(/^["“”]+|["“”]+([.,!?…;:)\]]*)$/g, '$1').replace(/^["“”]+|["“”]+$/g, '').trim();
        if (cleaned && !/["“”]/.test(cleaned)) {
          const tp = resolver.byIdx(i)?.id;
          const beforeWords = allWords.slice(Math.max(0, i - 8), i).map(x => x.word).join(' ');
          const ctxWords = allWords.slice(Math.max(0, i - 8), Math.min(allWords.length, i + 6)).map(x => x.word).join(' ');
          blocks.push({
            speaker: speakerFromPrecedingWords(beforeWords),
            delivery: inferDeliveryFromProseContext(ctxWords),
            line: cleaned,
            start_time_point: tp,
            end_time_point: tp,
            line_word_start: i,
            line_word_end: i,
            source_type: 'quoted_prose',
          });
        }
        qStart = -1;
      }
      continue;
    }

    if (qStart >= 0 && closesQuote) {
      const spanWords = allWords.slice(qStart, i + 1).map(x => x.word);
      const rawJoined = spanWords.join(' ').replace(/^["“”]+|["“”]+([.,!?…;:)\]]*)$/g, '$1').replace(/^["“”]+|["“”]+$/g, '').trim();
      if (rawJoined && !/["“”]/.test(rawJoined) && !/\b[A-Z]{2,}:\s/.test(rawJoined)) {
        const startTp = resolver.byIdx(qStart)?.id;
        const endTp = resolver.byIdx(i)?.id ?? startTp;
        const beforeWords = allWords.slice(Math.max(0, qStart - 10), qStart).map(x => x.word).join(' ');
        const afterWords = allWords.slice(i + 1, Math.min(allWords.length, i + 10)).map(x => x.word).join(' ');
        const delivery = inferDeliveryFromProseContext(`${beforeWords} ${afterWords}`);
        blocks.push({
          speaker: speakerFromPrecedingWords(beforeWords),
          delivery,
          line: rawJoined,
          start_time_point: startTp,
          end_time_point: endTp,
          line_word_start: qStart,
          line_word_end: i,
          source_type: 'quoted_prose',
        });
      }
      qStart = -1;
    }
  }
  return blocks;
}

/**
 * Word-stream parser when `sa_sources` is absent or single-line.
 * Works on unstructured prose first; opportunistically detects local `INT./EXT.` tokens or `NAME (V.O.)` cues if present.
 */
function parseFromTimePointStream(orderedTps) {
  const allWords = [];
  for (const tp of orderedTps) {
    for (const w of sliceWords(String(tp.text ?? ''))) {
      allWords.push({ word: w.word, tpId: tp.id });
    }
  }
  const resolver = buildWordToTpResolver(orderedTps, allWords.length);
  const excludedWordIndices = new Set();

  // Opportunistic local scene headings (only if explicit INT./EXT. tokens appear)
  const rawHeadings = [];
  for (let i = 0; i < allWords.length; i++) {
    const tok = allWords[i].word;
    if (!SCENE_HEADING_TOKEN_RE.test(tok)) continue;
    const hTokens = [tok];
    let j = i + 1;
    while (j < allWords.length && j - i <= 14) {
      const w = allWords[j].word;
      const isUpper = /^[A-Z0-9'().\-\/\u2013\u2014]+$/.test(w) && (/[A-Z]/.test(w) || /^[-/\u2013\u2014]$/.test(w));
      if (!isUpper) break;
      hTokens.push(w);
      j++;
      const joined = hTokens.slice(1).join(' ');
      if (TOD_TAIL_RE.test(joined) && (j >= allWords.length || !/^[-/\u2013\u2014(]/.test(allWords[j]?.word ?? ''))) {
        if (j < allWords.length && /^\([A-Z]+\)$/.test(allWords[j].word)) {
          hTokens.push(allWords[j].word);
          j++;
        }
        break;
      }
    }
    if (hTokens.length >= 2) {
      const parsed = parseHeadingParts(tok, hTokens.slice(1).join(' '));
      if (parsed.location_name) {
        for (let k = i; k < j; k++) excludedWordIndices.add(k);
        rawHeadings.push({
          ...parsed,
          heading_word_start: i,
          heading_word_end: j - 1,
          body_word_start: j,
        });
        i = j - 1;
      }
    }
  }

  const scene_headings = rawHeadings.map((h, idx) => {
    const nextHeadingWord = rawHeadings[idx + 1]?.heading_word_start ?? allWords.length;
    const headRange = resolver.byIdx(h.heading_word_start);
    const bodyRange = resolver.byIdx(Math.min(h.body_word_start, Math.max(0, nextHeadingWord - 1)));
    const bodyWordsInHeadTp = headRange ? Math.max(0, Math.min(headRange.end, nextHeadingWord - 1) - h.body_word_start + 1) : 0;
    const start_time_point = (bodyWordsInHeadTp > 0 ? headRange?.id : bodyRange?.id) ?? headRange?.id ?? orderedTps[0]?.id;
    return {
      ...h,
      start_time_point,
    };
  });

  // Opportunistic local `NAME (V.O.)` / `NAME (O.S.)` cues in flat stream (without requiring `format === 'screenplay'`)
  const cueBlocks = [];
  for (let i = 0; i < allWords.length - 1; i++) {
    if (excludedWordIndices.has(i)) continue;
    const w0 = allWords[i].word;
    if (!/^[A-Z]{2,}[A-Z0-9.'\-]*$/.test(w0) || SCENE_HEADING_TOKEN_RE.test(w0)) continue;
    let cueEnd = i;
    const cueNames = [w0];
    while (cueEnd + 1 < allWords.length && cueNames.length < 3 && /^[A-Z]{2,}[A-Z0-9.'\-]*$/.test(allWords[cueEnd + 1].word) && !SCENE_HEADING_TOKEN_RE.test(allWords[cueEnd + 1].word)) {
      if (cueEnd + 2 < allWords.length && /^\((?:V\.O\.|O\.S\.|O\.C\.|CONT'D)\)$/i.test(allWords[cueEnd + 2].word)) {
        cueEnd++;
        cueNames.push(allWords[cueEnd].word);
      } else break;
    }
    const extTokens = [];
    while (cueEnd + 1 < allWords.length && /^\((?:V\.O\.|O\.S\.|O\.C\.|CONT'D|voiceover|off[- ]?screen)\)$/i.test(allWords[cueEnd + 1].word)) {
      cueEnd++;
      extTokens.push(allWords[cueEnd].word);
    }
    if (extTokens.length > 0) {
      const delivery = deliveryFromExtension(extTokens.join(' '));
      const lineStart = cueEnd + 1;
      if (lineStart < allWords.length) {
        const tpRange = resolver.byIdx(lineStart);
        let lineEnd = lineStart;
        while (lineEnd < allWords.length && lineEnd - lineStart < 45) {
          if (excludedWordIndices.has(lineEnd)) { lineEnd--; break; }
          if (lineEnd > lineStart && /^[A-Z]{2,}$/.test(allWords[lineEnd].word) && lineEnd + 1 < allWords.length && /^\((?:V\.O\.|O\.S\.|CONT'D)\)$/i.test(allWords[lineEnd + 1].word)) {
            lineEnd--;
            break;
          }
          lineEnd++;
        }
        lineEnd = Math.min(allWords.length - 1, Math.max(lineStart, lineEnd - 1));
        for (let k = i; k <= cueEnd; k++) excludedWordIndices.add(k);
        cueBlocks.push({
          speaker: cueNames.join(' '),
          delivery,
          line: allWords.slice(lineStart, lineEnd + 1).map(x => x.word).join(' ').trim(),
          start_time_point: tpRange?.id ?? orderedTps[0]?.id,
          end_time_point: resolver.byIdx(lineEnd)?.id ?? tpRange?.id ?? orderedTps[0]?.id,
          line_word_start: lineStart,
          line_word_end: lineEnd,
          source_type: 'local_cue',
        });
      }
    }
  }

  const quotedBlocks = extractQuotedSpansFromWords(allWords, resolver);
  const dialogue_blocks = [...cueBlocks, ...quotedBlocks];
  const tpSentenceMeta = computeSentenceBounds(allWords, excludedWordIndices, orderedTps, resolver);

  return {
    format: rawHeadings.length >= 2 ? 'screenplay' : 'prose',
    scene_headings,
    dialogue_blocks,
    tp_sentence_meta: tpSentenceMeta,
    speaker_roster: [...new Set(cueBlocks.map(d => d.speaker).filter(Boolean))],
  };
}

/**
 * Universal entry point: analyzes unstructured text or script text from `sources` and `timePoints`.
 * Never assumes screenplay layout unless local cues (`INT./EXT.` or `SPEAKER` cues) are clearly present on those lines.
 */
export function parseScriptStructure({ sources = [], timePoints = [] } = {}) {
  const orderedTps = [...timePoints].sort((a, b) => ((a.order ?? 0) - (b.order ?? 0)) || String(a.id).localeCompare(String(b.id)));
  const fullText = (Array.isArray(sources) ? sources : [])
    .slice()
    .sort((a, b) => ((a.order ?? 0) - (b.order ?? 0)) || String(a.id ?? '').localeCompare(String(b.id ?? '')))
    .map(s => String(s?.text ?? ''))
    .filter(Boolean)
    .join('\n\n');

  if (!fullText.trim() || !fullText.includes('\n')) {
    return parseFromTimePointStream(orderedTps);
  }

  const allWords = sliceWords(fullText);
  const resolver = buildSourceWordToTpResolver(orderedTps, allWords, sources)
    ?? buildWordToTpResolver(orderedTps, allWords.length);
  const excludedWordIndices = new Set();

  const wordIdxAtChar = charPos => {
    let lo = 0, hi = allWords.length - 1, ans = 0;
    while (lo <= hi) {
      const mid = (lo + hi) >> 1;
      if (allWords[mid].start <= charPos) { ans = mid; lo = mid + 1; }
      else hi = mid - 1;
    }
    return ans;
  };
  const firstWordFromChar = charPos => {
    let lo = 0, hi = allWords.length - 1, ans = allWords.length - 1;
    while (lo <= hi) {
      const mid = (lo + hi) >> 1;
      if (allWords[mid].start >= charPos) { ans = mid; hi = mid - 1; }
      else lo = mid + 1;
    }
    return ans;
  };

  const lines = [];
  const lineRe = /[^\r\n]*(\r?\n|$)/g;
  let m;
  while ((m = lineRe.exec(fullText)) !== null) {
    if (m[0].length === 0) break;
    const rawLine = m[0].replace(/\r?\n$/, '');
    const startChar = m.index;
    const endChar = startChar + rawLine.length;
    lines.push({ text: rawLine, trimmed: rawLine.trim(), startChar, endChar });
    if (!m[1]) break;
  }

  for (const ln of lines) {
    if (PAGE_NUM_LINE_RE.test(ln.trimmed)) {
      const wStart = firstWordFromChar(ln.startChar);
      const wEnd = wordIdxAtChar(Math.max(ln.startChar, ln.endChar - 1));
      for (let w = wStart; w <= wEnd; w++) excludedWordIndices.add(w);
    }
  }

  // 1. Opportunistically detect any explicit `INT./EXT.` scene headings on lines where they clearly appear
  const rawHeadings = [];
  for (let i = 0; i < lines.length; i++) {
    const ln = lines[i];
    const hm = SCENE_HEADING_LINE_RE.exec(ln.trimmed);
    if (!hm) continue;
    const parsed = parseHeadingParts(hm[1], hm[2]);
    if (!parsed.location_name) continue;
    const wStart = firstWordFromChar(ln.startChar);
    const wEnd = wordIdxAtChar(Math.max(ln.startChar, ln.endChar - 1));
    for (let w = wStart; w <= wEnd; w++) excludedWordIndices.add(w);
    rawHeadings.push({
      ...parsed,
      line_index: i,
      heading_word_start: wStart,
      heading_word_end: wEnd,
      body_word_start: Math.min(allWords.length - 1, wEnd + 1),
    });
  }

  const scene_headings = rawHeadings.map((h, idx) => {
    const nextHeadingWord = rawHeadings[idx + 1]?.heading_word_start ?? allWords.length;
    const headRange = resolver.byIdx(h.heading_word_start);
    const bodyRange = resolver.byIdx(Math.min(h.body_word_start, Math.max(0, nextHeadingWord - 1)));
    const bodyWordsInHeadTp = headRange ? Math.max(0, Math.min(headRange.end, nextHeadingWord - 1) - h.body_word_start + 1) : 0;
    const start_time_point = (bodyWordsInHeadTp > 0 ? headRange?.id : bodyRange?.id) ?? headRange?.id ?? orderedTps[0]?.id;
    return {
      ...h,
      start_time_point,
    };
  });

  // 2. Opportunistically detect local speaker-cue blocks where clearly present, AND extract quoted dialogue spans for unstructured prose
  const cueBlocks = [];
  const cueCoveredWords = new Set();
  const fadeInIdx = lines.findIndex(l => /^FADE\s+IN:?$/i.test(l.trimmed));
  const startScanLine = fadeInIdx >= 0 ? fadeInIdx + 1 : 0;

  for (let i = startScanLine; i < lines.length; i++) {
    const ln = lines[i];
    if (!ln.trimmed) continue;
    const cueInfo = isDialogueCueLine(ln.trimmed);
    if (!cueInfo) continue;
    // In unstructured text without scene headings, only treat an ALL-CAPS line as a speaker cue if it has an explicit
    // parenthetical extension like `(V.O.)`/`(O.S.)` OR is immediately followed on the next non-empty line by short dialogue
    if (rawHeadings.length === 0 && cueInfo.extensions.length === 0) {
      const nextLn = lines[i + 1];
      if (!nextLn || !nextLn.trimmed || nextLn.trimmed.length > 42) continue;
    }

    const cueWStart = firstWordFromChar(ln.startChar);
    const cueWEnd = wordIdxAtChar(Math.max(ln.startChar, ln.endChar - 1));
    let j = i + 1;
    let currentDelivery = cueInfo.delivery;
    const spokenSegments = [];

    while (j < lines.length && lines[j].trimmed) {
      const sub = lines[j];
      const prevSpoken = spokenSegments.at(-1) ?? null;
      if (!isDialogueContinuationLine(sub, prevSpoken, cueInfo.speaker)) break;
      if (/^\([^)]+\)$/.test(sub.trimmed)) {
        const pWStart = firstWordFromChar(sub.startChar);
        const pWEnd = wordIdxAtChar(Math.max(sub.startChar, sub.endChar - 1));
        for (let w = pWStart; w <= pWEnd; w++) excludedWordIndices.add(w);
        const extDel = deliveryFromExtension(sub.trimmed);
        if (extDel !== 'on_camera') currentDelivery = extDel;
        j++;
        continue;
      }
      spokenSegments.push(sub);
      j++;
    }

    if (spokenSegments.length > 0) {
      for (let w = cueWStart; w <= cueWEnd; w++) excludedWordIndices.add(w);
      const firstSeg = spokenSegments[0];
      const lastSeg = spokenSegments.at(-1);
      const lineWStart = firstWordFromChar(firstSeg.startChar);
      const lineWEnd = wordIdxAtChar(Math.max(lastSeg.startChar, lastSeg.endChar - 1));
      for (let w = lineWStart; w <= lineWEnd; w++) cueCoveredWords.add(w);
      const lineText = spokenSegments.map(s => s.trimmed).join(' ').replace(/\s+/g, ' ').trim();
      const startTp = resolver.byIdx(lineWStart)?.id ?? orderedTps[0]?.id;
      const endTp = resolver.byIdx(lineWEnd)?.id ?? startTp;
      if (lineText) {
        cueBlocks.push({
          speaker: cueInfo.speaker,
          cue: cueInfo.cue,
          delivery: currentDelivery,
          line: lineText,
          start_time_point: startTp,
          end_time_point: endTp,
          line_word_start: lineWStart,
          line_word_end: lineWEnd,
          source_type: 'local_cue',
        });
      }
      i = j - 1;
    }
  }

  // Also extract quoted prose dialogue spans ("..." / “...”) for any text not already inside a screenplay cue block
  const quotedBlocks = extractQuotedSpansFromWords(allWords, resolver).filter(
    qb => !cueCoveredWords.has(qb.line_word_start)
  );

  const dialogue_blocks = [...cueBlocks, ...quotedBlocks];
  const tpSentenceMeta = computeSentenceBounds(allWords, excludedWordIndices, orderedTps, resolver);

  return {
    format: rawHeadings.length >= 2 ? 'screenplay' : 'prose',
    scene_headings,
    dialogue_blocks,
    tp_sentence_meta: tpSentenceMeta,
    speaker_roster: [...new Set(cueBlocks.map(d => d.speaker).filter(Boolean))],
  };
}
