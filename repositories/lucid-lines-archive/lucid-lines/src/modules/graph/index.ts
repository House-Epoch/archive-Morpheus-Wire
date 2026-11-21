/**
 * NARRATIVE GRAPH LAYER
 *
 * Computed view over PostgreSQL (adjacency lists + recursive CTEs).
 * Handles entity relationships, tension scoring, location conflict detection,
 * and thread progression queries.
 *
 * Starts as PG views — only migrate to Neo4j when query complexity demands it.
 */

import { eq, and, inArray, sql, asc, desc } from 'drizzle-orm';
import { db } from '../../db/index.js';
import {
  entities, entityRelationships, sceneEntityPresence,
  beats, points, sceneTags, entityPossessions,
} from '../../db/schema.js';
import {
  computeTensionScore,
  type TensionSignals,
  type TensionScore,
  type LocationConflict,
} from '../../types/v2/graph.js';

// ============================================================
// GRAPH OPERATIONS
// ============================================================

/**
 * Add an APPEARS_IN edge (entity → scene).
 * Co-occurrence is derived via traversal, not stored.
 */
export async function addAppearsIn(
  entityId: string,
  pointId: string,
  entityType: string,
  role: string = 'supporting',
  origin: string = 'pipeline',
): Promise<void> {
  await db.insert(sceneEntityPresence).values({
    pointId,
    entityId,
    entityType: entityType as any,
    role,
    origin,
  }).onConflictDoNothing();
}

/**
 * Add/update a RELATION edge between entities.
 */
export async function addRelationEdge(
  sourceEntityId: string,
  targetEntityId: string,
  relationshipType: string,
  edgeType: string = 'RELATION',
  weight: number = 1.0,
): Promise<void> {
  await db.insert(entityRelationships).values({
    sourceEntityId,
    targetEntityId,
    relationshipType,
    edgeType,
    weight,
  });
}

/**
 * Query co-occurrence: find all entities that appear in the same scenes as a given entity.
 * Derived via traversal: (Entity)-[:APPEARS_IN]->(Scene)<-[:APPEARS_IN]-(OtherEntity)
 */
export async function queryCoOccurrence(entityId: string): Promise<Array<{
  entity_id: string;
  name: string;
  shared_scenes: number;
}>> {
  const result = await db.execute(sql`
    SELECT
      e.id as entity_id,
      e.name,
      COUNT(DISTINCT sep1.point_id) as shared_scenes
    FROM scene_entity_presence sep1
    JOIN scene_entity_presence sep2 ON sep1.point_id = sep2.point_id
    JOIN entities e ON sep2.entity_id = e.id
    WHERE sep1.entity_id = ${entityId}
      AND sep2.entity_id != ${entityId}
    GROUP BY e.id, e.name
    ORDER BY shared_scenes DESC
  `);

  return (result as any[]) || [];
}

/**
 * Compute tension score for a scene (GP1 point).
 * Uses 5 weighted signals normalized against total beat count.
 */
export async function computeSceneTension(sceneId: string): Promise<TensionScore> {
  // Get all beats in this scene
  const sceneBeats = await db.select().from(beats).where(eq(beats.pointId, sceneId));
  const totalBeats = sceneBeats.length;

  if (totalBeats === 0) {
    return { score: 0, signals: { explicit_conflict: 0, dialogue_density: 0, co_occurrence_density: 0, state_accumulation: 0, contrast: 0 }, total_beats: 0, point_id: sceneId };
  }

  // Get entities in this scene
  const presence = await db.select().from(sceneEntityPresence).where(eq(sceneEntityPresence.pointId, sceneId));
  const entityIds = presence.map(p => p.entityId);

  // Signal 1: Explicit conflict (negative sentiment relationships)
  let explicitConflict = 0;
  if (entityIds.length >= 2) {
    const negativeEdges = await db.select().from(entityRelationships).where(
      and(
        inArray(entityRelationships.sourceEntityId, entityIds),
        inArray(entityRelationships.targetEntityId, entityIds),
        inArray(entityRelationships.edgeType, ['CONFLICT'] as any),
      )
    );
    explicitConflict = negativeEdges.length;
  }

  // Signal 2: Dialogue density
  const dialogueBeats = sceneBeats.filter(b => b.beatType === 'dialogue');
  const dialogueDensity = dialogueBeats.length;

  // Signal 3: Co-occurrence density
  const coOccurrence = entityIds.length;

  // Signal 4: State accumulation (STATE beats)
  const stateBeats = sceneBeats.filter(b => b.beatType === 'state');
  const stateAccumulation = stateBeats.length;

  // Signal 5: Contrast (both positive and negative edges)
  let contrast = 0;
  if (entityIds.length >= 2) {
    const allEdges = await db.select().from(entityRelationships).where(
      and(inArray(entityRelationships.sourceEntityId, entityIds), inArray(entityRelationships.targetEntityId, entityIds))
    );
    const hasPositive = allEdges.some(e => ['KINSHIP', 'ALLY'].includes(e.edgeType || ''));
    const hasNegative = allEdges.some(e => ['CONFLICT'].includes(e.edgeType || ''));
    if (hasPositive && hasNegative) contrast = 1;
  }

  const signals: TensionSignals = {
    explicit_conflict: explicitConflict,
    dialogue_density: dialogueDensity,
    co_occurrence_density: coOccurrence,
    state_accumulation: stateAccumulation,
    contrast,
  };

  return {
    score: computeTensionScore(signals, totalBeats),
    signals,
    total_beats: totalBeats,
    point_id: sceneId,
  };
}

