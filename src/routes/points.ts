import type { FastifyInstance } from 'fastify';
import { eq, and, asc, isNull, isNotNull, inArray } from 'drizzle-orm';
import { z } from 'zod';
import { db } from '../db/index.js';
import {
  beatAttachments,
  beats as beatRecords,
  points,
  pointGlyphs,
  frameComponents,
  pointEntityPresence,
  pointCharacters,
  entities,
  entityImages,
  referenceImages,
  narrativeThreads,
  threadPoints,
  sources,
  projects,
} from '../db/schema.js';
import { authenticate } from '../middleware/auth.js';
import { SCOPE_LABELS, type ProjectType } from '../types/scope-labels.js';
import { chat } from '../api/grok.js';
import { projectSceneProse } from '../services/beat-projection.js';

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

async function loadProjectedSceneProseMap(sceneIds: string[]): Promise<Map<string, string>> {
  if (sceneIds.length === 0) {
    return new Map();
  }

  const sceneBeatRows = await db
    .select({
      id: beatRecords.id,
      pointId: beatRecords.pointId,
      ordinal: beatRecords.ordinal,
      beatType: beatRecords.beatType,
      itemText: beatRecords.itemText,
      verbCanonical: beatRecords.verbCanonical,
      objectText: beatRecords.objectText,
      shorthandLine: beatRecords.shorthandLine,
      isAttempted: beatRecords.isAttempted,
    })
    .from(beatRecords)
    .where(inArray(beatRecords.pointId, sceneIds))
    .orderBy(asc(beatRecords.pointId), asc(beatRecords.ordinal));

  const beatIds = sceneBeatRows.map((row) => row.id);
  const attachmentRows = beatIds.length > 0
    ? await db
        .select({
          beatId: beatAttachments.beatId,
          attachmentType: beatAttachments.attachmentType,
          content: beatAttachments.content,
          signalType: beatAttachments.signalType,
          signalContent: beatAttachments.signalContent,
        })
        .from(beatAttachments)
        .where(inArray(beatAttachments.beatId, beatIds))
        .orderBy(asc(beatAttachments.beatId), asc(beatAttachments.ordinal))
    : [];

  const attachmentsByBeat = new Map<string, typeof attachmentRows>();
  for (const row of attachmentRows) {
    const bucket = attachmentsByBeat.get(row.beatId) ?? [];
    bucket.push(row);
    attachmentsByBeat.set(row.beatId, bucket);
  }

  const beatsByScene = new Map<string, typeof sceneBeatRows>();
  for (const row of sceneBeatRows) {
    const bucket = beatsByScene.get(row.pointId) ?? [];
    bucket.push(row);
    beatsByScene.set(row.pointId, bucket);
  }

  const projectedByScene = new Map<string, string>();
  for (const [sceneId, rows] of beatsByScene) {
    const projected = projectSceneProse(rows.map((row) => ({
      beatId: row.id,
      ordinal: row.ordinal,
      beatType: row.beatType,
      itemText: row.itemText,
      verbCanonical: row.verbCanonical,
      objectText: row.objectText,
      shorthandLine: row.shorthandLine,
      isAttempted: row.isAttempted,
      attachments: attachmentsByBeat.get(row.id) ?? [],
    })));

    if (projected.trim()) {
      projectedByScene.set(sceneId, projected);
    }
  }

  return projectedByScene;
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

    const projectedSceneProse = await loadProjectedSceneProseMap(
      sourcePoints
        .filter((point) => point.pointClass === 'grain' && point.grainLevel === 1)
        .map((point) => point.id),
    );

    // Batch-fetch entity presence for all returned points
    const pointIds = sourcePoints.map((p) => p.id);

    let presenceRows: Array<{ pointId: string; entityId: string; name: string; entityType: string; role: string | null }> = [];
    if (pointIds.length > 0) {
      presenceRows = await db
        .select({
          pointId: pointEntityPresence.pointId,
          entityId: pointEntityPresence.entityId,
          name: entities.name,
          entityType: pointEntityPresence.entityType,
          role: pointEntityPresence.role,
        })
        .from(pointEntityPresence)
        .innerJoin(entities, eq(pointEntityPresence.entityId, entities.id))
        .where(inArray(pointEntityPresence.pointId, pointIds));
    }

    // Deduplicate by (pointId, entityId) and group by point
    const presenceByPoint = new Map<string, Map<string, typeof presenceRows[0]>>();
    for (const row of presenceRows) {
      let entityMap = presenceByPoint.get(row.pointId);
      if (!entityMap) {
        entityMap = new Map();
        presenceByPoint.set(row.pointId, entityMap);
      }
      if (!entityMap.has(row.entityId)) {
        entityMap.set(row.entityId, row);
      }
    }

    const data = sourcePoints.map((pt) => ({
      ...pt,
      projectedProse: projectedSceneProse.get(pt.id) ?? null,
      entityPresence: [...(presenceByPoint.get(pt.id)?.values() ?? [])].map((r) => ({
        entityId: r.entityId,
        name: r.name,
        entityType: r.entityType,
        role: r.role,
      })),
    }));

    return reply.send({ success: true, data });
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
    const projectedSceneProse = await loadProjectedSceneProseMap(scenes.map((scene) => scene.id));

    // Batch-fetch entity presence for all scenes + beats (merge both tables for robustness)
    const allIds = [...scenes.map((s) => s.id), ...beats.map((b) => b.id)];
    let presenceRows: Array<{ pointId: string; entityId: string; name: string; entityType: string; role: string | null }> = [];
    if (allIds.length > 0) {
      presenceRows = await db
        .select({
          pointId: pointEntityPresence.pointId,
          entityId: pointEntityPresence.entityId,
          name: entities.name,
          entityType: pointEntityPresence.entityType,
          role: pointEntityPresence.role,
        })
        .from(pointEntityPresence)
        .innerJoin(entities, eq(pointEntityPresence.entityId, entities.id))
        .where(inArray(pointEntityPresence.pointId, allIds));
    }

    // Deduplicate by (pointId, entityId)
    const presenceByPoint = new Map<string, Map<string, typeof presenceRows[0]>>();
    for (const row of presenceRows) {
      let entityMap = presenceByPoint.get(row.pointId);
      if (!entityMap) {
        entityMap = new Map();
        presenceByPoint.set(row.pointId, entityMap);
      }
      if (!entityMap.has(row.entityId)) {
        entityMap.set(row.entityId, row);
      }
    }

    const toPresence = (id: string) =>
      [...(presenceByPoint.get(id)?.values() ?? [])].map((r) => ({
        entityId: r.entityId,
        name: r.name,
        entityType: r.entityType,
        role: r.role,
      }));

    // Group beats by parentId (GP1 scene id)
    const beatsByScene = new Map<string, (typeof beats[0] & { entityPresence: ReturnType<typeof toPresence> })[]>();
    for (const beat of beats) {
      if (!beat.parentId) continue;
      const arr = beatsByScene.get(beat.parentId) ?? [];
      arr.push({ ...beat, entityPresence: toPresence(beat.id) });
      beatsByScene.set(beat.parentId, arr);
    }

    const result = scenes.map((scene) => ({
      scene: {
        ...scene,
        projectedProse: projectedSceneProse.get(scene.id) ?? null,
        entityPresence: toPresence(scene.id),
      },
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

    const [glyphs, components, presenceRows] = await Promise.all([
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

    // Entities from pointEntityPresence with tag
    const baseEntityList = await db
      .select({
        entityId: pointEntityPresence.entityId,
        name: entities.name,
        entityType: pointEntityPresence.entityType,
        role: pointEntityPresence.role,
        tag: entities.tag,
      })
      .from(pointEntityPresence)
      .innerJoin(entities, eq(pointEntityPresence.entityId, entities.id))
      .where(eq(pointEntityPresence.pointId, id));

    // Batch-fetch profile images for all entities
    const entityIds = baseEntityList.map(e => e.entityId);
    const profileImages: Array<{ entityId: string; imageUrl: string }> = [];
    if (entityIds.length > 0) {
      profileImages.push(
        ...(await db
          .select({
            entityId: entityImages.entityId,
            imageUrl: entityImages.imageUrl,
          })
          .from(entityImages)
          .where(and(inArray(entityImages.entityId, entityIds), eq(entityImages.imageType, 'profile')))
          .limit(entityIds.length)) // at most one profile per entity
      );
    }

    // Build lookup map for profile images (one per entity)
    const profileImageMap = new Map<string, string>();
    for (const img of profileImages) {
      if (!profileImageMap.has(img.entityId)) {
        profileImageMap.set(img.entityId, img.imageUrl);
      }
    }

    // Enrich entities with profileImageUrl
    const entityList = baseEntityList.map(e => ({
      entityId: e.entityId,
      name: e.name,
      entityType: e.entityType,
      role: e.role,
      tag: e.tag,
      profileImageUrl: profileImageMap.get(e.entityId) ?? null,
    }));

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

  // GET /points/:id/references — resolve reference images for build mode
  // Returns entities with their best reference image URL, checking:
  //   1. pointEntityPresence (preferred)
  //   2. pointCharacters (legacy fallback)
  // For each entity: referenceImages (key ref) → entityImages (profile) → none
  app.get<{ Params: { id: string } }>('/points/:id/references', async (request, reply) => {
    const { id } = request.params;

    const [point] = await db
      .select({ id: points.id, sourceId: points.sourceId })
      .from(points)
      .where(eq(points.id, id))
      .limit(1);

    if (!point) return reply.status(404).send({ success: false, error: 'Point not found' });
    if (!(await verifySourceAccess(point.sourceId, request.jwtUser.id))) {
      return reply.status(404).send({ success: false, error: 'Point not found' });
    }

    // Collect entity IDs from both tables (deduplicated)
    const presenceRows = await db
      .select({ entityId: pointEntityPresence.entityId })
      .from(pointEntityPresence)
      .where(eq(pointEntityPresence.pointId, id));

    const charRows = await db
      .select({ entityId: pointCharacters.entityId })
      .from(pointCharacters)
      .where(eq(pointCharacters.pointId, id));

    const entityIds = [...new Set([
      ...presenceRows.map(r => r.entityId),
      ...charRows.map(r => r.entityId).filter(Boolean),
    ])] as string[];

    if (entityIds.length === 0) {
      return reply.send({ success: true, data: [] });
    }

    // Load entity names and tags
    const entityRows = await db
      .select({ id: entities.id, name: entities.name, tag: entities.tag, entityType: entities.entityType })
      .from(entities)
      .where(inArray(entities.id, entityIds));

    // Resolve best image for each entity
    const results = await Promise.all(entityRows.map(async (ent) => {
      // Priority 1: key reference from referenceImages
      const [keyRef] = await db
        .select({ imageUrl: referenceImages.imageUrl })
        .from(referenceImages)
        .where(and(
          eq(referenceImages.entityId, ent.id),
          eq(referenceImages.context, 'entity_portrait'),
          eq(referenceImages.isReady, true),
        ))
        .limit(1);

      if (keyRef) {
        return { entityId: ent.id, name: ent.name, tag: ent.tag, entityType: ent.entityType, imageUrl: keyRef.imageUrl, source: 'key_reference' as const };
      }

      // Priority 2: entityImages (any type)
      const [entImg] = await db
        .select({ imageUrl: entityImages.imageUrl })
        .from(entityImages)
        .where(eq(entityImages.entityId, ent.id))
        .limit(1);

      if (entImg) {
        return { entityId: ent.id, name: ent.name, tag: ent.tag, entityType: ent.entityType, imageUrl: entImg.imageUrl, source: 'entity_image' as const };
      }

      return { entityId: ent.id, name: ent.name, tag: ent.tag, entityType: ent.entityType, imageUrl: null, source: 'none' as const };
    }));

    return reply.send({ success: true, data: results });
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

    const { entityId, entityType: rawEntityType, role } = parsed.data;
    const entityType = rawEntityType === 'faction' ? 'world_detail' as const : rawEntityType;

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
          beats: [] as Array<{ id: string; title: string | null; ordinal: number | null }>,
        };
      });

      return reply.send({ success: true, data: enriched });
    }
  );

  // GET /sources/:id/script-view — GP2/GP3 points ordered by position for Script View editor
  app.get<{ Params: { id: string } }>(
    '/sources/:id/script-view',
    { preHandler: [authenticate] },
    async (request, reply) => {
      const sourceId = request.params.id;

      if (!(await verifySourceAccess(sourceId, request.jwtUser.id))) {
        return reply.status(404).send({ success: false, error: 'Source not found' });
      }

      // Fetch all GP2 (beats) and GP3 (frames) for this source, ordered by ordinal
      const scriptPoints = await db
        .select({
          id: points.id,
          parentId: points.parentId,
          pointClass: points.pointClass,
          pointType: points.pointType,
          grainLevel: points.grainLevel,
          title: points.title,
          summary: points.summary,
          prose: points.prose,
          ordinal: points.ordinal,
          breadcrumb: points.breadcrumb,
          locationId: points.locationId,
        })
        .from(points)
        .where(
          and(
            eq(points.sourceId, sourceId),
            eq(points.pointClass, 'grain'),
            isNotNull(points.grainLevel),
          ),
        )
        .orderBy(asc(points.ordinal));

      // Include GP1 (scene headers), GP2 (beats), and GP3 (frames)
      const gp1gp2gp3 = scriptPoints.filter(
        (p) => p.grainLevel === 1 || p.grainLevel === 2 || p.grainLevel === 3,
      );

      // Batch-fetch entity presence for all returned points
      const allIds = gp1gp2gp3.map((p) => p.id);
      let presenceRows: Array<{ pointId: string; entityId: string; name: string; entityType: string }> = [];
      if (allIds.length > 0) {
        presenceRows = await db
          .select({
            pointId: pointEntityPresence.pointId,
            entityId: pointEntityPresence.entityId,
            name: entities.name,
            entityType: pointEntityPresence.entityType,
          })
          .from(pointEntityPresence)
          .innerJoin(entities, eq(pointEntityPresence.entityId, entities.id))
          .where(inArray(pointEntityPresence.pointId, allIds));
      }

      const presenceByPoint = new Map<string, Map<string, typeof presenceRows[0]>>();
      for (const row of presenceRows) {
        let m = presenceByPoint.get(row.pointId);
        if (!m) { m = new Map(); presenceByPoint.set(row.pointId, m); }
        if (!m.has(row.entityId)) m.set(row.entityId, row);
      }

      const data = gp1gp2gp3.map((pt) => ({
        ...pt,
        entityPresence: [...(presenceByPoint.get(pt.id)?.values() ?? [])].map((r) => ({
          entityId: r.entityId,
          name: r.name,
          entityType: r.entityType,
        })),
      }));

      return reply.send({ success: true, data });
    },
  );

  // POST /sources/:id/summarize-scope — parallel Grok summarization for a set of points
  app.post<{
    Params: { id: string }
    Body: { pointIds: string[] }
  }>('/sources/:id/summarize-scope', async (request, reply) => {
    const sourceId = request.params.id;
    const { pointIds } = request.body ?? {};

    if (!Array.isArray(pointIds) || pointIds.length === 0) {
      return reply.status(400).send({ success: false, error: 'pointIds array required' });
    }

    if (!(await verifySourceAccess(sourceId, request.jwtUser.id))) {
      return reply.status(404).send({ success: false, error: 'Source not found' });
    }

    // Fetch the target points
    const targetPoints = await db
      .select({
        id: points.id,
        title: points.title,
        breadcrumb: points.breadcrumb,
        pointClass: points.pointClass,
        coarseLevel: points.coarseLevel,
        grainLevel: points.grainLevel,
      })
      .from(points)
      .where(and(eq(points.sourceId, sourceId), inArray(points.id, pointIds)));

    if (targetPoints.length === 0) {
      return reply.send({ success: true, data: { summarized: 0 } });
    }

    // Recursive descendant fetch — builds full story graph for each target point
    type PointNode = { id: string; title: string | null; summary: string | null; prose: string | null; ordinal: number | null; breadcrumb: string | null; children: PointNode[] };

    async function fetchDescendants(parentId: string): Promise<PointNode[]> {
      const rows = await db
        .select({
          id: points.id,
          title: points.title,
          summary: points.summary,
          prose: points.prose,
          ordinal: points.ordinal,
          breadcrumb: points.breadcrumb,
        })
        .from(points)
        .where(eq(points.parentId, parentId))
        .orderBy(asc(points.ordinal));

      return Promise.all(
        rows.map(async (r) => ({
          ...r,
          children: await fetchDescendants(r.id),
        })),
      );
    }

    function renderTree(nodes: PointNode[], depth = 0): string {
      const indent = '  '.repeat(depth);
      return nodes.map((n, i) => {
        const label = n.title ?? `Point ${i + 1}`;
        const content = n.summary || n.prose?.slice(0, 400) || '';
        const line = content ? `${indent}- ${label}: ${content}` : `${indent}- ${label}`;
        if (n.children.length > 0) {
          return `${line}\n${renderTree(n.children, depth + 1)}`;
        }
        return line;
      }).join('\n');
    }

    const SYSTEM_PROMPT = `You are a narrative summarizer. Given the full descendant story graph of a story unit (acts contain scenes, scenes contain beats, etc.), write a concise 2-3 sentence summary that captures the key dramatic action, character dynamics, and story progression. Write in present tense. Be specific — name characters and actions. Do not include labels or prefixes.`;

    const summarizeOne = async (tp: typeof targetPoints[0]): Promise<{ id: string; summary: string } | null> => {
      const descendants = await fetchDescendants(tp.id);
      if (descendants.length === 0) return null;

      const tree = renderTree(descendants);
      const userPrompt = `Summarize "${tp.title ?? 'Untitled'}" (${tp.breadcrumb ?? ''}) from its full story graph:\n\n${tree}`;

      try {
        const response = await chat(
          [
            { role: 'system', content: SYSTEM_PROMPT },
            { role: 'user', content: userPrompt },
          ],
          { temperature: 0.2, maxTokens: 200 },
        );

        const summary = response.content.trim();
        if (summary) {
          await db.update(points).set({ summary }).where(eq(points.id, tp.id));
          return { id: tp.id, summary };
        }
      } catch (err) {
        console.error(`Summarize failed for "${tp.title}": ${(err as Error).message}`);
      }
      return null;
    };

    // Fire all summarizations in parallel
    const results = await Promise.allSettled(targetPoints.map(summarizeOne));
    const summaries = results
      .filter((r): r is PromiseFulfilledResult<{ id: string; summary: string } | null> => r.status === 'fulfilled')
      .map(r => r.value)
      .filter(Boolean) as Array<{ id: string; summary: string }>;

    return reply.send({ success: true, data: { summarized: summaries.length, summaries } });
  });
}
