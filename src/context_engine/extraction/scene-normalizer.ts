/**
 * Scene Marker Normalizer
 * ========================
 * Normalizes screenplay scene headers (INT./EXT.), chapter markers,
 * and scene break indicators into consistent, machine-parseable formats.
 *
 * Added to the Wash linter pipeline — treats scene markers like spelling:
 * detect variations, normalize to canonical forms.
 *
 * Standard output formats:
 *   "INT. LOCATION - TIME"
 *   "EXT. LOCATION - TIME"
 *   "CHAPTER 4: Title"
 *   "--- SCENE BREAK ---"
 */

import type { LintSuggestion } from './script-linter.js';

// ─── Types ─────────────────────────────────────────────────

export interface SceneMarker {
  type: 'int' | 'ext' | 'int-ext' | 'chapter' | 'act' | 'scene' | 'break';
  original: string;
  normalized: string;
  offset: number;
  length: number;
  location?: string;   // extracted location name
  timeOfDay?: string;   // DAY, NIGHT, DAWN, etc.
}

// ─── Scene Marker Detection ────────────────────────────────

/**
 * Patterns for INT./EXT. screenplay scene headers.
 * Handles PDF line-break artifacts, missing periods, spelled-out forms.
 */
const INT_EXT_PATTERNS = [
  // Standard: INT. LOCATION - TIME  (with optional leading scene number like "1 EXT. ..." or "32 INT. ...")
  /^[ \t]*(?:\d+\s+)?(INT(?:ERIOR)?|EXT(?:ERIOR)?|INT\.?\/?EXT\.?)[\s.\-–—]+(.+?)(?:\s*[-–—]+\s*(DAY|NIGHT|DAWN|DUSK|EVENING|MORNING|LATER|CONTINUOUS|SAME|MOMENTS?\s+LATER))?\s*\d*[ \t]*$/gim,

  // PDF artifact: INT.\nLOCATION - TIME (line break inside marker)
  /^[ \t]*(?:\d+\s+)?(INT(?:ERIOR)?|EXT(?:ERIOR)?|INT\.?\/?EXT\.?)\s*\n\s*(.+?)(?:\s*[-–—]+\s*(DAY|NIGHT|DAWN|DUSK|EVENING|MORNING|LATER|CONTINUOUS|SAME))?[ \t]*$/gim,
];

/**
 * Chapter/Act/Scene header patterns.
 */
const STRUCTURE_PATTERNS = [
  // CHAPTER 4: Title  or  Chapter Four: Title
  /^[ \t]*(CHAPTER|Chapter)\s+(\d+|[A-Z][a-z]+)[\s:.\-–—]+(.+?)[ \t]*$/gim,
  // ACT I: Title  or  ACT 3
  /^[ \t]*(ACT)\s+([IVXivx\d]+)(?:[\s:.\-–—]+(.+?))?[ \t]*$/gim,
  // SCENE 1: Title
  /^[ \t]*(SCENE)\s+(\d+)(?:[\s:.\-–—]+(.+?))?[ \t]*$/gim,
];

/**
 * Scene break patterns (visual separators).
 */
