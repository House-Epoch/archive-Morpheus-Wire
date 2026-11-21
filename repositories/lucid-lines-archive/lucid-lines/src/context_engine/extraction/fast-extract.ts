/**
 * Fast Entity Extractor — SP1-based pre-filter
 *
 * Uses scene parser characters_present + location fields to collect candidate
 * entity names, then applies lightweight heuristic filters to reduce noise
 * before presenting candidates to the user for confirmation.
 *
 * No LLM calls. No heavy scoring. Pure string matching + sets + sorts.
 * Target: < 2 seconds for a full script, ~15-20 clean candidates output.
 */

import type { SceneFrame } from '../types.js';

// ─── Public Types ─────────────────────────────────────────────────────────────

export interface FastEntity {
  name: string;
  suggestedType: 'character' | 'location' | 'faction' | 'prop' | 'unknown';
  mentionCount: number;
  confidence: number; // 0-1, simple heuristic
  scenes: number[]; // scene numbers where they appear
  aliases?: string[];
}

// ─── Stoplist ─────────────────────────────────────────────────────────────────

const STOPLIST = new Set([
  // Document structure
  'Season', 'Episode', 'Chapter', 'Outline', 'Summary', 'Script', 'Scene', 'Act',
  'Series', 'Volume', 'Part', 'Section', 'Note', 'Draft', 'Title', 'Description',
  'Prologue', 'Epilogue', 'Introduction',
  // Common English words
  'The', 'She', 'Her', 'His', 'They', 'You', 'And', 'But', 'For', 'With',
  'This', 'That', 'Then', 'There', 'What', 'Where', 'When', 'How', 'Not',
  'Just', 'Are', 'Can', 'Does', 'Come', 'Back', 'One', 'Three', 'Yes',
  'Hello', 'Thank', 'However', 'Because', 'During', 'Through', 'Together',
  'Someone', 'Nothing', 'Being', 'Every', 'More', 'Really', 'Our', 'Your',
  'Their', 'First', 'Next', 'Another', 'Better', 'Slowly', 'Quickly',
  'Halfway', 'Immediately', 'Throughout', 'Meanwhile',
  // Prose sentence-start noise (capitalized mid-narrative)
  'Tonight', 'Today', 'Tomorrow', 'Yesterday', 'Thirty', 'Twenty', 'Hundred',
  'Wait', 'Six', 'Four', 'Five', 'Seven', 'Eight', 'Nine', 'Ten',
  'Look', 'Stay', 'Listen', 'Seriously', 'Patience', 'Schedule', 'Destination',
  'Confinement', 'Big', 'Deep', 'Small', 'Later', 'Soon', 'Perhaps', 'Maybe',
  'Instead', 'Finally', 'Suddenly', 'Already', 'Still', 'Even', 'Only', 'Also',
  'Enough', 'Something', 'Everything', 'Everyone', 'Anyone', 'Somebody',
  'Anybody', 'Nobody', 'Somewhere', 'Anywhere', 'Elsewhere', 'World',
  'Way', 'Well', 'Though', 'Thus', 'Yet', 'Hence', 'Indeed',
  'Network', 'Wants', 'Factions', 'Technologies', 'Diver',
  'Yeah', 'Yep', 'Okay', 'Anyways', 'Anyway', 'Sorry', 'Check', 'Cool',
  'Gpt', 'Chatgpt', 'Options', 'Silence', 'Because', 'Stuff', 'Thing',
  'Pants', 'Shirt', 'Dress', 'Octopus', 'Diver', 'Looks', 'Grabs', 'Away',
  'Him', 'Her', 'Them',
  // Common ethnonym adjectives (language-level, not project-specific)
  'Japanese', 'Chinese', 'American', 'Korean', 'British', 'French', 'German',
  'Italian', 'Spanish', 'Russian', 'Indian', 'Mexican', 'Australian',
  // Action/state words
  'Birth', 'Growth', 'Fear', 'Repair', 'Show', 'Let', 'Use', 'Day', 'May', 'Son',
  // Common titles/ranks (used standalone = noise)
  'Captain', 'Commander', 'Doctor', 'Officer', 'General', 'Colonel', 'Sergeant',
  'Lieutenant', 'Admiral', 'Major', 'Corporal',
  // Common nouns that appear as capitalized in scripts
  'Game', 'Grand', 'Merchant', 'Pitch', 'Props', 'Themes', 'Madame',
  'Young', 'Old', 'Man', 'Woman', 'Girl', 'Boy', 'Child', 'Baby',
  'King', 'Queen', 'Prince', 'Princess', 'Lord', 'Lady',
  'Night', 'Morning', 'Evening', 'Afternoon', 'Dark', 'Light',
  'Love', 'Death', 'War', 'Peace', 'Truth', 'Lies', 'Hope',
  'Room', 'House', 'Shop', 'Street', 'Door', 'Window', 'Floor',
  'Hand', 'Head', 'Eyes', 'Face', 'Heart', 'Mind', 'Body',
  // Other noise
  'Don', 'Grammar', 'Relay',
]);

const HEADING_WORDS = new Set([
  'season', 'episode', 'outline', 'summary', 'reference', 'quick', 'political',
  'entities', 'entity', 'profile', 'profiles', 'psychology', 'ritual', 'rituals',
  'work', 'notes', 'themes', 'theme', 'prop', 'props', 'world', 'threads',
  'thread', 'beats', 'beat', 'script', 'series', 'chapter', 'part', 'appendix',
]);

