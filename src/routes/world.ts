import type { FastifyInstance } from 'fastify';
import { eq, and } from 'drizzle-orm';
import { db } from '../db/index.js';
import { worldContext, sources, projects } from '../db/schema.js';
import { authenticate } from '../middleware/auth.js';

async function verifySourceAccess(sourceId: string, userId: string): Promise<boolean> {
  const result = await db
    .select({ id: sources.id })
    .from(sources)
    .innerJoin(projects, eq(sources.projectId, projects.id))
    .where(and(eq(sources.id, sourceId), eq(projects.userId, userId)))
    .limit(1);
  return result.length > 0;
}

export async function worldRoutes(app: FastifyInstance): Promise<void> {
  app.addHook('preHandler', authenticate);

  // GET /sources/:sourceId/world — full world context for a source
  app.get<{ Params: { sourceId: string } }>(
    '/sources/:sourceId/world',
    async (request, reply) => {
      const { sourceId } = request.params;

      if (!(await verifySourceAccess(sourceId, request.jwtUser.id))) {
        return reply.status(404).send({ success: false, error: 'Source not found' });
      }

      const [wc] = await db
        .select()
        .from(worldContext)
        .where(eq(worldContext.sourceId, sourceId))
        .limit(1);

      if (!wc) {
        return reply.status(404).send({ success: false, error: 'World context not found' });
      }

      return reply.send({ success: true, data: wc });
    },
  );
}
