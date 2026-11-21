/**
 * Glyph Resolve Pipeline — Type Scoring + Alias Detection + Noise Filtering
 *
 * Inserts between extraction and enrichment:
 *   Extract -> RESOLVE (type score + alias detect + noise filter) -> Enrich
 *
 * Pure TypeScript — no LLM calls. All scoring is computational.
 *
 * Scoring signals for type deduction:
 *   - Dialogue presence (speakers = characters)
 *   - ALL-CAPS character cue patterns
 *   - INT./EXT. scene header proximity (locations)
 *   - Action verb proximity (characters)
 *   - Preposition proximity (locations)
 *   - Common word / gerund / noise detection
 *   - Mention frequency
 *   - Name structure (title prefixes, org suffixes)
 */

import type { EntityCandidate, ScoredEntity, AliasGroup, ResolveResult, DialogueInfo, BehaviorHints } from '../types.js';

// ═══════════════════════════════════════════════════════════════════════════════
// NOISE WORD LISTS
// ═══════════════════════════════════════════════════════════════════════════════

const COMMON_ENGLISH_NOISE = new Set([
  "hello", "thank", "thanks", "please", "sorry", "yes", "no", "okay", "ok",
  "creating", "establishing", "combining", "including", "integrated", "iterative",
  "focusing", "contextualizes", "instagram", "keyword", "keywords", "module",
  "advanced", "master", "masters", "camera", "crowning", "glory", "mentor",
  "together", "intimacy", "cowboy", "live", "concept", "style", "visual",
  "dramatic", "scene", "story", "character", "production", "creative",
  "aesthetic", "technique", "process", "method", "quality", "design",
  "elements", "approach", "framework", "structure", "composition",
  "lighting", "texture", "atmosphere", "energy", "movement", "dynamic",
  "contrast", "balance", "rhythm", "pattern", "detail", "overall",
  "primary", "secondary", "final", "initial", "series", "episode",
]);

const ARTICLE_NOISE = new Set([
  "the", "a", "an", "and", "or", "but", "for", "nor", "yet", "so",
  "in", "on", "at", "to", "of", "by", "up", "as", "if", "is", "it",
  "we", "he", "she", "me", "my", "do", "be", "am", "are", "was",
]);

// Generic descriptors / stage direction labels (not entity names)
const GENERIC_DESCRIPTORS = new Set([
  "man", "woman", "boy", "girl", "kid", "child", "person", "people",
  "guy", "lady", "gentleman", "officer", "guard", "soldier", "worker",
  "driver", "passenger", "stranger", "figure", "someone", "everyone",
  "nobody", "anybody", "bartender", "waiter", "waitress", "nurse",
  "doctor", "teacher", "student", "customer", "clerk", "assistant",
  "voice", "narrator", "interviewer", "reporter", "anchor",
]);

// Title prefixes that indicate character names
const TITLE_PREFIXES = /^(?:Dr\.|Mr\.|Mrs\.|Ms\.|Captain|Professor|King|Queen|Prince|Princess|Lord|Lady|Sir|Agent|General|Colonel|Major|Sergeant|Detective|Inspector|Father|Mother|Brother|Sister|Uncle|Aunt|Chief|Commander|Admiral)\b/i;

// Organization / faction keywords
const FACTION_KEYWORDS = /\b(?:army|guild|house|clan|team|organization|council|coalition|corporation|corp|industries|inc|foundation|institute|agency|order|brotherhood|sisterhood|alliance|federation|empire|republic)\b/i;

// Location keywords (includes common slug-line place nouns)
const LOCATION_KEYWORDS_RE = /\b(?:city|town|village|island|mountain|river|lake|ocean|forest|desert|valley|plaza|square|station|airport|port|bridge|tower|castle|palace|temple|church|cathedral|mansion|estate|manor|street|avenue|road|boulevard|bus|shop|store|brothel|harbor|harbour|park|deck|hold|gym|pier|docks?)\b/i;

// Action verbs that indicate character-as-subject
const ACTION_VERB_RE = /\s+(?:walks|runs|looks|turns|says|tells|asks|grabs|pulls|pushes|opens|closes|enters|exits|stands|sits|moves|reaches|takes|gives|speaks|stares|watches|nods|shakes|smiles|frowns|laughs|cries|fights|strikes|throws|catches|holds|drops|picks|steps|crosses|approaches|retreats|advances|leans|bends|rises|falls|jumps|climbs|crawls|drives|flies|swims|dances|kneels|points|waves)\b/i;

// Location prepositions
const LOCATION_PREP_RE = /\b(?:in|at|near|inside|within|outside|around|throughout|across|beside)\s+$/i;

// Direction prepositions (weaker location signal)
const DIRECTION_PREP_RE = /\b(?:to|from|toward|towards|into|onto|through|past|beyond)\s+$/i;

// Age variant prefixes — entities with these should NOT be merged
const AGE_VARIANT_PREFIXES = new Set([
  "OLDER", "YOUNGER", "YOUNG", "OLD", "LITTLE", "TEENAGE", "TEEN", "ADULT", "CHILD",
]);

// Common gerunds (verb forms, not names)
const COMMON_GERUNDS = new Set([
  "creating", "establishing", "combining", "including", "focusing",
  "building", "running", "walking", "talking", "looking", "making",
  "taking", "giving", "getting", "going", "coming", "finding",
  "working", "playing", "moving", "turning", "opening", "closing",
  "starting", "ending", "setting", "writing", "reading", "thinking",
  "feeling", "living", "dying", "killing", "fighting", "loving",
  "crowning", "directing", "producing", "filming", "casting",
  "shooting", "editing", "scripting", "rendering", "composing",
  "lighting", "framing", "shaping", "crafting", "mastering",
  "learning", "ensuring", "prompting", "combining", "attempting",
]);

