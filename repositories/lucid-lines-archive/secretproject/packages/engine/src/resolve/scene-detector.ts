/**
 * Scene Detector — Entity-Set Similarity Boundaries
 * ===================================================
 * Detects scene boundaries by measuring how the active entity set
 * changes as we slide through the text. When the Jaccard similarity
 * between adjacent windows drops below threshold → scene boundary.
 *
 * Works on ANY text format (screenplay, novel, pitch) because it
 * uses entity presence signals, not formatting markers.
 *
 * Also integrates with explicit scene markers from the linter's
 * scene normalizer for screenplays that have INT./EXT. headers.
 *
 * Zero API cost. Pure computation on entity offsets.
 */

import { findOccurrences } from '../extraction/context-grabber.js';
import { findSceneMarkers } from '../discover/scene-normalizer.js';
import type { SceneMarker } from '../discover/scene-normalizer.js';
import type { EntityCandidate } from '../discover/discover-pipeline.js';

// ─── Types ─────────────────────────────────────────────────

export interface DetectedScene {
  index: number;
  startOffset: number;
  endOffset: number;
  title: string;                     // inferred or from marker
  source: 'marker' | 'entity-shift'; // how was this boundary detected
  entities: string[];                // entities present in this scene
  entityMentions: Map<string, number>; // entity → mention count in scene
  marker?: SceneMarker;              // original marker if from screenplay
}

export interface SceneDetectionResult {
  scenes: DetectedScene[];
  method: 'markers' | 'entity-shift' | 'hybrid';
  stats: {
    totalScenes: number;
    avgEntitiesPerScene: number;
    avgSceneLength: number;
  };
}

// ─── Jaccard Similarity ───────────────────────────────────

/**
 * Jaccard similarity between two sets: |A ∩ B| / |A ∪ B|
 */
function jaccard(a: Set<string>, b: Set<string>): number {
  if (a.size === 0 && b.size === 0) return 1;
  let intersection = 0;
  for (const item of a) {
    if (b.has(item)) intersection++;
  }
  const union = a.size + b.size - intersection;
  return union === 0 ? 1 : intersection / union;
}

// ─── Entity Window Computation ────────────────────────────

/**
 * Build a map of entity name → sorted offsets for fast window queries.
 */
function buildEntityOffsets(
  text: string,
  roster: EntityCandidate[],
  minMentions = 2
): Map<string, number[]> {
  const offsets = new Map<string, number[]>();

  for (const entity of roster) {
    if (entity.mentionCount < minMentions) continue;
    const positions = findOccurrences(text, entity.name);
    if (positions.length > 0) {
      offsets.set(entity.name, positions);
    }
  }

  return offsets;
}

/**
 * Get the set of entities present in a text window.
 */
function entitiesInWindow(
  entityOffsets: Map<string, number[]>,
  windowStart: number,
  windowEnd: number
): Set<string> {
  const present = new Set<string>();

  for (const [name, offsets] of entityOffsets) {
    // Binary search for first offset >= windowStart
    let lo = 0, hi = offsets.length;
    while (lo < hi) {
      const mid = (lo + hi) >> 1;
      if (offsets[mid] < windowStart) lo = mid + 1;
      else hi = mid;
    }

    // Check if any offset falls within the window
    if (lo < offsets.length && offsets[lo] < windowEnd) {
      present.add(name);
    }
  }

  return present;
}

// ─── Scene Detection via Entity Shift ─────────────────────

const DEFAULT_WINDOW = 800;    // characters per window
const DEFAULT_STRIDE = 200;    // step size between windows
const DEFAULT_THRESHOLD = 0.25; // Jaccard below this = scene boundary

/**
 * Detect scene boundaries by sliding window entity-set comparison.
 *
 * Algorithm:
 *   1. Slide a window across the text with a given stride
 *   2. For each position, compute the set of entities in the window
 *   3. Compare adjacent windows via Jaccard similarity
 *   4. When similarity drops below threshold → scene boundary
 *   5. Merge boundaries that are too close together
 */
function detectByEntityShift(
  text: string,
  entityOffsets: Map<string, number[]>,
  options: {
    window?: number;
    stride?: number;
    threshold?: number;
    minSceneLength?: number;
  } = {}
): number[] {
  const {
    window: windowSize = DEFAULT_WINDOW,
    stride = DEFAULT_STRIDE,
    threshold = DEFAULT_THRESHOLD,
    minSceneLength = 500,
  } = options;

  const boundaries: number[] = [0]; // always start with offset 0
  let prevEntities = new Set<string>();

  for (let pos = 0; pos < text.length - windowSize; pos += stride) {
    const currentEntities = entitiesInWindow(entityOffsets, pos, pos + windowSize);

    if (prevEntities.size > 0 && currentEntities.size > 0) {
      const sim = jaccard(prevEntities, currentEntities);

      if (sim < threshold) {
        const lastBoundary = boundaries[boundaries.length - 1];
        // Don't add boundaries too close together
        if (pos - lastBoundary >= minSceneLength) {
          boundaries.push(pos);
        }
      }
    }

    prevEntities = currentEntities;
  }

  return boundaries;
}

