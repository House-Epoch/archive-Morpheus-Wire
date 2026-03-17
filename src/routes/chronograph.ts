import type { FastifyInstance } from 'fastify';
import { eq, and, asc } from 'drizzle-orm';
import { db } from '../db/index.js';
import {
  narrativeThreads,
  threadPoints,
  points,
  sources,
  projects,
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
      const tpRows = await db
        .select({
          threadPointId: threadPoints.id,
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