// Common adverbs / adjectives that are not entity names
const COMMON_SINGLES = new Set([
  "better", "though", "still", "even", "already", "always", "never",
  "almost", "enough", "rather", "quite", "once", "twice", "suddenly",
  "slowly", "quickly", "clearly", "certainly", "simply", "truly",
  "merely", "barely", "hardly", "nearly", "roughly", "likely",
]);

const HEADING_WORDS = new Set([
  "season", "episode", "outline", "summary", "reference", "quick", "political",
  "entities", "entity", "profile", "profiles", "psychology", "ritual", "rituals",
  "work", "notes", "themes", "theme", "prop", "props", "series", "appendix",
]);

// ═══════════════════════════════════════════════════════════════════════════════
// HELPER: find occurrences of a name in text
// ═══════════════════════════════════════════════════════════════════════════════

function findOccurrences(
  text: string,
  name: string,
  maxResults: number = 15
): number[] {
  const offsets: number[] = [];
  const lowerText = text.toLowerCase();
  const lowerName = name.toLowerCase();
  let pos = 0;
  while (offsets.length < maxResults) {
    const idx = lowerText.indexOf(lowerName, pos);
    if (idx === -1) break;
    offsets.push(idx);
    pos = idx + name.length;
  }
  return offsets;
}

// ═══════════════════════════════════════════════════════════════════════════════
// TYPE SCORING FUNCTIONS
// ═══════════════════════════════════════════════════════════════════════════════

/** Score dialogue signal. Characters speak, locations don't. */
function scoreDialogue(
  name: string,
  speakerLines: Record<string, number>,
  addressees: Set<string>
): number {
  const nameLower = name.toLowerCase();
  let score = 0.0;

  // Check if entity has dialogue lines
  for (const [speaker, lineCount] of Object.entries(speakerLines)) {
    if (
      speaker.toLowerCase() === nameLower ||
      speaker.toLowerCase().includes(nameLower)
    ) {
      if (lineCount >= 5) {
        score += 0.35;
      } else if (lineCount >= 2) {
        score += 0.25;
      } else {
        score += 0.1;
      }
      break;
    }
  }

  // Check if spoken to
  if (addressees.has(nameLower)) {
    score += 0.15;
  }

  return Math.min(0.5, score);
}

/** Score ALL-CAPS character cue presence (screenplay convention). */
function scoreCapsCue(name: string, text: string): number {
  const escaped = name.toUpperCase().replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const pattern = new RegExp(
    `^\\s*${escaped}\\s*(?:\\([^)]+\\))?\\s*$`,
    "gm"
  );
  const matches = text.match(pattern);
  const count = matches ? matches.length : 0;
  if (count >= 3) return 0.25;
  if (count >= 1) return 0.15;
  return 0.0;
}

/** Score INT./EXT. scene header proximity -> location signal. */
function scoreSceneHeader(name: string, text: string): number {
  const escaped = name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const pattern = new RegExp(
    `(?:INT\\.|EXT\\.|INT/EXT\\.)\\s*[^\\-\\n]*${escaped}`,
    "gi"
  );
  const matches = text.match(pattern);
  const count = matches ? matches.length : 0;
  if (count >= 2) return 0.3;
  if (count >= 1) return 0.2;
  return 0.0;
}

/** Score action verb proximity. Characters are subjects of verbs. */
function scoreActionVerbs(name: string, text: string): number {
  const offsets = findOccurrences(text, name, 10);
  if (offsets.length === 0) return 0.0;

  let actionCount = 0;
  for (const offset of offsets) {
    const after = text.slice(offset + name.length, offset + name.length + 60);
    if (ACTION_VERB_RE.test(after)) {
      actionCount++;
    }
  }

  if (actionCount >= 3) return 0.25;
  if (actionCount >= 1) return 0.15;
  return 0.0;
}

/** Score preposition proximity. Locations follow prepositions. */
function scorePrepositions(name: string, text: string): number {
  const offsets = findOccurrences(text, name, 15);
  if (offsets.length === 0) return 0.0;

  let prepCount = 0;
  for (const offset of offsets) {
    const before = text.slice(Math.max(0, offset - 30), offset);
    if (LOCATION_PREP_RE.test(before) || DIRECTION_PREP_RE.test(before)) {
      prepCount++;
    }
  }

  const ratio = offsets.length > 0 ? prepCount / offsets.length : 0;
  if (ratio >= 0.4 && prepCount >= 3) return 0.3;
  if (ratio >= 0.25 && prepCount >= 2) return 0.2;
  if (prepCount >= 1) return 0.1;
  return 0.0;
}

