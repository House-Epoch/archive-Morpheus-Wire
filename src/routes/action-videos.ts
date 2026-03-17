/**
 * Action Video Routes — ◈SBD-VP
 *
 * POST   /action-videos/generate           — trigger on-demand video generation from GP3/Action
 * GET    /action-videos/:frameComponentId  — list action videos for a frame component
 * DELETE /action-videos/:id               — remove an action video record
 */

import type { FastifyInstance } from 'fastify';
import { and, eq } from 'drizzle-orm';
import { db } from '../db/index.js';
import { actionVideos, beatShots, frameComponents, points, sources, projects } from '../db/schema.js';
import { authenticate } from '../middleware/auth.js';
import { generateActionVideo, getActionVideos, deleteActionVideo } from '../services/action-video.js';

/** Verify a source belongs to the authenticated user. */
async function verifySourceOwnership(sourceId: string, userId: string): Promise<boolean> {
  const [source] = await db
    .select({ projectId: sources.projectId })
    .from(sources)
    .where(eq(sources.id, sourceId))
    .limit(1);
  if (!source) return false;

  const [project] = await db
    .select({ id: projects.id })
    .from(projects)
    .where(and(eq(projects.id, source.projectId), eq(projects.userId, userId)))
    .limit(1);
  return !!project;
}

export async function actionVideoRoutes(app: FastifyInstance): Promise<void> {
  app.addHook('preHandler', authenticate);

  // ── POST /action-videos/generate ─────────────────────────────────────────
  app.post<{
    Body: { frameComponentId: string; beatShotId?: string; model?: string };
  }>(
    '/action-videos/generate',
    async (request, reply) => {
      const { frameComponentId, beatShotId, model } = request.body as {
        frameComponentId: string;
        beatShotId?: string;
        model?: string;
      };

      if (!frameComponentId) {
        return reply.status(400).send({ success: false, error: 'frameComponentId is required' });
      }

      // Resolve frameComponent → point → source for ownership check
      const [fc] = await db
        .select({
          id: frameComponents.id,
          componentType: frameComponents.componentType,
          content: frameComponents.content,
          framePointId: frameComponents.framePointId,
        })
        .from(frameComponents)
        .where(eq(frameComponents.id, frameComponentId))
        .limit(1);

      if (!fc) {
        return reply.status(404).send({ success: false, error: 'Frame component not found' });
      }

      if (fc.componentType !== 'action') {
        return reply
          .status(400)
          .send({ success: false, error: 'Frame component must be of type "action"' });
      }

      if (!fc.content) {
        return reply.status(400).send({ success: false, error: 'Action component has no content' });
      }

      // Trace ownership: frameComponent → point → source → project → user
      const [pt] = await db
        .select({ sourceId: points.sourceId })
        .from(points)
        .where(eq(points.id, fc.framePointId))
        .limit(1);

      if (!pt || !(await verifySourceOwnership(pt.sourceId, request.jwtUser.id))) {
        return reply.status(404).send({ success: false, error: 'Frame component not found' });
      }

      // Optionally resolve beatShot reference image URL
      let beatShotImageUrl: string | undefined;
      if (beatShotId) {
        const [shot] = await db
          .select({ imageUrl: beatShots.imageUrl, sourceId: beatShots.sourceId })
          .from(beatShots)
          .where(eq(beatShots.id, beatShotId))
          .limit(1);

        if (!shot) {
          return reply.status(404).send({ success: false, error: 'Beat shot not found' });
        }
        if (!(await verifySourceOwnership(shot.sourceId, request.jwtUser.id))) {
          return reply.status(403).send({ success: false, error: 'Access denied' });
        }
        beatShotImageUrl = shot.imageUrl ?? undefined;
      }

      try {
        const result = await generateActionVideo(
          frameComponentId,
          fc.content,
          beatShotImageUrl,
          beatShotId,
          model,
        );
        return reply.send({ success: true, data: result });
      } catch (err) {
        request.log.error(err, 'Action video generation failed');
        return reply.status(500).send({
          success: false,
          error: err instanceof Error ? err.message : 'Generation failed',
        });
      }
    },
  );

  // ── GET /action-videos/:frameComponentId ─────────────────────────────────
  app.get<{ Params: { frameComponentId: string } }>(
    '/action-videos/:frameComponentId',
    async (request, reply) => {
      const videos = await getActionVideos(request.params.frameComponentId);
      return reply.send({ success: true, data: videos });
    },
  );

  // ── DELETE /action-videos/:id ─────────────────────────────────────────────
  app.delete<{ Params: { id: string } }>(
    '/action-videos/:id',
    async (request, reply) => {
      const [row] = await db
        .select({ frameComponentId: actionVideos.frameComponentId })
        .from(actionVideos)
        .where(eq(actionVideos.id, request.params.id))
        .limit(1);

      if (!row) {
        return reply.status(404).send({ success: false, error: 'Action video not found' });
      }

      // Trace ownership through frameComponent → point → source
      const [fc] = await db
        .select({ framePointId: frameComponents.framePointId })
        .from(frameComponents)
        .where(eq(frameComponents.id, row.frameComponentId))
        .limit(1);

      if (fc) {
        const [pt] = await db
          .select({ sourceId: points.sourceId })
          .from(points)
          .where(eq(points.id, fc.framePointId))
          .limit(1);

        if (pt && !(await verifySourceOwnership(pt.sourceId, request.jwtUser.id))) {
          return reply.status(403).send({ success: false, error: 'Access denied' });
        }
      }

      await deleteActionVideo(request.params.id);
      return reply.send({ success: true });
    },
  );
}
