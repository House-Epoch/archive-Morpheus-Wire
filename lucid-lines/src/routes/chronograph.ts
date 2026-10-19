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
import type {
  ThreadTrack,
  ChronographDataPoint,
  ChronographResponse,
  CP2Container,
  ChronographColumn,
} from '../types/index.js';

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

  // GET /sources/:id/chronograph — thread tracks + scope-aligned columns
  app.get<{
    Params: { id: string };
    Querystring: {
      narrativeType?: string;
      scopeLevel?: 'cp2' | 'cp1';
      parentPointId?: string;
    };
  }>(
    '/sources/:id/chronograph',
    async (request, reply) => {
    const sourceId = request.params.id;
    const narrativeTypeFilter = request.query.narrativeType;
    const requestedScopeLevel = request.query.scopeLevel === 'cp1' && request.query.parentPointId
      ? 'cp1'
      : 'cp2';
    const parentPointId = request.query.parentPointId ?? null;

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

    const pointRows = await db
      .select({
        id: points.id,
        title: points.title,
        summary: points.summary,
        ordinal: points.ordinal,
        parentId: points.parentId,
        pointClass: points.pointClass,
        coarseLevel: points.coarseLevel,
        grainLevel: points.grainLevel,
        startOrdinal: points.startOrdinal,
        endOrdinal: points.endOrdinal,
      })
      .from(points)
      .where(eq(points.sourceId, sourceId));

    const pointMap = new Map(pointRows.map((row) => [row.id, row]));

    // Resolve project type for medium-polymorphic CP2 label
    const projectRow = await db
      .select({ projectType: projects.projectType })
      .from(sources)
      .innerJoin(projects, eq(sources.projectId, projects.id))
      .where(eq(sources.id, sourceId))
      .limit(1);

    const projectType = projectRow[0]?.projectType ?? 'series';
    const mediumLabel = SCOPE_LABELS[projectType] ?? 'Section';

    const buildColumns = (
      rows: typeof pointRows,
      scopeLevel: ChronographColumn['scopeLevel'],
    ): ChronographColumn[] => rows
      .sort((a, b) => (a.ordinal ?? 0) - (b.ordinal ?? 0))
      .map((row) => ({
        id: row.id,
        label: row.title ?? '',
        ordinal: row.ordinal ?? 0,
        scopeLevel,
        parentPointId: row.parentId ?? null,
        startPosition: row.startOrdinal ?? undefined,
        endPosition: row.endOrdinal ?? undefined,
      }));

    const requestedRows = pointRows.filter((row) => {
      if (requestedScopeLevel === 'cp1') {
        return row.pointClass === 'coarse' && row.coarseLevel === 1 && row.parentId === parentPointId;
      }
      return row.pointClass === 'coarse' && row.coarseLevel === 2;
    });

    const sceneFallbackRows = pointRows.filter((row) => {
      if (row.pointClass !== 'grain' || row.grainLevel !== 1) return false;
      if (requestedScopeLevel === 'cp1' && parentPointId) {
        return row.parentId === parentPointId;
      }
      return true;
    });

    const columns: ChronographColumn[] = requestedRows.length > 0
      ? buildColumns(requestedRows, requestedScopeLevel)
      : buildColumns(sceneFallbackRows, 'gp1');

    const columnIdSet = new Set(columns.map((column) => column.id));
    const columnMap = new Map(columns.map((column) => [column.id, column]));

    const resolveColumnId = (pointId: string): string | null => {
      let current = pointMap.get(pointId);
      while (current) {
        if (columnIdSet.has(current.id)) return current.id;
        current = current.parentId ? pointMap.get(current.parentId) : undefined;
      }
      return null;
    };

    // Get all threads for this source, optionally filtered by narrativeType
    const threadConditions = narrativeTypeFilter
      ? and(eq(narrativeThreads.sourceId, sourceId), eq(narrativeThreads.narrativeType, narrativeTypeFilter))
      : eq(narrativeThreads.sourceId, sourceId);

    const threads = await db
      .select()
      .from(narrativeThreads)
      .where(threadConditions)
      .orderBy(asc(narrativeThreads.name));

    const threadTracks: ThreadTrack[] = [];

    for (const thread of threads) {
      const sceneTagRows = await db
        .select({
          pointId: sceneTags.pointId,
          intensity: sceneTags.intensity,
        })
        .from(sceneTags)
        .where(eq(sceneTags.threadId, thread.id));

      const fallbackRows = sceneTagRows.length === 0
        ? await db
            .select({
              pointId: threadPoints.pointId,
              intensity: threadPoints.intensity,
            })
            .from(threadPoints)
            .where(eq(threadPoints.threadId, thread.id))
        : [];

      const rawRows = sceneTagRows.length > 0 ? sceneTagRows : fallbackRows;
      const buckets = new Map<string, { intensity: number }>();

      for (const row of rawRows) {
        const columnId = resolveColumnId(row.pointId);
        if (!columnId) continue;

        const current = buckets.get(columnId);
        if (current) {
          current.intensity = Math.max(current.intensity, row.intensity ?? 0);
        } else {
          buckets.set(columnId, { intensity: row.intensity ?? 0 });
        }
      }

      const dataPoints: ChronographDataPoint[] = [...buckets.entries()]
        .map(([columnId, bucket]) => {
          const column = columnMap.get(columnId);
          const columnPoint = pointMap.get(columnId);
          return {
            pointId: columnId,
            position: column?.ordinal ?? 0,
            intensity: bucket.intensity,
            title: column?.label ?? columnPoint?.title ?? '',
            summary: columnPoint?.summary ?? undefined,
            pointClass: columnPoint?.pointClass ?? 'coarse',
            coarseLevel: columnPoint?.coarseLevel ?? null,
            grainLevel: columnPoint?.grainLevel ?? null,
          };
        })
        .sort((a, b) => a.position - b.position);

      threadTracks.push({
        threadId: thread.id,
        threadName: thread.name,
        color: thread.color ?? '#6366f1',
        threadType: thread.threadType ?? undefined,
        description: thread.description ?? undefined,
        dataPoints,
        narrativeType: (thread.narrativeType as ThreadTrack['narrativeType']) ?? undefined,
        isMainPlot: thread.isMainPlot ?? false,
      });
    }

    const cp2Containers: CP2Container[] = requestedScopeLevel === 'cp2' && columns.every((column) => column.scopeLevel === 'cp2')
      ? columns.map((column) => ({
          id: column.id,
          label: column.label,
          ordinal: column.ordinal,
          mediumLabel,
          startPosition: column.startPosition ?? 0,
          endPosition: column.endPosition ?? 0,
        }))
      : [];

    const response: ChronographResponse = {
      threadTracks,
      pointCount: pointRows.length,
      columns,
      cp2Containers,
    };

    return reply.send({ success: true, data: response });
  });
}