/** Score noise signals. Returns noise penalty (positive = more likely noise). */
function scoreNoise(name: string): number {
  const nameLower = name.toLowerCase().trim();
  let score = 0.0;

  // Direct noise word match
  if (COMMON_ENGLISH_NOISE.has(nameLower)) {
    score += 0.5;
  }

  // Article / short function word
  if (ARTICLE_NOISE.has(nameLower)) {
    score += 0.6;
  }

  // Generic descriptor (not a specific name)
  if (GENERIC_DESCRIPTORS.has(nameLower)) {
    score += 0.4;
  }

  // Gerund (-ing) that's a verb, not a name
  if (nameLower.endsWith("ing") && nameLower.length > 4) {
    if (COMMON_GERUNDS.has(nameLower)) {
      score += 0.5;
    }
  }

  // Very short single word (1-2 chars)
  if (nameLower.length <= 2 && !nameLower.includes(" ")) {
    score += 0.4;
  }

  // Single common adjective/verb
  if (COMMON_SINGLES.has(nameLower)) {
    score += 0.5;
  }

  const words = nameLower.split(/\s+/).filter(Boolean);
  if (words.length > 0 && words.length <= 4 && words.every((word) => HEADING_WORDS.has(word))) {
    score += 0.7;
  }
  if (words.some((word) => HEADING_WORDS.has(word)) && !FACTION_KEYWORDS.test(name) && !TITLE_PREFIXES.test(name)) {
    score += 0.35;
  }

  return score;
}

/**
 * Score behavioral signals (8th signal) from the linter's behavior hints.
 *
 * Positive score → character bias (dialogue, action).
 * Negative score → location bias (header presence, passive context).
 *
 * This is additive weight only — does not override hard deduction rules.
 */
export function scoreBehavior(candidate: EntityCandidate, hints?: BehaviorHints): number {
  if (!hints) return 0;

  let score = 0;

  // Strong character signals
  if (hints.dialogueCount > 0) score += 0.3;   // speaks → almost certainly character
  if (hints.actionSubject > 0) score += 0.2;   // does things → character
  if (hints.possessiveLinks > 2) score += 0.1; // owns multiple things → character or faction

  // Location signals (subtracted)
  if (hints.passiveContext > 1) score -= 0.2;  // 'the X was/grew' → likely location
  if (hints.headerPresence > 0) score -= 0.3;  // in INT./EXT. → location

  // Absence of character evidence: if hints were scanned but entity shows NO
  // dialogue and NO action — it may be noise, but could also be a character
  // referenced by others (e.g. "Find Petey", "Tell the Earl").
  // Apply a softer penalty so mentioned-by-others characters aren't killed.
  const totalActivity = hints.dialogueCount + hints.actionSubject;
  if (totalActivity === 0 && hints.headerPresence === 0) {
    // If entity has possessive links it's at least referenced as owning things
    if (hints.possessiveLinks > 0) {
      score -= 0.1; // mild penalty — still referenced possessively
    } else {
      score -= 0.2; // moderate penalty (was -0.35) — preserve borderline characters
    }
  }

  void candidate;

  return score;
}

/** Score name structure signals. */
function scoreStructure(name: string): Record<string, number> {
  const signals: Record<string, number> = {};

  if (TITLE_PREFIXES.test(name)) {
    signals["title_prefix"] = 0.2; // strong character signal
  }

  if (FACTION_KEYWORDS.test(name)) {
    signals["faction_keyword"] = 0.2;
  }

  if (LOCATION_KEYWORDS_RE.test(name)) {
    signals["location_keyword"] = 0.2;
  }

  // Very short name (<=3 chars, no spaces)
  if (name.length <= 3 && !name.includes(" ")) {
    signals["short_name"] = -0.1;
  }

  return signals;
}

// ═══════════════════════════════════════════════════════════════════════════════
// TYPE DEDUCTION
// ═══════════════════════════════════════════════════════════════════════════════

interface DeductionResult {
  type: string;
  confidence: number;
  reasoning: string;
}

/**
 * Deduce entity type from score signals.
 * Returns { type, confidence, reasoning }.
 */