/**
 * Detect location conflicts for a scene.
 * Checks character presence against previous scene.
 */
export async function detectLocationConflicts(sceneId: string): Promise<LocationConflict[]> {
  const [scene] = await db.select().from(points).where(eq(points.id, sceneId)).limit(1);
  if (!scene || !scene.parentId || !scene.locationId) return [];

  // Find previous scene
  const siblings = await db.select().from(points)
    .where(and(eq(points.parentId, scene.parentId), eq(points.pointClass, 'grain')))
    .orderBy(asc(points.ordinal));

  const idx = siblings.findIndex(s => s.id === sceneId);
  if (idx <= 0) return [];

  const prevScene = siblings[idx - 1];
  if (!prevScene.locationId || prevScene.locationId === scene.locationId) return [];

  // Check character presence
  const [currPresence, prevPresence] = await Promise.all([
    db.select().from(sceneEntityPresence).where(and(eq(sceneEntityPresence.pointId, sceneId), eq(sceneEntityPresence.entityType, 'character'))),
    db.select().from(sceneEntityPresence).where(and(eq(sceneEntityPresence.pointId, prevScene.id), eq(sceneEntityPresence.entityType, 'character'))),
  ]);

  const conflicts: LocationConflict[] = [];
  const prevEntityIds = new Set(prevPresence.map(p => p.entityId));

  for (const curr of currPresence) {
    if (!prevEntityIds.has(curr.entityId)) continue;

    // Check time jump
    const timeJump = hasTimeJump(prevScene.timeOfDay, scene.timeOfDay);

    if (!timeJump) {
      const [entity] = await db.select({ name: entities.name }).from(entities).where(eq(entities.id, curr.entityId)).limit(1);
      conflicts.push({
        entity_id: curr.entityId,
        entity_name: entity?.name || 'Unknown',
        scene_id: sceneId,
        current_location_id: scene.locationId!,
        current_location_name: scene.locationText || '',
        previous_location_id: prevScene.locationId!,
        previous_location_name: prevScene.locationText || '',
        previous_scene_id: prevScene.id,
        time_jump_detected: false,
        severity: 'soft',
      });
    }
  }

  return conflicts;
}

/**
 * Incremental re-index on scene move.
 * Only updates affected edges — NOT full recalc.
 */
export async function incrementalReindex(
  sceneId: string,
  oldParentId: string,
  newParentId: string,
): Promise<void> {
  // Scene ordinals are already updated by the move route.
  // Here we just need to recompute tension for affected episodes.
  // This is a lightweight operation — no full graph recalc.

  // Get all scenes in source and destination episodes
  const [srcScenes, dstScenes] = await Promise.all([
    db.select({ id: points.id }).from(points).where(and(eq(points.parentId, oldParentId), eq(points.pointClass, 'grain'))),
    db.select({ id: points.id }).from(points).where(and(eq(points.parentId, newParentId), eq(points.pointClass, 'grain'))),
  ]);

  // Recompute tension for all affected scenes (async, non-blocking)
  const allSceneIds = [...srcScenes, ...dstScenes].map(s => s.id);
  // In production, this would be queued as a background job
  // For now, fire-and-forget
  Promise.all(allSceneIds.map(id => computeSceneTension(id))).catch(console.error);
}

function hasTimeJump(prev: string | null, curr: string | null): boolean {
  if (!prev || !curr) return false;
  const ORDER = ['dawn', 'morning', 'midday', 'afternoon', 'dusk', 'night'];
  const pi = ORDER.indexOf(prev);
  const ci = ORDER.indexOf(curr);
  return pi >= 0 && ci >= 0 && Math.abs(ci - pi) >= 2;
}
