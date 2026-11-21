/**
 * TAGGER — SCENE DETECTION (GP1 Boundaries)
 *
 * Auto-detects scene boundaries via:
 * 1. Location change (new place)
 * 2. Temporal change (time jump)
 * 3. Semantic paragraph completion
 *
 * NOT based on INT./EXT. headings or formatting conventions.
 * Semantic, not structural.
 * User can always override: manually split or merge scenes.
 */

import type { TokenizedEntity } from './tokenizer.js';
import type { SceneBoundaryReason } from '../../types/v2/beats.js';

// ============================================================
// TYPES
// ============================================================

export interface SceneBoundary {
  /** Character offset in the document where the boundary occurs */
  position: number;
  /** Why this boundary was detected */
  reason: SceneBoundaryReason;
  /** Confidence of the detection (0–1) */
  confidence: number;
  /** Optional: new location entity if detected */
  location_entity_id?: string;
  location_name?: string;
  /** Optional: time-of-day if detected */
  time_of_day?: string;
}

// ============================================================
// LOCATION CHANGE PATTERNS
// ============================================================

const LOCATION_INTRO_PATTERNS = [
  // Screenplay headers (INT./EXT.)
  /^(?:INT\.|EXT\.|INT\/EXT\.)\s+(.+?)(?:\s*[-–—]\s*|\s*$)/im,
  // Prose location markers
  /(?:arrived? at|entered?|walked? into|stepped? into|came? to|reached?)\s+(?:the\s+)?([A-Z][a-zA-Z\s]+)/g,
  // Setting descriptions with "in the" / "at the"
  /(?:^|\.\s+)(?:In|At|Inside|Outside|Within|Near|Beneath|Above|Beyond)\s+(?:the\s+)?([A-Z][a-zA-Z\s]+)/gm,
];

// ============================================================
// TEMPORAL CHANGE PATTERNS
// ============================================================

const TIME_JUMP_PATTERNS = [
  // Explicit time markers
  /\b(?:later that|the next|that (?:same )?(?:night|morning|evening|afternoon|day)|hours? later|days? later|weeks? later|months? later|years? later|the following|dawn|dusk|sunrise|sunset|midnight|noon)\b/gi,
  // Time-of-day transitions
  /\b(?:morning|afternoon|evening|night|dawn|dusk)\b.*(?:turned to|became|gave way to|faded into)/gi,
  // Temporal adverbs at paragraph start
  /^(?:Meanwhile|Later|Earlier|Afterward|Subsequently|Eventually|Finally|Soon|Before long)/im,
];

const TIME_OF_DAY_KEYWORDS: Record<string, string> = {
  'dawn': 'dawn',
  'sunrise': 'dawn',
  'morning': 'morning',
  'midday': 'midday',
  'noon': 'midday',
  'afternoon': 'afternoon',
  'dusk': 'dusk',
  'sunset': 'dusk',
  'evening': 'night',
  'night': 'night',
  'midnight': 'night',
};

// ============================================================
// SCENE DETECTOR
// ============================================================

/**
 * Detect scene boundaries in a text chunk.
 *
 * @param text - The prose text to scan
 * @param offset - Character offset of this text in the full document
 * @param entities - Entity matches (used for location detection)
 * @param currentLocationId - Current scene's location entity ID
 */
export function detectSceneBoundaries(
  text: string,
  offset: number,
  entities: TokenizedEntity[],
  currentLocationId: string | null,
): SceneBoundary[] {
  const boundaries: SceneBoundary[] = [];

  // Split into paragraphs
  const paragraphs = splitIntoParagraphs(text);

  for (const para of paragraphs) {
    if (!para.text.trim()) continue;

    // 1. Check for location change
    const locationBoundary = detectLocationChange(
      para.text, offset + para.start, entities, currentLocationId
    );
    if (locationBoundary) {
      boundaries.push(locationBoundary);
      continue; // Location change is the strongest signal
    }

    // 2. Check for temporal change
    const timeBoundary = detectTimeJump(para.text, offset + para.start);
    if (timeBoundary) {
      boundaries.push(timeBoundary);
      continue;
    }

    // 3. Check for paragraph completion (weak signal)
    // Only applies after substantial text
    if (para.text.length > 200 && isSemanticBreak(para.text)) {
      boundaries.push({
        position: offset + para.start,
        reason: 'PARAGRAPH_COMPLETION',
        confidence: 0.4, // Low confidence — user should confirm
      });
    }
  }

  return boundaries;
}

