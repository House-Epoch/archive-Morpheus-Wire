import type { FastifyInstance } from 'fastify';
import { eq, and, asc, isNull } from 'drizzle-orm';
import { z } from 'zod';
import { db } from '../db/index.js';
import {
  points,
  pointCharacters,
  pointGlyphs,
  frameComponents,
  sources,
  projects,
} from '../db/schema.js';
import { authenticate } from '../middleware/auth.js';

const createPointSchema = z.object({
  parentId: z.string().uuid().nullable().optional(),
  pointClass: z.enum(['coarse', 'grain']),
  pointType: z.string().optional(),
  coarseLevel: z.number().int().optional(),
  grainLevel: z.number().int().optional(),
  title: z.string().optional(),
  summary: z.string().optional(),
  prose: z.string().optional(),
  ordinal: z.number().int().optional(),
  breadcrumb: z.string().optional(),
});

const updatePointSchema = z.object({
  parentId: z.string().uuid().nullable().optional(),
  pointClass: z.enum(['coarse', 'grain']).optional(),
  pointType: z.string().optional(),
  coarseLevel: z.number().int().optional(),
  grainLevel: z.number().int().optional(),
  title: z.string().optional(),
  summary: z.string().optional(),
  prose: z.string().optional(),
  ordinal: z.number().int().optional(),
  breadcrumb: z.string().optional(),
});

