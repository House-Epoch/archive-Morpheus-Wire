/**
 * prompt-builder.ts — Beat shot prompt filtering and enrichment layer (◈WQ-1)
 *
 * Provides buildBeatShotPrompt() which pre-processes raw GP2 beat prose before
 * it reaches the Replicate image generation API.  Two modes are supported:
 *
 *   'natural-language'  — Clean, readable image prompt with entity/location
 *                         injection and a cinematic suffix.
 *   'glyph-context'     — Pipe-delimited structured prompt grounded in the
 *                         glyph legend, suited for models that benefit from
 *                         explicit semantic tagging.
 *
 * CONSTRAINT: Does NOT touch /src/context_engine/.
 */

import fs from 'fs';

// ─── Public Interface ─────────────────────────────────────────────────────────

export interface BuildPromptParams {
  /** Raw GP2 beat prose (may contain dialogue, action lines, etc.) */
  beatText: string;
  /** FK to the points table — carried through for future tracing */
  pointId: string;
  /** e.g. 'series', 'feature', 'comic_book', 'novel' */
  projectType: string;
  /** Entities confirmed present at this point via pointEntityPresence */
  entities?: { name: string; entityType: string }[];
  /** Location entity name if one is available */
  locationName?: string;
  /** Optional path to master_glyph.png for glyph-context mode */
  glyphLegendPath?: string;
  mode: 'glyph-context' | 'natural-language';
}

// ─── Internal helpers ─────────────────────────────────────────────────────────

/**
 * Strip dialogue lines from beat prose, keeping only action/environmental text.
 *
 * Removed patterns:
 *   - Lines that start (after whitespace) with a double-quote: "Hello..."
 *   - Lines that match a CHARACTER_NAME: pattern (all-caps or mixed, then colon)
 *   - Parenthetical stage directions that are purely for actors: (quietly)
 *   - Blank lines left behind after stripping
 */
function stripDialogue(text: string): string {
  const lines = text.split('\n');

  const kept: string[] = [];
  for (const line of lines) {
    const trimmed = line.trim();

    // Empty line — skip (we'll re-join without excess whitespace)
    if (!trimmed) continue;

    // Line starting with a quote character
    if (trimmed.startsWith('"') || trimmed.startsWith('\u2018') || trimmed.startsWith('\u201c')) {
      continue;
    }

    // "CHAR:" or "Char:" speaker attribution pattern
    // Matches: "JOHN:" / "John Smith:" / "DR. JONES:" etc.
    if (/^[A-Z][A-Z0-9 .'-]*:/u.test(trimmed)) {
      continue;
    }

    // Parenthetical actor direction on its own line: "(beat)" / "(quietly)"
    if (/^\([^)]{1,40}\)$/.test(trimmed)) {
      continue;
    }

    kept.push(trimmed);
  }

  return kept.join(' ').replace(/\s{2,}/g, ' ').trim();
}

/**
 * Truncate a string to approximately maxWords words, ending cleanly at a
 * sentence boundary where possible.
 */
function capWords(text: string, maxWords: number): string {
  const words = text.split(/\s+/);
  if (words.length <= maxWords) return text;

  const truncated = words.slice(0, maxWords).join(' ');

  // Try to find the last sentence boundary within the truncated text
  const lastPeriod = Math.max(
    truncated.lastIndexOf('. '),
    truncated.lastIndexOf('! '),
    truncated.lastIndexOf('? '),
  );

  if (lastPeriod > truncated.length * 0.5) {
    // Snap to sentence boundary if it's in the second half of the string
    return truncated.slice(0, lastPeriod + 1).trim();
  }

  return truncated.trim();
}

/** Separate character entities from all other entity types. */
function partitionEntities(entities: { name: string; entityType: string }[]): {
  characters: string[];
  others: string[];
} {
  const characters: string[] = [];
  const others: string[] = [];
  for (const e of entities) {
    if (e.entityType === 'character') {
      characters.push(e.name);
    } else {
      others.push(e.name);
    }
  }
  return { characters, others };
}

// ─── Core builder ─────────────────────────────────────────────────────────────

/**
 * Build an image generation prompt from raw GP2 beat prose.
 *
 * @param params  See BuildPromptParams
 * @returns       A prompt string ready to pass to runPrediction()
 */
export function buildBeatShotPrompt(params: BuildPromptParams): string {
  const {
    beatText,
    projectType,
    entities = [],
    locationName,
    glyphLegendPath,
    mode,
  } = params;

  // Step 1: Strip dialogue — common to both modes
  const visualProse = stripDialogue(beatText);

  if (mode === 'natural-language') {
    return buildNaturalLanguagePrompt(visualProse, entities, locationName);
  }

  return buildGlyphContextPrompt(
    visualProse,
    entities,
    locationName,
    projectType,
    glyphLegendPath,
  );
}

// ─── Natural-language mode ────────────────────────────────────────────────────

function buildNaturalLanguagePrompt(
  visualProse: string,
  entities: { name: string; entityType: string }[],
  locationName?: string,
): string {
  const parts: string[] = [];

  // Cap the scene description at ~150 words
  const scene = capWords(visualProse, 150);
  if (scene) parts.push(scene);

  // Entity injection — characters first
  const { characters } = partitionEntities(entities);
  if (characters.length > 0) {
    parts.push(`featuring ${characters.join(', ')}`);
  }

  // Location injection
  if (locationName) {
    parts.push(`at ${locationName}`);
  }

  // Cinematic suffix — always appended
  parts.push('cinematic storyboard panel, film still');

  return parts.join(', ');
}

// ─── Glyph-context mode ───────────────────────────────────────────────────────

function buildGlyphContextPrompt(
  visualProse: string,
  entities: { name: string; entityType: string }[],
  locationName: string | undefined,
  projectType: string,
  glyphLegendPath?: string,
): string {
  const parts: string[] = [];

  // Scene description (capped at ~150 words, same as NL mode for consistency)
  const scene = capWords(visualProse, 150);
  if (scene) parts.push(scene);

  // Entity segment — all entity types separated by semicolons within the field
  const { characters, others } = partitionEntities(entities);
  const allEntityNames = [...characters, ...others];
  parts.push(`featuring: ${allEntityNames.length > 0 ? allEntityNames.join('; ') : 'unspecified'}`);

  // Location segment
  parts.push(`location: ${locationName ?? 'unspecified'}`);

  // Project type narrative context
  parts.push(`${projectType} narrative context`);

  // Storyboard suffix
  parts.push('storyboard panel, cinematic');

  // Base prompt is pipe-delimited
  const basePrompt = parts.join(' | ');

  // Glyph legend availability check
  let glyphNote = '';
  if (glyphLegendPath && fs.existsSync(glyphLegendPath)) {
    // Read the legend as base64 so callers can attach it as a vision input if needed.
    // We don't embed the raw base64 in the text prompt — that would be noise for text-only
    // image models.  Instead we annotate the prompt so the caller knows it's available.
    const legendBase64 = fs.readFileSync(glyphLegendPath).toString('base64');
    // Attach as a metadata comment at the end (non-intrusive to diffusion models)
    glyphNote = ` [glyph-legend-available: ${legendBase64.length} bytes base64]`;
  }

  return `[glyph-grounded narrative prompt] ${basePrompt}${glyphNote}`;
}