// ============================================================
// DETECTION FUNCTIONS
// ============================================================

function detectLocationChange(
  text: string,
  offset: number,
  entities: TokenizedEntity[],
  currentLocationId: string | null,
): SceneBoundary | null {
  // Check for screenplay-style headers
  for (const pattern of LOCATION_INTRO_PATTERNS) {
    const regex = new RegExp(pattern.source, pattern.flags);
    const match = regex.exec(text);
    if (match) {
      // Check if the matched location is a known location entity
      const locationEntities = entities.filter(e =>
        e.entity_type === 'location' &&
        e.start >= offset &&
        e.end <= offset + text.length
      );

      // If a different location entity is found at the start, it's a scene break
      if (locationEntities.length > 0) {
        const newLoc = locationEntities[0];
        if (newLoc.entity_id !== currentLocationId) {
          return {
            position: offset,
            reason: 'LOCATION_CHANGE',
            confidence: 0.9,
            location_entity_id: newLoc.entity_id,
            location_name: newLoc.canonical_name,
          };
        }
      }

      // Even without a known entity, screenplay header is strong signal
      if (text.match(/^(?:INT\.|EXT\.)/i)) {
        return {
          position: offset,
          reason: 'LOCATION_CHANGE',
          confidence: 0.85,
          location_name: match[1]?.trim(),
        };
      }
    }
  }

  return null;
}

function detectTimeJump(text: string, offset: number): SceneBoundary | null {
  for (const pattern of TIME_JUMP_PATTERNS) {
    const regex = new RegExp(pattern.source, pattern.flags);
    const match = regex.exec(text);
    if (match) {
      // Try to extract time-of-day
      let timeOfDay: string | undefined;
      const lowerText = text.toLowerCase();
      for (const [keyword, tod] of Object.entries(TIME_OF_DAY_KEYWORDS)) {
        if (lowerText.includes(keyword)) {
          timeOfDay = tod;
          break;
        }
      }

      return {
        position: offset,
        reason: 'TIME_JUMP',
        confidence: 0.7,
        time_of_day: timeOfDay,
      };
    }
  }

  return null;
}

/**
 * Check if a paragraph ends with a natural semantic break.
 * This is a weak signal — used for paragraph completion scene boundaries.
 */
function isSemanticBreak(text: string): boolean {
  const trimmed = text.trim();

  // Ends with strong sentence ender
  if (/[.!?]$/.test(trimmed)) {
    // Check for concluding language
    const endings = [
      /and (?:then )?(?:everything|it all|the world|silence)/i,
      /(?:turned|walked|left|departed|disappeared)/i,
      /(?:darkness|silence|nothing) (?:fell|descended|followed|remained)/i,
      /\b(?:end|finish|over|done|complete)\b/i,
    ];

    return endings.some(pattern => pattern.test(trimmed.slice(-100)));
  }

  return false;
}

// ============================================================
// HELPERS
// ============================================================

interface Paragraph {
  text: string;
  start: number;
  end: number;
}

function splitIntoParagraphs(text: string): Paragraph[] {
  const paragraphs: Paragraph[] = [];
  const parts = text.split(/\n\s*\n/);

  let offset = 0;
  for (const part of parts) {
    // Find the actual position (accounting for split delimiters)
    const idx = text.indexOf(part, offset);
    paragraphs.push({
      text: part,
      start: idx >= 0 ? idx : offset,
      end: (idx >= 0 ? idx : offset) + part.length,
    });
    offset = (idx >= 0 ? idx : offset) + part.length;
  }

  return paragraphs;
}