const NOISE_PHRASES = new Set([
  'quick reference',
  'political entities',
  'character profile',
  'character profiles',
  'work rituals',
  'season outline',
  'season 1 outline',
  'season one outline',
  'psychology',
  'profile',
  'profiles',
  'prop',
  'props',
  'theme',
  'themes',
]);

const SINGLE_WORD_DOCUMENT_NOISE = new Set([
  'voice',
  'fears',
  'attention',
  'consent',
  'tone',
  'needs',
  'public',
  'mid',
  // Generic establishment / structure words (need a proper name modifier)
  'brothel',
  'shop',
  'store',
  'office',
  'room',
  'street',
  'road',
  'bus',
  'end',
  'fin',
  // Character-bible / profile field labels and abstract traits
  'strengths',
  'weaknesses',
  'psychology',
  'behavior',
  'fatigue',
  'impulse',
  'courage',
  'dignity',
  'spectacle',
  'investigates',
  'redirect',
  'build',
  'drop',
  'talk',
  'micro',
  'post',
  'green',
  'ears',
  'tail',
  'section',
  'one',
  'line',
  'role',
  'function',
  'texture',
  'cadence',
  'phrasebank',
  'reads',
  'soft',
  'space',
  'bid',
  'boundaries',
  'alignment',
  'zords',
  'delight',
  'permission',
  'pick',
  'tease',
  'sample',
  'dialogue',
  'buttons',
]);

/** Bare ranks / transition leftovers that must never seed as characters. */
const ROLE_OR_TRANSITION_NOISE = new Set([
  'detective', 'commander', 'captain', 'sergeant', 'corporal', 'lieutenant',
  'officer', 'general', 'colonel', 'major', 'admiral', 'doctor', 'professor',
  'agent', 'inspector', 'chief', 'mrs', 'mr', 'ms', 'miss',
  'fade', 'out', 'fade out', 'fade out.', 'fade in', 'fade in.',
  'the end', 'end', 'fin', 'blackout', 'credits',
]);

/** Section/transition strings that sometimes land in scene.location. */
function isNonLocationHeading(name: string): boolean {
  const n = name.toLowerCase().replace(/[:.]+$/g, '').trim();
  if (ROLE_OR_TRANSITION_NOISE.has(n)) return true;
  if (/^fade\s+(in|out)/i.test(n)) return true;
  if (/^(the\s+)?end$/i.test(n)) return true;
  if (/^(act|scene|chapter|part|episode)\b/i.test(n)) return true;
  // Numbered outline section headers used as pseudo-locations in document parse
  if (/^\d+[\.\)]\s+/.test(name.trim())) return true;
  if (/\b(factions?|species|physiology|technology|characters?|arcs?|entities|locations|profiles?)\b/i.test(n) &&
      !hasFactionKeyword(name) &&
      !/\b(station|street|city|planet|earth|ship)\b/i.test(n)) {
    return true;
  }
  return false;
}

const LEADING_FACTION_NOISE = new Set([
  'joined',
  'major',
  'minor',
  'advanced',
  'main',
  'key',
  'political',
]);

const LOWERCASE_FRAGMENT_WORDS = new Set([
  'a', 'an', 'the', 'and', 'or', 'but', 'to', 'from', 'of', 'for', 'with', 'without',
  'inside', 'outside', 'into', 'onto', 'toward', 'towards', 'through', 'throughout',
  'across', 'around', 'before', 'after', 'beyond', 'under', 'over', 'between', 'against',
  'in', 'at', 'by', 'past', 'near', 'within', 'along', 'during', 'as', 'while', 'if',
  'then', 'already', 'still', 'just', 'help', 'helps', 'helped', 'walks', 'walked',
  'moves', 'moved', 'steps', 'stepped', 'entered', 'enters', 'left', 'leaves', 'leave',
  'show', 'shows', 'showed', 'give', 'gives', 'gave', 'caught', 'begin', 'began',
]);

// ─── Dedup Stopwords ──────────────────────────────────────────────────────────
// Generic words that should NOT trigger shared-component merges in dedup passes.

const DEDUP_STOPWORDS = new Set([
  // Place / building nouns (from spec)
  'king', 'queen', 'team', 'group', 'room', 'house', 'city', 'town', 'castle',
  'street', 'road', 'river', 'lake', 'mountain', 'forest', 'island', 'bay',
  'port', 'bridge', 'tower', 'hall', 'park', 'square', 'market', 'temple',
  'church', 'palace', 'garden', 'gate', 'wall', 'camp', 'fort', 'dock',
  'mine', 'cave', 'farm', 'mill', 'inn', 'shop', 'pub', 'bank', 'court',
  'prison', 'school', 'library', 'hospital', 'factory', 'station', 'office',
  'warehouse', 'arena', 'theater', 'museum', 'gallery', 'chapel',
  // Titles / ranks — prevents "Captain Lyron" + "Captain Drake" merging on "captain"
  'captain', 'commander', 'doctor', 'officer', 'general', 'colonel', 'sergeant',
  'lieutenant', 'admiral', 'major', 'corporal', 'lord', 'lady', 'prince', 'princess',
]);

// ─── Dedup Helpers ────────────────────────────────────────────────────────────

/** Levenshtein edit distance. */
function levenshtein(a: string, b: string): number {
  const m = a.length;
  const n = b.length;
  const dp: number[][] = Array.from({ length: m + 1 }, () => Array(n + 1).fill(0));
  for (let i = 0; i <= m; i++) dp[i][0] = i;
  for (let j = 0; j <= n; j++) dp[0][j] = j;
  for (let i = 1; i <= m; i++) {
    for (let j = 1; j <= n; j++) {
      dp[i][j] = a[i - 1] === b[j - 1]
        ? dp[i - 1][j - 1]
        : 1 + Math.min(dp[i - 1][j], dp[i][j - 1], dp[i - 1][j - 1]);
    }
  }
  return dp[m][n];
}