const reorderSchema = z.object({
  orderedIds: z.array(z.string().uuid()),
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

export async function pointRoutes(app: FastifyInstance): Promise<void> {
  app.addHook('preHandler', authenticate);

  // GET /sources/:id/points — flat list, supports ?pointClass=&coarseLevel=&parentId=
  app.get<{
    Params: { id: string }
    Querystring: { pointClass?: string; coarseLevel?: string; grainLevel?: string; parentId?: string }
  }>('/sources/:id/points', async (request, reply) => {
    const sourceId = request.params.id;
    const { pointClass, coarseLevel, grainLevel, parentId } = request.query;

    if (!(await verifySourceAccess(sourceId, request.jwtUser.id))) {
      return reply.status(404).send({ success: false, error: 'Source not found' });
    }

    const conditions = [eq(points.sourceId, sourceId)];
    if (pointClass === 'coarse' || pointClass === 'grain') {
      conditions.push(eq(points.pointClass, pointClass));
    }
    if (coarseLevel !== undefined) {
      const lvl = parseInt(coarseLevel, 10);
      if (!isNaN(lvl)) conditions.push(eq(points.coarseLevel, lvl));
    }
    if (grainLevel !== undefined) {
      const lvl = parseInt(grainLevel, 10);
      if (!isNaN(lvl)) conditions.push(eq(points.grainLevel, lvl));
    }
    if (parentId) {
      conditions.push(eq(points.parentId, parentId));
    }

    const sourcePoints = await db
      .select()
      .from(points)
      .where(and(...conditions))
      .orderBy(asc(points.ordinal));

    return reply.send({ success: true, data: sourcePoints });
  });

  // GET /sources/:id/points/hierarchy — nested tree structure
  app.get<{ Params: { id: string } }>('/sources/:id/points/hierarchy', async (request, reply) => {
    const sourceId = request.params.id;

    if (!(await verifySourceAccess(sourceId, request.jwtUser.id))) {
      return reply.status(404).send({ success: false, error: 'Source not found' });
    }

    const allPoints = await db
      .select()
      .from(points)
      .where(eq(points.sourceId, sourceId))
      .orderBy(asc(points.ordinal));

    // Build tree
    type PointNode = (typeof allPoints)[0] & { children: PointNode[] };
    const nodeMap = new Map<string, PointNode>();
    const roots: PointNode[] = [];

    for (const pt of allPoints) {
      nodeMap.set(pt.id, { ...pt, children: [] });
    }

    for (const pt of allPoints) {
      const node = nodeMap.get(pt.id)!;
      if (pt.parentId && nodeMap.has(pt.parentId)) {
        nodeMap.get(pt.parentId)!.children.push(node);
      } else {
        roots.push(node);
      }
    }

    return reply.send({ success: true, data: roots });
  });

  // GET /points/:id — single point with characters, glyphs, frame components
  app.get<{ Params: { id: string } }>('/points/:id', async (request, reply) => {
    const { id } = request.params;

    const [point] = await db
      .select()
      .from(points)
      .where(eq(points.id, id))
      .limit(1);

    if (!point) {
      return reply.status(404).send({ success: false, error: 'Point not found' });
    }

    if (!(await verifySourceAccess(point.sourceId, request.jwtUser.id))) {
      return reply.status(404).send({ success: false, error: 'Point not found' });
    }

    const [characters, glyphs, components] = await Promise.all([
      db.select().from(pointCharacters).where(eq(pointCharacters.pointId, id)),
      db.select().from(pointGlyphs).where(eq(pointGlyphs.pointId, id)),
      db
        .select()
        .from(frameComponents)
        .where(eq(frameComponents.framePointId, id))
        .orderBy(asc(frameComponents.ordinal)),
    ]);

    return reply.send({
      success: true,
      data: { ...point, characters, glyphs, frameComponents: components },
    });
  });

  // POST /sources/:id/points
  app.post<{ Params: { id: string } }>('/sources/:id/points', async (request, reply) => {
    const sourceId = request.params.id;

    if (!(await verifySourceAccess(sourceId, request.jwtUser.id))) {
      return reply.status(404).send({ success: false, error: 'Source not found' });
    }

    const parsed = createPointSchema.safeParse(request.body);
    if (!parsed.success) {
      return reply.status(400).send({
        success: false,
        error: parsed.error.issues.map((i) => i.message).join(', '),
      });
    }

    const [point] = await db
      .insert(points)
      .values({ ...parsed.data, sourceId })
      .returning();

    return reply.status(201).send({ success: true, data: point });
  });

  // PUT /points/:id
  app.put<{ Params: { id: string } }>('/points/:id', async (request, reply) => {
    const { id } = request.params;

    const [existing] = await db
      .select()
      .from(points)
      .where(eq(points.id, id))
      .limit(1);

    if (!existing) {
      return reply.status(404).send({ success: false, error: 'Point not found' });
    }

    if (!(await verifySourceAccess(existing.sourceId, request.jwtUser.id))) {
      return reply.status(404).send({ success: false, error: 'Point not found' });
    }

    const parsed = updatePointSchema.safeParse(request.body);
    if (!parsed.success) {
      return reply.status(400).send({
        success: false,
        error: parsed.error.issues.map((i) => i.message).join(', '),
      });
    }

    const [updated] = await db
      .update(points)
      .set(parsed.data)
      .where(eq(points.id, id))
      .returning();

    return reply.send({ success: true, data: updated });
  });

  // DELETE /points/:id
  app.delete<{ Params: { id: string } }>('/points/:id', async (request, reply) => {
    const { id } = request.params;

    const [existing] = await db
      .select()
      .from(points)
      .where(eq(points.id, id))
      .limit(1);

    if (!existing) {
      return reply.status(404).send({ success: false, error: 'Point not found' });
    }

    if (!(await verifySourceAccess(existing.sourceId, request.jwtUser.id))) {
      return reply.status(404).send({ success: false, error: 'Point not found' });
    }

    await db.delete(points).where(eq(points.id, id));

    return reply.send({ success: true, data: { deleted: id } });
  });

  // PUT /sources/:id/points/reorder
  app.put<{ Params: { id: string } }>('/sources/:id/points/reorder', async (request, reply) => {
    const sourceId = request.params.id;

    if (!(await verifySourceAccess(sourceId, request.jwtUser.id))) {
      return reply.status(404).send({ success: false, error: 'Source not found' });
    }

    const parsed = reorderSchema.safeParse(request.body);
    if (!parsed.success) {
      return reply.status(400).send({
        success: false,
        error: parsed.error.issues.map((i) => i.message).join(', '),
      });
    }

    const updates = parsed.data.orderedIds.map((id, index) =>
      db
        .update(points)
        .set({ ordinal: index })
        .where(and(eq(points.id, id), eq(points.sourceId, sourceId))),
    );

    await Promise.all(updates);

    return reply.send({ success: true, data: { reordered: parsed.data.orderedIds.length } });
  });
}
