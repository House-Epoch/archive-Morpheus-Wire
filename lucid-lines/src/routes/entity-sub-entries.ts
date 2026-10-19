/**
 * ENTITY SUB-ENTRY ROUTES
 *
 * CRUD for the container model: add/edit/remove individual sub-entries.
 * Entity merge with beat FK re-pointing.
 */

import type { FastifyInstance } from 'fastify';
import { eq, and, inArray, asc } from 'drizzle-orm';
import { db } from '../db/index.js';
import {
  entities,
  entitySubEntries,
  entityAliases,
  entityImages,
  entityRelationships,
  entityEvidence,
  beats,
  sceneEntityPresence,
  characterStates,
  projects,
} from '../db/schema.js';
import { authenticate } from '../middleware/auth.js';
import * as crypto from 'crypto';
import {
  normalizeNarrativeFieldInput,
  type NarrativeFieldScope,
} from '../lib/narrative-model.js';

async function verifyEntityAccess(entityId: string, userId: string): Promise<boolean> {
  const result = await db
    .select({ id: entities.id })
    .from(entities)
    .innerJoin(projects, eq(entities.projectId, projects.id))
    .where(and(eq(entities.id, entityId), eq(projects.userId, userId)))
    .limit(1);
  return result.length > 0;
}

async function getEntityAccessRecord(entityId: string, userId: string): Promise<{
  id: string;
  entityType: string;
} | null> {
  const [entity] = await db
    .select({
      id: entities.id,
      entityType: entities.entityType,
    })
    .from(entities)
    .innerJoin(projects, eq(entities.projectId, projects.id))
    .where(and(eq(entities.id, entityId), eq(projects.userId, userId)))
    .limit(1);

  return entity ?? null;
}

async function getSubEntryAccessRecord(subId: string, userId: string): Promise<{
  subId: string;
  entityId: string;
  entityType: string;
  fieldName: string;
  fieldCategory: string;
  value: string | null;
  ordinal: number | null;
} | null> {
  const [row] = await db
    .select({
      subId: entitySubEntries.id,
      entityId: entitySubEntries.entityId,
      entityType: entities.entityType,
      fieldName: entitySubEntries.fieldName,
      fieldCategory: entitySubEntries.fieldCategory,
      value: entitySubEntries.value,
      ordinal: entitySubEntries.ordinal,
    })
    .from(entitySubEntries)
    .innerJoin(entities, eq(entitySubEntries.entityId, entities.id))
    .innerJoin(projects, eq(entities.projectId, projects.id))
    .where(and(eq(entitySubEntries.id, subId), eq(projects.userId, userId)))
    .limit(1);

  return row ?? null;
}

function getSubEntryScope(entityType: string): NarrativeFieldScope {
  return entityType === 'world' ? 'world' : 'entity';
}

