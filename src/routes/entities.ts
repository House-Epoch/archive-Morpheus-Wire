import type { FastifyInstance } from 'fastify';
import { eq, and, inArray } from 'drizzle-orm';
import { z } from 'zod';
import { db } from '../db/index.js';
import {
  entities,
  entityFields,
  entityAliases,
  entityEvidence,
  entityGlyphs,
  entityRelationships,
  entityImages,
  pointEntityPresence,
  pointCharacters,
  narrativeThreads,
  threadPoints,
  points,
  sources,
  projects,
} from '../db/schema.js';
import { authenticate } from '../middleware/auth.js';

const createEntitySchema = z.object({
  name: z.string().min(1).max(255),
  entityType: z.enum(['character', 'location', 'faction', 'prop', 'world']),
  mentionCount: z.number().int().optional(),
  confidence: z.number().optional(),
  isNoise: z.boolean().optional(),
});

const updateEntitySchema = z.object({
  name: z.string().min(1).max(255).optional(),
  entityType: z.enum(['character', 'location', 'faction', 'prop', 'world']).optional(),
  mentionCount: z.number().int().optional(),
  confidence: z.number().optional(),
  isNoise: z.boolean().optional(),
});

async function verifySourceAccess(sourceId: string, userId: string): Promise<boolean> {
  const result = await db
    .select({ id: sources.id })
    .from(sources)
    .innerJoin(projects, eq(sources.projectId, projects.id))
    .where(and(eq(sources.id, sourceId), eq(projects.userId, userId)))
    .limit(1);
  return result.length > 0;
}

