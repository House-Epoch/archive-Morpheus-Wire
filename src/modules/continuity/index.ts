/**
 * CONTINUITY SYSTEM
 *
 * Grok-powered visual consistency across frames.
 * Entity appearance conflict detection.
 * Surfaces location conflicts as blocking warnings before media gen.
 */

import { eq, inArray } from 'drizzle-orm';
import { db } from '../../db/index.js';
import { entities, entitySubEntries, beatShots, points } from '../../db/schema.js';
import { detectLocationConflicts } from '../graph/index.js';

// ============================================================
// TYPES
// ============================================================

export interface ContinuityReport {
  sceneId: string;
  locationConflicts: Array<{ entityName: string; message: string }>;
  appearanceConflicts: Array<{ entityName: string; field: string; expected: string; found: string }>;
  isBlocking: boolean; // true if unresolved conflicts exist
  generatedAt: Date;
}

// ============================================================
// CONTINUITY CHECK
// ============================================================

/**
 * Run a continuity check for a scene before media generation.
 * Surfaces location conflicts and appearance inconsistencies.
 */
export async function runContinuityCheck(sceneId: string): Promise<ContinuityReport> {
  // Check location conflicts via graph layer
  const locationConflicts = await detectLocationConflicts(sceneId);

  const locationMessages = locationConflicts.map(c => ({
    entityName: c.entity_name,
    message: `${c.entity_name} is here, but was last seen at ${c.previous_location_name}. No time jump detected.`,
  }));

  // Check appearance consistency (compare entity sub-entries against generated frames)
  const appearanceConflicts = await checkAppearanceConsistency(sceneId);

  return {
    sceneId,
    locationConflicts: locationMessages,
    appearanceConflicts,
    isBlocking: locationConflicts.length > 0,
    generatedAt: new Date(),
  };
}

/**
 * Check if entity appearances in generated frames match their profile data.
 */
async function checkAppearanceConsistency(sceneId: string): Promise<Array<{
  entityName: string;
  field: string;
  expected: string;
  found: string;
}>> {
  // This would use Grok to analyze generated images against entity profiles
  // For now, return empty — implementation requires visual analysis API
  return [];
}

/**
 * Get entity appearance data for image generation consistency.
 * Used by the Entity Manager step of the 4-step image pipeline.
 */
export async function getEntityAppearanceForGeneration(
  entityIds: string[],
): Promise<Record<string, Record<string, string>>> {
  if (entityIds.length === 0) return {};

  const allSubEntries = await db.select()
    .from(entitySubEntries)
    .where(inArray(entitySubEntries.entityId, entityIds));

  const entitiesData = await db.select()
    .from(entities)
    .where(inArray(entities.id, entityIds));

  const result: Record<string, Record<string, string>> = {};

  for (const entity of entitiesData) {
    const appearance: Record<string, string> = {};
    const entries = allSubEntries.filter(
      (s) => s.entityId === entity.id && s.fieldCategory === 'appearance',
    );

    for (const entry of entries) {
      if (entry.value) {
        appearance[entry.fieldName] = entry.value;
      }
    }

    result[entity.name] = appearance;
  }

  return result;
}
