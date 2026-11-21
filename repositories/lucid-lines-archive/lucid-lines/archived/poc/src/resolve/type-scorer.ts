/**
 * Type Scorer — Programmatic Entity Type Deduction
 * ==================================================
 * Scores each roster candidate using graph/text pattern signals.
 * Zero API cost. Pure deduction from data we already have.
 *
 * Scoring dimensions:
 *   - dialogue: has dialogue lines, speaks to others
 *   - verb: subject of action verbs in context
 *   - preposition: preceded by in/at/from (location signal)
 *   - formatting: ALL CAPS in screenplay (stage direction signal)
 *   - connection: has graph edges, isn't isolated
 *   - structure: name structure (title prefix, multi-word, etc.)
 *
 * Output: scored candidates with type + confidence, split into
 *   confirmed (high confidence) and ambiguous (needs LLM audit)
 */

import { findOccurrences } from '../extraction/context-grabber.js';
import type { EntityCandidate } from '../discover/discover-pipeline.js';
import {
  TITLE_PREFIX_REGEX,
  ACTION_VERB_REGEX,
  LOCATION_PREP_REGEX,
  DIRECTION_PREP_REGEX,
  LOCATION_KEYWORD_REGEX,
  FACTION_KEYWORD_REGEX,
  GENERIC_DESCRIPTOR_REGEX,
  GENERIC_ROLE_REGEX,
} from '../patterns.js';

// ─── Types ─────────────────────────────────────────────────

export interface TypeScore {
  dialogue: number;      // -2 to +5
  verb: number;          // -2 to +3
  preposition: number;   // -1 to +4
  formatting: number;    // -1 to +3  (stage direction detection)
  connection: number;    // -2 to +3
  structure: number;     // -1 to +2
  total: number;         // sum
}

export interface ScoredEntity {
  name: string;
  mentionCount: number;
  originalType: EntityCandidate['type'];
  scores: TypeScore;
  deducedType: 'character' | 'location' | 'faction' | 'prop' | 'noise' | 'partial' | 'uncertain';
  confidence: number;    // 0-1
  reasoning: string;
}

export interface TypeScorerResult {
  confirmed: ScoredEntity[];   // high confidence — type is reliable
  ambiguous: ScoredEntity[];   // needs LLM audit
}

// ─── Dialogue Stats Interface ─────────────────────────────

export interface DialogueInfo {
  /** Map<entityName, lineCount> */
  speakerLines: Map<string, number>;
  /** Map<entityName, Set<addressee>> */
  speakerAddressees: Map<string, Set<string>>;
  /** Set of all entity names that appear as addressees */
  addressees: Set<string>;
}

// ─── Scoring Functions ────────────────────────────────────

/**
 * Score dialogue signal for an entity.
 * Characters speak. Locations and props don't.
 */
function scoreDialogue(name: string, dialogueInfo: DialogueInfo): number {
  const nameLower = name.toLowerCase();
  let score = 0;

  // Check if this entity has dialogue lines
  for (const [speaker, lines] of dialogueInfo.speakerLines) {
    if (speaker.toLowerCase() === nameLower || speaker.toLowerCase().includes(nameLower)) {
      score += lines >= 5 ? 5 : lines >= 2 ? 3 : 1;
      break;
    }
  }

  // Check if this entity is spoken TO
  if (dialogueInfo.addressees.has(nameLower)) {
    score += 2;
  }

  // Entities that never appear in dialogue context get a penalty
  if (score === 0) {
    score = -1;
  }

  return Math.min(5, Math.max(-2, score));
}

/**
 * Score verb/action signal from context windows.
 * Characters are subjects of action verbs. Locations are objects of prepositions.
 */
function scoreVerbs(name: string, text: string): number {
  const offsets = findOccurrences(text, name).slice(0, 10);
  if (offsets.length === 0) return 0;

  let actionSubject = 0;
  let passiveObject = 0;

  for (const offset of offsets) {
    // Check 100 chars AFTER the name for verb (Name + verb = subject)
    const after = text.slice(offset + name.length, offset + name.length + 100);
    if (ACTION_VERB_REGEX.test(after.slice(0, 40))) {
      actionSubject++;
    }

    // Check if name appears after a verb (passive/object position)
    const before = text.slice(Math.max(0, offset - 60), offset);
    if (ACTION_VERB_REGEX.test(before.slice(-40))) {
      passiveObject++;
    }
  }

  if (actionSubject >= 3) return 3;
  if (actionSubject >= 1) return 2;
  if (passiveObject >= 2) return 1;
  if (offsets.length >= 5 && actionSubject === 0 && passiveObject === 0) return -1;
  return 0;
}

/**
 * Score preposition signal for location detection.
 * "in Gotham", "at Wayne Manor", "from Earth" → location signals.
 */
