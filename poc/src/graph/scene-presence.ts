/**
 * Scene Co-presence — Which entities share scenes?
 * ==================================================
 * Cross-references structure nodes (chapters/scenes) with entity mentions.
 * Different from co-occurrence: scene co-presence means entities are
 * in the same dramatic unit, not just near each other in text.
 *
 * Zero API cost — text search within segment boundaries.
 */

import { findOccurrences } from '../extraction/context-grabber.js';
import type { SceneCopresence } from './types.js';

interface SegmentRange {
  id: string;
  title: string;
  startOffset: number;
  endOffset: number;
}

/**
 * Compute scene co-presence for all entities across all structure segments.
 * Returns a flat list of (segment, entity, mentionCount) tuples.
 */
export function computeSceneCopresence(
  scriptText: string,
  entities: Array<{ id: string; name: string; type: string }>,
  segments: SegmentRange[]
): SceneCopresence[] {
  const results: SceneCopresence[] = [];

  for (const segment of segments) {
    const segmentText = scriptText.slice(segment.startOffset, segment.endOffset);

    for (const entity of entities) {
      const offsets = findOccurrences(segmentText, entity.name);
      if (offsets.length === 0) continue;

      results.push({
        structureId: segment.id,
        structureTitle: segment.title,
        entityId: entity.id,
        entityName: entity.name,
        entityType: entity.type,
        mentionCount: offsets.length,
      });
    }
  }

  return results;
}

/**
 * Get scene pairs: which entities share which scenes?
 * Returns a summary of co-present entities per scene.
 */
export function getSceneSummaries(
  copresence: SceneCopresence[]
): Array<{ scene: string; entities: Array<{ name: string; type: string; mentions: number }> }> {
  const byScene = new Map<string, Array<{ name: string; type: string; mentions: number }>>();

  for (const cp of copresence) {
    if (!byScene.has(cp.structureTitle)) byScene.set(cp.structureTitle, []);
    byScene.get(cp.structureTitle)!.push({
      name: cp.entityName,
      type: cp.entityType,
      mentions: cp.mentionCount,
    });
  }

  // Sort entities within each scene by mention count
  for (const entities of byScene.values()) {
    entities.sort((a, b) => b.mentions - a.mentions);
  }

  return Array.from(byScene.entries())
    .map(([scene, entities]) => ({ scene, entities }));
}