// ─── Main Scene Detection ─────────────────────────────────

/**
 * Detect scenes in text using best available method:
 *   1. If explicit markers exist (INT./EXT., Chapter) → use markers
 *   2. If no markers → use entity-shift detection
 *   3. Hybrid: use markers as primary, entity-shift to fill gaps
 *
 * @param text - The script text (clean version preferred)
 * @param roster - Entity roster from wash pipeline
 * @param options - Detection parameters
 */
export function detectScenes(
  text: string,
  roster: EntityCandidate[],
  options: {
    window?: number;
    stride?: number;
    threshold?: number;
    minSceneLength?: number;
    minEntityMentions?: number;
  } = {}
): SceneDetectionResult {
  const { minEntityMentions = 2 } = options;

  // Build entity offset index
  const entityOffsets = buildEntityOffsets(text, roster, minEntityMentions);

  // Check for explicit scene markers
  const markers = findSceneMarkers(text);
  const structuralMarkers = markers.filter(m => m.type !== 'break');

  let scenes: DetectedScene[];
  let method: SceneDetectionResult['method'];

  if (structuralMarkers.length >= 3) {
    // ── Marker-based detection (screenplays with INT./EXT., chapters) ──
    method = structuralMarkers.length > 5 ? 'markers' : 'hybrid';

    const markerBoundaries = structuralMarkers.map(m => ({
      offset: m.offset,
      marker: m,
    }));

    scenes = buildScenesFromBoundaries(
      text,
      markerBoundaries.map(mb => mb.offset),
      entityOffsets,
      markerBoundaries.map(mb => mb.marker)
    );
  } else {
    // ── Entity-shift detection (novels, pitches, unmarked text) ──
    method = 'entity-shift';

    const boundaries = detectByEntityShift(text, entityOffsets, options);
    scenes = buildScenesFromBoundaries(text, boundaries, entityOffsets);
  }

  // Compute stats
  const avgEntities = scenes.length > 0
    ? scenes.reduce((sum, s) => sum + s.entities.length, 0) / scenes.length
    : 0;
  const avgLength = scenes.length > 0
    ? scenes.reduce((sum, s) => sum + (s.endOffset - s.startOffset), 0) / scenes.length
    : 0;

  return {
    scenes,
    method,
    stats: {
      totalScenes: scenes.length,
      avgEntitiesPerScene: Math.round(avgEntities * 10) / 10,
      avgSceneLength: Math.round(avgLength),
    },
  };
}

// ─── Scene Building Helper ────────────────────────────────

/**
 * Build DetectedScene objects from boundary offsets.
 * Computes entity presence for each scene segment.
 */
function buildScenesFromBoundaries(
  text: string,
  boundaries: number[],
  entityOffsets: Map<string, number[]>,
  markers?: SceneMarker[]
): DetectedScene[] {
  const scenes: DetectedScene[] = [];

  for (let i = 0; i < boundaries.length; i++) {
    const start = boundaries[i];
    const end = i + 1 < boundaries.length ? boundaries[i + 1] : text.length;
    const marker = markers?.[i];

    // Find entities in this scene
    const present = entitiesInWindow(entityOffsets, start, end);

    // Count mentions per entity in this scene
    const mentionCounts = new Map<string, number>();
    for (const name of present) {
      const offsets = entityOffsets.get(name) ?? [];
      const count = offsets.filter(o => o >= start && o < end).length;
      if (count > 0) mentionCounts.set(name, count);
    }

    // Generate title
    let title: string;
    if (marker) {
      title = marker.normalized;
    } else {
      // Auto-generate title from top entities
      const topEntities = [...mentionCounts.entries()]
        .sort((a, b) => b[1] - a[1])
        .slice(0, 3)
        .map(([name]) => name);
      title = topEntities.length > 0
        ? `Scene ${i + 1}: ${topEntities.join(', ')}`
        : `Scene ${i + 1}`;
    }

    scenes.push({
      index: i,
      startOffset: start,
      endOffset: end,
      title,
      source: marker ? 'marker' : 'entity-shift',
      entities: [...present],
      entityMentions: mentionCounts,
      marker,
    });
  }

  return scenes;
}
