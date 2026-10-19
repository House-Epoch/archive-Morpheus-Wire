/**
 * Dialogue Parser — Speaker extraction + emotion classification + edge graph
 *
 * Three detection patterns: post-attribution, pre-attribution, screenplay format.
 * Emotion classification via keyword lexicon (7 categories).
 * Edge builder creates speaker-transition graph with weights.
 *
 * Pure regex + keyword matching — no LLM dependency.
 */

import type { DialogueLine, Emotion, DialogueEdge } from '../types.js';

// ─── Dialogue cleaning ──────────────────────────────────────────────────────

/** Strip parenthetical stage directions and normalize whitespace. */
function cleanDialogue(text: string): string {
  let t = text;
  // Remove parenthetical directions: (beat), (sobbing), (to Sarah)
  t = t.replace(/\s*\([^)]*\)\s*/g, ' ');
  // Collapse whitespace
  t = t.replace(/\s{2,}/g, ' ');
  return t.trim();
}

// ─── Speech verbs ────────────────────────────────────────────────────────────

const SPEECH_VERBS =
  'said|asked|replied|whispered|shouted|murmured|muttered|exclaimed|called|' +
  'yelled|cried|sighed|laughed|snapped|demanded|insisted|suggested|offered|' +
  'warned|promised|admitted|confessed|explained|announced|declared|noted|' +
  'added|continued|began|finished|interrupted|groaned|screamed|hissed|' +
  'growled|pleaded|begged|confirmed|argued|responded|answered|stated|' +
  'observed|remarked|repeated|urged|conceded|protested';

// Quote characters (straight + curly)
const Q = '["""\u201C\u201D\u2018\u2019\'"]';
const NQ = '[^"""\u201C\u201D\u2018\u2019\'"]';

// ─── Emotion lexicon ────────────────────────────────────────────────────────

const EMOTION_LEXICON: Record<Exclude<Emotion, 'neutral'>, RegExp> = {
  hostile: /\b(kill|fight|attack|destroy|hate|rage|fury|anger|threat|betray|enemy|war|blood|death|die|murder|cruel|violent|slash|stab|shoot|punch|smash|wrath|scream|yell|snarl|growl|curse|damn|hostile|strike|burn)\b/gi,
  tense: /\b(fear|afraid|danger|risk|trap|escape|chase|flee|panic|worry|desperate|urgent|shock|gasp|tremble|sweat|nerve|dread|anxiety|suspense|cornered|tense|stalk|lurk|frozen|strain|squeeze|brace|wary|uneasy|ominous)\b/gi,
  fearful: /\b(terror|horror|nightmare|scream|dark|shadow|monster|haunt|shiver|chill|fright|petrified|helpless|doom|abyss|phantom|sinister)\b/gi,
  warm: /\b(love|kiss|embrace|tender|comfort|joy|happy|hug|caress|cherish|adore|devotion|affection|warmth|reunite|forgive|healing|soothe|home|family)\b/gi,
  playful: /\b(joke|tease|play|fun|grin|wink|dance|skip|tickle|giggle|silly|mischief|prank|game|laugh|chuckle|amuse|delight|smile|smirk|dry)\b/gi,
  reverent: /\b(sacred|divine|pray|worship|awe|wonder|miracle|holy|blessing|ancient|ritual|spirit|solemn|humble|grace|cathedral|temple|ceremony)\b/gi,
};

// ─── Emotion classifier ────────────────────────────────────────────────────

function classifyEmotion(text: string, context = ''): Emotion {
  const combined = `${text} ${context}`.toLowerCase();
  let bestEmotion: Emotion = 'neutral';
  let bestScore = 0;

  for (const [emotion, pattern] of Object.entries(EMOTION_LEXICON)) {
    const matches = combined.match(pattern);
    const score = matches?.length ?? 0;
    if (score > bestScore) {
      bestScore = score;
      bestEmotion = emotion as Emotion;
    }
  }

  return bestEmotion;
}

// ─── Character matching ─────────────────────────────────────────────────────

function matchToKnown(speaker: string, known: string[]): string | null {
  if (known.length === 0) return null;
  const sl = speaker.toLowerCase().trim();

  for (const c of known) {
    if (c.toLowerCase() === sl) return c;
  }
  for (const c of known) {
    const first = c.split(' ')[0].toLowerCase();
    if (first.length > 2 && first === sl) return c;
  }
  for (const c of known) {
    const parts = c.split(' ');
    if (parts.length > 1 && parts[parts.length - 1].toLowerCase() === sl) return c;
  }
  for (const c of known) {
    if (c.toLowerCase().includes(sl) || sl.includes(c.toLowerCase())) return c;
  }
  return null;
}

// ─── Dialogue extraction ────────────────────────────────────────────────────

