/**
 * Temporal Positioning — When entities matter in the story
 * ==========================================================
 * Uses mention offsets to compute:
 * - firstOffset: where the entity first appears
 * - lastOffset: where the entity last appears
 * - peakOffset: densest mention area (sliding window)
 * - presenceRatio: how much of the script they span
 *
 * Zero API cost — pure offset math on existing data.
 */

import { findOccurrences } from '../extraction/context-grabber.js';
import type { TemporalPosition } from './types.js';

interface SegmentBoundary {
  id: string;
  title: string;
  startOffset: number;
  endOffset: number;
}

/**
 * Find which segment a character offset falls in.
 */
function offsetToSegment(offset: number, segments: SegmentBoundary[]): string {
  for (const seg of segments) {
    if (offset >= seg.startOffset && offset < seg.endOffset) {
      return seg.title || seg.id;
    }
  }
  return segments[segments.length - 1]?.title ?? 'unknown';
}

/**
 * Find the peak density position using a sliding window.
 * Returns the center of the window with the most mentions.
 */
function findPeakOffset(offsets: number[], windowSize = 2000): number {
  if (offsets.length <= 1) return offsets[0] ?? 0;

  let bestStart = offsets[0];
  let bestCount = 0;

  for (let i = 0; i < offsets.length; i++) {
    const windowStart = offsets[i];
    const windowEnd = windowStart + windowSize;
    let count = 0;

    for (let j = i; j < offsets.length && offsets[j] <= windowEnd; j++) {
      count++;
    }

    if (count > bestCount) {
      bestCount = count;
      bestStart = windowStart;
    }
  }

  return bestStart + Math.floor(windowSize / 2);
}

/**
 * Compute temporal positions for all entities.
 * Requires the raw script text to find offsets, and structure segments
 * to map offsets to scene/chapter names.
 */
export function computeTemporalPositions(
  scriptText: string,
  entities: Array<{ id: string; name: string; type: string; aliases?: string[] }>,
  segments: SegmentBoundary[]
): TemporalPosition[] {
  const scriptLength = scriptText.length;
  const results: TemporalPosition[] = [];

  for (const entity of entities) {
    // Find all mention offsets (including aliases)
    const allTerms = [entity.name, ...(entity.aliases ?? [])];
    const allOffsets: number[] = [];

    for (const term of allTerms) {
      allOffsets.push(...findOccurrences(scriptText, term));
    }

    if (allOffsets.length === 0) {
      results.push({
        entityId: entity.id,
        entityName: entity.name,
        entityType: entity.type,
        firstOffset: -1,
        lastOffset: -1,
        peakOffset: -1,
        presenceRatio: 0,
        firstSegment: 'none',
        peakSegment: 'none',
        lastSegment: 'none',
      });
      continue;
    }

    allOffsets.sort((a, b) => a - b);

    const firstOffset = allOffsets[0];
    const lastOffset = allOffsets[allOffsets.length - 1];
    const peakOffset = findPeakOffset(allOffsets);
    const presenceRatio = scriptLength > 0
      ? (lastOffset - firstOffset) / scriptLength
      : 0;

    results.push({
      entityId: entity.id,
      entityName: entity.name,
      entityType: entity.type,
      firstOffset,
      lastOffset,
      peakOffset,
      presenceRatio: Math.round(presenceRatio * 1000) / 1000,
      firstSegment: offsetToSegment(firstOffset, segments),
      peakSegment: offsetToSegment(peakOffset, segments),
      lastSegment: offsetToSegment(lastOffset, segments),
    });
  }

  return results;
}

/**
 * Build segment boundaries from structure data and script text.
 * Finds the character offset where each segment's title appears.
 */
export function buildSegmentBoundaries(
  scriptText: string,
  structures: Array<{ id: string; title: string; idx: number }>
): SegmentBoundary[] {
  const boundaries: SegmentBoundary[] = [];

  for (const struct of structures) {
    const offsets = findOccurrences(scriptText, struct.title);
    const startOffset = offsets.length > 0 ? offsets[0] : 0;
    boundaries.push({
      id: struct.id,
      title: struct.title,
      startOffset,
      endOffset: scriptText.length, // will be overwritten below
    });
  }

  // Sort by start offset and set end offsets
  boundaries.sort((a, b) => a.startOffset - b.startOffset);
  for (let i = 0; i < boundaries.length - 1; i++) {
    boundaries[i].endOffset = boundaries[i + 1].startOffset;
  }

  return boundaries;
}