function deduceType(
  name: string,
  scores: Record<string, unknown>,
  mentionCount: number,
  typeHint?: string,
): DeductionResult {
  const dialogue = (scores["dialogue"] as number) ?? 0;
  const capsCue = (scores["caps_cue"] as number) ?? 0;
  const sceneHeader = (scores["scene_header"] as number) ?? 0;
  const actionVerbs = (scores["action_verbs"] as number) ?? 0;
  const prepositions = (scores["prepositions"] as number) ?? 0;
  const noiseScore = (scores["noise"] as number) ?? 0;
  const structure = (scores["structure"] as Record<string, number>) ?? {};
  const behavior = (scores["behavior"] as number) ?? 0;  // signal #8
  const normalizedTypeHint = (typeHint ?? '').toLowerCase();

  const highMention = mentionCount >= 10;

  if (
    normalizedTypeHint === "location" &&
    dialogue === 0 &&
    capsCue === 0 &&
    actionVerbs === 0 &&
    noiseScore < 0.4
  ) {
    return {
      type: "location",
      confidence: 0.82,
      reasoning: "Extractor hinted location and text does not show character behavior",
    };
  }

  // ── BEHAVIOR OVERRIDE (highest priority for prose text) ─────────────────
  // Linter behavioral evidence is the most reliable signal. If an entity has
  // dialogue or action in the linter, it IS a character — override everything.
  if (behavior >= 0.4) {
    return {
      type: "character",
      confidence: 0.9,
      reasoning: `Strong behavioral evidence: dialogue + action (behavior_score=${behavior.toFixed(2)})`,
    };
  }
  if (behavior >= 0.2) {
    return {
      type: "character",
      confidence: 0.8,
      reasoning: `Behavioral evidence: action or dialogue (behavior_score=${behavior.toFixed(2)})`,
    };
  }

  // Preserve strong extractor priors when there is no conflicting evidence.
  if (normalizedTypeHint === "faction" && (structure["faction_keyword"] ?? 0) > 0) {
    return {
      type: "faction",
      confidence: 0.92,
      reasoning: "Extractor and structure both indicate faction",
    };
  }
  if (
    normalizedTypeHint === "location" &&
    dialogue === 0 &&
    ((sceneHeader >= 0.2) || (prepositions >= 0.1) || (structure["location_keyword"] ?? 0) > 0)
  ) {
    return {
      type: "location",
      confidence: 0.82,
      reasoning: "Extractor hinted location and text does not show character behavior",
    };
  }

  // ── NOISE detection (high priority)
  if (noiseScore >= 0.4 && !highMention) {
    return {
      type: "noise",
      confidence: 0.85,
      reasoning: `Common word / noise pattern (noise_score=${noiseScore.toFixed(2)})`,
    };
  }
  if (noiseScore >= 0.4 && highMention) {
    return {
      type: "noise",
      confidence: 0.5,
      reasoning: `Noise signals BUT ${mentionCount} mentions — borderline`,
    };
  }

  // ── FACTION detection
  if ((structure["faction_keyword"] ?? 0) > 0) {
    return {
      type: "faction",
      confidence: 0.9,
      reasoning: "Name contains organization keyword",
    };
  }

  // ── LOCATION detection (strong)
  // In prose, high-frequency personal names often sit after prepositions
  // ("to Name", "with Name") — do not promote those to locations.
  // Also: document "headers" scoring can false-positive on character names.
  const strongPersonPrior =
    (normalizedTypeHint === "character" && mentionCount >= 5) ||
    (mentionCount >= 15 && (structure["location_keyword"] ?? 0) === 0) ||
    (structure["title_prefix"] ?? 0) > 0 ||
    actionVerbs >= 0.15;

  if (sceneHeader >= 0.2 && dialogue === 0 && !strongPersonPrior) {
    return {
      type: "location",
      confidence: 0.85,
      reasoning: "Appears in INT./EXT. headers, no dialogue",
    };
  }
  if ((structure["location_keyword"] ?? 0) > 0 && dialogue === 0 && !strongPersonPrior) {
    return {
      type: "location",
      confidence: 0.85,
      reasoning: "Name contains location keyword, no dialogue",
    };
  }
  if (prepositions >= 0.2 && dialogue === 0 && !strongPersonPrior) {
    return {
      type: "location",
      confidence: 0.8,
      reasoning: "Frequently preceded by prepositions, no dialogue",
    };
  }

  // ── CHARACTER detection (strong)
  if (dialogue >= 0.25 && actionVerbs >= 0.15) {
    return {
      type: "character",
      confidence: 0.95,
      reasoning: "Has dialogue + action verbs",
    };
  }
  if (dialogue >= 0.25) {
    return {
      type: "character",
      confidence: 0.85,
      reasoning: "Significant dialogue presence",
    };
  }
  if (capsCue >= 0.15 && actionVerbs >= 0.15) {
    return {
      type: "character",
      confidence: 0.85,
      reasoning: "ALL-CAPS cue + action verbs",
    };
  }
  if (capsCue >= 0.15 && dialogue >= 0.1) {
    return {
      type: "character",
      confidence: 0.8,
      reasoning: "ALL-CAPS cue + some dialogue",
    };
  }

  // ── CHARACTER detection (moderate)
  if ((structure["title_prefix"] ?? 0) > 0) {
    return {
      type: "character",
      confidence: 0.8,
      reasoning: "Has title prefix (Dr., Captain, etc.)",
    };
  }
  if (actionVerbs >= 0.15 && prepositions === 0) {
    return {
      type: "character",
      confidence: 0.75,
      reasoning: "Subject of action verbs, not preceded by prepositions",
    };
  }
  if (capsCue >= 0.15) {
    return {
      type: "character",
      confidence: 0.7,
      reasoning: "ALL-CAPS character cue present",
    };
  }
  if (
    normalizedTypeHint === "character" &&
    mentionCount >= 4 &&
    noiseScore < 0.4 &&
    sceneHeader === 0 &&
    (structure["faction_keyword"] ?? 0) === 0
  ) {
    return {
      type: "character",
      confidence: 0.72,
      reasoning: `Extractor hinted character and ${mentionCount} mentions support keeping it`,
    };
  }

  // ── LOCATION detection (moderate)
  if (prepositions >= 0.1 && dialogue === 0 && actionVerbs === 0) {
    return {
      type: "location",
      confidence: 0.6,
      reasoning: "Some preposition signals, no character signals",
    };
  }

  // ── PARTIAL detection
  if (name.length <= 3 && dialogue === 0 && actionVerbs === 0 && !highMention) {
    return {
      type: "partial",
      confidence: 0.7,
      reasoning: `Very short name (${name.length} chars), no signals`,
    };
  }

  // ── BEHAVIOR signal #8: use linter hints when other signals are weak ───────
  // behavior > 0 = character bias (dialogue/action); behavior < 0 = location/noise bias
  if (behavior >= 0.3 && dialogue === 0 && capsCue === 0) {
    return {
      type: "character",
      confidence: 0.7,
      reasoning: `Behavioral signals suggest character (behavior_score=${behavior.toFixed(2)})`,
    };
  }
  if (behavior <= -0.3 && dialogue === 0 && actionVerbs === 0) {
    // No behavioral evidence for character + no dialogue + no action verbs
    // If also no location signals, this is likely noise (common word, descriptor)
    if (sceneHeader > 0 || prepositions >= 0.1) {
      return {
        type: "location",
        confidence: 0.7,
        reasoning: `No character behavior + location signals (behavior_score=${behavior.toFixed(2)})`,
      };
    }
    return {
      type: "noise",
      confidence: 0.75,
      reasoning: `No dialogue, no action, no behavioral evidence (behavior_score=${behavior.toFixed(2)})`,
    };
  }

  // ── Weak / uncertain — use mention count and original type hint
  // Behavior signal adds weight to char/loc totals without overriding hard rules
  const charScore = dialogue + capsCue + actionVerbs + Math.max(0, behavior);
  const locScore = sceneHeader + prepositions + Math.max(0, -behavior);

  if (charScore > locScore && charScore > 0) {
    const conf = Math.min(0.65, 0.4 + charScore);
    return {
      type: "character",
      confidence: conf,
      reasoning: `Weak character signals (score=${charScore.toFixed(2)})`,
    };
  }

  if (locScore > charScore && locScore > 0) {
    const conf = Math.min(0.65, 0.4 + locScore);
    return {
      type: "location",
      confidence: conf,
      reasoning: `Weak location signals (score=${locScore.toFixed(2)})`,
    };
  }

  // Fallback — if behavior is clearly negative, likely not a character
  if (behavior < -0.1) {
    return {
      type: "noise",
      confidence: 0.6,
      reasoning: `No signals, negative behavior (${behavior.toFixed(2)}) — likely not an entity`,
    };
  }

  // Moderate mention count (5+) — preserve as character with low confidence
  // rather than discarding. These are often referenced-by-others characters.
  if (mentionCount >= 5) {
    return {
      type: "character",
      confidence: 0.55,
      reasoning: `No strong signals but ${mentionCount} mentions — likely character`,
    };
  }

  if (highMention) {
    return {
      type: "character",
      confidence: 0.6,
      reasoning: `No strong signals but ${mentionCount} mentions — assume character`,
    };
  }

  // Proper-name priors: character bibles / profiles often mention the subject
  // only a few times with no dialogue cues. Keep extractor character hints
  // when the surface form looks like a *person* name — not ALL-CAPS emphasis
  // tokens (DIVER / PANTS / LOOKS) common in shooting scripts and prose.
  const trimmedName = name.trim();
  const isAllCapsToken =
    !trimmedName.includes(' ') &&
    trimmedName === trimmedName.toUpperCase() &&
    /[A-Z]/.test(trimmedName);
  const looksLikePersonName =
    /^[A-Z][\p{L}'-]+(?:\s+[A-Z][\p{L}'.-]+){0,3}$/u.test(trimmedName) &&
    !COMMON_ENGLISH_NOISE.has(name.toLowerCase()) &&
    !GENERIC_DESCRIPTORS.has(name.toLowerCase()) &&
    !ARTICLE_NOISE.has(name.toLowerCase()) &&
    !COMMON_SINGLES.has(name.toLowerCase()) &&
    !isAllCapsToken;
  if (
    normalizedTypeHint === 'character' &&
    looksLikePersonName &&
    mentionCount >= 2 &&
    noiseScore < 0.5
  ) {
    return {
      type: 'character',
      confidence: 0.6,
      reasoning: `Proper-name shape with character prior (${mentionCount} mentions)`,
    };
  }

  return {
    type: "noise",
    confidence: 0.5,
    reasoning: "Insufficient signals — no evidence this is a real entity",
  };
}