function scorePreposition(name: string, text: string): number {
  const offsets = findOccurrences(text, name).slice(0, 15);
  if (offsets.length === 0) return 0;

  let prepCount = 0;
  let directionCount = 0;

  for (const offset of offsets) {
    const before = text.slice(Math.max(0, offset - 30), offset);
    if (LOCATION_PREP_REGEX.test(before)) prepCount++;
    if (DIRECTION_PREP_REGEX.test(before)) directionCount++;
  }

  const totalLocSignals = prepCount + directionCount;
  const ratio = totalLocSignals / offsets.length;

  if (ratio >= 0.4 && totalLocSignals >= 3) return 4;
  if (ratio >= 0.25 && totalLocSignals >= 2) return 3;
  if (totalLocSignals >= 1) return 1;
  return 0; // no preposition signals = neutral (absence of evidence, not evidence of absence)
}

/**
 * Score formatting signals for stage direction detection.
 * Screenplay stage directions use ALL CAPS character names.
 * If a name ONLY appears in ALL CAPS context (no narrative), it's likely a stage direction label.
 */
function scoreFormatting(name: string, text: string): number {
  // Check if this appears to be a generic descriptor, not a proper name
  if (GENERIC_DESCRIPTOR_REGEX.test(name)) return 3; // strong noise signal

  // Check if name is a common generic role (not a specific character)
  if (GENERIC_ROLE_REGEX.test(name)) return 3;

  // Compound reference check (e.g., "Wayne and Ducard")
  if (/\band\b/i.test(name)) return 2;

  return -1; // no formatting noise signals
}

/**
 * Score graph connection signal.
 * Entities with graph edges are more likely real.
 * Isolated candidates might be noise.
 */
function scoreConnection(
  name: string,
  graphEdges: Map<string, Set<string>> | undefined
): number {
  if (!graphEdges || graphEdges.size === 0) return 0; // no graph data available

  const nameLower = name.toLowerCase();
  let edgeCount = 0;

  for (const [entity, neighbors] of graphEdges) {
    if (entity.toLowerCase() === nameLower) {
      edgeCount = neighbors.size;
      break;
    }
  }

  if (edgeCount >= 5) return 3;
  if (edgeCount >= 3) return 2;
  if (edgeCount >= 1) return 1;
  return -2; // isolated = suspicious
}

/**
 * Score name structure signal.
 * Title prefixes (Dr., Captain) → character.
 * Org suffixes (Industries, Coalition) → faction.
 * Single short words → possibly noise.
 */
function scoreStructure(name: string): number {
  // Title prefix → character
  if (TITLE_PREFIX_REGEX.test(name)) {
    return 2;
  }

  // Org suffix → faction (handled separately in type deduction)
  if (FACTION_KEYWORD_REGEX.test(name)) {
    return 2;
  }

  // Location keywords
  if (LOCATION_KEYWORD_REGEX.test(name)) {
    return 2;
  }

  // Very short single word (2-3 chars) → possibly a fragment
  if (name.length <= 3 && !name.includes(' ')) {
    return -1;
  }

  return 0;
}

// ─── Type Deduction Rules ─────────────────────────────────

/**
 * Deduce entity type from scores using logical rules.
 */
