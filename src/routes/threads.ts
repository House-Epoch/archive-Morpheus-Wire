/**
 * THREAD ENGINE ROUTES
 *
 * Thread CRUD + scene tagging via SceneTag join table.
 * Tags travel with scenes on drag-and-drop (portable block).
 */

import type { FastifyInstance } from 'fastify';
import { eq, and, asc } from 'drizzle-orm';
import { db } from '../db/index.js';
import { narrativeThreads, sceneTags, points, sources, projects } from '../db/schema.js';
import { authenticate } from '../middleware/auth.js';

export async function threadRoutes(app: FastifyInstance): Promise<void> {
  app.addHook('preHandler', authenticate);

  /** POST /api/threads — Create thread */
  app.post<{
    Body: { sourceId: string; name: string; color?: string; narrativeType?: string; description?: string; isMainPlot?: boolean };
  }>('/api/threads', async (request, reply) => {
    const { sourceId, name, color, narrativeType, description, isMainPlot } = request.body;
    try {
      const [thread] = await db.insert(narrativeThreads).values({
        sourceId,
        name,
        color: color || '#8b5cf6',
        narrativeType: narrativeType || 'story_narrative',
        description,
        isMainPlot: isMainPlot ?? false,
      }).returning();
      return reply.status(201).send({ success: true, data: thread });
    } catch (err) {
      return reply.status(500).send({ success: false, error: err instanceof Error ? err.message : 'Failed' });
    }
  });

  /** GET /api/sources/:id/threads — List threads for a source */
  app.get<{ Params: { id: string } }>('/api/sources/:id/threads', async (request, reply) => {
    try {
      const threads = await db.select().from(narrativeThreads)
        .where(eq(narrativeThreads.sourceId, request.params.id))
        .orderBy(asc(narrativeThreads.createdAt));
      return reply.send({ success: true, data: threads });
    } catch (err) {
      return reply.status(500).send({ success: false, error: err instanceof Error ? err.message : 'Failed' });
    }
  });

  /** PUT /api/threads/:id — Update thread */
  app.put<{
    Params: { id: string };
    Body: Partial<{ name: string; color: string; narrativeType: string; description: string; isMainPlot: boolean }>;
  }>('/api/threads/:id', async (request, reply) => {
    try {
      const [updated] = await db.update(narrativeThreads)
        .set({ ...request.body, updatedAt: new Date() })
        .where(eq(narrativeThreads.id, request.params.id))
        .returning();
      if (!updated) return reply.status(404).send({ success: false, error: 'Not found' });
      return reply.send({ success: true, data: updated });
    } catch (err) {
      return reply.status(500).send({ success: false, error: err instanceof Error ? err.message : 'Failed' });
    }
  });

  /** DELETE /api/threads/:id — Delete thread (cascade removes scene tags) */
  app.delete<{ Params: { id: string } }>('/api/threads/:id', async (request, reply) => {
    try {
      await db.delete(narrativeThreads).where(eq(narrativeThreads.id, request.params.id));
      return reply.send({ success: true });
    } catch (err) {
      return reply.status(500).send({ success: false, error: err instanceof Error ? err.message : 'Failed' });
    }
  });

  /** POST /api/scenes/:id/tags — Add narrative tag to scene */
  app.post<{
    Params: { id: string };
    Body: { threadId: string; addedBy?: string; intensity?: number };
  }>('/api/scenes/:id/tags', async (request, reply) => {
    const { threadId, addedBy = 'user', intensity } = request.body;
    try {
      const [tag] = await db.insert(sceneTags).values({
        pointId: request.params.id,
        threadId,
        addedBy: addedBy as any,
        intensity: intensity ?? null,
      }).returning();
      return reply.status(201).send({ success: true, data: tag });
    } catch (err) {
      return reply.status(500).send({ success: false, error: err instanceof Error ? err.message : 'Failed' });
    }
  });

  /** DELETE /api/scenes/:id/tags/:threadId — Remove narrative tag */
  app.delete<{
    Params: { id: string; threadId: string };
  }>('/api/scenes/:id/tags/:threadId', async (request, reply) => {
    try {
      await db.delete(sceneTags).where(
        and(eq(sceneTags.pointId, request.params.id), eq(sceneTags.threadId, request.params.threadId))
      );
      return reply.send({ success: true });
    } catch (err) {
      return reply.status(500).send({ success: false, error: err instanceof Error ? err.message : 'Failed' });
    }
  });

  /** GET /api/threads/:id/scenes — All scenes progressing this thread */
  app.get<{ Params: { id: string } }>('/api/threads/:id/scenes', async (request, reply) => {
    try {
      const tags = await db.select({
        tagId: sceneTags.id,
        pointId: sceneTags.pointId,
        intensity: sceneTags.intensity,
        addedBy: sceneTags.addedBy,
        sceneTitle: points.title,
        sceneSummary: points.summary,
        sceneOrdinal: points.ordinal,
      })
        .from(sceneTags)
        .innerJoin(points, eq(sceneTags.pointId, points.id))
        .where(eq(sceneTags.threadId, request.params.id))
        .orderBy(asc(points.ordinal));
      return reply.send({ success: true, data: tags });
    } catch (err) {
      return reply.status(500).send({ success: false, error: err instanceof Error ? err.message : 'Failed' });
    }
  });
}
