import type { FastifyInstance } from 'fastify';
import { eq, and, asc, isNull, inArray } from 'drizzle-orm';
import { z } from 'zod';
import { db } from '../db/index.js';
import {
  points,
  pointCharacters,
  pointGlyphs,
  frameComponents,
  pointEntityPresence,
  entities,
  narrativeThreads,
  threadPoints,
  sources,
  projects,
} from '../db/schema.js';
import { authenticate } from '../middleware/auth.js';
import { SCOPE_LABELS, type ProjectType } from '../types/scope-labels.js';

type PointEntityPresence = {
  id: string;
  pointId: string;
  entityId: string;
  entityType: string;
  role: string | null;
  name: string;
  createdAt: Date;
};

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

  // GET /sources/:id/points/scene-beats — GP1 scenes with nested GP2 beats in a single query (fixes N+1)
  app.get<{ Params: { id: string } }>('/sources/:id/points/scene-beats', async (request, reply) => {
    const sourceId = request.params.id;

    if (!(await verifySourceAccess(sourceId, request.jwtUser.id))) {
      return reply.status(404).send({ success: false, error: 'Source not found' });
    }

    // Fetch GP1 scenes and GP2 beats in two queries instead of N+1
    const [scenes, beats] = await Promise.all([
      db.select().from(points).where(and(
        eq(points.sourceId, sourceId),
        eq(points.pointClass, 'grain'),
        eq(points.grainLevel, 1),
      )).orderBy(asc(points.ordinal)),
      db.select().from(points).where(and(
        eq(points.sourceId, sourceId),
        eq(points.pointClass, 'grain'),
        eq(points.grainLevel, 2),
      )).orderBy(asc(points.ordinal)),
    ]);

    // Group beats by parentId (GP1 scene id)
    const beatsByScene = new Map<string, typeof beats>();
    for (const beat of beats) {
      if (!beat.parentId) continue;
      const arr = beatsByScene.get(beat.parentId) ?? [];
      arr.push(beat);
      beatsByScene.set(beat.parentId, arr);
    }

    const result = scenes.map((scene) => ({
      scene,
      beats: beatsByScene.get(scene.id) ?? [],
    }));

    return reply.send({ success: true, data: result });
  });

  // GET /sources/:id/points/hierarchy — nested tree structure with displayLabel, breadcrumb, GP3 derived flag
  app.get<{ Params: { id: string } }>('/sources/:id/points/hierarchy', async (request, reply) => {
    const sourceId = request.params.id;

    if (!(await verifySourceAccess(sourceId, request.jwtUser.id))) {
      return reply.status(404).send({ success: false, error: 'Source not found' });
    }

    // Fetch projectType for medium-polymorphic label resolution
    const [sourceRow] = await db
      .select({ projectType: projects.projectType })
      .from(sources)
      .innerJoin(projects, eq(sources.projectId, projects.id))
      .where(eq(sources.id, sourceId))
      .limit(1);

    const projectType = (sourceRow?.projectType ?? 'series') as ProjectType;
    const labels = SCOPE_LABELS[projectType] ?? SCOPE_LABELS['series'];

    const allPoints = await db
      .select()
      .from(points)
      .where(eq(points.sourceId, sourceId))
      .orderBy(asc(points.ordinal));

    function getLevelKey(pt: (typeof allPoints)[0]): keyof typeof labels | null {
      if (pt.pointClass === 'coarse') {
        if (pt.coarseLevel === 3) return 'cp3';
        if (pt.coarseLevel === 2) return 'cp2';
        if (pt.coarseLevel === 1) return 'cp1';
      } else if (pt.pointClass === 'grain') {
        if (pt.grainLevel === 1) return 'gp1';
        if (pt.grainLevel === 2) return 'gp2';
        if (pt.grainLevel === 3) return 'gp3';
      }
      return null;
    }

    type PointNode = (typeof allPoints)[0] & {
      children: PointNode[];
      displayLabel: string | null;
      derived?: true;
      breadcrumb: string;
      frameComponents?: unknown[];
    };

    const nodeMap = new Map<string, PointNode>();
    const roots: PointNode[] = [];
    const gp3Ids: string[] = [];

    for (const pt of allPoints) {
      const levelKey = getLevelKey(pt);
      const displayLabel = levelKey ? labels[levelKey] : null;
      const isGP3 = pt.pointClass === 'grain' && pt.grainLevel === 3;
      if (isGP3) gp3Ids.push(pt.id);
      nodeMap.set(pt.id, {
        ...pt,
        children: [],
        displayLabel,
        ...(isGP3 ? { derived: true as const } : {}),
        breadcrumb: '',
      });
    }

    for (const pt of allPoints) {
      const node = nodeMap.get(pt.id)!;
      if (pt.parentId && nodeMap.has(pt.parentId)) {
        nodeMap.get(pt.parentId)!.children.push(node);
      } else {
        roots.push(node);
      }
    }

    // Walk top-down to assign breadcrumbs (CP3 → current node)
    function assignBreadcrumbs(node: PointNode, ancestorCrumb: string): void {
      node.breadcrumb = ancestorCrumb
        ? `${ancestorCrumb} > ${node.displayLabel ?? ''}`
        : (node.displayLabel ?? '');
      for (const child of node.children) {
        assignBreadcrumbs(child, node.breadcrumb);
      }
    }
    for (const root of roots) {
      assignBreadcrumbs(root, '');
    }

    // Fetch and attach frameComponents for GP3 (derived event-point) nodes
    if (gp3Ids.length > 0) {
      const allComponents = await db
        .select()
        .from(frameComponents)
        .where(inArray(frameComponents.framePointId, gp3Ids))
        .orderBy(asc(frameComponents.ordinal));

      const compsByPoint = new Map<string, typeof allComponents>();
      for (const comp of allComponents) {
        if (!compsByPoint.has(comp.framePointId)) compsByPoint.set(comp.framePointId, []);
        compsByPoint.get(comp.framePointId)!.push(comp);
      }
      for (const id of gp3Ids) {
        nodeMap.get(id)!.frameComponents = compsByPoint.get(id) ?? [];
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

    const [characters, glyphs, components, presenceRows] = await Promise.all([
      db.select().from(pointCharacters).where(eq(pointCharacters.pointId, id)),
      db.select().from(pointGlyphs).where(eq(pointGlyphs.pointId, id)),
      db
        .select()
        .from(frameComponents)
        .where(eq(frameComponents.framePointId, id))
        .orderBy(asc(frameComponents.ordinal)),
      db
        .select({
          id: pointEntityPresence.id,
          pointId: pointEntityPresence.pointId,
          entityId: pointEntityPresence.entityId,
          entityType: pointEntityPresence.entityType,
          role: pointEntityPresence.role,
          name: entities.name,
          createdAt: pointEntityPresence.createdAt,
        })
        .from(pointEntityPresence)
        .innerJoin(entities, eq(pointEntityPresence.entityId, entities.id))
        .where(eq(pointEntityPresence.pointId, id)),
    ]);

    // Resolve speakerEntityId → { id, name } for each frame component
    const speakerIds = components
      .map((c) => c.speakerEntityId)
      .filter((sid): sid is string => sid != null);
    const speakerMap = new Map<string, { id: string; name: string }>();
    if (speakerIds.length > 0) {
      const speakers = await db
        .select({ id: entities.id, name: entities.name })
        .from(entities)
        .where(inArray(entities.id, speakerIds));
      for (const s of speakers) speakerMap.set(s.id, s);
    }
    const componentsWithSpeakers = components.map((c) => ({
      ...c,
      ...(c.speakerEntityId
        ? { speakerEntity: speakerMap.get(c.speakerEntityId) ?? null }
        : {}),
    }));

    return reply.send({
      success: true,
      data: {
        ...point,
        characters,
        glyphs,
        frameComponents: componentsWithSpeakers,
        entityPresence: presenceRows as PointEntityPresence[],
      },
    });
  });

  // GET /points/:id/context — full narrative context for a selected point
  app.get<{ Params: { id: string } }>('/points/:id/context', async (request, reply) => {
    const { id } = request.params;

    const [point] = await db
      .select({
        id: points.id,
        title: points.title,
        summary: points.summary,
        coarseLevel: points.coarseLevel,
        grainLevel: points.grainLevel,
        sourceId: points.sourceId,
      })
      .from(points)
      .where(eq(points.id, id))
      .limit(1);

    if (!point) return reply.status(404).send({ success: false, error: 'Point not found' });
    if (!(await verifySourceAccess(point.sourceId, request.jwtUser.id))) {
      return reply.status(404).send({ success: false, error: 'Point not found' });
    }

    // Entities: prefer pointEntityPresence, fallback to pointCharacters
    const presenceRows = await db
      .select({
        entityId: pointEntityPresence.entityId,
        name: entities.name,
        entityType: pointEntityPresence.entityType,
        role: pointEntityPresence.role,
      })
      .from(pointEntityPresence)
      .innerJoin(entities, eq(pointEntityPresence.entityId, entities.id))
      .where(eq(pointEntityPresence.pointId, id));

    let entityList: { entityId: string; name: string; entityType: string; role: string | null }[];
    if (presenceRows.length > 0) {
      entityList = presenceRows;
    } else {
      entityList = await db
        .select({
          entityId: pointCharacters.entityId,
          name: entities.name,
          entityType: entities.entityType,
          role: pointCharacters.role,
        })
        .from(pointCharacters)
        .innerJoin(entities, eq(pointCharacters.entityId, entities.id))
        .where(eq(pointCharacters.pointId, id));
    }

    // Narrative threads that include this point via threadPoints
    const threadRows = await db
      .select({
        id: narrativeThreads.id,
        name: narrativeThreads.name,
        color: narrativeThreads.color,
        narrativeType: narrativeThreads.narrativeType,
        isMainPlot: narrativeThreads.isMainPlot,
      })
      .from(threadPoints)
      .innerJoin(narrativeThreads, eq(threadPoints.threadId, narrativeThreads.id))
      .where(eq(threadPoints.pointId, id));

    return reply.send({
      success: true,
      data: {
        point: {
          id: point.id,
          title: point.title,
          summary: point.summary,
          coarseLevel: point.coarseLevel,
          grainLevel: point.grainLevel,
        },
        entities: entityList,
        threads: threadRows,
      },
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

  // PUT /points/:id/entity-presence — tag an entity at this point (upsert)
  app.put<{ Params: { id: string } }>('/points/:id/entity-presence', async (request, reply) => {
    const { id } = request.params;

    const [point] = await db.select().from(points).where(eq(points.id, id)).limit(1);
    if (!point) return reply.status(404).send({ success: false, error: 'Point not found' });
    if (!(await verifySourceAccess(point.sourceId, request.jwtUser.id))) {
      return reply.status(404).send({ success: false, error: 'Point not found' });
    }

    const parsed = z
      .object({
        entityId: z.string().uuid(),
        entityType: z.enum(['character', 'location', 'faction', 'prop', 'world']),
        role: z.string().max(255).optional(),
      })
      .safeParse(request.body);
    if (!parsed.success) {
      return reply.status(400).send({
        success: false,
        error: parsed.error.issues.map((i) => i.message).join(', '),
      });
    }

    const { entityId, entityType, role } = parsed.data;

    const [existing] = await db
      .select()
      .from(pointEntityPresence)
      .where(and(eq(pointEntityPresence.pointId, id), eq(pointEntityPresence.entityId, entityId)))
      .limit(1);

    if (existing) {
      const [updated] = await db
        .update(pointEntityPresence)
        .set({ entityType, role: role ?? null })
        .where(eq(pointEntityPresence.id, existing.id))
        .returning();
      return reply.send({ success: true, data: updated });
    }

    const [created] = await db
      .insert(pointEntityPresence)
      .values({ pointId: id, entityId, entityType, role: role ?? null, origin: 'user' })
      .returning();
    return reply.status(201).send({ success: true, data: created });
  });

  // DELETE /points/:id/entity-presence/:entityId — remove entity presence tag
  app.delete<{ Params: { id: string; entityId: string } }>(
    '/points/:id/entity-presence/:entityId',
    async (request, reply) => {
      const { id, entityId } = request.params;

      const [point] = await db.select().from(points).where(eq(points.id, id)).limit(1);
      if (!point) return reply.status(404).send({ success: false, error: 'Point not found' });
      if (!(await verifySourceAccess(point.sourceId, request.jwtUser.id))) {
        return reply.status(404).send({ success: false, error: 'Point not found' });
      }

      await db
        .delete(pointEntityPresence)
        .where(
          and(eq(pointEntityPresence.pointId, id), eq(pointEntityPresence.entityId, entityId)),
        );

      return reply.send({ success: true, data: { deleted: entityId } });
    },
  );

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

  // GET /sources/:id/table-read — all frame components across source for Table Read view
  app.get<{ Params: { id: string } }>(
    '/sources/:id/table-read',
    { preHandler: [authenticate] },
    async (request, reply) => {
      const sourceId = request.params.id;

      if (!(await verifySourceAccess(sourceId, request.jwtUser.id))) {
        return reply.status(404).send({ success: false, error: 'Source not found' });
      }

      // All frame components ordered by their parent frame point ordinal, then component ordinal
      const allComponents = await db
        .select({
          id: frameComponents.id,
          componentType: frameComponents.componentType,
          content: frameComponents.content,
          speaker: frameComponents.speaker,
          speakerEntityId: frameComponents.speakerEntityId,
          ordinal: frameComponents.ordinal,
          framePointId: frameComponents.framePointId,
          framePointOrdinal: points.ordinal,
        })
        .from(frameComponents)
        .innerJoin(points, eq(frameComponents.framePointId, points.id))
        .where(eq(points.sourceId, sourceId))
        .orderBy(asc(points.ordinal), asc(frameComponents.ordinal));

      // Resolve speaker entities
      const speakerIds = [...new Set(
        allComponents.map(c => c.speakerEntityId).filter((id): id is string => id != null)
      )];
      const speakerMap = new Map<string, { id: string; name: string }>();
      if (speakerIds.length > 0) {
        const speakers = await db
          .select({ id: entities.id, name: entities.name })
          .from(entities)
          .where(inArray(entities.id, speakerIds));
        for (const s of speakers) speakerMap.set(s.id, s);
      }

      // Get parent frame points info for scene grouping
      const framePointIds = [...new Set(allComponents.map(c => c.framePointId))];
      const framePointInfoMap = new Map<string, { id: string; title: string | null; parentId: string | null; ordinal: number | null }>();
      if (framePointIds.length > 0) {
        const fps = await db
          .select({ id: points.id, title: points.title, parentId: points.parentId, ordinal: points.ordinal })
          .from(points)
          .where(inArray(points.id, framePointIds));
        for (const fp of fps) framePointInfoMap.set(fp.id, fp);
      }

      // Resolve parent scene titles (GP1 - grainLevel 1)
      const parentIds = [...new Set(
        Array.from(framePointInfoMap.values()).map(fp => fp.parentId).filter((id): id is string => id != null)
      )];
      const sceneMap = new Map<string, { id: string; title: string | null; ordinal: number | null }>();
      if (parentIds.length > 0) {
        const scenes = await db
          .select({ id: points.id, title: points.title, ordinal: points.ordinal })
          .from(points)
          .where(inArray(points.id, parentIds));
        for (const s of scenes) sceneMap.set(s.id, s);
      }

      const enriched = allComponents.map(c => {
        const fp = framePointInfoMap.get(c.framePointId);
        const scene = fp?.parentId ? sceneMap.get(fp.parentId) : null;
        return {
          id: c.id,
          componentType: c.componentType,
          content: c.content,
          speaker: c.speaker,
          speakerEntityId: c.speakerEntityId,
          speakerEntity: c.speakerEntityId ? (speakerMap.get(c.speakerEntityId) ?? null) : null,
          ordinal: c.ordinal,
          framePointId: c.framePointId,
          framePointOrdinal: c.framePointOrdinal,
          beatTitle: fp?.title ?? null,
          sceneId: scene?.id ?? null,
          sceneTitle: scene?.title ?? null,
          sceneOrdinal: scene?.ordinal ?? null,
        };
      });

      return reply.send({ success: true, data: enriched });
    }
  );
}