export async function entitySubEntryRoutes(app: FastifyInstance): Promise<void> {
  app.addHook('preHandler', authenticate);

  /**
   * GET /api/entities/:id/full
   * Returns entity with sub-entries grouped by category + aliases + images + states
   */
  app.get<{ Params: { id: string } }>('/api/entities/:id/full', async (request, reply) => {
    const { id } = request.params;
    if (!(await verifyEntityAccess(id, request.jwtUser.id))) {
      return reply.status(404).send({ success: false, error: 'Entity not found' });
    }

    try {
      const [entity] = await db.select().from(entities).where(eq(entities.id, id)).limit(1);
      if (!entity) return reply.status(404).send({ success: false, error: 'Not found' });

      const [subEntries, aliases, images, evidence, relationships, states] = await Promise.all([
        db.select().from(entitySubEntries).where(eq(entitySubEntries.entityId, id)).orderBy(asc(entitySubEntries.fieldCategory), asc(entitySubEntries.ordinal)),
        db.select().from(entityAliases).where(eq(entityAliases.entityId, id)),
        db.select().from(entityImages).where(eq(entityImages.entityId, id)),
        db.select().from(entityEvidence).where(eq(entityEvidence.entityId, id)),
        db.select().from(entityRelationships).where(eq(entityRelationships.sourceEntityId, id)),
        entity.entityType === 'character'
          ? db.select().from(characterStates).where(eq(characterStates.entityId, id)).orderBy(asc(characterStates.createdAt))
          : Promise.resolve([]),
      ]);

      // Group sub-entries by category
      const grouped: Record<string, typeof subEntries> = {};
      for (const entry of subEntries) {
        if (!grouped[entry.fieldCategory]) grouped[entry.fieldCategory] = [];
        grouped[entry.fieldCategory].push(entry);
      }

      return reply.send({
        success: true,
        data: {
          ...entity,
          subEntries: grouped,
          aliases,
          images,
          evidence,
          relationships,
          states,
        },
      });
    } catch (err) {
      return reply.status(500).send({ success: false, error: err instanceof Error ? err.message : 'Failed' });
    }
  });

  /**
   * POST /api/entities/:id/sub-entries
   * Add a sub-entry to an entity
   */
  app.post<{
    Params: { id: string };
    Body: { category: string; fieldName: string; fieldValue: string; origin?: string; confidence?: number };
  }>('/api/entities/:id/sub-entries', async (request, reply) => {
    const { id } = request.params;
    const { category, fieldName, fieldValue, origin = 'user', confidence } = request.body;

    if (!category || !fieldName) {
      return reply.status(400).send({ success: false, error: 'Missing category or fieldName' });
    }

    try {
      const entity = await getEntityAccessRecord(id, request.jwtUser.id);
      if (!entity) {
        return reply.status(404).send({ success: false, error: 'Entity not found' });
      }

      const normalized = normalizeNarrativeFieldInput(fieldName, fieldValue, {
        scopeHint: getSubEntryScope(entity.entityType),
        categoryHint: category,
      });

      if (!normalized) {
        return reply.status(400).send({ success: false, error: 'Missing field value' });
      }
      if (normalized.temporal) {
        return reply.status(400).send({
          success: false,
          error: `Field "${normalized.fieldName}" is temporal and must be tracked through character states or beats, not entity sub-entries.`,
        });
      }

      // Get max ordinal for this category
      const existing = await db.select({ ordinal: entitySubEntries.ordinal })
        .from(entitySubEntries)
        .where(and(eq(entitySubEntries.entityId, id), eq(entitySubEntries.fieldCategory, normalized.category)))
        .orderBy(asc(entitySubEntries.ordinal));
      const nextOrdinal = existing.length > 0 ? Math.max(...existing.map(e => e.ordinal ?? 0)) + 1 : 0;

      const [entry] = await db.insert(entitySubEntries).values({
        entityId: id,
        fieldCategory: normalized.category,
        fieldName: normalized.fieldName,
        value: normalized.value,
        origin,
        confidence: confidence ?? null,
        ordinal: nextOrdinal,
      }).returning();

      // Update entity version hash
      await updateVersionHash(id);

      return reply.status(201).send({ success: true, data: entry });
    } catch (err) {
      return reply.status(500).send({ success: false, error: err instanceof Error ? err.message : 'Failed' });
    }
  });

  /**
   * PUT /api/entities/sub-entries/:subId
   * Edit a sub-entry
   */
  app.put<{
    Params: { subId: string };
    Body: Partial<{ fieldName: string; fieldValue: string; category: string; ordinal: number }>;
  }>('/api/entities/sub-entries/:subId', async (request, reply) => {
    const { subId } = request.params;

    try {
      const existing = await getSubEntryAccessRecord(subId, request.jwtUser.id);
      if (!existing) return reply.status(404).send({ success: false, error: 'Not found' });

      const nextFieldName = request.body.fieldName ?? existing.fieldName;
      const nextFieldValue = request.body.fieldValue ?? existing.value;
      const nextCategory = request.body.category ?? existing.fieldCategory;
      const normalized = normalizeNarrativeFieldInput(nextFieldName, nextFieldValue, {
        scopeHint: getSubEntryScope(existing.entityType),
        categoryHint: nextCategory,
      });

      if (!normalized) {
        return reply.status(400).send({ success: false, error: 'Missing field value' });
      }
      if (normalized.temporal) {
        return reply.status(400).send({
          success: false,
          error: `Field "${normalized.fieldName}" is temporal and must be tracked through character states or beats, not entity sub-entries.`,
        });
      }

      const updatePayload: Partial<typeof entitySubEntries.$inferInsert> = {
        updatedAt: new Date(),
        fieldName: normalized.fieldName,
        value: normalized.value,
        fieldCategory: normalized.category,
      };
      if (request.body.ordinal !== undefined) updatePayload.ordinal = request.body.ordinal;

      const [updated] = await db.update(entitySubEntries)
        .set(updatePayload)
        .where(eq(entitySubEntries.id, subId))
        .returning();

      if (!updated) return reply.status(404).send({ success: false, error: 'Not found' });

      await updateVersionHash(updated.entityId);
      return reply.send({ success: true, data: updated });
    } catch (err) {
      return reply.status(500).send({ success: false, error: err instanceof Error ? err.message : 'Failed' });
    }
  });

  /**
   * DELETE /api/entities/sub-entries/:subId
   * Remove a sub-entry
   */
  app.delete<{ Params: { subId: string } }>('/api/entities/sub-entries/:subId', async (request, reply) => {
    const { subId } = request.params;

    try {
      const existing = await getSubEntryAccessRecord(subId, request.jwtUser.id);
      if (!existing) return reply.status(404).send({ success: false, error: 'Not found' });

      const [deleted] = await db.delete(entitySubEntries).where(eq(entitySubEntries.id, subId)).returning();
      if (!deleted) return reply.status(404).send({ success: false, error: 'Not found' });

      await updateVersionHash(deleted.entityId);
      return reply.send({ success: true });
    } catch (err) {
      return reply.status(500).send({ success: false, error: err instanceof Error ? err.message : 'Failed' });
    }
  });

  /**
   * POST /api/entities/:id/aliases
   * Add an alias
   */
  app.post<{
    Params: { id: string };
    Body: { aliasName: string; aliasType?: string; isPrimary?: boolean };
  }>('/api/entities/:id/aliases', async (request, reply) => {
    const { id } = request.params;
    const { aliasName, aliasType = 'nickname', isPrimary = false } = request.body;

    try {
      // If setting as primary, unset others
      if (isPrimary) {
        await db.update(entityAliases).set({ isPrimary: false }).where(eq(entityAliases.entityId, id));
      }

      const [alias] = await db.insert(entityAliases).values({
        entityId: id,
        aliasName,
        aliasType,
        isPrimary,
        origin: 'user',
      }).returning();

      return reply.status(201).send({ success: true, data: alias });
    } catch (err) {
      return reply.status(500).send({ success: false, error: err instanceof Error ? err.message : 'Failed' });
    }
  });

  /**
   * DELETE /api/entities/aliases/:aliasId
   */
  app.delete<{ Params: { aliasId: string } }>('/api/entities/aliases/:aliasId', async (request, reply) => {
    try {
      await db.delete(entityAliases).where(eq(entityAliases.id, request.params.aliasId));
      return reply.send({ success: true });
    } catch (err) {
      return reply.status(500).send({ success: false, error: err instanceof Error ? err.message : 'Failed' });
    }
  });

  /**
   * POST /api/entities/merge
   * Merge two entities: secondary → primary
   * Step 1: Pick primary (keeps ID)
   * Step 2: Merge sub-entries
   * Step 3: Re-point graph edges
   * Step 4: Update beat FKs
   * Step 5: Delete secondary
   */
  app.post<{
    Body: { primaryId: string; secondaryId: string };
  }>('/api/entities/merge', async (request, reply) => {
    const { primaryId, secondaryId } = request.body;

    if (!primaryId || !secondaryId || primaryId === secondaryId) {
      return reply.status(400).send({ success: false, error: 'Invalid merge IDs' });
    }

    try {
      // Step 2: Move sub-entries from secondary to primary
      await db.update(entitySubEntries)
        .set({ entityId: primaryId })
        .where(eq(entitySubEntries.entityId, secondaryId));

      // Move aliases (skip duplicates via ON CONFLICT)
      const secondaryAliases = await db.select().from(entityAliases).where(eq(entityAliases.entityId, secondaryId));
      for (const alias of secondaryAliases) {
        try {
          await db.insert(entityAliases).values({ ...alias, id: undefined, entityId: primaryId, isPrimary: false } as any);
        } catch { /* duplicate — skip */ }
      }

      // Step 3: Re-point relationship edges
      await db.update(entityRelationships)
        .set({ sourceEntityId: primaryId })
        .where(eq(entityRelationships.sourceEntityId, secondaryId));
      await db.update(entityRelationships)
        .set({ targetEntityId: primaryId })
        .where(eq(entityRelationships.targetEntityId, secondaryId));

      // Step 4: Update beat FK refs
      await db.update(beats)
        .set({ itemEntityId: primaryId })
        .where(eq(beats.itemEntityId, secondaryId));
      await db.update(beats)
        .set({ objectEntityId: primaryId })
        .where(eq(beats.objectEntityId, secondaryId));

      // Re-point scene presence
      await db.update(sceneEntityPresence)
        .set({ entityId: primaryId })
        .where(eq(sceneEntityPresence.entityId, secondaryId));

      // Move evidence
      await db.update(entityEvidence)
        .set({ entityId: primaryId })
        .where(eq(entityEvidence.entityId, secondaryId));

      // Move images
      await db.update(entityImages)
        .set({ entityId: primaryId })
        .where(eq(entityImages.entityId, secondaryId));

      // Step 5: Delete secondary
      await db.delete(entities).where(eq(entities.id, secondaryId));

      await updateVersionHash(primaryId);

      return reply.send({
        success: true,
        data: { merged: true, primaryId, secondaryId },
      });
    } catch (err) {
      return reply.status(500).send({ success: false, error: err instanceof Error ? err.message : 'Merge failed' });
    }
  });

  /**
   * POST /api/entities/:id/states
   * Create a character state (beat-anchored modifier)
   */
  app.post<{
    Params: { id: string };
    Body: { stateType: string; stateValue: string; triggerBeatId: string; resolutionBeatId?: string };
  }>('/api/entities/:id/states', async (request, reply) => {
    const { id } = request.params;
    const { stateType, stateValue, triggerBeatId, resolutionBeatId } = request.body;

    try {
      const [state] = await db.insert(characterStates).values({
        entityId: id,
        stateType,
        stateValue,
        triggerBeatId,
        resolutionBeatId: resolutionBeatId || null,
      }).returning();

      return reply.status(201).send({ success: true, data: state });
    } catch (err) {
      return reply.status(500).send({ success: false, error: err instanceof Error ? err.message : 'Failed' });
    }
  });

  /**
   * PUT /api/entities/states/:stateId
   */
  app.put<{
    Params: { stateId: string };
    Body: Partial<{ stateType: string; stateValue: string; resolutionBeatId: string | null }>;
  }>('/api/entities/states/:stateId', async (request, reply) => {
    try {
      const [updated] = await db.update(characterStates)
        .set({ ...request.body, updatedAt: new Date() })
        .where(eq(characterStates.id, request.params.stateId))
        .returning();

      if (!updated) return reply.status(404).send({ success: false, error: 'Not found' });
      return reply.send({ success: true, data: updated });
    } catch (err) {
      return reply.status(500).send({ success: false, error: err instanceof Error ? err.message : 'Failed' });
    }
  });

  /**
   * DELETE /api/entities/states/:stateId
   */
  app.delete<{ Params: { stateId: string } }>('/api/entities/states/:stateId', async (request, reply) => {
    try {
      await db.delete(characterStates).where(eq(characterStates.id, request.params.stateId));
      return reply.send({ success: true });
    } catch (err) {
      return reply.status(500).send({ success: false, error: err instanceof Error ? err.message : 'Failed' });
    }
  });
}

async function updateVersionHash(entityId: string): Promise<void> {
  const hash = crypto.createHash('sha256').update(`${entityId}-${Date.now()}`).digest('hex').slice(0, 16);
  await db.update(entities).set({ versionHash: hash, updatedAt: new Date() }).where(eq(entities.id, entityId));
}
