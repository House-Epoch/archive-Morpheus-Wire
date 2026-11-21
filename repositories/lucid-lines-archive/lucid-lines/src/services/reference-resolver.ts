/**
 * Reference Resolver — resolves entity tags to reference image URLs.
 *
 * Resolution priority (adapted from Greenlight's _add_reference_urls):
 *   1. referenceImages with context='entity_portrait' for this entity (user-selected key reference)
 *   2. referenceImages whose URL path matches the entity tag pattern ({TAG}.ext)
 *   3. First entityImages record for this entity (generated profile fallback)
 *   4. source='none' — no image available
 */

import { eq, and, inArray, desc } from 'drizzle-orm';
import { db } from '../db/index.js';
import {
  entities,
  entityImages,
  referenceImages,
  pointEntityPresence,
  sources,
} from '../db/schema.js';

export interface ResolvedReference {
  entityId: string;
  tag: string;
  imageUrl: string;
  source: 'key_reference' | 'tag_match' | 'entity_image' | 'none';
}

/**
 * Resolve the best reference image for a single entity.
 *
 * Priority 1: referenceImages with context='entity_portrait' and matching entityId
 * Priority 2: referenceImages whose imageUrl path contains the entity tag (case-insensitive)
 * Priority 3: First entityImages record for this entity
 * Priority 4: Return source='none'
 */
export async function resolveEntityReference(entityId: string): Promise<ResolvedReference> {
  // Load entity to get tag
  const [entity] = await db
    .select({ id: entities.id, tag: entities.tag })
    .from(entities)
    .where(eq(entities.id, entityId))
    .limit(1);

  const tag = entity?.tag ?? '';

  // Priority 1: Key reference — entity_portrait in referenceImages
  const [keyRef] = await db
    .select({ imageUrl: referenceImages.imageUrl })
    .from(referenceImages)
    .where(
      and(
        eq(referenceImages.entityId, entityId),
        eq(referenceImages.context, 'entity_portrait'),
        eq(referenceImages.isReady, true),
      ),
    )
    .orderBy(desc(referenceImages.createdAt))
    .limit(1);

  if (keyRef) {
    return { entityId, tag, imageUrl: keyRef.imageUrl, source: 'key_reference' };
  }

  // Priority 2: Tag match — any referenceImages whose URL contains the tag
  if (tag) {
    const tagLower = tag.toLowerCase();
    const allRefs = await db
      .select({ imageUrl: referenceImages.imageUrl })
      .from(referenceImages)
      .where(
        and(
          eq(referenceImages.entityId, entityId),
          eq(referenceImages.isReady, true),
        ),
      )
      .orderBy(desc(referenceImages.createdAt));

    const tagMatch = allRefs.find((r) => r.imageUrl.toLowerCase().includes(tagLower));
    if (tagMatch) {
      return { entityId, tag, imageUrl: tagMatch.imageUrl, source: 'tag_match' };
    }
  }

  // Priority 3: First entityImages record
  const [entImg] = await db
    .select({ imageUrl: entityImages.imageUrl })
    .from(entityImages)
    .where(eq(entityImages.entityId, entityId))
    .orderBy(desc(entityImages.createdAt))
    .limit(1);

  if (entImg) {
    return { entityId, tag, imageUrl: entImg.imageUrl, source: 'entity_image' };
  }

  // Priority 4: No image
  return { entityId, tag, imageUrl: '', source: 'none' };
}

/**
 * Resolve reference images for all entities present at a given point (scene/beat).
 */
export async function resolveReferencesForPoint(pointId: string): Promise<ResolvedReference[]> {
  const presenceRows = await db
    .select({ entityId: pointEntityPresence.entityId })
    .from(pointEntityPresence)
    .where(eq(pointEntityPresence.pointId, pointId));

  const results = await Promise.all(
    presenceRows.map((row) => resolveEntityReference(row.entityId)),
  );

  return results;
}

/**
 * Build a tag → imageUrl map for all entities in a project.
 * Used by board generation to batch-resolve references without N+1 queries.
 */
export async function buildKeyReferenceMap(projectId: string): Promise<Map<string, string>> {
  const map = new Map<string, string>();

  // Get all source IDs for this project
  const srcRows = await db
    .select({ id: sources.id })
    .from(sources)
    .where(eq(sources.projectId, projectId));

  if (srcRows.length === 0) return map;

  const sourceIds = srcRows.map((r) => r.id);

  // Load all entities with tags for these sources
  const entityRows = await db
    .select({ id: entities.id, tag: entities.tag })
    .from(entities)
    .where(inArray(entities.sourceId, sourceIds));

  const entitiesWithTags = entityRows.filter((e) => e.tag);
  if (entitiesWithTags.length === 0) return map;

  const entityIds = entitiesWithTags.map((e) => e.id);

  // Batch-load referenceImages (entity_portrait, ready) for all entities
  const refRows = await db
    .select({
      entityId: referenceImages.entityId,
      imageUrl: referenceImages.imageUrl,
    })
    .from(referenceImages)
    .where(
      and(
        inArray(referenceImages.entityId, entityIds),
        eq(referenceImages.context, 'entity_portrait'),
        eq(referenceImages.isReady, true),
      ),
    )
    .orderBy(desc(referenceImages.createdAt));

  // First pass: key references (most recent entity_portrait per entity)
  const keyRefMap = new Map<string, string>();
  for (const row of refRows) {
    if (row.entityId && !keyRefMap.has(row.entityId)) {
      keyRefMap.set(row.entityId, row.imageUrl);
    }
  }

  // Batch-load entityImages fallback for entities without a key reference
  const missingIds = entityIds.filter((id) => !keyRefMap.has(id));
  const fallbackMap = new Map<string, string>();

  if (missingIds.length > 0) {
    const fallbackRows = await db
      .select({
        entityId: entityImages.entityId,
        imageUrl: entityImages.imageUrl,
      })
      .from(entityImages)
      .where(inArray(entityImages.entityId, missingIds))
      .orderBy(desc(entityImages.createdAt));

    for (const row of fallbackRows) {
      if (!fallbackMap.has(row.entityId)) {
        fallbackMap.set(row.entityId, row.imageUrl);
      }
    }
  }

  // Build final tag → imageUrl map
  for (const entity of entitiesWithTags) {
    const url = keyRefMap.get(entity.id) ?? fallbackMap.get(entity.id);
    if (url && entity.tag) {
      map.set(entity.tag, url);
    }
  }

  return map;
}