export async function entityRoutes(app: FastifyInstance): Promise<void> {
  app.addHook('preHandler', authenticate);

  // GET /sources/:id/entities
  app.get<{ Params: { id: string } }>('/sources/:id/entities', async (request, reply) => {
    const sourceId = request.params.id;

    if (!(await verifySourceAccess(sourceId, request.jwtUser.id))) {
      return reply.status(404).send({ success: false, error: 'Source not found' });
    }

    const sourceEntities = await db
      .select()
      .from(entities)
      .where(and(eq(entities.sourceId, sourceId), eq(entities.isNoise, false)))
      .orderBy(entities.name);

    // Attach images to each entity
    const entitiesWithImages = await Promise.all(
      sourceEntities.map(async (entity) => {
        const images = await db
          .select()
          .from(entityImages)
          .where(eq(entityImages.entityId, entity.id));
        return { ...entity, images };
      }),
    );

    return reply.send({ success: true, data: entitiesWithImages });
  });

  // GET /entities/:id — full entity with fields, aliases, evidence, glyphs, relationships
  app.get<{ Params: { id: string } }>('/entities/:id', async (request, reply) => {
    const { id } = request.params;

    const [entity] = await db
      .select()
      .from(entities)
      .where(eq(entities.id, id))
      .limit(1);

    if (!entity) {
      return reply.status(404).send({ success: false, error: 'Entity not found' });
    }

    if (!(await verifySourceAccess(entity.sourceId, request.jwtUser.id))) {
      return reply.status(404).send({ success: false, error: 'Entity not found' });
    }

    const [fields, aliases, evidence, glyphs, relationships, images] = await Promise.all([
      db.select().from(entityFields).where(eq(entityFields.entityId, id)),
      db.select().from(entityAliases).where(eq(entityAliases.entityId, id)),
      db.select().from(entityEvidence).where(eq(entityEvidence.entityId, id)),
      db.select().from(entityGlyphs).where(eq(entityGlyphs.entityId, id)),
      db.select().from(entityRelationships).where(eq(entityRelationships.sourceEntityId, id)),
      db.select().from(entityImages).where(eq(entityImages.entityId, id)),
    ]);

    // Build keyed record from field rows for easy UI consumption
    const fieldsRecord: Record<string, string> = {};
    for (const f of fields) {
      if (f.fieldName && f.fieldValue) {
        fieldsRecord[f.fieldName] = f.fieldValue;
      }
    }

    return reply.send({
      success: true,
      data: { ...entity, fields, fieldsRecord, aliases, evidence, glyphs, relationships, images },
    });
  });

  // POST /sources/:id/entities
  app.post<{ Params: { id: string } }>('/sources/:id/entities', async (request, reply) => {
    const sourceId = request.params.id;

    if (!(await verifySourceAccess(sourceId, request.jwtUser.id))) {
      return reply.status(404).send({ success: false, error: 'Source not found' });
    }

    const parsed = createEntitySchema.safeParse(request.body);
    if (!parsed.success) {
      return reply.status(400).send({
        success: false,
        error: parsed.error.issues.map((i) => i.message).join(', '),
      });
    }

    const [entity] = await db
      .insert(entities)
      .values({ ...parsed.data, sourceId })
      .returning();

    return reply.status(201).send({ success: true, data: entity });
  });

  // PUT /entities/:id
  app.put<{ Params: { id: string } }>('/entities/:id', async (request, reply) => {
    const { id } = request.params;

    const [existing] = await db
      .select()
      .from(entities)
      .where(eq(entities.id, id))
      .limit(1);

    if (!existing) {
      return reply.status(404).send({ success: false, error: 'Entity not found' });
    }

    if (!(await verifySourceAccess(existing.sourceId, request.jwtUser.id))) {
      return reply.status(404).send({ success: false, error: 'Entity not found' });
    }

    const parsed = updateEntitySchema.safeParse(request.body);
    if (!parsed.success) {
      return reply.status(400).send({
        success: false,
        error: parsed.error.issues.map((i) => i.message).join(', '),
      });
    }

    const [updated] = await db
      .update(entities)
      .set(parsed.data)
      .where(eq(entities.id, id))
      .returning();

    return reply.send({ success: true, data: updated });
  });

  // GET /entities/:id/points — all points where this entity has presence tags
  app.get<{ Params: { id: string } }>('/entities/:id/points', async (request, reply) => {
    const { id } = request.params;

    const [entity] = await db.select().from(entities).where(eq(entities.id, id)).limit(1);
    if (!entity) return reply.status(404).send({ success: false, error: 'Entity not found' });
    if (!(await verifySourceAccess(entity.sourceId, request.jwtUser.id))) {
      return reply.status(404).send({ success: false, error: 'Entity not found' });
    }

    const rows = await db
      .select({
        presenceId: pointEntityPresence.id,
        role: pointEntityPresence.role,
        entityType: pointEntityPresence.entityType,
        point: points,
      })
      .from(pointEntityPresence)
      .innerJoin(points, eq(pointEntityPresence.pointId, points.id))
      .where(eq(pointEntityPresence.entityId, id));

    return reply.send({ success: true, data: rows });
  });

  // GET /entities/:id/context — narrative context for a selected entity
  app.get<{ Params: { id: string } }>('/entities/:id/context', async (request, reply) => {
    const { id } = request.params;

    const [entity] = await db.select().from(entities).where(eq(entities.id, id)).limit(1);
    if (!entity) return reply.status(404).send({ success: false, error: 'Entity not found' });
    if (!(await verifySourceAccess(entity.sourceId, request.jwtUser.id))) {
      return reply.status(404).send({ success: false, error: 'Entity not found' });
    }

    // Build fields record
    const fields = await db.select().from(entityFields).where(eq(entityFields.entityId, id));
    const fieldsRecord: Record<string, string> = {};
    for (const f of fields) {
      if (f.fieldName && f.fieldValue) fieldsRecord[f.fieldName] = f.fieldValue;
    }

    // Gather point IDs from both presence systems
    const [presencePoints, charPoints] = await Promise.all([
      db
        .select({ pointId: pointEntityPresence.pointId })
        .from(pointEntityPresence)
        .where(eq(pointEntityPresence.entityId, id)),
      db
        .select({ pointId: pointCharacters.pointId })
        .from(pointCharacters)
        .where(eq(pointCharacters.entityId, id)),
    ]);

    const allPointIds = [
      ...new Set([...presencePoints.map((r) => r.pointId), ...charPoints.map((r) => r.pointId)]),
    ];

    // Distinct narrative threads that include any of those points
    let threadRows: {
      id: string;
      name: string;
      color: string | null;
      narrativeType: string | null;
      isMainPlot: boolean | null;
    }[] = [];
    if (allPointIds.length > 0) {
      threadRows = await db
        .selectDistinct({
          id: narrativeThreads.id,
          name: narrativeThreads.name,
          color: narrativeThreads.color,
          narrativeType: narrativeThreads.narrativeType,
          isMainPlot: narrativeThreads.isMainPlot,
        })
        .from(threadPoints)
        .innerJoin(narrativeThreads, eq(threadPoints.threadId, narrativeThreads.id))
        .where(inArray(threadPoints.pointId, allPointIds));
    }

    return reply.send({
      success: true,
      data: {
        entity: {
          id: entity.id,
          name: entity.name,
          entityType: entity.entityType,
          fields: fieldsRecord,
        },
        threads: threadRows,
      },
    });
  });

  // DELETE /entities/:id
  app.delete<{ Params: { id: string } }>('/entities/:id', async (request, reply) => {
    const { id } = request.params;

    const [existing] = await db
      .select()
      .from(entities)
      .where(eq(entities.id, id))
      .limit(1);

    if (!existing) {
      return reply.status(404).send({ success: false, error: 'Entity not found' });
    }

    if (!(await verifySourceAccess(existing.sourceId, request.jwtUser.id))) {
      return reply.status(404).send({ success: false, error: 'Entity not found' });
    }

    await db.delete(entities).where(eq(entities.id, id));

    return reply.send({ success: true, data: { deleted: id } });
  });
}
