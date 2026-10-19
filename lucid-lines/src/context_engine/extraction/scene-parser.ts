/**
 * Glyph Scene Parser — Script text -> Scenes & Beats
 *
 * TypeScript port of glyph_scene_parser.py from Lucid Lines AI.
 * Parses screenplay/treatment text into structured SceneFrame objects.
 * Detects INT/EXT locations, character names, action vs dialogue, time markers.
 *
 * Supports multiple input formats:
 * - screenplay: INT./EXT. slug lines, ALL-CAPS character cues
 * - markdown_script: markdown with ## headers and dialogue
 * - prose: narrative text with paragraphs and quoted dialogue
 * - document: brand docs, bibles, bullet points, structured info
 * - lore: world-building docs with section headers, descriptions
 *
 * Pure regex — no LLM, no external deps.
 */

import type { ScriptFormat, DialogueLine, SceneFrame } from '../types.js';

// ─── Regex patterns ──────────────────────────────────────────────────────────

/** Slug line: INT./EXT./INT-EXT. LOCATION -- TIME */
const SLUG_RE = /^(?:\d+\s+)?(INT\.|EXT\.|INT\/EXT\.|INT\.\/EXT\.|I\/E\.)\s*(.+?)(?:\s*[-—]+\s*(.+?))?(?:\s+\d+)?$/im;