const BREAK_PATTERNS = [
  /^[ \t]*[*]{3,}[ \t]*$/gm,       // ***
  /^[ \t]*[-]{3,}[ \t]*$/gm,       // ---
  /^[ \t]*[#]{3,}[ \t]*$/gm,       // ###
  /^[ \t]*[=]{3,}[ \t]*$/gm,       // ===
  /^[ \t]*~{3,}[ \t]*$/gm,         // ~~~
  /^[ \t]*\* \* \*[ \t]*$/gm,      // * * *
  /^[ \t]*- - -[ \t]*$/gm,         // - - -
];

// ─── Normalization ────────────────────────────────────────

/**
 * Normalize a scene type prefix.
 */
function normalizeSceneType(raw: string): 'INT' | 'EXT' | 'INT/EXT' {
  const upper = raw.toUpperCase().replace(/\./g, '').replace(/\s+/g, '');
  if (upper === 'INTERIOR' || upper === 'INT') return 'INT';
  if (upper === 'EXTERIOR' || upper === 'EXT') return 'EXT';
  if (upper.includes('INT') && upper.includes('EXT')) return 'INT/EXT';
  return 'INT'; // fallback
}

/**
 * Normalize a time-of-day string.
 */
function normalizeTime(raw: string | undefined): string | undefined {
  if (!raw) return undefined;
  const upper = raw.trim().toUpperCase();
  const timeMap: Record<string, string> = {
    'DAY': 'DAY',
    'NIGHT': 'NIGHT',
    'DAWN': 'DAWN',
    'DUSK': 'DUSK',
    'EVENING': 'EVENING',
    'MORNING': 'MORNING',
    'LATER': 'LATER',
    'CONTINUOUS': 'CONTINUOUS',
    'SAME': 'SAME',
    'MOMENTS LATER': 'MOMENTS LATER',
    'MOMENT LATER': 'MOMENTS LATER',
  };
  return timeMap[upper] ?? upper;
}

/**
 * Clean location text: trim, collapse whitespace, fix PDF artifacts.
 */
function cleanLocation(raw: string): string {
  return raw
    .replace(/\n/g, ' ')           // PDF line breaks
    .replace(/\s+/g, ' ')          // collapse whitespace
    .replace(/[-–—]+\s*$/, '')     // trailing dashes
    .trim()
    .toUpperCase();                 // screenplay convention
}

// ─── Scene Marker Extraction ─────────────────────────────

/**
 * Find all scene markers in the text.
 * Returns structured markers with positions and normalized forms.
 */
export function findSceneMarkers(text: string): SceneMarker[] {
  const markers: SceneMarker[] = [];

  // ── INT./EXT. headers ──
  for (const pattern of INT_EXT_PATTERNS) {
    // Reset lastIndex for reuse
    pattern.lastIndex = 0;
    let match: RegExpExecArray | null;
    try {
    while ((match = pattern.exec(text)) !== null) {
      const sceneType = normalizeSceneType(match[1]);
      const location = cleanLocation(match[2]);
      const time = normalizeTime(match[3]);

      const normalized = time
        ? `${sceneType}. ${location} - ${time}`
        : `${sceneType}. ${location}`;

      markers.push({
        type: sceneType === 'INT' ? 'int' : sceneType === 'EXT' ? 'ext' : 'int-ext',
        original: match[0].trim(),
        normalized,
        offset: match.index,
        length: match[0].length,
        location,
        timeOfDay: time,
      });
    }
    } catch (err) {
      const error = err instanceof Error ? err : new Error(String(err));
      console.error('[normalize:scene_markers] ERROR: INT/EXT pattern exec failed:', error.message, error.stack?.slice(0, 1500));
    }
  }

  // ── Chapter/Act/Scene headers ──
  for (const pattern of STRUCTURE_PATTERNS) {
    pattern.lastIndex = 0;
    let match: RegExpExecArray | null;
    try {
    while ((match = pattern.exec(text)) !== null) {
      const headerType = match[1].toUpperCase();
      const number = match[2];
      const title = match[3]?.trim() ?? '';

      let type: SceneMarker['type'] = 'chapter';
      if (headerType === 'ACT') type = 'act';
      if (headerType === 'SCENE') type = 'scene';

      const normalized = title
        ? `${headerType} ${number.toUpperCase()}: ${title}`
        : `${headerType} ${number.toUpperCase()}`;

      markers.push({
        type,
        original: match[0].trim(),
        normalized,
        offset: match.index,
        length: match[0].length,
      });
    }
    } catch (err) {
      const error = err instanceof Error ? err : new Error(String(err));
      console.error('[normalize:scene_markers] ERROR: Structure pattern exec failed:', error.message, error.stack?.slice(0, 1500));
    }
  }

  // ── Scene breaks ──
  for (const pattern of BREAK_PATTERNS) {
    pattern.lastIndex = 0;
    let match: RegExpExecArray | null;
    try {
    while ((match = pattern.exec(text)) !== null) {
      markers.push({
        type: 'break',
        original: match[0].trim(),
        normalized: '--- SCENE BREAK ---',
        offset: match.index,
        length: match[0].length,
      });
    }
    } catch (err) {
      const error = err instanceof Error ? err : new Error(String(err));
      console.error('[normalize:scene_markers] ERROR: Break pattern exec failed:', error.message, error.stack?.slice(0, 1500));
    }
  }

  // Sort by offset
  markers.sort((a, b) => a.offset - b.offset);

  // Deduplicate overlapping markers (PDF patterns may double-match)
  const deduped: SceneMarker[] = [];
  for (const m of markers) {
    const prev = deduped[deduped.length - 1];
    if (prev && m.offset < prev.offset + prev.length) {
      // Overlapping — keep the longer/more specific one
      if (m.length > prev.length) {
        deduped[deduped.length - 1] = m;
      }
      continue;
    }
    deduped.push(m);
  }

  // Count markers by type for debug logging
  const typeCounts: Record<string, number> = {};
  for (const m of deduped) {
    typeCounts[m.type] = (typeCounts[m.type] ?? 0) + 1;
  }
  console.log('[normalize:scene_markers] Markers found by type', typeCounts);
  console.log('[normalize:scene_markers] Total markers normalized', deduped.length);

  return deduped;
}

// ─── Lint Suggestions for Scene Markers ──────────────────

/**
 * Generate lint suggestions for scene marker normalization.
 * Integrates with the existing script-linter suggestion system.
 */
export function checkSceneMarkers(text: string): LintSuggestion[] {
  const suggestions: LintSuggestion[] = [];
  const markers = findSceneMarkers(text);

  for (const marker of markers) {
    // Only flag if the original doesn't match the normalized form
    if (marker.original !== marker.normalized && marker.type !== 'break') {
      suggestions.push({
        type: 'formatting',
        severity: 'info',
        offset: marker.offset,
        length: marker.length,
        original: marker.original,
        suggested: marker.normalized,
        confidence: 0.85,
        reason: `Normalize scene marker to standard format`,
        context: marker.original,
        autoFixable: true,
      });
    }
  }

  return suggestions;
}