// ═══════════════════════════════════════════════════════════════════════════════
// MAIN SCORING FUNCTION
// ═══════════════════════════════════════════════════════════════════════════════

/**
 * Score all candidates and split into confirmed vs ambiguous.
 *
 * Returns [confirmed, ambiguous].
 */
export function scoreEntityTypes(
  candidates: EntityCandidate[],
  scriptText: string,
  dialogueInfo?: DialogueInfo | null,
  confirmThreshold: number = 0.7,
  behaviorHints?: Map<string, BehaviorHints> | null,
): [ScoredEntity[], ScoredEntity[]] {
  const info: DialogueInfo = dialogueInfo ?? {
    speakerLines: {},
    addressees: new Set(),
  };

  const speakerLines = info.speakerLines;
  const addressees = info.addressees;

  const confirmed: ScoredEntity[] = [];
  const ambiguous: ScoredEntity[] = [];

  for (const candidate of candidates) {
    const name = candidate.name;

    // Look up behavior hints by canonical name or lowercase key
    const hints = behaviorHints?.get(name) ?? behaviorHints?.get(name.toLowerCase());

    const scores: Record<string, unknown> = {
      dialogue: scoreDialogue(name, speakerLines, addressees),
      caps_cue: scoreCapsCue(name, scriptText),
      scene_header: scoreSceneHeader(name, scriptText),
      action_verbs: scoreActionVerbs(name, scriptText),
      prepositions: scorePrepositions(name, scriptText),
      noise: scoreNoise(name),
      structure: scoreStructure(name),
      behavior: scoreBehavior(candidate, hints),   // signal #8
    };

    const { type: deducedType, confidence, reasoning } = deduceType(
      name,
      scores,
      candidate.mentionCount,
      candidate.entityType,
    );

    const scored: ScoredEntity = {
      name,
      mentionCount: candidate.mentionCount,
      deducedType,
      confidence,
      scores,
      reasoning,
    };

    if (
      confidence >= confirmThreshold &&
      deducedType !== "noise" &&
      deducedType !== "partial"
    ) {
      confirmed.push(scored);
    } else if (deducedType === "noise") {
      // Noise always goes to confirmed (as noise) regardless of confidence
      confirmed.push(scored);
    } else if (deducedType === "partial") {
      confirmed.push(scored);
    } else {
      ambiguous.push(scored);
    }
  }

  // Sort
  confirmed.sort((a, b) => b.confidence - a.confidence || b.mentionCount - a.mentionCount);
  ambiguous.sort((a, b) => b.mentionCount - a.mentionCount);

  return [confirmed, ambiguous];
}