/** Character cue: ALL-CAPS name, optionally with (V.O.)/(O.S.)/(CONT'D) */
const CHAR_CUE_RE = /^([A-Z][A-Z\s'\-\.]{1,40})(?:\s*\([^)]+\))?\s*$/;

/** Time-of-day keywords */
const TIME_KEYWORDS: Record<string, string> = {
  NIGHT: 'night',
  EVENING: 'night',
  DUSK: 'dusk',
  DAY: 'day',
  MORNING: 'morning',
  DAWN: 'dawn',
  AFTERNOON: 'afternoon',
  SUNSET: 'sunset',
  SUNRISE: 'dawn',
  LATER: 'day',
  CONTINUOUS: 'day',
  'MOMENTS LATER': 'day',
  PRESENT: 'day',
  'PRESENT DAY': 'day',
};

/** FLASH/CUT TO markers (common in treatments) */
const FLASH_RE =
  /^(?:FLASH|CUT TO|SMASH CUT|FLASHBACK)\s*[-—:]+\s*(.+?)(?:\s*[-—]+\s*(.+))?$/im;

/** Section header: ALL-CAPS line that looks like a section title */
const SECTION_RE = /^(?:THE\s+)?[A-Z][A-Z\s'\-—:,\.]+$/;

/** Mood keywords for extraction (8-category lexicon) */
const MOOD_KEYWORDS: Record<string, string[]> = {
  tense: ['tense', 'tension', 'uneasy', 'suspense', 'nervous', 'charged', 'strained'],
  grim: ['dark', 'grim', 'foreboding', 'ominous', 'bleak', 'somber', 'grave'],
  dramatic: ['dramatic', 'intense', 'pivotal', 'stakes', 'confrontation', 'explosive'],
  melancholic: ['sad', 'melancholy', 'wistful', 'mourn', 'grief', 'loss', 'heavy'],
  joyful: ['joy', 'happy', 'bright', 'warm', 'uplifting', 'celebration', 'delight'],
  mysterious: ['mystery', 'enigmatic', 'foggy', 'uncertain', 'shadow', 'hidden'],
  epic: ['epic', 'grand', 'vast', 'awe', 'sweeping', 'monumental'],
  calm: ['calm', 'serene', 'peaceful', 'still', 'quiet', 'gentle', 'soft'],
};

/** Emotion categories for dialogue lines (7 categories) */
type Emotion = 'hostile' | 'tense' | 'fearful' | 'warm' | 'playful' | 'reverent' | 'neutral';

const EMOTION_KEYWORDS: Record<Emotion, string[]> = {
  hostile: [
    'kill', 'destroy', 'hate', 'rage', 'fury', 'attack', 'threat', 'damn', 'hell',
    'shut up', 'fight', 'war', 'crush', 'punish', 'revenge', 'enemy', 'die', 'murder',
  ],
  tense: [
    'tense', 'tension', 'nervous', 'careful', 'watch', 'danger', 'risk', 'urgent',
    'hurry', 'quick', 'wait', 'listen', 'quiet', 'suspect', 'trap', 'warning',
  ],
  fearful: [
    'afraid', 'fear', 'scared', 'terrified', 'horror', 'panic', 'scream', 'run',
    'hide', 'escape', 'dread', 'nightmare', 'trembl', 'shak', 'help',
  ],
  warm: [
    'love', 'care', 'heart', 'kind', 'gentle', 'thank', 'friend', 'family',
    'together', 'home', 'safe', 'comfort', 'hug', 'hold', 'dear', 'sweet', 'miss',
  ],
  playful: [
    'laugh', 'joke', 'fun', 'play', 'smile', 'grin', 'tease', 'wink', 'silly',
    'game', 'trick', 'bet', 'dare', 'haha', 'funny', 'amuse',
  ],
  reverent: [
    'sacred', 'holy', 'divine', 'prayer', 'god', 'faith', 'spirit', 'blessing',
    'honor', 'worship', 'ancient', 'destiny', 'prophecy', 'chosen', 'oath', 'vow',
  ],
  neutral: [],
};

// ─── Helpers ─────────────────────────────────────────────────────────────────

/** Map raw time string to canonical time-of-day. */
function normalizeTime(raw: string | undefined | null): string {
  if (!raw) return 'day';
  const upper = raw.trim().toUpperCase();
  for (const [keyword, canonical] of Object.entries(TIME_KEYWORDS)) {
    if (upper.includes(keyword)) return canonical;
  }
  return 'day';
}

/** Extract mood keywords from text block (8-category lexicon). */
function extractMood(text: string): string[] {
  const lower = text.toLowerCase();
  const moods: string[] = [];
  for (const [mood, keywords] of Object.entries(MOOD_KEYWORDS)) {
    if (keywords.some((kw) => lower.includes(kw))) {
      moods.push(mood);
    }
  }
  return moods.length > 0 ? moods : ['dramatic'];
}

/** Classify emotion of a dialogue line text (7 categories). */
function classifyEmotion(text: string): Emotion {
  const lower = text.toLowerCase();
  let bestEmotion: Emotion = 'neutral';
  let bestCount = 0;
  for (const [emotion, keywords] of Object.entries(EMOTION_KEYWORDS) as [Emotion, string[]][]) {
    if (emotion === 'neutral') continue;
    const count = keywords.filter((kw) => lower.includes(kw)).length;
    if (count > bestCount) {
      bestCount = count;
      bestEmotion = emotion;
    }
  }
  return bestEmotion;
}

// Common non-character all-caps lines to skip
const SKIP_CUES = new Set([
  // Transitions
  'THE', 'CUT TO', 'FADE IN', 'FADE OUT', 'FLASH', 'SMASH CUT',
  'CUT TO BLACK', 'CUT TO BLACK.', 'FADE TO BLACK', 'FADE TO BLACK.',
  'END', 'CONTINUED', 'CONT', 'MORE', 'FLASHBACK', 'MONTAGE',
  'BACK TO', 'INTERCUT', 'DISSOLVE TO', 'TIME CUT',
  'MATCH CUT', 'JUMP CUT', 'CROSS CUT', 'WIPE TO',
  // Camera/shot directions
  'ANGLE ON', 'CLOSE ON', 'CLOSE UP', 'WIDE SHOT', 'TIGHT ON',
  'PAN TO', 'ZOOM IN', 'ZOOM OUT', 'TRACKING SHOT', 'POV',
  'REVERSE ANGLE', 'TWO SHOT', 'INSERT', 'ESTABLISHING',
  // Scene atmosphere / short action fragments
  'SILENCE', 'DARKNESS', 'BLACK', 'WHITE', 'LATER',
  'DAWN', 'DUSK', 'NIGHT', 'DAY', 'MORNING', 'EVENING',
  'MOMENTS LATER', 'SAME TIME', 'CONTINUOUS', 'SIMULTANEOUSLY',
  'TITLE CARD', 'SUPER', 'SUBTITLE', 'CHYRON',
  'THE END', 'FIN', 'BLACKOUT', 'CURTAIN',
]);

// ─── Dialogue cleaning ──────────────────────────────────────────────────────

/** Strip parenthetical stage directions from a dialogue line. */
function stripParentheticals(line: string): string {
  return line.replace(/\s*\([^)]*\)\s*/g, ' ').trim();
}

/** Common action-line verbs that signal leaked stage directions. */
const ACTION_LEAK_RE =
  /^(he|she|they|it|we|the|a|an|his|her|their|its)\s/i;

/** Additional action patterns — verbs that rarely start spoken dialogue. */
const ACTION_VERB_RE =
  /^(walks?|turns?|looks?|moves?|stands?|sits?|crosses?|exits?|enters?|opens?|closes?|grabs?|pulls?|pushes?|reaches?|picks?|puts?|runs?|steps?|leans?|pauses?|stares?|glances?|nods?|shakes?|points?|holds?|drops?|falls?|rises?|lifts?|sets?|takes?|throws?|slams?|stops?|starts?|begins?|watches?|sighs?|smiles?|frowns?|laughs?|cries?)\b/i;

/** Return true if a line looks like leaked action/stage direction. */
function isActionLeak(line: string): boolean {
  if (ACTION_LEAK_RE.test(line)) return true;
  if (ACTION_VERB_RE.test(line)) return true;
  // ALL-CAPS short lines that look like transitions (not already in SKIP_CUES)
  if (line === line.toUpperCase() && line.length > 1 && !/[a-z]/.test(line) && !line.includes('"') && !line.includes("'")) {
    return true;
  }
  return false;
}

// Single-word ALL-CAPS that are common nouns/adjectives, not character names
const SINGLE_WORD_NOISE = new Set([
  'SILENCE', 'DARKNESS', 'BLACKOUT', 'OUTSIDE', 'INSIDE',
  'SUDDENLY', 'MEANWHILE', 'ELSEWHERE', 'LATER', 'BEFORE',
  'AFTER', 'ABOVE', 'BELOW', 'BEHIND', 'BETWEEN',
  'NOTHING', 'EVERYTHING', 'SOMEONE', 'NOBODY', 'EVERYONE',
  'RESUME', 'PAUSE', 'STOP', 'BEGIN', 'AGAIN',
  'DREAM', 'REALITY', 'MEMORY', 'VISION', 'PRESENT',
  'SERIES', 'TITLE', 'CREDITS', 'OPENING', 'CLOSING',
  'MUSIC', 'SOUND', 'VOICE', 'NOISE', 'THUNDER', 'RAIN',
  'BANG', 'CRASH', 'BOOM', 'RING', 'CLICK', 'KNOCK',
]);

/** Return character name if line is a character cue, else null. */
function isCharacterCue(line: string): string | null {
  const stripped = line.trim();
  if (!stripped || stripped.length < 2) return null;
  if (!/^[A-Z]/.test(stripped)) return null;

  const base = stripped.replace(/\s*\([^)]+\)\s*$/, '').replace(/[:.]+$/g, '').trim();
  if (SKIP_CUES.has(base) || SKIP_CUES.has(base.toUpperCase()) || base.length > 40) return null;
  // Reject single-word common nouns/sounds that aren't character names
  if (!base.includes(' ') && SINGLE_WORD_NOISE.has(base)) return null;
  // "ZOE IN WAREHOUSE" / "GREGORY ON BIKE" are mini-slugs, not dialogue cues
  if (/\b(?:IN|ON|AT|TO)\b/.test(base) && base.split(/\s+/).length >= 3) return null;
  // Camera / transition fragments
  if (/^(?:CUT|FADE|DISSOLVE|SMASH|MATCH|JUMP|WIPE)\b/i.test(base)) return null;

  const m = stripped.match(CHAR_CUE_RE);
  if (m) {
    const name = m[1].trim().replace(/[:.]+$/g, '');
    // Filter out lines that are clearly scene directions
    if (SLUG_RE.test(stripped) || FLASH_RE.test(stripped)) return null;
    if (/\b(?:IN|ON|AT)\b/.test(name) && name.split(/\s+/).length >= 3) return null;
    if (name.length >= 2 && name.toUpperCase() === name) return name;
  }
  return null;
}

// All-caps words to skip when scanning action lines for character names
const ACTION_CAPS_SKIP = new Set([
  'THE', 'AND', 'BUT', 'FOR', 'NOT', 'WITH', 'HIS',
  'HER', 'HAS', 'HAD', 'WAS', 'ARE', 'THIS', 'THAT',
  'THEY', 'THEM', 'THEN', 'THAN', 'INTO', 'FROM',
  'WILL', 'EACH', 'WHICH', 'THEIR', 'HAVE', 'BEEN',
  'DOES', 'DONE', 'JUST', 'ONLY', 'VERY', 'ALSO',
  'FLASH', 'BEAT', 'RAPID', 'MONTAGE', 'CONTINUED',
  'CONT', 'CUT', 'FADE', 'PRESENT', 'ANGLE', 'CLOSE',
  'WIDE', 'SHOT', 'OVER', 'BACK', 'KILLS',
  // Transitions / structure that leak into characters_present
  'OUT', 'END', 'FIN', 'TITLE', 'CREDITS', 'SUPER',
  // Bare ranks (kept only when attached to a proper name cue)
  'DETECTIVE', 'COMMANDER', 'CAPTAIN', 'SERGEANT', 'CORPORAL',
  'LIEUTENANT', 'OFFICER', 'GENERAL', 'COLONEL', 'MAJOR', 'ADMIRAL',
  'DOCTOR', 'PROFESSOR', 'AGENT', 'INSPECTOR', 'CHIEF',
]);

/** Transition / non-scene lines that must never open a scene via SECTION_RE. */
const NON_SCENE_SECTION = /^(?:FADE\s+IN|FADE\s+OUT|THE\s+END|END|FIN|BLACKOUT|CUT\s+TO|SMASH\s+CUT|DISSOLVE\s+TO|TITLE\s+CARD|SUPER|CREDITS)[:.\s]*$/i;

/**
 * Pull full names from action intros like "MAYA CHEN (28), messenger bag…"
 * Fountain/action often capitalizes First Last + age; single-token CAPS scan splits them.
 */
function extractActionIntroNames(line: string): string[] {
  const names: string[] = [];
  const re =
    /\b([A-Z][A-Z]+(?:\s+[A-Z][A-Z]+){0,2})\s*\(\d{1,2}(?:[-–]\d{1,2})?\)/g;
  let m: RegExpExecArray | null;
  while ((m = re.exec(line)) !== null) {
    const raw = m[1].trim();
    if (!raw || SKIP_CUES.has(raw) || ACTION_CAPS_SKIP.has(raw)) continue;
    // Drop leading bare rank token if present ("DETECTIVE SAMIRA HOLT (42)" → keep full)
    const tokens = raw.split(/\s+/);
    if (tokens.length >= 2 && ACTION_CAPS_SKIP.has(tokens[0])) {
      // rank + name is still a useful full cue; keep as-is for later title strip in extract
      names.push(raw);
    } else if (tokens.length >= 1) {
      names.push(raw);
    }
  }
  return names;
}

// ─── Main parser (screenplay format) ────────────────────────────────────────

/** Parse screenplay/treatment text into SceneFrame list. */
export function parseScript(text: string): SceneFrame[] {
  const lines = text.split('\n');
  const scenes: SceneFrame[] = [];
  let current: SceneFrame | null = null;
  let pendingSpeaker: string | null = null;
  let pendingDialogue: string[] = [];
  let sceneCounter = 0;
  let charOffset = 0;

  function flushDialogue(): void {
    if (pendingSpeaker && current && pendingDialogue.length > 0) {
      const dlText = pendingDialogue.join(' ').trim();
      current.dialogue_lines.push({
        character: pendingSpeaker,
        text: dlText,
        emotion: classifyEmotion(dlText),
        offset: charOffset,
      });
      if (!current.characters_present.includes(pendingSpeaker)) {
        current.characters_present.push(pendingSpeaker);
      }
    }
    pendingSpeaker = null;
    pendingDialogue = [];
  }

  function startScene(heading: string, intExt: string, location: string, timeRaw: string): void {
    flushDialogue();
    if (current) {
      finalizeScene(current);
      scenes.push(current);
    }
    sceneCounter++;
    current = {
      scene_number: sceneCounter,
      location: location.trim(),
      time_of_day: normalizeTime(timeRaw),
      int_ext: intExt,
      characters_present: [],
      action_description: '',
      mood_keywords: [],
      dialogue_lines: [],
      scene_heading: heading.trim(),
      raw_text: '',
      offset: charOffset,
    };
  }

  for (const line of lines) {
    const stripped = line.trim();

    // ── Slug line -> new scene
    const slug = stripped.match(SLUG_RE);
    if (slug) {
      let env = slug[1].replace(/\./g, '').toUpperCase().replace(/\//g, '/').trim();
      if (env === 'INT' || env === 'I') {
        env = 'INT';
      } else if (env === 'EXT') {
        env = 'EXT';
      } else {
        env = 'INT/EXT';
      }
      startScene(stripped, env, slug[2], slug[3] || '');
      charOffset += line.length + 1;
      continue;
    }

    // ── FLASH/CUT TO -> new scene (treatment style)
    const flash = stripped.match(FLASH_RE);
    if (flash) {
      const location = flash[1].trim();
      const timeRaw = flash[2] || '';
      const upperLoc = location.toUpperCase();
      let env: string;
      if (upperLoc.startsWith('INT')) {
        env = 'INT';
      } else if (
        ['EXTERIOR', 'OUTSIDE', 'STREET', 'STRIP', 'CITY', 'HEADQUARTERS'].some(
          (kw) => upperLoc.includes(kw)
        )
      ) {
        env = 'EXT';
      } else {
        env = 'EXT'; // FLASH usually implies exterior/montage
      }
      startScene(stripped, env, location, timeRaw);
      charOffset += line.length + 1;
      continue;
    }

    // ── Character cue -> dialogue
    const charName = isCharacterCue(stripped);
    if (charName) {
      flushDialogue();
      pendingSpeaker = charName;
      const cur = current as SceneFrame | null;
      if (cur && !cur.characters_present.includes(charName)) {
        cur.characters_present.push(charName);
      }
      charOffset += line.length + 1;
      continue;
    }

    // ── Dialogue continuation
    if (pendingSpeaker && stripped) {
      // Detect leaked action/stage directions and flush instead of appending
      if (isActionLeak(stripped)) {
        flushDialogue();
        // Treat as action line
        const actionCurDlg = current as SceneFrame | null;
        if (actionCurDlg) {
          if (actionCurDlg.action_description) {
            actionCurDlg.action_description += ' ' + stripped;
          } else {
            actionCurDlg.action_description = stripped;
          }
          actionCurDlg.raw_text += stripped + '\n';
        }
        charOffset += line.length + 1;
        continue;
      }
      // Strip parenthetical directions before storing as spoken text
      const cleaned = stripParentheticals(stripped);
      if (cleaned) {
        pendingDialogue.push(cleaned);
      }
      charOffset += line.length + 1;
      continue;
    }

    // ── Blank line ends dialogue
    if (!stripped) {
      flushDialogue();
      charOffset += line.length + 1;
      continue;
    }

    // ── Action line
    const actionCur = current as SceneFrame | null;
    if (actionCur && !pendingSpeaker) {
      if (actionCur.action_description) {
        actionCur.action_description += ' ' + stripped;
      } else {
        actionCur.action_description = stripped;
      }
      actionCur.raw_text += stripped + '\n';

      // Prefer full intro names ("MAYA CHEN (28)") before CAPS scan
      for (const fullName of extractActionIntroNames(stripped)) {
        if (!actionCur.characters_present.includes(fullName)) {
          actionCur.characters_present.push(fullName);
        }
      }

      // Multi-word ALL-CAPS only from action (shooting scripts CAPS-emphasize verbs:
      // GRABBED / LANDS / SCREAMS — single tokens are noise; names are "YOUNG BRUCE", "RA'S AL GHUL")
      const multiCaps = stripped.match(/\b([A-Z][A-Z][A-Z'.-]*(?:\s+[A-Z][A-Z'.-]+){1,3})\b/g) || [];
      for (const phrase of multiCaps) {
        const cleaned = phrase.replace(/\s+/g, ' ').trim();
        if (
          cleaned.length >= 5 &&
          cleaned.length <= 40 &&
          !ACTION_CAPS_SKIP.has(cleaned) &&
          !cleaned.split(/\s+/).every((w) => ACTION_CAPS_SKIP.has(w)) &&
          !actionCur.characters_present.includes(cleaned)
        ) {
          actionCur.characters_present.push(cleaned);
        }
      }
    } else if (!(current as SceneFrame | null) && stripped) {
      // Before first scene — section headers only (never FADE IN / THE END)
      if (
        SECTION_RE.test(stripped) &&
        stripped.length > 5 &&
        !NON_SCENE_SECTION.test(stripped) &&
        !SKIP_CUES.has(stripped.replace(/[:.]+$/, '').trim())
      ) {
        startScene(stripped, 'INT', stripped, '');
      }
    }

    charOffset += line.length + 1;
  }

  // Flush remaining
  flushDialogue();
  if (current) {
    finalizeScene(current);
    scenes.push(current);
  }

  return scenes;
}

/** Post-process a scene: extract moods, deduplicate characters. */
function finalizeScene(scene: SceneFrame): void {
  let allText = scene.action_description;
  for (const dl of scene.dialogue_lines) {
    allText += ' ' + dl.text;
  }
  scene.mood_keywords = extractMood(allText);

  // Deduplicate characters, preserving order
  const seen = new Set<string>();
  const unique: string[] = [];
  for (const c of scene.characters_present) {
    if (!seen.has(c)) {
      seen.add(c);
      unique.push(c);
    }
  }
  scene.characters_present = unique;
}

// ═══════════════════════════════════════════════════════════════════════════════
// FORMAT DETECTION
// ═══════════════════════════════════════════════════════════════════════════════

/** Detect the format of input text. Returns one of the 5 ScriptFormat values. */
export function detectFormat(text: string): ScriptFormat {
  const lines = text.split('\n');
  const nonEmpty = lines.map((l) => l.trim()).filter((l) => l.length > 0);
  const total = nonEmpty.length || 1;

  // Count screenplay indicators
  const slugCount = nonEmpty.filter((l) => SLUG_RE.test(l)).length;
  const capsCueCount = nonEmpty.filter((l) => isCharacterCue(l) !== null).length;

  // Screenplay: >=3 slug lines AND >=3 character cues
  if (slugCount >= 3 && capsCueCount >= 3) return 'screenplay';

  // Count markdown indicators
  const mdHeaderLines = nonEmpty.filter((l) => /^#{1,4}\s+/.test(l));
  const mdHeaders = mdHeaderLines.length;
  const hasBullets = nonEmpty.filter((l) => /^\s*[*\-\u2022]\s/.test(l)).length;
  const hasNumbered = nonEmpty.filter((l) => /^\s*\d+[.)]\s/.test(l)).length;
  const hasTables = nonEmpty.filter((l) => l.includes('|') && (l.match(/\|/g) || []).length >= 2).length;

  // Detect "fake headers" — if >60% of non-empty lines start with #
  const mdHeaderRatio = mdHeaders / total;
  const fakeHeaders = mdHeaderRatio > 0.5;

  if (fakeHeaders) {
    const strippedLines = nonEmpty.map((l) => l.replace(/^#{1,4}\s+/, ''));
    const longStripped = strippedLines.filter((l) => l.length > 80).length;
    if (longStripped / total > 0.3) return 'prose';
  }

  // Dialogue indicators
  const quotedLines = nonEmpty.filter((l) => l.includes('"')).length;
  const colonDialogue = nonEmpty.filter((l) => /^[A-Z][a-zA-Z\s]{1,30}:\s/.test(l)).length;

  // Lore indicators
  const loreKeywords = nonEmpty.filter((l) =>
    /\b(species|physiology|faction|lore|worldbuilding|hybrid|colony|ancient|descendant|civilization|planet|galaxy|coalition|empire|kingdom)\b/i.test(l)
  ).length;

  // Document indicators
  const docKeywords = nonEmpty.filter((l) =>
    /\b(brand|archetype|aesthetic|guidelines|manifesto|strategy|signature|industry|lane|production|platform|module)\b/i.test(l)
  ).length;

  // Character profile indicators
  const charProfileHeaders = mdHeaderLines.filter((l) =>
    /^#{1,3}\s+\*{0,2}[A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2}\*{0,2}\s*$/.test(l)
  ).length;

  // Prose indicators
  const checkLines = mdHeaders > 0 ? nonEmpty.map((l) => l.replace(/^#{1,4}\s+/, '')) : nonEmpty;
  const longLines = checkLines.filter((l) => l.length > 80).length;
  const longRatio = longLines / total;

  // Lore: markdown headers + lore keywords
  if (mdHeaders >= 3 && !fakeHeaders && loreKeywords >= 5) return 'lore';

  // Document: structured info, brand/profile docs
  if (hasBullets >= 5 || hasNumbered >= 3 || docKeywords >= 5 || hasTables >= 3) {
    if (mdHeaders >= 2 || hasNumbered >= 2) return 'document';
  }

  // Series bible / overview
  if (mdHeaders >= 2 && !fakeHeaders && charProfileHeaders >= 2) {
    if (loreKeywords >= 2) return 'lore';
    return 'document';
  }

  // Document with character profiles and bullet points
  if (mdHeaders >= 3 && !fakeHeaders && (hasBullets >= 3 || charProfileHeaders >= 2)) {
    return 'document';
  }

  // Markdown script
  if (mdHeaders >= 3 && !fakeHeaders && (colonDialogue >= 3 || quotedLines >= 5)) {
    return 'markdown_script';
  }

  // Prose: mostly long paragraph lines with some dialogue
  if (longRatio > 0.4 && quotedLines >= 2) return 'prose';
  if (longRatio > 0.5) return 'prose';

  // Markdown with headers but no strong dialogue = document
  if (mdHeaders >= 3 && !fakeHeaders) {
    if (hasBullets >= 3 || loreKeywords >= 2) {
      return loreKeywords >= 2 ? 'lore' : 'document';
    }
    return 'document';
  }

  // Fallback: bullets/numbered = document
  if (hasBullets >= 5 || hasNumbered >= 3) return 'document';

  // Long text without structure = prose
  if (longRatio > 0.3) return 'prose';

  // Default to screenplay (original behavior)
  return 'screenplay';
}

// ═══════════════════════════════════════════════════════════════════════════════
// SHARED HELPERS FOR NON-SCREENPLAY PARSERS
// ═══════════════════════════════════════════════════════════════════════════════

const NAME_STOPWORDS = new Set([
  'the', 'and', 'but', 'for', 'not', 'with', 'his', 'her', 'has', 'had',
  'was', 'are', 'this', 'that', 'they', 'them', 'then', 'than', 'into',
  'from', 'will', 'each', 'which', 'their', 'have', 'been', 'does', 'done',
  'just', 'only', 'very', 'also', 'about', 'after', 'before', 'between',
  'through', 'during', 'while', 'would', 'could', 'should', 'where', 'when',
  'what', 'there', 'here', 'other', 'some', 'many', 'most', 'more', 'much',
  'these', 'those', 'such', 'like', 'over', 'under', 'upon', 'both', 'same',
  'however', 'meanwhile', 'although', 'because', 'since', 'until', 'chapter',
  'section', 'note', 'season', 'episode', 'part', 'volume', 'series',
  'main', 'major', 'minor', 'key', 'core', 'first', 'last', 'next', 'new',
  'old', 'young', 'every', 'still', 'even', 'back', 'down', 'away', 'off',
]);

const FALSE_POSITIVE_NAMES = new Set([
  'The', 'This', 'That', 'These', 'Those', 'Each', 'Every', 'Some', 'Many',
  'Most', 'More', 'Much', 'Such', 'Like', 'Both', 'Same', 'Other', 'Another',
  'However', 'Meanwhile', 'Although', 'Because', 'Since', 'Until', 'After',
  'Before', 'During', 'While', 'Where', 'When', 'What', 'Which', 'Their',
  'Chapter', 'Section', 'Season', 'Episode', 'Part', 'Volume', 'Series',
  'Note', 'Status', 'Overview', 'Summary', 'Introduction', 'Conclusion',
  'Module', 'Table', 'Figure', 'Example', 'Key', 'Core', 'Main', 'Major',
  'Minor', 'First', 'Last', 'Next', 'New', 'Old', 'Young', 'Here', 'There',
  'Immediately', 'Throughout', 'Initially', 'Finally', 'Additionally',
  'Furthermore', 'Consequently', 'Subsequently', 'Previously', 'Currently',
  'Responding', 'Motivated', 'Alarmed', 'Overall', 'Instead',
  'Brand', 'Archetype', 'Aesthetic', 'Guidelines', 'Manifesto', 'Strategy',
  'Signature', 'Industry', 'Lane', 'Production', 'Platform', 'Advanced',
  'Technology', 'Constructs', 'Society', 'Locations', 'Characters', 'Arcs',
  'Background', 'Strengths', 'Tendencies', 'Visual', 'Growth', 'Skills',
  'Personality', 'Physical', 'Culture', 'Notable', 'Known', 'Female', 'Male',
  'Human', 'Accessories', 'Styling', 'Lighting', 'Camera', 'Color', 'Style',
  'Resolution', 'Composition', 'Subject', 'Medium', 'Artist', 'Description',
  'Effect', 'Setup', 'Vibe', 'Texture', 'Silhouette', 'Combine', 'Apply',
  'Select', 'Close', 'Wide', 'Angle', 'Shot', 'Full', 'High', 'Low',
  'Artistic', 'Movements', 'Genre', 'Rendering', 'Quality', 'Atmospheric',
  'Category', 'Component', 'Dimension', 'Hierarchy', 'Pillar', 'Power',
  'Combining', 'Framing', 'Shaping', 'Directing', 'Crafting', 'Mastering',
  'Learning', 'Ensuring', 'Prompt', 'Prompting', 'Negative', 'Simple',
  'Complex', 'Digital', 'Consistent', 'Natural', 'Interior', 'Overall',
  'Billionaire', 'Chosen', 'Arc', 'Canada',
  'Above', 'Below', 'Behind', 'Inside', 'Outside', 'Center', 'Deep',
  'Perhaps', 'Beneath', 'Beyond', 'Across', 'Along', 'Among', 'Around',
  'Between', 'Within', 'Without', 'Toward', 'Against', 'Nothing', 'Something',
  'Everything', 'Everyone', 'Anyone', 'Nobody', 'Somebody', 'Anything',
  'Aliens', 'But', 'And', 'For', 'Not', 'Just', 'Now', 'Then', 'Yet',
  'Also', 'Only', 'Even', 'Still', 'Already', 'Always', 'Never', 'Almost',
  'Enough', 'Rather', 'Quite', 'Once', 'Twice', 'Suddenly', 'Slowly',
  'Quickly', 'Carefully', 'Clearly', 'Certainly', 'Exactly', 'Simply',
  'Truly', 'Merely', 'Barely', 'Hardly', 'Nearly', 'Roughly', 'Likely',
  'Night', 'Morning', 'Evening', 'Afternoon', 'Midnight', 'Dawn', 'Dusk',
  'Today', 'Tomorrow', 'Yesterday', 'Day', 'Week', 'Month', 'Year',
  'Finds', 'Creates', 'Begins', 'Starts', 'Ends', 'Makes', 'Takes',
  'Gives', 'Tells', 'Knows', 'Thinks', 'Feels', 'Seems', 'Appears',
  'Becomes', 'Remains', 'Continues', 'Includes', 'Requires', 'Provides',
  'Follows', 'Leads', 'Brings', 'Shows', 'Turns', 'Holds', 'Keeps',
  'Reaches', 'Pulls', 'Pushes', 'Opens', 'Closes', 'Attempts', 'Produces',
  'All', 'With', 'From', 'Into', 'Through', 'Under', 'Over', 'Upon',
  'Females', 'Males', 'Hybrid', 'Species', 'Colony', 'Entry',
  'Eco', 'Falls', 'Control',
  'Aesthetics', 'Align', 'Attempting', 'Cinematographer', 'Combining',
  'Creates', 'Decreases', 'Details', 'Drama', 'Editorial', 'Increases',
  'Come', 'How', 'Let', 'His', 'Her', 'Its', 'Our', 'Your', 'My',
  'She', 'He', 'They', 'We', 'You', 'Who', 'Whom', 'Whose', 'Him',
  'Great', 'Small', 'Large', 'Long', 'Short', 'Big', 'Little', 'Far',
  'Near', 'Right', 'Wrong', 'True', 'False', 'Good', 'Bad', 'Best',
  'Worst', 'Real', 'Own', 'Same', 'Different', 'Several', 'Few',
  'Relative', 'Absolute', 'Critical', 'Essential', 'Important',
  'Particular', 'Specific', 'General', 'Various', 'Certain',
  'Internet', 'International', 'Convention', 'Conference', 'Coalition',
  'Industries', 'University', 'Institute', 'Organization', 'Association',
  'Republic', 'Empire', 'Kingdom', 'Nation', 'Government', 'Council',
  'Committee', 'Commission', 'Department', 'Division', 'Bureau', 'Agency',
  'Confidence', 'Consistency', 'Clarity', 'Extreme', 'Enclosing',
  'Emulation', 'Eye', 'Emotion', 'Fabric', 'Cyberpunk', 'Deco',
  'Intensity', 'Warmth', 'Focus', 'Play', 'Serenity',
  'Bible',
  'Halfway', 'Really', 'Slowly', 'Gently', 'Softly', 'Proudly',
  'Precisely', 'Desperately', 'Deliberately', 'Reluctantly',
  'Silently', 'Eagerly', 'Anxiously', 'Calmly', 'Firmly',
  'Dad', 'Mom', 'Mother', 'Father', 'Brother', 'Sister',
  'Art', 'Film', 'Fashion', 'Hair', 'Clothing', 'Era', 'Hook',
  'Humor', 'Image', 'Gothic', 'Gogh', 'Guide', 'Generate',
  'Frames', 'Prompt', 'Syntax', 'Type', 'Effect', 'Position',
  'Purpose', 'Result', 'Process', 'Method', 'Technique',
  // Prose sentence-start / number words
  'Tonight', 'Today', 'Tomorrow', 'Yesterday', 'Thirty', 'Twenty',
  'Three', 'Four', 'Five', 'Six', 'Seven', 'Eight', 'Nine', 'Ten',
  'Hundred', 'Thousand', 'Wait', 'Look', 'Stay', 'Listen', 'Seriously',
  'Patience', 'Schedule', 'Destination', 'Confinement', 'Hello', 'World',
  'Thank', 'Yes', 'Can', 'Big', 'Later', 'Soon', 'Perhaps', 'Maybe',
  'Instead', 'Finally', 'Suddenly', 'Already', 'Still', 'Even', 'Only',
  'Also', 'Enough', 'Something', 'Everything', 'Everyone', 'Anyone',
  'Somebody', 'Anybody', 'Nobody', 'Somewhere', 'Anywhere', 'Elsewhere',
  'Way', 'Well', 'Though', 'Thus', 'Yet', 'Hence', 'Indeed',
  'Network', 'Wants', 'Factions', 'Technologies', 'Diver',
  'Yeah', 'Yep', 'Okay', 'Anyways', 'Anyway', 'Sorry', 'Check', 'Cool',
  'Gpt', 'Chatgpt', 'Options', 'Silence', 'Because', 'Stuff', 'Thing',
  // Ethnonyms (not personal names)
  'Japanese', 'Chinese', 'American', 'Korean', 'British', 'French', 'German',
  'Italian', 'Spanish', 'Russian', 'Indian', 'Mexican', 'Australian',
]);

const SPEECH_VERBS = new Set([
  'said', 'says', 'asked', 'whispered', 'shouted', 'replied', 'answered',
  'muttered', 'exclaimed', 'called', 'cried', 'declared', 'announced',
  'murmured', 'yelled', 'screamed', 'demanded', 'insisted', 'suggested',
  'continued', 'added', 'noted', 'remarked', 'observed', 'explained',
  'responded', 'spoke', 'told', 'stated', 'wondered', 'breathed',
]);

const SETTING_WORDS_RE = new RegExp(
  '\\b(room|hall|chamber|office|street|road|city|town|village|house|home|' +
  'building|tower|castle|palace|temple|church|forest|mountain|river|lake|' +
  'ocean|sea|beach|island|cave|garden|park|station|airport|port|bridge|' +
  'laboratory|lab|library|school|hospital|prison|ship|spacecraft|observatory|' +
  'apartment|mansion|cabin|cottage|shop|store|market|plaza|square|' +
  'headquarters|base|compound|facility|arena|stadium|theater|museum|' +
  'kitchen|bedroom|bathroom|basement|attic|rooftop|balcony|courtyard|' +
  'garage|warehouse|factory|studio|restaurant|bar|cafe|club|lobby|' +
  'corridor|hallway|stairway|elevator|deck|bridge|cockpit|hangar)\\b',
  'gi',
);

/**
 * Extract proper nouns (capitalized words) that appear at least `minCount` times.
 * Returns names sorted by frequency (most common first).
 */
function extractProperNames(text: string, minCount: number = 2): string[] {
  // Include Unicode letters via \p{L} (accented proper names, etc.)
  const singleCaps = text.match(/\b([A-Z][\p{L}]{2,})\b/gu) || [];
  const multiCapsRe =
    /\b((?:Dr\.|Mr\.|Mrs\.|Ms\.|Captain|Commander|Professor|King|Queen|Prince|Princess|Lord|Lady|Sir|Agent)\s+[A-Z][\p{L}]+(?:\s+[A-Z][\p{L}]+)?)\b/gu;
  const multiCaps: string[] = [];
  let mm: RegExpExecArray | null;
  while ((mm = multiCapsRe.exec(text)) !== null) {
    multiCaps.push(mm[1]);
  }

  // Multi-word proper names without titles (ships, orgs, full personal names)
  const multiPlainRe = /\b([A-Z][\p{L}]+(?:\s+[A-Z][\p{L}]+){1,3})\b/gu;
  while ((mm = multiPlainRe.exec(text)) !== null) {
    const phrase = mm[1];
    // Skip if every token is a known false positive
    const tokens = phrase.split(/\s+/);
    if (tokens.every((t) => FALSE_POSITIVE_NAMES.has(t) || NAME_STOPWORDS.has(t.toLowerCase()))) continue;
    if (tokens.some((t) => !FALSE_POSITIVE_NAMES.has(t) && !NAME_STOPWORDS.has(t.toLowerCase()))) {
      multiCaps.push(phrase);
    }
  }

  const counts = new Map<string, number>();

  for (const name of singleCaps) {
    if (!FALSE_POSITIVE_NAMES.has(name) && !NAME_STOPWORDS.has(name.toLowerCase())) {
      counts.set(name, (counts.get(name) || 0) + 1);
    }
  }

  for (const name of multiCaps) {
    counts.set(name, (counts.get(name) || 0) + 1);
    const parts = name.split(/\s+/);
    const last = parts[parts.length - 1];
    if (!FALSE_POSITIVE_NAMES.has(last) && !NAME_STOPWORDS.has(last.toLowerCase())) {
      counts.set(last, (counts.get(last) || 0) + 1);
    }
  }

  return [...counts.entries()]
    .filter(([, count]) => count >= minCount)
    .sort((a, b) => b[1] - a[1])
    .map(([name]) => name);
}

/** Extract location names from descriptive text using setting words. */
function extractLocationsFromText(text: string): string[] {
  const locations = new Set<string>();
  let m: RegExpExecArray | null;
  const re = new RegExp(SETTING_WORDS_RE.source, 'gi');
  while ((m = re.exec(text)) !== null) {
    const start = Math.max(0, m.index - 40);
    const end = Math.min(text.length, m.index + m[0].length + 20);
    const context = text.slice(start, end);
    const escapedWord = m[0].replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    const locMatch = context.match(
      new RegExp('(?:the\\s+|at\\s+|in\\s+|to\\s+)?([A-Z][a-zA-Z\\s]{0,30}?' + escapedWord + ')', 'i')
    );
    if (locMatch) {
      const loc = locMatch[1].trim();
      if (loc.length > 3) locations.add(loc);
    } else {
      locations.add(m[0].trim());
    }
  }
  return [...locations];
}

/** Extract dialogue from quoted speech with attribution. */
function extractDialogueFromQuotes(text: string): DialogueLine[] {
  const dialogues: DialogueLine[] = [];
  const quoteRe = /"([^"]{5,})"/g;
  const speechVerbPattern = [...SPEECH_VERBS].join('|');
  let qm: RegExpExecArray | null;

  while ((qm = quoteRe.exec(text)) !== null) {
    const quoteText = qm[1];
    const before = text.slice(Math.max(0, qm.index - 60), qm.index);
    const after = text.slice(qm.index + qm[0].length, Math.min(text.length, qm.index + qm[0].length + 60));

    let speaker: string | null = null;

    // Check after: said Name, asked Name
    const afterMatch = after.match(new RegExp('(?:' + speechVerbPattern + ')\\s+([A-Z][a-z]+)'));
    if (afterMatch) {
      speaker = afterMatch[1];
    } else {
      // Check before: Name said,
      const beforeMatch = before.match(new RegExp('([A-Z][a-z]+)\\s+(?:' + speechVerbPattern + ')'));
      if (beforeMatch) {
        speaker = beforeMatch[1];
      }
    }

    if (speaker && !FALSE_POSITIVE_NAMES.has(speaker)) {
      dialogues.push({
        character: speaker,
        text: quoteText,
        emotion: classifyEmotion(quoteText),
        offset: qm.index,
      });
    }
  }

  return dialogues;
}

// ═══════════════════════════════════════════════════════════════════════════════
// MARKDOWN SCRIPT PARSER
// ═══════════════════════════════════════════════════════════════════════════════

function parseMarkdownScript(text: string): SceneFrame[] {
  const lines = text.split('\n');
  const scenes: SceneFrame[] = [];
  let sceneCounter = 0;
  let currentLines: string[] = [];
  let currentHeading = '';
  let charOffset = 0;

  function flushSection(): void {
    if (!currentHeading && currentLines.length === 0) return;

    sceneCounter++;
    const sectionText = currentLines.join('\n');

    // Extract characters from this section
    const chars = extractProperNames(sectionText, 1);

    // Extract dialogue
    const dialogues = extractDialogueFromQuotes(sectionText);
    // Also check Name: dialogue pattern
    for (const line of currentLines) {
      const m = line.trim().match(/^(?:\*\*)?([A-Z][a-zA-Z\s]{1,25})(?:\*\*)?:\s+(.+)/);
      if (m) {
        const speaker = m[1].trim();
        if (!FALSE_POSITIVE_NAMES.has(speaker)) {
          const dlText = m[2].trim();
          dialogues.push({
            character: speaker,
            text: dlText,
            emotion: classifyEmotion(dlText),
            offset: 0,
          });
          if (!chars.includes(speaker)) chars.push(speaker);
        }
      }
    }

    // Add dialogue speakers to characters
    for (const dl of dialogues) {
      if (!chars.includes(dl.character)) chars.push(dl.character);
    }

    // Determine location
    let location = currentHeading || 'UNKNOWN';
    const locMatch = currentHeading.match(/(?:INT\.|EXT\.)\s*(.+?)(?:\s*[-—]|$)/i);
    if (locMatch) location = locMatch[1].trim();

    const action = currentLines
      .filter((l) => l.trim() && !l.trim().startsWith('#'))
      .map((l) => l.trim())
      .join(' ')
      .slice(0, 500);

    const scene: SceneFrame = {
      scene_number: sceneCounter,
      location,
      time_of_day: normalizeTime(currentHeading),
      int_ext: 'INT',
      characters_present: chars.slice(0, 20),
      action_description: action,
      mood_keywords: [],
      dialogue_lines: dialogues,
      scene_heading: currentHeading,
      raw_text: sectionText,
      offset: charOffset,
    };
    finalizeScene(scene);
    scenes.push(scene);
  }

  for (const line of lines) {
    const stripped = line.trim();
    const headerMatch = stripped.match(/^#{1,4}\s+(.+)/);
    if (headerMatch) {
      flushSection();
      currentHeading = headerMatch[1].trim();
      currentLines = [];
      charOffset += line.length + 1;
      continue;
    }
    currentLines.push(stripped);
    charOffset += line.length + 1;
  }

  flushSection();
  return scenes;
}

// ═══════════════════════════════════════════════════════════════════════════════
// PROSE PARSER
// ═══════════════════════════════════════════════════════════════════════════════

/** Target and max chars per prose scene chunk. */
const PROSE_TARGET_CHARS = 1500;
const PROSE_MAX_CHARS = 3000;

/**
 * Split a prose body into paragraph-grouped chunks of roughly PROSE_TARGET_CHARS.
 * Keeps contiguous paragraphs together until the target is exceeded.
 */
function splitBodyIntoParagraphChunks(body: string, header: string): Array<{ header: string; body: string }> {
  const chunks: Array<{ header: string; body: string }> = [];
  const paragraphs = body.split(/\n[ \t]*\n/);
  let batch: string[] = [];
  let batchLen = 0;
  let firstChunk = true;

  for (const para of paragraphs) {
    const pLen = para.trim().length;
    if (batchLen + pLen > PROSE_TARGET_CHARS && batchLen > 0) {
      chunks.push({ header: firstChunk ? header : '', body: batch.join('\n\n').trim() });
      firstChunk = false;
      batch = [para];
      batchLen = pLen;
    } else {
      batch.push(para);
      batchLen += pLen + 2;
    }
  }
  if (batch.length > 0) {
    chunks.push({ header: firstChunk ? header : '', body: batch.join('\n\n').trim() });
  }
  return chunks.filter((c) => c.body.trim().length > 0);
}

function parseProse(text: string): SceneFrame[] {
  // Clean markdown heading markers
  const cleanedLines: string[] = [];
  for (const line of text.split('\n')) {
    let stripped = line.trim();
    if (stripped.startsWith('# ')) stripped = stripped.slice(2);
    cleanedLines.push(stripped);
  }
  const cleanedText = cleanedLines.join('\n');

  // ── Step 1: Structural break detection ───────────────────────────────────
  // Detect any line that signals a new major section:
  //   - Markdown headers: ## Title, ### Sub, etc.
  //   - Chapter/Part markers: CHAPTER 1, Chapter One, PART I, Part 2:
  //   - Horizontal rules: ---, ***, ===  (3+ chars on their own line)
  //   - Numbered section lines at line-start: "1. Title" or "I. Title"
  // Allow mid-paragraph chapter breaks ("…awaited. Chapter 5: The Long Journey")
  // as well as line-start headers and markdown/HR markers.
  const STRUCTURAL_RE =
    /(?:^|\n|[.!?]\s+)([ \t]*(?:#{1,4} [^\n]+|(?:CHAPTER|Chapter|PART|Part) [\dIVXivxA-Za-z]+(?:[:\. ][^\n]*)?|[-*=]{3,}[ \t]*|[\dIVX]+[.)]\s+[A-Z][^\n]{0,80}))(?=\n|$)/gm;

  type BreakInfo = { index: number; header: string; endIndex: number };
  const breaks: BreakInfo[] = [];
  let bm: RegExpExecArray | null;
  const structRe = new RegExp(STRUCTURAL_RE.source, 'gm');
  while ((bm = structRe.exec(cleanedText)) !== null) {
    const raw = bm[1].trim();
    // Derive a clean heading from the matched text
    const heading = raw
      .replace(/^#{1,4}\s+/, '')
      .replace(/^[-*=]{3,}\s*$/, '')
      .trim();
    breaks.push({ index: bm.index, header: heading, endIndex: bm.index + bm[0].length });
  }

  // ── Step 2: Build raw segments from break positions ──────────────────────
  type RawSegment = { header: string; body: string };
  const rawSegments: RawSegment[] = [];

  if (breaks.length > 0) {
    // Preamble text before the first structural break
    const pre = cleanedText.slice(0, breaks[0].index).trim();
    if (pre) rawSegments.push({ header: '', body: pre });

    for (let i = 0; i < breaks.length; i++) {
      const { endIndex, header } = breaks[i];
      const bodyEnd = i + 1 < breaks.length ? breaks[i + 1].index : cleanedText.length;
      const body = cleanedText.slice(endIndex, bodyEnd).trim();
      if (body || header) rawSegments.push({ header, body });
    }
  } else {
    // No structural breaks — try triple newlines as a coarser split
    const tripleBlocks = cleanedText.split(/\n[ \t]*\n[ \t]*\n/);
    for (const block of tripleBlocks) {
      const b = block.trim();
      if (b) rawSegments.push({ header: '', body: b });
    }
    if (rawSegments.length === 0) rawSegments.push({ header: '', body: cleanedText.trim() });
  }

  // ── Step 3: Sub-split any segment > PROSE_MAX_CHARS into paragraph chunks ─
  const chunks: RawSegment[] = [];
  for (const seg of rawSegments) {
    if (!seg.body && !seg.header) continue;
    if (seg.body.length <= PROSE_MAX_CHARS) {
      chunks.push(seg);
    } else {
      const subChunks = splitBodyIntoParagraphChunks(seg.body, seg.header);
      chunks.push(...subChunks);
    }
  }

  if (chunks.length === 0) chunks.push({ header: '', body: cleanedText.trim() });

  // ── Step 4: Build SceneFrames ─────────────────────────────────────────────
  const allNames = extractProperNames(cleanedText, 2);
  const scenes: SceneFrame[] = [];
  let sceneCounter = 0;
  let charOffset = 0;

  for (const chunk of chunks) {
    const sectionText = chunk.body;
    if (!sectionText.trim()) {
      charOffset += sectionText.length + 1;
      continue;
    }

    sceneCounter++;

    // Characters present in this chunk
    const sectionNames = extractProperNames(sectionText, 1);
    let chars = sectionNames.filter((n) => allNames.includes(n));
    if (chars.length === 0) chars = sectionNames.slice(0, 10);

    // Dialogue from quoted speech
    const dialogues = extractDialogueFromQuotes(sectionText);
    for (const dl of dialogues) {
      if (!chars.includes(dl.character)) chars.push(dl.character);
    }

    // Location from setting vocabulary
    const locations = extractLocationsFromText(sectionText);
    const heading = chunk.header || `Scene ${sceneCounter}`;
    const location = locations.length > 0 ? locations[0] : heading;
    const action = sectionText.trim().slice(0, 500);

    const scene: SceneFrame = {
      scene_number: sceneCounter,
      location,
      time_of_day: normalizeTime(sectionText),
      int_ext: 'INT',
      characters_present: chars.slice(0, 20),
      action_description: action,
      mood_keywords: [],
      dialogue_lines: dialogues,
      scene_heading: heading,
      raw_text: sectionText,
      offset: charOffset,
    };
    finalizeScene(scene);
    scenes.push(scene);
    charOffset += sectionText.length + 1;
  }

  return scenes;
}

// ═══════════════════════════════════════════════════════════════════════════════
// DOCUMENT PARSER
// ═══════════════════════════════════════════════════════════════════════════════

function parseDocument(text: string): SceneFrame[] {
  // ── Collect all structural break positions ───────────────────────────────
  // Patterns detected (in order of priority):
  //   1. Markdown headers: ## Title, ### Sub
  //   2. Numbered sections: 1. Title, 1) Title
  //   3. ALL-CAPS section headers (whole line, 3–60 chars)
  //   4. Horizontal rules: ---, ***, ===
  type HMatch = { header: string; start: number; end: number };
  const headerMatches: HMatch[] = [];

  // Markdown headers + numbered sections
  const mdRe = /(?:^|\n)(#{1,4}\s+(.+)|(\d+[.)]\s+[^\n]+))/g;
  let hm: RegExpExecArray | null;
  while ((hm = mdRe.exec(text)) !== null) {
    const header = ((hm[2] || hm[3]) || '').trim().replace(/\*\*/g, '');
    headerMatches.push({ header, start: hm.index, end: hm.index + hm[0].length });
  }

  // ALL-CAPS lines (e.g. "OVERVIEW", "BACKGROUND", "THE HIERARCHY OF POWER")
  const capsRe = /(?:^|\n)((?:THE )?[A-Z][A-Z :'"\-—,\.]{2,58}[A-Z])[ \t]*(?=\n|$)/gm;
  while ((hm = capsRe.exec(text)) !== null) {
    // Skip if this position is already covered by a markdown match
    const alreadyCovered = headerMatches.some(
      (m) => hm!.index >= m.start && hm!.index < m.end
    );
    if (!alreadyCovered) {
      const header = hm[1].trim().replace(/\*\*/g, '');
      headerMatches.push({ header, start: hm.index, end: hm.index + hm[0].length });
    }
  }

  // Horizontal rules (---  ***  ===)
  const hRuleRe = /(?:^|\n)([-*=]{3,})[ \t]*(?=\n|$)/gm;
  while ((hm = hRuleRe.exec(text)) !== null) {
    const alreadyCovered = headerMatches.some(
      (m) => hm!.index >= m.start && hm!.index < m.end
    );
    if (!alreadyCovered) {
      headerMatches.push({ header: '', start: hm.index, end: hm.index + hm[0].length });
    }
  }

  // Sort by position, remove overlaps
  headerMatches.sort((a, b) => a.start - b.start);
  const dedupedHeaders: HMatch[] = [];
  for (const h of headerMatches) {
    if (dedupedHeaders.length === 0 || h.start >= dedupedHeaders[dedupedHeaders.length - 1].end) {
      dedupedHeaders.push(h);
    }
  }

  // ── Build raw sections from break positions ──────────────────────────────
  const rawSections: Array<[string, string]> = [];
  if (dedupedHeaders.length > 0) {
    for (let i = 0; i < dedupedHeaders.length; i++) {
      const { header, end } = dedupedHeaders[i];
      const nextStart = i + 1 < dedupedHeaders.length ? dedupedHeaders[i + 1].start : text.length;
      const body = text.slice(end, nextStart).trim();
      if (body || header) rawSections.push([header, body]);
    }
  } else {
    const paragraphs = text.split(/\n\s*\n/);
    paragraphs.forEach((para, i) => {
      if (para.trim()) rawSections.push([`Section ${i + 1}`, para.trim()]);
    });
  }

  // ── Sub-split large sections by paragraph grouping ───────────────────────
  const sections: Array<[string, string]> = [];
  for (const [header, body] of rawSections) {
    if (body.length <= PROSE_MAX_CHARS) {
      sections.push([header, body]);
    } else {
      const subChunks = splitBodyIntoParagraphChunks(body, header);
      for (const c of subChunks) sections.push([c.header, c.body]);
    }
  }

  const allNames = extractProperNames(text, 2);
  const scenes: SceneFrame[] = [];
  let sceneCounter = 0;
  let charOffset = 0;

  for (const [header, body] of sections) {
    if (!body.trim() && !header) continue;

    sceneCounter++;
    const fullSection = header + '\n' + body;

    const chars: string[] = [];

    // Check if this section IS a character profile
    const charProfile = header.match(/^([A-Z][a-zA-Z\s]+?)(?:\s*\(.*?\))?\s*$/);
    if (charProfile) {
      let name = charProfile[1].trim().replace(/\*\*/g, '');
      if (name && !FALSE_POSITIVE_NAMES.has(name) && name.length < 40) {
        chars.push(name);
      }
    }

    // Extract names from body
    const sectionNames = extractProperNames(fullSection, 1);
    for (const n of sectionNames) {
      if (!chars.includes(n) && allNames.includes(n)) chars.push(n);
    }
    if (chars.length === 0) {
      for (const n of sectionNames.slice(0, 10)) {
        if (!chars.includes(n)) chars.push(n);
      }
    }

    // Profile-style names
    for (const line of body.split('\n')) {
      const m = line.trim().match(/^(?:\*\*)?([A-Z][a-zA-Z\s]{1,30})(?:\*\*)?\s*[:(]/);
      if (m) {
        let name = m[1].trim().replace(/\*\*/g, '');
        if (!chars.includes(name) && !FALSE_POSITIVE_NAMES.has(name) && name.length < 30) {
          chars.push(name);
        }
      }
    }

    // Archetype patterns: "N. Name (The Archetype)"
    const archetypeRe = /\d+\.\s+([A-Z][a-z]+(?:\s+[A-Z]?[a-z]+)?)\s*\(/g;
    let am: RegExpExecArray | null;
    while ((am = archetypeRe.exec(fullSection)) !== null) {
      const name = am[1].trim();
      if (!chars.includes(name) && !FALSE_POSITIVE_NAMES.has(name)) {
        chars.push(name);
      }
    }

    const location = header || `Section ${sceneCounter}`;
    const action = body.trim().slice(0, 500);

    const scene: SceneFrame = {
      scene_number: sceneCounter,
      location,
      time_of_day: 'day',
      int_ext: 'INT',
      characters_present: chars.slice(0, 20),
      action_description: action,
      mood_keywords: [],
      dialogue_lines: [],
      scene_heading: header,
      raw_text: fullSection,
      offset: charOffset,
    };
    finalizeScene(scene);
    scenes.push(scene);
    charOffset += fullSection.length + 1;
  }

  return scenes;
}

// ═══════════════════════════════════════════════════════════════════════════════
// LORE PARSER
// ═══════════════════════════════════════════════════════════════════════════════

function parseLore(text: string): SceneFrame[] {
  // ── Collect markdown headers ──────────────────────────────────────────────
  const headerRe = /(?:^|\n)(#{1,4})\s+\*{0,2}(.+?)\*{0,2}\s*$/gm;
  const headerMatches: Array<{ header: string; level: number; end: number; matchStart: number }> = [];
  let hm: RegExpExecArray | null;
  while ((hm = headerRe.exec(text)) !== null) {
    headerMatches.push({
      header: hm[2].trim().replace(/\*\*/g, ''),
      level: hm[1].length,
      end: hm.index + hm[0].length,
      matchStart: hm.index,
    });
  }

  // ── If no markdown headers, try ALL-CAPS and horizontal-rule breaks ───────
  if (headerMatches.length === 0) {
    // ALL-CAPS lines like "GEOGRAPHY", "THE FACTIONS", "HISTORY & LORE"
    const capsRe = /(?:^|\n)((?:THE )?[A-Z][A-Z :'"\-—,\.]{2,58}[A-Z])[ \t]*(?=\n|$)/gm;
    const hRuleRe = /(?:^|\n)([-*=]{3,})[ \t]*(?=\n|$)/gm;
    const altBreaks: Array<{ header: string; end: number; matchStart: number }> = [];
    while ((hm = capsRe.exec(text)) !== null) {
      altBreaks.push({
        header: hm[1].trim(),
        matchStart: hm.index,
        end: hm.index + hm[0].length,
      });
    }
    while ((hm = hRuleRe.exec(text)) !== null) {
      const alreadyCovered = altBreaks.some(
        (b) => hm!.index >= b.matchStart && hm!.index < b.end
      );
      if (!alreadyCovered) {
        altBreaks.push({ header: '', matchStart: hm.index, end: hm.index + hm[0].length });
      }
    }
    altBreaks.sort((a, b) => a.matchStart - b.matchStart);

    if (altBreaks.length === 0) return parseDocument(text);

    // Build sections from these alt breaks, then route through lore scene builder
    const allNames = extractProperNames(text, 2);
    const scenes: SceneFrame[] = [];
    let sceneCounter = 0;
    let charOffset = 0;

    for (let i = 0; i < altBreaks.length; i++) {
      const { header, end } = altBreaks[i];
      const nextStart = i + 1 < altBreaks.length ? altBreaks[i + 1].matchStart : text.length;
      const body = text.slice(end, nextStart).trim();
      if (!body) { charOffset += header.length + 2; continue; }

      // Sub-split large bodies
      const bodyChunks: Array<{ header: string; body: string }> = body.length <= PROSE_MAX_CHARS
        ? [{ header, body }]
        : splitBodyIntoParagraphChunks(body, header);

      for (const chunk of bodyChunks) {
        if (!chunk.body.trim()) continue;
        sceneCounter++;
        const fullSection = (chunk.header ? chunk.header + '\n' : '') + chunk.body;
        const chars: string[] = [];
        if (/^[A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2}$/.test(chunk.header) && !FALSE_POSITIVE_NAMES.has(chunk.header)) {
          chars.push(chunk.header);
        }
        const sectionNames = extractProperNames(fullSection, 1);
        for (const n of sectionNames) {
          if (!chars.includes(n) && (allNames.includes(n) || chunk.body.length < 500)) chars.push(n);
        }
        const isLocation = /\b(location|place|city|planet|region|territory|realm|world|site|area|zone)\b/i.test(
          chunk.header + ' ' + chunk.body.slice(0, 200)
        );
        const scene: SceneFrame = {
          scene_number: sceneCounter,
          location: chunk.header || `Section ${sceneCounter}`,
          time_of_day: 'day',
          int_ext: isLocation ? 'EXT' : 'INT',
          characters_present: chars.slice(0, 20),
          action_description: chunk.body.trim().slice(0, 500),
          mood_keywords: [],
          dialogue_lines: [],
          scene_heading: chunk.header || `Section ${sceneCounter}`,
          raw_text: fullSection,
          offset: charOffset,
        };
        finalizeScene(scene);
        scenes.push(scene);
        charOffset += fullSection.length + 1;
      }
    }
    return scenes;
  }

  // Build raw sections from markdown headers
  const rawLoreSections: Array<{ header: string; level: number; body: string }> = [];
  for (let i = 0; i < headerMatches.length; i++) {
    const { header, level, end } = headerMatches[i];
    const nextStart = i + 1 < headerMatches.length ? headerMatches[i + 1].matchStart : text.length;
    const body = text.slice(end, nextStart).trim();
    rawLoreSections.push({ header, level, body });
  }

  // Sub-split large sections into paragraph chunks
  type LoreChunk = { header: string; body: string };
  const loreChunks: LoreChunk[] = [];
  for (const { header, body } of rawLoreSections) {
    if (!body.trim()) continue;
    if (body.length <= PROSE_MAX_CHARS) {
      loreChunks.push({ header, body });
    } else {
      const subChunks = splitBodyIntoParagraphChunks(body, header);
      for (const c of subChunks) loreChunks.push({ header: c.header, body: c.body });
    }
  }

  const allNames = extractProperNames(text, 2);
  const scenes: SceneFrame[] = [];
  let sceneCounter = 0;
  let charOffset = 0;

  for (const { header, body } of loreChunks) {
    if (!body.trim()) {
      charOffset += header.length + body.length + 2;
      continue;
    }

    sceneCounter++;
    const fullSection = (header ? header + '\n' : '') + body;

    const chars: string[] = [];

    // If header looks like a character name
    if (/^[A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2}$/.test(header)) {
      if (!FALSE_POSITIVE_NAMES.has(header)) chars.push(header);
    }

    // Extract names from body
    const sectionNames = extractProperNames(fullSection, 1);
    for (const n of sectionNames) {
      if (!chars.includes(n)) {
        if (allNames.includes(n) || body.length < 500) chars.push(n);
      }
    }

    // Faction/race/species names from bullet points
    const bulletRe = /(?:^\s*[*\-\u2022]\s*)([A-Z][a-zA-Z\s]+?)(?:\s*[:—\-]|\s+is\b|\s+are\b)/gm;
    let bm: RegExpExecArray | null;
    while ((bm = bulletRe.exec(body)) !== null) {
      const name = bm[1].trim().replace(/\*\*/g, '');
      if (!chars.includes(name) && !FALSE_POSITIVE_NAMES.has(name) && name.length < 30) {
        chars.push(name);
      }
    }

    // Determine if this is a location section
    const isLocation = /\b(location|place|city|planet|region|territory|realm|world|site|area|zone)\b/i.test(
      header + ' ' + body.slice(0, 200)
    );

    const scene: SceneFrame = {
      scene_number: sceneCounter,
      location: header || `Section ${sceneCounter}`,
      time_of_day: 'day',
      int_ext: isLocation ? 'EXT' : 'INT',
      characters_present: chars.slice(0, 20),
      action_description: body.trim().slice(0, 500),
      mood_keywords: [],
      dialogue_lines: [],
      scene_heading: header || `Section ${sceneCounter}`,
      raw_text: fullSection,
      offset: charOffset,
    };
    finalizeScene(scene);
    scenes.push(scene);
    charOffset += fullSection.length + 1;
  }

  return scenes;
}

// ═══════════════════════════════════════════════════════════════════════════════
// MULTI-FORMAT PARSER ENTRY POINT
// ═══════════════════════════════════════════════════════════════════════════════

/** Auto-detect format and parse. Returns [format_name, scenes]. */
export function parseScriptAuto(text: string): [ScriptFormat, SceneFrame[]] {
  const fmt = detectFormat(text);
  let scenes: SceneFrame[];

  switch (fmt) {
    case 'screenplay':
      scenes = parseScript(text);
      break;
    case 'markdown_script':
      scenes = parseMarkdownScript(text);
      break;
    case 'prose':
      scenes = parseProse(text);
      break;
    case 'document':
      scenes = parseDocument(text);
      break;
    case 'lore':
      scenes = parseLore(text);
      break;
    default:
      scenes = parseScript(text);
  }

  return [fmt, scenes];
}

// ─── Convenience ─────────────────────────────────────────────────────────────

export {
  normalizeTime,
  extractMood,
  classifyEmotion,
  isCharacterCue,
  extractProperNames,
  extractLocationsFromText,
  extractDialogueFromQuotes,
  parseMarkdownScript,
  parseProse,
  parseDocument,
  parseLore,
};
