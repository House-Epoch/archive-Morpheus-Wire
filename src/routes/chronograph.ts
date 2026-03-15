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
import type { ThreadTrack, ChronographDataPoint, ChronographResponse } from '../types/index.js';

export async function chronographRoutes(app: FastifyInstance): Promise<void> {
  app.addHook('preHandler', authenticate);

  // GET /sources/:id/chronograph — thread tracks + intensity data for Recharts
  app.get<{ Params: { id: string } }>('/sources/:id/chronograph', async (request, reply) => {
    const sourceId = request.params.id;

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

    // Get all threads for this source
    const threads = await db
      .select()
      .from(narrativeThreads)
      .where(eq(narrativeThreads.sourceId, sourceId))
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
      });
    }

    // Count total points for the source
    const allPoints = await db
      .select({ id: points.id })
      .from(points)
      .where(eq(points.sourceId, sourceId));

    const response: ChronographResponse = {
      threadTracks,
      pointCount: allPoints.length,
    };

    return reply.send({ success: true, data: response });
  });
}