// ═══════════════════════════════════════════════════════════════════════════════
// ALIAS DETECTION
// ═══════════════════════════════════════════════════════════════════════════════

/** Extract meaningful name components (skip short words). */
function nameComponents(name: string): string[] {
  const stopWords = new Set(["the", "and", "for", "but", "not"]);
  return name
    .toLowerCase()
    .split(/\s+/)
    .filter((w) => w.length >= 3 && !stopWords.has(w));
}

/** Morphological/ethnonym relatives must not be treated as aliases. */
function isMorphologicalRelative(a: string, b: string): boolean {
  const [shorter, longer] = a.length <= b.length
    ? [a.toLowerCase(), b.toLowerCase()]
    : [b.toLowerCase(), a.toLowerCase()];
  if (!shorter || !longer || shorter === longer) return false;
  if (!longer.startsWith(shorter)) return false;
  const suffix = longer.slice(shorter.length);
  const morph = new Set([
    's', 'es', 'ed', 'ing', 'er', 'est', 'ly', 'n', "'s",
    'an', 'ian', 'ean', 'ese', 'ish', 'ite', 'ic',
  ]);
  return morph.has(suffix) || (suffix.length <= 4 && ['ese', 'ian', 'ean', 'ish', 'an'].some((s) => suffix.endsWith(s)));
}

/** Check if shorter is a fragment/subset of longer (token-level, not char substring). */
function isFragmentOf(shorter: string, longer: string): boolean {
  if (shorter.length >= longer.length) return false;
  if (isMorphologicalRelative(shorter, longer)) return false;
  const sLower = shorter.toLowerCase();
  const lLower = longer.toLowerCase();
  const lTokens = lLower.split(/\s+/).filter(Boolean);
  if (lTokens.includes(sLower)) return true;
  if (lLower.startsWith(sLower + ' ') || lLower.endsWith(' ' + sLower) || lLower.includes(' ' + sLower + ' ')) {
    return true;
  }
  const sc = nameComponents(shorter);
  const lc = nameComponents(longer);
  return sc.length > 0 && sc.every((c) => lc.includes(c));
}

function stripTitlePrefix(name: string): string {
  return name.replace(TITLE_PREFIXES, '').trim();
}

function isTitledVariantPair(a: string, b: string): boolean {
  const strippedA = stripTitlePrefix(a);
  const strippedB = stripTitlePrefix(b);
  if (strippedA === a && strippedB === b) return false;

  return strippedA.toLowerCase() === b.toLowerCase() || strippedB.toLowerCase() === a.toLowerCase();
}

/** Check if name starts with an age variant prefix. */
function hasAgeVariantPrefix(name: string): boolean {
  const parts = name.toUpperCase().split(/\s+/);
  return parts.length >= 2 && AGE_VARIANT_PREFIXES.has(parts[0]);
}

/** Check if two names are age variants of the same character (must NOT merge). */
function isAgeVariantPair(a: string, b: string): boolean {
  const aHas = hasAgeVariantPrefix(a);
  const bHas = hasAgeVariantPrefix(b);

  if (aHas && bHas) {
    // Both have prefixes — different variants (OLDER EARL vs YOUNG EARL)
    const aBase = a.toUpperCase().split(/\s+/).slice(1).join(" ");
    const bBase = b.toUpperCase().split(/\s+/).slice(1).join(" ");
    return aBase === bBase;
  }

  if (aHas) {
    const aBase = a.toUpperCase().split(/\s+/).slice(1).join(" ");
    return aBase === b.toUpperCase();
  }

  if (bHas) {
    const bBase = b.toUpperCase().split(/\s+/).slice(1).join(" ");
    return bBase === a.toUpperCase();
  }

  return false;
}

function isHeadingLikeName(name: string): boolean {
  const words = name.toLowerCase().split(/\s+/).filter(Boolean);
  if (words.length === 0) return true;
  if (words.length <= 4 && words.every((word) => HEADING_WORDS.has(word))) {
    return true;
  }
  return words.some((word) => HEADING_WORDS.has(word)) && !FACTION_KEYWORDS.test(name) && !TITLE_PREFIXES.test(name);
}

function isSingleWordStemVariantPair(a: string, b: string): boolean {
  const aWords = a.toLowerCase().split(/\s+/).filter(Boolean);
  const bWords = b.toLowerCase().split(/\s+/).filter(Boolean);
  if (aWords.length !== 1 || bWords.length !== 1) return false;

  const [shorter, longer] = a.length <= b.length
    ? [a.toLowerCase(), b.toLowerCase()]
    : [b.toLowerCase(), a.toLowerCase()];
  if (longer.length - shorter.length < 1 || longer.length - shorter.length > 3) return false;
  if (!longer.startsWith(shorter)) return false;

  const suffix = longer.slice(shorter.length);
  return /^[a-z]{1,3}$/.test(suffix);
}

