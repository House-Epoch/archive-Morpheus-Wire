import type { FastifyInstance } from 'fastify';
import { eq, and, asc, inArray } from 'drizzle-orm';
import { db } from '../db/index.js';
import {
  narrativeThreads,
  threadPoints,
  sceneTags,
  points,
  sources,
  projects,
  pointEntityPresence,
  sceneEntityPresence,
  entities,
} from '../db/schema.js';
import { authenticate } from '../middleware/auth.js';
import type { ThreadTrack, ChronographDataPoint, ChronographResponse, CP2Container } from '../types/index.js';

const SCOPE_LABELS: Record<string, string> = {
  series: 'Season',
  feature: 'Act',
  comic_book: 'Issue',
  novel: 'Chapter',
  book: 'Chapter',
  short_film: 'Act',
};

export async function chronographRoutes(app: FastifyInstance): Promise<void> {
  app.addHook('preHandler', authenticate);

  // GET /sources/:id/chronograph — thread tracks + intensity data for Recharts
  // Optional query param: ?narrativeType=character_arc|story_narrative|main_plot
  app.get<{ Params: { id: string }; Querystring: { narrativeType?: string } }>(
    '/sources/:id/chronograph',
    async (request, reply) => {
    const sourceId = request.params.id;
    const narrativeTypeFilter = request.query.narrativeType;

    // Verify source access
    const accessCheck = await db
      .select({ id: sources.id })
      .from(sources)
      .innerJoin(projects, eq(sources.projectId, projects.id))
      .where(and(eq(sources.id, sourceId), eq(projects.userId, request.jwtUser.id)))
      .limit(1);

    if (accessCheck.length === 0) {
      return reply.status(404).send({ success: false, error: 'Source not found' });
    }

    // Get all threads for this source, optionally filtered by narrativeType
    const threadConditions = narrativeTypeFilter
      ? and(eq(narrativeThreads.sourceId, sourceId), eq(narrativeThreads.narrativeType, narrativeTypeFilter))
      : eq(narrativeThreads.sourceId, sourceId);

    const threads = await db
      .select()
      .from(narrativeThreads)
      .where(threadConditions)
      .orderBy(asc(narrativeThreads.name));

    // Get all thread points with their associated point data
    const threadTracks: ThreadTrack[] = [];

    for (const thread of threads) {
      const sceneTagRows = await db
        .select({
          pointId: sceneTags.pointId,
          intensity: sceneTags.intensity,
          position: points.ordinal,
          pointTitle: points.title,
        })
        .from(sceneTags)
        .innerJoin(points, eq(sceneTags.pointId, points.id))
        .where(eq(sceneTags.threadId, thread.id))
        .orderBy(asc(points.ordinal));

      const tpRows = sceneTagRows.length > 0
        ? sceneTagRows
        : await db
            .select({
              pointId: threadPoints.pointId,
              intensity: threadPoints.intensity,
              position: threadPoints.position,
              pointTitle: points.title,
            })
            .from(threadPoints)
            .innerJoin(points, eq(threadPoints.pointId, points.id))
            .where(eq(threadPoints.threadId, thread.id))
            .orderBy(asc(threadPoints.position));

      const dataPoints: ChronographDataPoint[] = tpRows.map((row) => ({
        pointId: row.pointId,
        position: row.position ?? 0,
        intensity: row.intensity ?? 0,
        title: row.pointTitle ?? '',
      }));

      threadTracks.push({
        threadId: thread.id,
        threadName: thread.name,
        color: thread.color ?? '#6366f1',
        dataPoints,
        narrativeType: (thread.narrativeType as ThreadTrack['narrativeType']) ?? undefined,
        isMainPlot: thread.isMainPlot ?? false,
      });
    }

    // Enrich dataPoints with entity data and summaries
    // Collect all unique pointIds from all dataPoints
    const allPointIds = Array.from(
      new Set(threadTracks.flatMap((track) => track.dataPoints.map((dp) => dp.pointId)))
    );

    // Batch query entity presence data
    const entityPresenceRows = allPointIds.length > 0
      ? await db
          .select({
            pointId: sceneEntityPresence.pointId,
            entityName: entities.name,
            entityType: sceneEntityPresence.entityType,
          })
          .from(sceneEntityPresence)
          .innerJoin(entities, eq(sceneEntityPresence.entityId, entities.id))
          .where(inArray(sceneEntityPresence.pointId, allPointIds))
      : [];

    const fallbackPresenceRows = allPointIds.length > 0 && entityPresenceRows.length === 0
      ? await db
          .select({
            pointId: pointEntityPresence.pointId,
            entityName: entities.name,
            entityType: pointEntityPresence.entityType,
          })
          .from(pointEntityPresence)
          .innerJoin(entities, eq(pointEntityPresence.entityId, entities.id))
          .where(inArray(pointEntityPresence.pointId, allPointIds))
      : [];

    const effectivePresenceRows = entityPresenceRows.length > 0
      ? entityPresenceRows
      : fallbackPresenceRows;

    // Batch query point summaries
    const pointSummaryRows = allPointIds.length > 0
      ? await db
          .select({
            id: points.id,
            summary: points.summary,
          })
          .from(points)
          .where(inArray(points.id, allPointIds))
      : [];

    // Build lookup maps
    const entityMap = new Map<string, string[]>();
    effectivePresenceRows.forEach((row) => {
      if (!entityMap.has(row.pointId)) {
        entityMap.set(row.pointId, []);
      }
      entityMap.get(row.pointId)!.push(row.entityName);
    });

    const summaryMap = new Map<string, string | null>();
    pointSummaryRows.forEach((row) => {
      summaryMap.set(row.id, row.summary);
    });

    // Enrich threadTracks with entity names and summary
    threadTracks.forEach((track) => {
      track.dataPoints.forEach((dp) => {
        dp.entityNames = entityMap.get(dp.pointId) ?? [];
        dp.summary = summaryMap.get(dp.pointId) ?? undefined;
      });
    });

    // Count total points for the source
    const allPoints = await db
      .select({ id: points.id })
      .from(points)
      .where(eq(points.sourceId, sourceId));

    // Resolve project type for medium-polymorphic CP2 label
    const projectRow = await db
      .select({ projectType: projects.projectType })
      .from(sources)
      .innerJoin(projects, eq(sources.projectId, projects.id))
      .where(eq(sources.id, sourceId))
      .limit(1);

    const projectType = projectRow[0]?.projectType ?? 'series';
    const mediumLabel = SCOPE_LABELS[projectType] ?? 'Section';

    // Query CP2 coarse points for this source, ordered by ordinal
    const cp2Rows = await db
      .select({
        id: points.id,
        title: points.title,
        ordinal: points.ordinal,
        startOrdinal: points.startOrdinal,
        endOrdinal: points.endOrdinal,
      })
      .from(points)
      .where(
        and(
          eq(points.sourceId, sourceId),
          eq(points.pointClass, 'coarse'),
          eq(points.coarseLevel, 2),
        ),
      )
      .orderBy(asc(points.ordinal));

    const cp2Containers: CP2Container[] = cp2Rows.map((row) => ({
      id: row.id,
      label: row.title ?? '',
      ordinal: row.ordinal ?? 0,
      mediumLabel,
      startPosition: row.startOrdinal ?? 0,
      endPosition: row.endOrdinal ?? 0,
    }));

    const response: ChronographResponse = {
      threadTracks,
      pointCount: allPoints.length,
      cp2Containers,
    };

    return reply.send({ success: true, data: response });
  });
}