/** Normalize a name for dedup: lowercase, strip leading articles, collapse whitespace. */
function normalizeForDedup(name: string): string {
  return name
    .toLowerCase()
    .replace(/^(the|a|an)\s+/i, '')
    .replace(/[''`]/g, "'")
    .replace(/[^\w\s'-]/g, '')
    .replace(/\s+/g, ' ')
    .trim();
}

/** Extract significant components: words ≥3 chars, not in DEDUP_STOPWORDS. */
function nameComponents(name: string): string[] {
  return normalizeForDedup(name)
    .split(' ')
    .filter((w) => w.length >= 3 && !DEDUP_STOPWORDS.has(w));
}

/**
 * Morphological / ethnonym relatives must NOT merge
 * (stem + plural/adjective/ethnonym suffix are different entities).
 */
function isMorphologicalRelative(a: string, b: string): boolean {
  const [shorter, longer] = a.length <= b.length
    ? [normalizeForDedup(a), normalizeForDedup(b)]
    : [normalizeForDedup(b), normalizeForDedup(a)];
  if (!shorter || !longer || shorter === longer) return false;
  if (!longer.startsWith(shorter)) return false;
  const suffix = longer.slice(shorter.length);
  if (!suffix) return false;
  const morph = new Set([
    's', 'es', 'ed', 'ing', 'er', 'est', 'ly', 'n', "'s",
    'an', 'ian', 'ean', 'ese', 'ish', 'ite', 'ic',
  ]);
  if (morph.has(suffix)) return true;
  // stem + morph + optional plural
  if (suffix.endsWith('s') && morph.has(suffix.slice(0, -1))) return true;
  if (suffix.length <= 4 && ['ese', 'ian', 'ean', 'ish', 'an'].some((s) => suffix.endsWith(s))) {
    return true;
  }
  return false;
}

/**
 * True if `shorter` is a whole-token fragment of `longer`
 * (e.g. given name inside a full name). Not character-substring matches.
 */
function isFragmentOf(shorter: string, longer: string): boolean {
  const s = normalizeForDedup(shorter);
  const l = normalizeForDedup(longer);
  if (s === l || s.length >= l.length) return false;
  if (isMorphologicalRelative(shorter, longer)) return false;

  const lTokens = l.split(/\s+/).filter(Boolean);
  if (lTokens.includes(s)) return true;
  if (l.startsWith(s + ' ') || l.endsWith(' ' + s) || l.includes(' ' + s + ' ')) return true;

  const sc = nameComponents(shorter);
  const lc = nameComponents(longer);
  return sc.length > 0 && sc.every((c) => lc.some((lp) => lp === c));
}

/** Significant components shared between two names (with 1-edit tolerance for >5-char words). */
function sharedSignificantComponents(a: string, b: string): string[] {
  const ac = nameComponents(a);
  const bc = nameComponents(b);
  const shared: string[] = [];
  for (const ca of ac) {
    for (const cb of bc) {
      const maxDist = ca.length > 5 && cb.length > 5 ? 1 : 0;
      if (ca === cb || (maxDist > 0 && levenshtein(ca, cb) <= maxDist)) {
        shared.push(ca);
        break;
      }
    }
  }
  return shared;
}

/** True if two names are likely typos (1 edit per 5 chars, max 2 edits). */
function isTypo(a: string, b: string): boolean {
  const na = normalizeForDedup(a);
  const nb = normalizeForDedup(b);
  const dist = levenshtein(na, nb);
  const maxLen = Math.max(na.length, nb.length);
  return dist > 0 && dist <= Math.min(2, Math.ceil(maxLen / 5));
}

// ─── Faction Keywords ─────────────────────────────────────────────────────────

const FACTION_KEYWORDS = [
  'Industries', 'Coalition', 'Corp', 'Corporation', 'Organization', 'Guild',
  'Alliance', 'Empire', 'Kingdom', 'Council', 'Bureau', 'Agency', 'Company',
  'Federation', 'Union', 'Order', 'Institute', 'Foundation',
];

const FACTION_KEYWORDS_SET = new Set(FACTION_KEYWORDS);

const TITLE_PREFIX_RE = /^(?:Dr\.|Mr\.|Mrs\.|Ms\.|Captain|Professor|King|Queen|Prince|Princess|Lord|Lady|Sir|Agent|General|Colonel|Major|Sergeant|Detective|Inspector|Chief|Commander|Admiral)\b/i;

// ─── Known Locations ──────────────────────────────────────────────────────────

const KNOWN_LOCATIONS = new Set([
  // Planets / celestial
  'Earth', 'Mars', 'Moon', 'Venus', 'Jupiter', 'Saturn',
  // Countries
  'Japan', 'China', 'USA', 'America', 'France', 'Germany', 'Italy', 'Spain',
  'Russia', 'India', 'Brazil', 'Canada', 'Australia', 'Mexico', 'Korea',
  'England', 'Britain', 'Ireland', 'Sweden', 'Norway', 'Denmark',
  // Major cities / regions
  'Tokyo', 'Beijing', 'Paris', 'London', 'Berlin', 'Rome', 'Moscow',
  'NewYork', 'LosAngeles', 'Chicago', 'Sydney', 'Mumbai', 'Seoul',
]);

// Regex to find multi-word faction names in raw text (at least one prefix word)
const FACTION_RE = new RegExp(
  `\\b([A-Z][a-zA-Z]+(?:\\s+[A-Z][a-zA-Z]+)*)\\s+(${FACTION_KEYWORDS.join('|')})\\b`,
  'g',
);

// ─── Helpers ──────────────────────────────────────────────────────────────────

/** Count case-insensitive occurrences of needle in haystack. */
function countMentions(haystack: string, needle: string): number {
  if (!needle.trim()) return 0;
  const escaped = needle.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const pattern = new RegExp(`(^|[^a-z0-9])${escaped}(?=$|[^a-z0-9])`, 'gi');
  return Array.from(haystack.matchAll(pattern)).length;
}

/** Reject if the name (case-insensitive) is in the stoplist. */
function isStopword(name: string): boolean {
  const tokens = name.split(/\s+/);
  if (tokens.length === 1) return STOPLIST.has(tokens[0]);
  return tokens.every((t) => STOPLIST.has(t));
}

/** Reject names that are pure numbers. */
function isNumericNoise(name: string): boolean {
  return /^\d+$/.test(name);
}

/**
 * Returns true if name B is a whole-word substring of name A (or vice versa).
 * Short token "Acme" is contained in "Acme Coalition"; bare "The Coalition" is not.
 */
function nameContains(outer: string, inner: string): boolean {
  if (outer === inner) return false;
  const lo = outer.toLowerCase();
  const li = inner.toLowerCase();
  const idx = lo.indexOf(li);
  if (idx === -1) return false;
  const before = idx === 0 || !/[a-z0-9]/i.test(lo[idx - 1]);
  const after = idx + li.length >= lo.length || !/[a-z0-9]/i.test(lo[idx + li.length]);
  return before && after;
}

/** Last word of a name. "Acme Coalition" → "Coalition" */
function lastWord(name: string): string {
  const parts = name.split(/\s+/);
  return parts[parts.length - 1];
}

function normalizeCandidateWhitespace(name: string): string {
  return name
    .replace(/[\u2018\u2019]/g, "'")
    .replace(/\s+/g, ' ')
    .trim();
}

function normalizePhrase(name: string): string {
  return normalizeCandidateWhitespace(name)
    .toLowerCase()
    .replace(/[^\w\s'-]/g, '')
    .trim();
}

function hasFactionKeyword(name: string): boolean {
  return name
    .split(/\s+/)
    .some((token) => FACTION_KEYWORDS_SET.has(token));
}

function isHeadingLikeName(name: string): boolean {
  const normalized = normalizePhrase(name);
  if (!normalized) return true;
  if (NOISE_PHRASES.has(normalized)) return true;

  const tokens = normalized.split(/\s+/).filter(Boolean);
  if (tokens.length === 0) return true;
  if (tokens.length <= 4 && tokens.every((token) => HEADING_WORDS.has(token))) {
    return true;
  }

  if (tokens.some((token) => HEADING_WORDS.has(token)) && !hasFactionKeyword(name) && !TITLE_PREFIX_RE.test(name)) {
    const nonHeading = tokens.filter((token) => !HEADING_WORDS.has(token));
    if (nonHeading.length <= 1) return true;
  }

  return false;
}

function sanitizeCandidateName(name: string): string {
  const lines = name
    .split(/\r?\n+/)
    .map((line) => normalizeCandidateWhitespace(line))
    .filter(Boolean);

  if (lines.length === 0) return '';
  if (lines.length === 1) return lines[0];

  const preferred = [...lines].reverse().find((line) => !isHeadingLikeName(line));
  return preferred ?? lines[lines.length - 1];
}

function sanitizeFactionName(name: string): string {
  const cleaned = sanitizeCandidateName(name);
  const tokens = cleaned.split(/\s+/).filter(Boolean);
  while (tokens.length > 2 && LEADING_FACTION_NOISE.has(tokens[0].toLowerCase())) {
    tokens.shift();
  }
  return tokens.join(' ');
}

function stripTitlePrefix(name: string): string {
  return name.replace(TITLE_PREFIX_RE, '').trim();
}

function isTitledVariantPair(a: string, b: string): boolean {
  const strippedA = stripTitlePrefix(a);
  const strippedB = stripTitlePrefix(b);
  if (strippedA === a && strippedB === b) return false;

  const normalizedA = normalizeForDedup(a);
  const normalizedB = normalizeForDedup(b);
  const normalizedStrippedA = normalizeForDedup(strippedA);
  const normalizedStrippedB = normalizeForDedup(strippedB);

  return normalizedStrippedA === normalizedB || normalizedStrippedB === normalizedA;
}

function isDocumentFragmentNoise(name: string): boolean {
  const normalized = normalizeCandidateWhitespace(name);
  if (!normalized) return true;

  const tokens = normalized.split(/\s+/).filter(Boolean);
  if (tokens.length <= 3) return false;
  if (TITLE_PREFIX_RE.test(normalized) || hasFactionKeyword(normalized)) return false;

  const lowercaseNoiseCount = tokens.filter((token) => {
    const plain = token.replace(/[^\w'-]/g, '');
    if (!plain) return false;
    if (LOWERCASE_FRAGMENT_WORDS.has(plain.toLowerCase())) return true;
    return plain === plain.toLowerCase();
  }).length;

  if (tokens.length >= 5 && lowercaseNoiseCount >= 2) return true;
  if (tokens.length >= 4 && lowercaseNoiseCount >= 3) return true;
  return false;
}

/** Heading-lead junk: "Political Entities The Magla Coalition", "Joined Magla Coalition", "Female Lyran". */
function isHeadingLeadEntityNoise(name: string): boolean {
  const tokens = normalizeCandidateWhitespace(name).split(/\s+/).filter(Boolean);
  if (tokens.length < 2) return false;
  const lead = tokens[0].toLowerCase();
  if (LEADING_FACTION_NOISE.has(lead)) return true;
  if (/^(political|entities?|female|male|joined|among|stars?|major|minor|advanced|main)$/i.test(lead)) {
    return true;
  }
  // "Political Entities The …"
  if (
    tokens.length >= 3 &&
    /^(political|character|world|work)$/i.test(tokens[0]) &&
    /^(entities|entity|profiles?|rituals?|notes|themes?)$/i.test(tokens[1])
  ) {
    return true;
  }
  return false;
}

/**
 * Dialogue / action location mentions with structural place nouns.
 * Source-agnostic: requires Title Case / ALL CAPS + station|street|…
 */
function extractMentionedLocations(rawText: string): string[] {
  const found = new Set<string>();
  const re =
    /\b((?:[A-Z][\p{L}'-]+(?:\s+[A-Z][\p{L}'-]+){0,3})\s+(?:Station|Street|Avenue|Road|Boulevard|Bridge|Harbor|Harbour|Airport|Hospital|School|University|Church|Temple|Park|Plaza|Square|Market|Docks?|Pier|Overpass|Gym|Bus|Shop|Brothel))\b/gu;
  let m: RegExpExecArray | null;
  while ((m = re.exec(rawText)) !== null) {
    const name = sanitizeCandidateName(m[1]);
    if (!name || name.split(/\s+/).length < 2) continue;
    if (isStopword(name) || isHeadingLikeName(name)) continue;
    found.add(name);
  }
  // Short place tokens often spoken alone after being established ("…at Pike")
  // only kept when also present as a scene slug fragment — handled by locScenes.
  return [...found];
}

/**
 * Strip leading rank from ALL-CAPS action intros only:
 * "DETECTIVE SAMIRA HOLT" → "SAMIRA HOLT".
 * Do NOT strip Title-Case "Captain Lyron" (kept as titled variant / alias).
 */
function stripLeadingRank(name: string): string {
  const tokens = name.trim().split(/\s+/);
  if (tokens.length < 2) return name;
  const first = tokens[0];
  const isAllCapsRank =
    first === first.toUpperCase() &&
    /[A-Z]/.test(first) &&
    ROLE_OR_TRANSITION_NOISE.has(first.toLowerCase().replace(/\./g, ''));
  if (isAllCapsRank) {
    return tokens.slice(1).join(' ');
  }
  return name;
}

function isSingleWordStemVariantPair(a: string, b: string): boolean {
  const na = normalizeForDedup(a);
  const nb = normalizeForDedup(b);
  const aWords = na.split(' ').filter(Boolean);
  const bWords = nb.split(' ').filter(Boolean);
  if (aWords.length !== 1 || bWords.length !== 1) return false;

  const [shorter, longer] = na.length <= nb.length ? [na, nb] : [nb, na];
  if (longer.length - shorter.length < 1 || longer.length - shorter.length > 3) return false;
  if (!longer.startsWith(shorter)) return false;

  const suffix = longer.slice(shorter.length);
  return /^[a-z]{1,3}$/.test(suffix);
}

function canonicalQuality(candidate: { name: string; suggestedType: FastEntity['suggestedType']; sceneNums: Set<number> }): number {
  let score = 0;
  if (!isHeadingLikeName(candidate.name)) score += 2;
  if (candidate.suggestedType === 'character') score += 1;
  if (TITLE_PREFIX_RE.test(candidate.name)) score -= 0.5;
  if (hasFactionKeyword(candidate.name) && candidate.suggestedType !== 'faction') score -= 2;
  if (candidate.sceneNums.size >= 3) score += 1;
  if (candidate.name.split(/\s+/).length === 1) score += 0.5;
  return score;
}

function shouldBlockAutoMerge(
  a: { name: string; suggestedType: FastEntity['suggestedType'] },
  b: { name: string; suggestedType: FastEntity['suggestedType'] },
): boolean {
  if (isHeadingLikeName(a.name) !== isHeadingLikeName(b.name)) return true;
  if (hasFactionKeyword(a.name) !== hasFactionKeyword(b.name)) return true;
  if (isMorphologicalRelative(a.name, b.name)) return true;

  if (a.suggestedType === 'character' && b.suggestedType === 'character') {
    if (isSingleWordStemVariantPair(a.name, b.name)) return true;
    // Block near-miss single tokens (1-edit) that are different entities
    const na = normalizeForDedup(a.name);
    const nb = normalizeForDedup(b.name);
    if (!na.includes(' ') && !nb.includes(' ') && na !== nb) {
      const dist = levenshtein(na, nb);
      if (dist === 1 && Math.min(na.length, nb.length) >= 4) return true;
    }
  }

  return false;
}

// ─── Main Export ──────────────────────────────────────────────────────────────

/**
 * Fast entity extraction using SP1 (scene parser output) as the signal source.
 *
 * @param scenes    SceneFrame[] from parseScriptAuto
 * @param rawText   Original script text (lowercased internally for counting)
 * @param projectTitle  Optional project title — words in the title are filtered out
 */
export function fastExtractEntities(
  scenes: SceneFrame[],
  rawText: string,
  projectTitle?: string,
): FastEntity[] {
  const lowerRaw = rawText.toLowerCase();

  // ── STEP 1: Collect raw names from SP1 ──────────────────────────────────────

  // character name → set of scene numbers
  const charScenes = new Map<string, Set<number>>();
  // location name → set of scene numbers
  const locScenes = new Map<string, Set<number>>();

  for (const scene of scenes) {
    const sn = scene.scene_number;

    for (const charName of scene.characters_present) {
      let trimmed = sanitizeCandidateName(charName);
      if (!trimmed) continue;
      trimmed = stripLeadingRank(trimmed);
      if (!trimmed) continue;
      if (!charScenes.has(trimmed)) charScenes.set(trimmed, new Set());
      charScenes.get(trimmed)!.add(sn);
    }

    // Slug lines often use "GARDENS, WAYNE MANOR" — split on commas / " - "
    const rawLoc = scene.location ?? '';
    const locParts = rawLoc
      .split(/,|(?:\s+-\s+)/)
      .map((p) => sanitizeCandidateName(p))
      .filter(Boolean);
    // Prefer the most specific part (usually last: WAYNE MANOR) but keep all structural
    for (const loc of locParts) {
      if (ROLE_OR_TRANSITION_NOISE.has(loc.toLowerCase()) || isNonLocationHeading(loc)) continue;
      // Drop bare pronouns / emphasis tokens leaked into location
      if (/^(him|her|them|looks?|away|old|young|man|woman)$/i.test(loc)) continue;
      if (!locScenes.has(loc)) locScenes.set(loc, new Set());
      locScenes.get(loc)!.add(sn);
    }
  }

  // Dialogue/action locations with structural place nouns (Harbor Station, Pike Street, …)
  for (const mentioned of extractMentionedLocations(rawText)) {
    if (!locScenes.has(mentioned)) locScenes.set(mentioned, new Set());
    // Attribute to every scene that mentions the phrase (or scene 1 as fallback)
    let hit = false;
    for (const scene of scenes) {
      const hay = `${scene.raw_text ?? ''} ${scene.action_description ?? ''} ${scene.location ?? ''}`;
      if (new RegExp(`\\b${mentioned.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}\\b`, 'i').test(hay)) {
        locScenes.get(mentioned)!.add(scene.scene_number);
        hit = true;
      }
    }
    if (!hit) locScenes.get(mentioned)!.add(scenes[0]?.scene_number ?? 1);
  }

  // Document/bible title subjects: "PETEY - Character Profile", "LYRA - Character Bible"
  const titleSubjectRe =
    /^\s*([A-Z][\p{L}'-]+(?:\s+[A-Z][\p{L}'.-]+){0,3})\s*[-—:]\s*(?:Character|Profile|Bible|Arc|Dossier)\b/gimu;
  let titleMatch: RegExpExecArray | null;
  const headSlice = rawText.slice(0, 1200);
  while ((titleMatch = titleSubjectRe.exec(headSlice)) !== null) {
    const subject = sanitizeCandidateName(titleMatch[1]);
    if (!subject || subject.length < 2) continue;
    if (STOPLIST.has(subject) || SINGLE_WORD_DOCUMENT_NOISE.has(subject.toLowerCase())) continue;
    if (!charScenes.has(subject)) charScenes.set(subject, new Set());
    charScenes.get(subject)!.add(scenes[0]?.scene_number ?? 1);
  }

  // Multi-word place phrases in body text (Southern Reach, Wayne Manor, …)
  const placePhraseRe =
    /\b((?:[A-Z][\p{L}'-]+(?:\s+[A-Z][\p{L}'-]+){0,3})\s+(?:Reach|Manor|Asylum|Gardens?|Well|Jail|District|Sector|Quarter|Ward|Heights|Hills|Valley|Bay|Harbor|Harbour))\b/gu;
  let placeM: RegExpExecArray | null;
  while ((placeM = placePhraseRe.exec(rawText)) !== null) {
    const place = sanitizeCandidateName(placeM[1]);
    if (!place || place.split(/\s+/).length < 2) continue;
    if (!locScenes.has(place)) locScenes.set(place, new Set());
    let hit = false;
    for (const scene of scenes) {
      const hay = `${scene.raw_text ?? ''} ${scene.action_description ?? ''}`;
      if (new RegExp(`\\b${place.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}\\b`, 'i').test(hay)) {
        locScenes.get(place)!.add(scene.scene_number);
        hit = true;
      }
    }
    if (!hit) locScenes.get(place)!.add(scenes[0]?.scene_number ?? 1);
  }

  // Supplemental: scan raw text for multi-word faction names (not in SP1 characters_present)
  const factionNames = new Map<string, Set<number>>();
  let m: RegExpExecArray | null;
  FACTION_RE.lastIndex = 0;
  while ((m = FACTION_RE.exec(rawText)) !== null) {
    const full = sanitizeFactionName(m[0]);
    if (!full || isHeadingLeadEntityNoise(full)) continue;
    if (!factionNames.has(full)) factionNames.set(full, new Set());
  }

  // Assign faction scene numbers: check raw_text and action_description per scene
  for (const [name] of factionNames) {
    const lowerName = name.toLowerCase();
    for (const scene of scenes) {
      const haystack = [
        scene.raw_text ?? '',
        scene.action_description,
      ].join(' ').toLowerCase();
      if (haystack.includes(lowerName)) {
        factionNames.get(name)!.add(scene.scene_number);
      }
    }
    // Fallback: if no scene matched, assign scene 1 (name still appears in rawText)
    if (factionNames.get(name)!.size === 0) {
      factionNames.get(name)!.add(scenes[0]?.scene_number ?? 1);
    }
  }

  // ── STEP 2: Build project title word set ────────────────────────────────────

  const titleWords = new Set<string>();
  if (projectTitle) {
    for (const word of projectTitle.split(/[\s\/\-_|]+/)) {
      if (word.length >= 2) titleWords.add(word.toLowerCase());
    }
  }

  // ── STEP 3: Pre-filter noise ─────────────────────────────────────────────────

  interface RawCandidate {
    name: string;
    source: 'character' | 'location' | 'faction';
    sceneNums: Set<number>;
    mentionCount: number;
  }

  const candidates: RawCandidate[] = [];

  function shouldReject(name: string): boolean {
    if (name.length < 2) return true;
    if (isNumericNoise(name)) return true;
    if (isStopword(name)) return true;
    if (isHeadingLikeName(name)) return true;
    if (isDocumentFragmentNoise(name)) return true;
    if (isHeadingLeadEntityNoise(name)) return true;
    if (isNonLocationHeading(name)) return true;
    const tokens = name.split(/\s+/);
    const lower = name.toLowerCase().replace(/[:.]+$/g, '').trim();
    if (ROLE_OR_TRANSITION_NOISE.has(lower)) return true;
    if (tokens.length === 1 && SINGLE_WORD_DOCUMENT_NOISE.has(name.toLowerCase())) return true;
    // Single-word project title filter
    if (tokens.length === 1 && titleWords.has(name.toLowerCase())) return true;
    // Standalone faction keyword word = noise (e.g. just "Industries")
    if (FACTION_KEYWORDS_SET.has(name)) return true;
    return false;
  }

  // Process character names — if also in locScenes, promote to 'location' source
  for (const [name, sceneNums] of charScenes) {
    if (shouldReject(name)) continue;
    const source: 'character' | 'location' = locScenes.has(name) ? 'location' : 'character';
    const mentions = Math.max(countMentions(lowerRaw, name), 1);
    const combinedScenes = new Set(sceneNums);
    if (locScenes.has(name)) {
      for (const sn of locScenes.get(name)!) combinedScenes.add(sn);
    }
    candidates.push({ name, source, sceneNums: combinedScenes, mentionCount: mentions });
  }

  // Process location names NOT already captured from characters_present.
  // Slug-line / structural locations are trustworthy even at 1 boundary mention
  // (e.g. "EXT. PIKE STREET" once + spoken "Pike").
  for (const [name, sceneNums] of locScenes) {
    if (charScenes.has(name)) continue; // already processed above
    if (shouldReject(name)) continue;
    const rawMentions = Math.max(countMentions(lowerRaw, name), sceneNums.size, 1);
    // Soft floor: allow 1 for multi-word place names or setting-noun names
    const isStructuralPlace =
      name.includes(' ') ||
      /\b(station|street|avenue|road|bridge|harbor|harbour|shop|park|deck|hold|bus)\b/i.test(name);
    if (rawMentions < 2 && !isStructuralPlace) continue;
    // Boost so resolve (minMentions≈2) does not drop slug-line locations
    const mentions = isStructuralPlace ? Math.max(rawMentions, 2) : rawMentions;
    candidates.push({
      name,
      source: 'location',
      sceneNums,
      mentionCount: mentions,
    });
  }

  // Process faction names
  for (const [name, sceneNums] of factionNames) {
    if (shouldReject(name)) continue;
    const mentions = Math.max(countMentions(lowerRaw, name), 1);
    candidates.push({ name, source: 'faction', sceneNums, mentionCount: mentions });
  }

  // ── STEP 4: Type suggestion ──────────────────────────────────────────────────

  interface TypedCandidate extends RawCandidate {
    suggestedType: FastEntity['suggestedType'];
    confidence: number;
  }

  const typed: TypedCandidate[] = candidates.map((c) => {
    let suggestedType: FastEntity['suggestedType'];
    let confidence = 0.6;

    if (KNOWN_LOCATIONS.has(c.name)) {
      suggestedType = 'location';
      confidence = 0.9;
    } else if (c.source === 'faction') {
      suggestedType = 'faction';
      confidence = 0.85;
    } else if (c.source === 'location') {
      suggestedType = 'location';
      confidence = 0.7;
    } else {
      // characters_present — check if name's last token is a faction keyword
      const nameTokens = c.name.split(/\s+/);
      if (nameTokens.some((t) => FACTION_KEYWORDS_SET.has(t))) {
        suggestedType = 'faction';
        confidence = 0.8;
      } else {
        suggestedType = 'character';
        confidence = 0.75;
      }
    }

    // Boost confidence for higher mention counts
    if (c.mentionCount >= 20) confidence = Math.min(confidence + 0.15, 1.0);
    else if (c.mentionCount >= 5) confidence = Math.min(confidence + 0.1, 1.0);

    return { ...c, suggestedType, confidence };
  });

  // ── STEP 5: 3-pass deduplication ─────────────────────────────────────────────
  // Pass 1: Fragment matches  ("Petey" → "Petey Sarutobi")
  // Pass 2: Shared significant components  ("Captain Lyron" + "Lyron Alsire" → share "Lyron")
  // Pass 3: Typo detection  ("Brce Wayne" → "Bruce Wayne")
  // Merging candidates are absorbed into their canonical: mention counts summed,
  // scene sets unioned, absorbed name stored in aliases.

  type AliasedCandidate = TypedCandidate & { _aliases?: string[] };

  // Live map: name → candidate. Removing an entry = absorbed into another.
  const entityMap = new Map<string, AliasedCandidate>();
  for (const c of typed) entityMap.set(c.name, c as AliasedCandidate);

  /**
   * Absorb `fromName` into `intoName`: sum mentions, union scenes, collect aliases.
   * Transitives are handled naturally because we mutate the live map entry for `into`.
   */
  function absorb(fromName: string, intoName: string): void {
    const from = entityMap.get(fromName);
    const into = entityMap.get(intoName);
    if (!from || !into || from === into) return;
    into.mentionCount += from.mentionCount;
    for (const sn of from.sceneNums) into.sceneNums.add(sn);
    into._aliases = [
      ...(into._aliases ?? []),
      fromName,
      ...(from._aliases ?? []),
    ];
    entityMap.delete(fromName);
  }

  /** Pick which of two candidates should be the canonical one.
   *  Prefer highest mention count first (the name the script actually uses),
   *  then longest name as tiebreaker (more specific). */
  function pickCanonical(a: AliasedCandidate, b: AliasedCandidate): AliasedCandidate {
    if (isTitledVariantPair(a.name, b.name)) {
      return TITLE_PREFIX_RE.test(a.name) ? b : a;
    }
    const qualityDelta = canonicalQuality(a) - canonicalQuality(b);
    if (qualityDelta !== 0) return qualityDelta > 0 ? a : b;
    if (a.mentionCount !== b.mentionCount) return a.mentionCount > b.mentionCount ? a : b;
    if (a.name.length !== b.name.length) return a.name.length > b.name.length ? a : b;
    return a.name < b.name ? a : b;
  }

  // ── Pass 1: Fragment matches (given name → full name) ───────────────────────
  // Snapshot keys; check entityMap.has() before acting (entries may be absorbed mid-loop).
  for (const a of [...entityMap.keys()]) {
    if (!entityMap.has(a)) continue;
    for (const b of [...entityMap.keys()]) {
      if (a === b || !entityMap.has(b)) continue;
      const ca = entityMap.get(a)!;
      const cb = entityMap.get(b)!;
      if (shouldBlockAutoMerge(ca, cb)) continue;
      if (isTitledVariantPair(a, b)) {
        const canonical = TITLE_PREFIX_RE.test(a) ? b : a;
        const other = canonical === a ? b : a;
        absorb(other, canonical);
        if (!entityMap.has(a)) break;
        continue;
      }
      if (isFragmentOf(a, b)) {
        // a is a fragment of b — absorb a into b
        absorb(a, b);
        break;
      } else if (isFragmentOf(b, a)) {
        // b is a fragment of a — absorb b into a
        absorb(b, a);
      }
    }
  }

  // ── Pass 2: Shared significant components ───────────────────────────────────
  const pass2 = [...entityMap.keys()];
  for (let i = 0; i < pass2.length; i++) {
    const aName = pass2[i];
    if (!entityMap.has(aName)) continue;
    for (let j = i + 1; j < pass2.length; j++) {
      if (!entityMap.has(aName)) break; // aName may have been absorbed
      const bName = pass2[j];
      if (!entityMap.has(bName)) continue;
      const ca = entityMap.get(aName)!;
      const cb = entityMap.get(bName)!;
      if (ca.suggestedType !== cb.suggestedType) continue;
      if (shouldBlockAutoMerge(ca, cb)) continue;

      const shared = sharedSignificantComponents(aName, bName);
      if (shared.length === 0) continue;

      // For 2-component names require ALL to match; for longer require ≥50%.
      const shorterComps = Math.min(nameComponents(aName).length, nameComponents(bName).length);
      const threshold = shorterComps <= 2 ? shorterComps : Math.ceil(shorterComps * 0.5);
      if (shared.length >= threshold) {
        const canonical = pickCanonical(ca, cb);
        const other = canonical === ca ? cb : ca;
        absorb(other.name, canonical.name);
      }
    }
  }

  // ── Pass 3: Typo detection ───────────────────────────────────────────────────
  const pass3 = [...entityMap.keys()];
  for (let i = 0; i < pass3.length; i++) {
    const aName = pass3[i];
    if (!entityMap.has(aName)) continue;
    for (let j = i + 1; j < pass3.length; j++) {
      if (!entityMap.has(aName)) break; // aName may have been absorbed
      const bName = pass3[j];
      if (!entityMap.has(bName)) continue;
      const ca = entityMap.get(aName)!;
      const cb = entityMap.get(bName)!;
      if (ca.suggestedType !== cb.suggestedType) continue;
      if (shouldBlockAutoMerge(ca, cb)) continue;
      if (isTypo(aName, bName)) {
        const canonical = pickCanonical(ca, cb);
        const other = canonical === ca ? cb : ca;
        absorb(other.name, canonical.name);
      }
    }
  }

  const merged = [...entityMap.values()];

  // ── STEP 6: Build output ─────────────────────────────────────────────────────

  const result: FastEntity[] = merged.map((c) => ({
    name: c.name,
    suggestedType: c.suggestedType,
    mentionCount: c.mentionCount,
    confidence: c.confidence,
    scenes: [...c.sceneNums].sort((a, b) => a - b),
    aliases: c._aliases,
  }));

  // Final sort: cleaner, scene-linked entities first; mention count is a tiebreaker.
  result.sort((a, b) => {
    const qualityDelta = canonicalQuality({
      name: a.name,
      suggestedType: a.suggestedType,
      sceneNums: new Set(a.scenes),
    }) - canonicalQuality({
      name: b.name,
      suggestedType: b.suggestedType,
      sceneNums: new Set(b.scenes),
    });
    if (qualityDelta !== 0) return qualityDelta > 0 ? -1 : 1;
    return b.mentionCount - a.mentionCount;
  });

  return result;
}
