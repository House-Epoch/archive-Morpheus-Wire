/**
 * Coverage statistics — entity/glyph coverage metrics for a source.
 */

import { eq, sql, and } from 'drizzle-orm';
import { db } from '../db/index.js';
import { entities, entityFields, entityGlyphs } from '../db/schema.js';

export interface CoverageStats {
  totalEntities: number;
  totalFields: number;
  totalGlyphs: number;
  byType: Record<string, number>;
  fieldCoverage: number;
  glyphCoverage: number;
}

export async function getCoverageStats(sourceId: string): Promise<CoverageStats> {
  const [entityCount] = await db
    .select({ c: sql<number>`count(*)::int` })
    .from(entities)
    .where(eq(entities.sourceId, sourceId));

  const [fieldCount] = await db
    .select({ c: sql<number>`count(*)::int` })
    .from(entityFields)
    .innerJoin(entities, eq(entityFields.entityId, entities.id))
    .where(eq(entities.sourceId, sourceId));

  const [glyphCount] = await db
    .select({ c: sql<number>`count(*)::int` })
    .from(entityGlyphs)
    .innerJoin(entities, eq(entityGlyphs.entityId, entities.id))
    .where(eq(entities.sourceId, sourceId));

  const byTypeRows = await db
    .select({
      entityType: entities.entityType,
      c: sql<number>`count(*)::int`,
    })
    .from(entities)
    .where(eq(entities.sourceId, sourceId))
    .groupBy(entities.entityType);

  const total = entityCount.c;
  const byType: Record<string, number> = {};
  for (const row of byTypeRows) {
    byType[row.entityType] = row.c;
  }

  return {
    totalEntities: total,
    totalFields: fieldCount.c,
    totalGlyphs: glyphCount.c,
    byType,
    fieldCoverage: total > 0 ? fieldCount.c / total : 0,
    glyphCoverage: total > 0 ? glyphCount.c / total : 0,
  };
}