function deduceType(
  name: string,
  scores: TypeScore,
  mentionCount = 0
): { type: ScoredEntity['deducedType']; confidence: number; reasoning: string } {

  // ── HIGH-MENTION GUARD ──
  // Entities with many mentions are structurally significant —
  // never classify as noise/partial, send to LLM as uncertain instead
  const highMention = mentionCount >= 10;

  // ── NOISE detection (high priority) ──
  if (scores.formatting >= 3 && !highMention) {
    return {
      type: 'noise',
      confidence: 0.85,
      reasoning: `Generic descriptor or stage direction label`,
    };
  }
  if (scores.formatting >= 3 && highMention) {
    return {
      type: 'uncertain',
      confidence: 0.4,
      reasoning: `Generic formatting signals BUT ${mentionCount} mentions — needs LLM review`,
    };
  }

  // ── PARTIAL reference detection ──
  if (name.length <= 3 && scores.connection <= 0 && scores.dialogue <= 0 && !highMention) {
    return {
      type: 'partial',
      confidence: 0.7,
      reasoning: `Very short name (${name.length} chars), no connections, no dialogue — likely fragment`,
    };
  }

  // ── FACTION detection ──
  if (FACTION_KEYWORD_REGEX.test(name)) {
    return {
      type: 'faction',
      confidence: 0.9,
      reasoning: `Name contains organization keyword`,
    };
  }

  // ── CHARACTER detection (strong) ──
  if (scores.dialogue >= 3 && scores.verb >= 2) {
    return {
      type: 'character',
      confidence: 0.95,
      reasoning: `Has dialogue (${scores.dialogue}) + action verbs (${scores.verb})`,
    };
  }
  if (scores.dialogue >= 3) {
    return {
      type: 'character',
      confidence: 0.85,
      reasoning: `Has significant dialogue presence`,
    };
  }
  if (scores.verb >= 2 && scores.preposition <= 0) {
    return {
      type: 'character',
      confidence: 0.8,
      reasoning: `Subject of action verbs, not preceded by location prepositions`,
    };
  }

  // ── LOCATION detection (strong) ──
  if (scores.preposition >= 3 && scores.dialogue <= 0) {
    return {
      type: 'location',
      confidence: 0.85,
      reasoning: `Frequently preceded by prepositions (${scores.preposition}), no dialogue`,
    };
  }
  if (scores.structure >= 2 && LOCATION_KEYWORD_REGEX.test(name)) {
    return {
      type: 'location',
      confidence: 0.85,
      reasoning: `Name contains location keyword`,
    };
  }

  // ── CHARACTER detection (moderate) ──
  if (scores.dialogue >= 1 && scores.connection >= 1) {
    return {
      type: 'character',
      confidence: 0.7,
      reasoning: `Some dialogue + graph connections`,
    };
  }
  if (scores.structure >= 2 && TITLE_PREFIX_REGEX.test(name)) {
    return {
      type: 'character',
      confidence: 0.8,
      reasoning: `Has title prefix indicating a person`,
    };
  }

  // ── LOCATION detection (moderate) ──
  if (scores.preposition >= 1 && scores.dialogue <= 0 && scores.verb <= 0) {
    return {
      type: 'location',
      confidence: 0.6,
      reasoning: `Some preposition signals, no character signals`,
    };
  }

  // ── Weak signals — uncertain ──
  if (scores.total >= 2) {
    // Leaning character if positive total
    return {
      type: 'uncertain',
      confidence: 0.4,
      reasoning: `Mixed signals (total score: ${scores.total})`,
    };
  }

  if (scores.total <= -2 && !highMention) {
    return {
      type: 'noise',
      confidence: 0.6,
      reasoning: `Negative signals — likely noise (total: ${scores.total})`,
    };
  }
  if (scores.total <= -2 && highMention) {
    return {
      type: 'uncertain',
      confidence: 0.35,
      reasoning: `Negative signals BUT ${mentionCount} mentions — needs LLM review`,
    };
  }

  return {
    type: 'uncertain',
    confidence: 0.3,
    reasoning: `Insufficient signals for confident classification`,
  };
}

// ─── Main Scorer ─────────────────────────────────────────

/**
 * Score all roster candidates and split into confirmed vs ambiguous.
 *
 * @param roster - Entity candidates from wash pipeline
 * @param scriptText - The corrected script text
 * @param dialogueInfo - Dialogue stats (who speaks, who's spoken to)
 * @param graphEdges - Graph adjacency data (optional, from existing DB)
 * @param confirmThreshold - Confidence above this = confirmed (default 0.7)
 */
export function scoreEntityTypes(
  roster: EntityCandidate[],
  scriptText: string,
  dialogueInfo: DialogueInfo,
  graphEdges?: Map<string, Set<string>>,
  confirmThreshold = 0.7
): TypeScorerResult {
  const confirmed: ScoredEntity[] = [];
  const ambiguous: ScoredEntity[] = [];

  for (const entity of roster) {
    const dialogueScore = scoreDialogue(entity.name, dialogueInfo);
    const verbScore = scoreVerbs(entity.name, scriptText);
    const prepScore = scorePreposition(entity.name, scriptText);
    const fmtScore = scoreFormatting(entity.name, scriptText);
    const connScore = scoreConnection(entity.name, graphEdges);
    const structScore = scoreStructure(entity.name);

    const scores: TypeScore = {
      dialogue: dialogueScore,
      verb: verbScore,
      preposition: prepScore,
      formatting: fmtScore,
      connection: connScore,
      structure: structScore,
      total: dialogueScore + verbScore + prepScore - fmtScore + connScore + structScore,
    };

    const { type, confidence, reasoning } = deduceType(entity.name, scores, entity.mentionCount);

    const scored: ScoredEntity = {
      name: entity.name,
      mentionCount: entity.mentionCount,
      originalType: entity.type,
      scores,
      deducedType: type,
      confidence,
      reasoning,
    };

    if (confidence >= confirmThreshold && type !== 'uncertain') {
      confirmed.push(scored);
    } else {
      ambiguous.push(scored);
    }
  }

  // Sort confirmed by confidence desc, ambiguous by mention count desc
  confirmed.sort((a, b) => b.confidence - a.confidence || b.mentionCount - a.mentionCount);
  ambiguous.sort((a, b) => b.mentionCount - a.mentionCount);

  return { confirmed, ambiguous };
}