const SKIP_NAMES = new Set([
  'THE', 'CUT TO', 'FADE IN', 'FADE OUT', 'FLASH', 'SMASH CUT',
  'END', 'CONTINUED', 'MONTAGE', 'BACK TO', 'INTERCUT',
]);

/**
 * Extract dialogue lines from script text using 3 pattern layers.
 *
 * Pattern 1: Post-attribution — "text," Speaker verb
 * Pattern 2: Pre-attribution — Speaker verb, "text"
 * Pattern 3: Screenplay format — CHARACTER NAME:\n dialogue text
 */
export function parseDialogue(
  scriptText: string,
  knownCharacters: string[] = [],
): DialogueLine[] {
  const lines: DialogueLine[] = [];

  // Pattern 1: Post-attribution
  const postAttr = new RegExp(
    `${Q}(${NQ}{3,})${Q}[,.]?\\s+(?:(\\w[\\w\\s'./-]*?)\\s+)?(?:${SPEECH_VERBS})(?:\\s+(\\w[\\w\\s'./-]*?))?[,.]?`,
    'gi',
  );
  let m: RegExpExecArray | null;
  while ((m = postAttr.exec(scriptText)) !== null) {
    const speaker = (m[2] || m[3] || '').trim();
    if (speaker.length > 0 && speaker.length < 40) {
      const text = cleanDialogue(m[1]);
      if (!text) continue;
      lines.push({
        character: speaker,
        text,
        emotion: classifyEmotion(text),
        offset: m.index,
      });
    }
  }

  // Pattern 2: Pre-attribution
  const preAttr = new RegExp(
    `(\\w[\\w\\s'./-]*?)\\s+(?:${SPEECH_VERBS})[,:]?\\s*${Q}(${NQ}{3,})${Q}`,
    'gi',
  );
  while ((m = preAttr.exec(scriptText)) !== null) {
    const speaker = m[1].trim();
    if (speaker.length > 0 && speaker.length < 40 && !speaker.includes('\n')) {
      const text = cleanDialogue(m[2]);
      if (!text) continue;
      lines.push({
        character: speaker,
        text,
        emotion: classifyEmotion(text),
        offset: m.index,
      });
    }
  }

  // Pattern 3: Screenplay format — CHARACTER NAME\n dialogue
  const screenplayRe = /^([A-Z][A-Z\s'\-.]+?)(?:\s*\([^)]+\))?\s*\n((?:(?![A-Z][A-Z\s]{2,}\n).+\n?)+)/gm;
  while ((m = screenplayRe.exec(scriptText)) !== null) {
    const speaker = m[1].trim();
    if (SKIP_NAMES.has(speaker) || speaker.length < 2 || speaker.length > 40) continue;
    const text = cleanDialogue(m[2]);
    if (text) {
      lines.push({
        character: speaker,
        text,
        emotion: classifyEmotion(text),
        offset: m.index,
      });
    }
  }

  // Normalize — match speakers to known characters
  for (const line of lines) {
    const matched = matchToKnown(line.character, knownCharacters);
    if (matched) line.character = matched;
  }

  // Deduplicate by offset proximity
  const sorted = lines.sort((a, b) => a.offset - b.offset);
  const seenOffsets: number[] = [];
  const unique: DialogueLine[] = [];
  for (const line of sorted) {
    if (seenOffsets.some((o) => Math.abs(o - line.offset) < 10)) continue;
    seenOffsets.push(line.offset);
    unique.push(line);
  }

  return unique;
}

// ─── Dialogue edges ─────────────────────────────────────────────────────────

/**
 * Build edges between consecutive speakers within an offset window.
 * Creates a speaker-transition graph with exchange counts and sample text.
 */
export function buildDialogueEdges(
  lines: DialogueLine[],
  window = 1000,
): DialogueEdge[] {
  if (lines.length < 2) return [];

  const sorted = [...lines].sort((a, b) => a.offset - b.offset);
  const edgeMap = new Map<string, { count: number; sample: string }>();

  for (let i = 0; i < sorted.length - 1; i++) {
    const a = sorted[i];
    const b = sorted[i + 1];
    if (a.character === b.character) continue;
    if (b.offset - a.offset > window) continue;

    const key = [a.character, b.character].sort().join('|||');
    const existing = edgeMap.get(key);
    if (existing) {
      existing.count++;
    } else {
      edgeMap.set(key, {
        count: 1,
        sample: `${a.character}: "${a.text.slice(0, 60)}..."`,
      });
    }
  }

  const edges: DialogueEdge[] = [];
  for (const [key, data] of edgeMap) {
    const [speaker, addressee] = key.split('|||');
    edges.push({
      speaker,
      addressee,
      exchangeCount: data.count,
      sample: data.sample,
    });
  }

  return edges.sort((a, b) => b.exchangeCount - a.exchangeCount);
}