function shouldBlockAliasMerge(a: ScoredEntity, b: ScoredEntity): boolean {
  if (a.deducedType !== b.deducedType) return true;
  if (isHeadingLikeName(a.name) !== isHeadingLikeName(b.name)) return true;
  if (Boolean(FACTION_KEYWORDS.test(a.name)) !== Boolean(FACTION_KEYWORDS.test(b.name))) return true;
  if (isMorphologicalRelative(a.name, b.name)) return true;
  if (a.deducedType === "character" && isSingleWordStemVariantPair(a.name, b.name)) return true;
  return false;
}

/** Jaccard similarity of graph neighborhoods. */
function neighborOverlap(
  nameA: string,
  nameB: string,
  graphEdges: Record<string, Set<string>>
): number {
  const neighborsA = new Set(graphEdges[nameA] ?? []);
  neighborsA.delete(nameB);
  const neighborsB = new Set(graphEdges[nameB] ?? []);
  neighborsB.delete(nameA);

  if (neighborsA.size === 0 && neighborsB.size === 0) return 0.0;

  let intersectionCount = 0;
  for (const n of neighborsA) {
    if (neighborsB.has(n)) intersectionCount++;
  }

  const unionSet = new Set([...neighborsA, ...neighborsB]);
  return unionSet.size > 0 ? intersectionCount / unionSet.size : 0.0;
}

/** Merge alias groups that share the same canonical name. */
function consolidateGroups(groups: AliasGroup[]): AliasGroup[] {
  const byCanonical = new Map<string, AliasGroup>();
  for (const group of groups) {
    const existing = byCanonical.get(group.canonical);
    if (existing) {
      existing.aliases.push(...group.aliases);
      existing.signals.push(...group.signals);
      existing.confidence = Math.max(existing.confidence, group.confidence);
    } else {
      byCanonical.set(group.canonical, {
        canonical: group.canonical,
        aliases: [...group.aliases],
        confidence: group.confidence,
        signals: [...group.signals],
      });
    }
  }
  return Array.from(byCanonical.values());
}

/**
 * Detect alias groups among scored entities.
 * Returns [confirmedAliases, aliasCandidates].
 */
export function detectAliases(
  entities: ScoredEntity[],
  _scriptText: string,
  graphEdges?: Record<string, Set<string>> | null,
  confirmThreshold: number = 0.7
): [AliasGroup[], AliasGroup[]] {
  const confirmed: AliasGroup[] = [];
  const candidates: AliasGroup[] = [];
  const merged = new Set<string>();

  // Sort by mention count descending (canonical = most mentioned)
  const sortedEntities = [...entities].sort(
    (a, b) => b.mentionCount - a.mentionCount
  );

  for (let i = 0; i < sortedEntities.length; i++) {
    const a = sortedEntities[i];
    if (merged.has(a.name)) continue;
    if (a.deducedType === "noise") continue;

    for (let j = i + 1; j < sortedEntities.length; j++) {
      const b = sortedEntities[j];
      if (merged.has(b.name)) continue;
      if (b.deducedType === "noise") continue;

      // BLOCK: never merge age variants
      if (isAgeVariantPair(a.name, b.name)) continue;
      if (shouldBlockAliasMerge(a, b)) continue;

      const signals: string[] = [];
      const signalStrengths: number[] = [];
      let hasNameSignal = false;

      if (isTitledVariantPair(a.name, b.name)) {
        const canonical = TITLE_PREFIXES.test(a.name) ? b : a;
        const alias = canonical === a ? b : a;
        const group: AliasGroup = {
          canonical: canonical.name,
          aliases: [alias.name],
          confidence: 0.92,
          signals: ['Title-prefixed variant of the same base name'],
        };
        confirmed.push(group);
        merged.add(alias.name);
        continue;
      }

      // Signal 1: Fragment match
      if (isFragmentOf(b.name, a.name)) {
        signals.push(`"${b.name}" is a fragment of "${a.name}"`);
        signalStrengths.push(0.6);
        hasNameSignal = true;
      }

      // Signal 2: Shared name components
      const shared = new Set(
        nameComponents(a.name).filter((c) =>
          nameComponents(b.name).includes(c)
        )
      );
      if (shared.size > 0 && !isFragmentOf(b.name, a.name)) {
        const shorterComps = Math.min(
          nameComponents(a.name).length,
          nameComponents(b.name).length
        );
        const shareRatio = shared.size / Math.max(1, shorterComps);
        if (shareRatio >= 0.5) {
          signals.push(`Shared components: ${Array.from(shared).join(", ")}`);
          signalStrengths.push(shareRatio * 0.7);
          hasNameSignal = true;
        }
      }

      // Signal 3: Graph neighbor overlap
      if (graphEdges && hasNameSignal) {
        const overlap = neighborOverlap(a.name, b.name, graphEdges);
        if (overlap >= 0.3) {
          signals.push(`${(overlap * 100).toFixed(0)}% neighbor overlap`);
          signalStrengths.push(overlap);
        }
      }

      if (!hasNameSignal) continue;

      // Compute confidence
      const maxSignal = Math.max(...signalStrengths);
      const avgSignal =
        signalStrengths.reduce((s, v) => s + v, 0) / signalStrengths.length;
      const multiBonus = signals.length >= 2 ? 0.15 : 0.0;
      const confidence = Math.min(
        1.0,
        maxSignal * 0.6 + avgSignal * 0.4 + multiBonus
      );

      const group: AliasGroup = {
        canonical: a.name,
        aliases: [b.name],
        confidence,
        signals,
      };

      if (confidence >= confirmThreshold) {
        confirmed.push(group);
        merged.add(b.name);
      } else if (confidence >= 0.3) {
        candidates.push(group);
      }
    }
  }

  return [consolidateGroups(confirmed), consolidateGroups(candidates)];
}

