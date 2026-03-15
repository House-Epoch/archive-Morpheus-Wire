import type { FastifyInstance } from 'fastify';
import { eq, and } from 'drizzle-orm';
import { db } from '../db/index.js';
import { sources, projects } from '../db/schema.js';
import { authenticate } from '../middleware/auth.js';
import { getCoverageStats } from '../context_engine/coverage.js';

export async function coverageStatsRoutes(app: FastifyInstance): Promise<void> {
  app.addHook('preHandler', authenticate);

  // GET /api/coverage-stats?sourceId=<uuid>
  app.get<{ Querystring: { sourceId: string } }>(
    '/api/coverage-stats',
    async (request, reply) => {
      const { sourceId } = request.query;
      if (!sourceId) {
        return reply.status(400).send({ success: false, error: 'sourceId query param required' });
      }

      // Verify user owns this source
      const access = await db
        .select({ id: sources.id })
        .from(sources)
        .innerJoin(projects, eq(sources.projectId, projects.id))
        .where(and(eq(sources.id, sourceId), eq(projects.userId, request.jwtUser.id)))
        .limit(1);

      if (access.length === 0) {
        return reply.status(404).send({ success: false, error: 'Source not found' });
      }

      const stats = await getCoverageStats(sourceId);
      return reply.send({ success: true, data: stats });
    },
  );
}