// ═══════════════════════════════════════════════════════════════════════════════
// NOISE FILTER
// ═══════════════════════════════════════════════════════════════════════════════

/**
 * Filter noise from scored entities.
 * Returns [kept, removed].
 */
export function filterNoise(
  scoredEntities: ScoredEntity[],
  minMentions: number = 2
): [ScoredEntity[], ScoredEntity[]] {
  const kept: ScoredEntity[] = [];
  const removed: ScoredEntity[] = [];

  for (const entity of scoredEntities) {
    if (entity.deducedType === "noise") {
      removed.push(entity);
    } else if (
      entity.deducedType === "partial" &&
      entity.mentionCount < minMentions
    ) {
      removed.push(entity);
    } else if (
      entity.mentionCount < minMentions &&
      entity.confidence < 0.5
    ) {
      removed.push(entity);
    } else {
      kept.push(entity);
    }
  }

  return [kept, removed];
}

// ═══════════════════════════════════════════════════════════════════════════════
// DIALOGUE INFO BUILDER (fallback: ALL-CAPS detection)
// ═══════════════════════════════════════════════════════════════════════════════

/**
 * Build dialogue info for type scoring.
 * Uses ALL-CAPS character cue detection from script text.
 */
export function buildDialogueInfo(
  scriptText: string,
  _knownChars?: string[] | null
): DialogueInfo {
  const speakerLines: Record<string, number> = {};
  const addressees = new Set<string>();

  // Detect speakers from ALL-CAPS character cues
  const cueRe = /^([A-Z][A-Z\s'\-.]{1,40})(?:\s*\([^)]+\))?\s*$/gm;
  let m: RegExpExecArray | null;
  while ((m = cueRe.exec(scriptText)) !== null) {
    const name = m[1].trim().toLowerCase();
    if (name.length >= 2) {
      speakerLines[name] = (speakerLines[name] ?? 0) + 1;
    }
  }

  return { speakerLines, addressees };
}

// ═══════════════════════════════════════════════════════════════════════════════
// MAIN RESOLVE PIPELINE
// ═══════════════════════════════════════════════════════════════════════════════

/**
 * Full resolve pipeline:
 * 1. Build dialogue info
 * 2. Score entity types
 * 3. Filter noise
 * 4. Detect aliases
 * 5. Return ResolveResult
 *
 * Pure computation — no LLM calls.
 */
export function runResolve(
  candidates: EntityCandidate[],
  scriptText: string,
  options: {
    minMentions?: number;
    confirmThreshold?: number;
    graphEdges?: Record<string, Set<string>> | null;
    behaviorHints?: Map<string, BehaviorHints> | null;
  } = {}
): ResolveResult {
  const minMentions = options.minMentions ?? 2;
  const confirmThreshold = options.confirmThreshold ?? 0.7;
  const graphEdges = options.graphEdges ?? null;
  const behaviorHints = options.behaviorHints ?? null;

  const totalCandidates = candidates.length;

  // Filter by minimum mentions first
  const filtered = candidates.filter((c) => c.mentionCount >= minMentions);
  const belowMin = totalCandidates - filtered.length;

  // Build dialogue info
  const knownChars = filtered
    .filter((c) => c.mentionCount >= 3)
    .map((c) => c.name);
  const dialogueInfo = buildDialogueInfo(scriptText, knownChars);

  // Step 1: Score entity types (signal #8 behaviorHints injected here)
  const [confirmedScored, ambiguousScored] = scoreEntityTypes(
    filtered,
    scriptText,
    dialogueInfo,
    confirmThreshold,
    behaviorHints,
  );

  // Step 2: Separate noise/partials from confirmed
  const allScored = [...confirmedScored, ...ambiguousScored];
  const [kept, noiseRemoved] = filterNoise(allScored, minMentions);

  // Also add below-min-mentions as noise
  for (const c of candidates) {
    if (c.mentionCount < minMentions) {
      noiseRemoved.push({
        name: c.name,
        mentionCount: c.mentionCount,
        deducedType: "noise",
        confidence: 0.8,
        scores: {},
        reasoning: `Below minimum mentions (${c.mentionCount} < ${minMentions})`,
      });
    }
  }

  // Step 3: Detect aliases among kept entities
  const [confirmedAliases, aliasCandidates] = detectAliases(
    kept,
    scriptText,
    graphEdges,
    confirmThreshold
  );
  const allAliases = [...confirmedAliases, ...aliasCandidates];

  return {
    confirmed: kept,
    noise: noiseRemoved,
    aliases: allAliases,
    stats: {
      total_candidates: totalCandidates,
      below_min_mentions: belowMin,
      confirmed: kept.length,
      noise_removed: noiseRemoved.length,
      aliases_merged: confirmedAliases.reduce(
        (sum, g) => sum + g.aliases.length,
        0
      ),
      alias_candidates: aliasCandidates.reduce(
        (sum, g) => sum + g.aliases.length,
        0
      ),
    },
  };
}
