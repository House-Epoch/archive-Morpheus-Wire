/**
 * Frame Cut Routes — ◈SBD-FC
 *
 * POST   /frame-cuts/generate        — generate a camera-angle cut of a beat shot
 * GET    /frame-cuts/:beatShotId     — list all frame cuts for a beat shot
 * DELETE /frame-cuts/:id             — remove a frame cut record
 */

import type { FastifyInstance } from 'fastify';
import { eq } from 'drizzle-orm';
import { db } from '../db/index.js';
import { frameCuts, beatShots, sources, projects } from '../db/schema.js';
import { authenticate } from '../middleware/auth.js';
import { generateFrameCut, getFrameCuts, deleteFrameCut } from '../services/frame-cuts.js';

/** Verify the beat shot's source belongs to the authenticated user. */
async function verifyBeatShotOwnership(beatShotId: string, userId: string): Promise<boolean> {
  const [beatShot] = await db
    .select({ sourceId: beatShots.sourceId })
    .from(beatShots)
    .where(eq(beatShots.id, beatShotId))
    .limit(1);
  if (!beatShot) return false;

  const [source] = await db
    .select({ projectId: sources.projectId })
    .from(sources)
    .where(eq(sources.id, beatShot.sourceId))
    .limit(1);
  if (!source) return false;

  const [project] = await db
    .select({ id: projects.id })
    .from(projects)
    .where(eq(projects.id, source.projectId))
    .limit(1);

  return !!project && (project as { id: string; userId?: string } & typeof project).userId === userId;
}

export async function frameCutRoutes(app: FastifyInstance): Promise<void> {
  app.addHook('preHandler', authenticate);

  // ── POST /frame-cuts/generate ─────────────────────────────────────────
  app.post<{
    Body: {
      beatShotId: string;
      framePointId?: string;
      cameraDirection: string;
      model?: string;
    };
  }>(
    '/frame-cuts/generate',
    async (request, reply) => {
      const { beatShotId, framePointId, cameraDirection, model } =
        request.body as {
          beatShotId: string;
          framePointId?: string;
          cameraDirection: string;
          model?: string;
        };

      if (!beatShotId || !cameraDirection) {
        return reply.status(400).send({
          success: false,
          error: 'beatShotId and cameraDirection are required',
        });
      }

      if (!(await verifyBeatShotOwnership(beatShotId, request.jwtUser.id))) {
        return reply.status(404).send({ success: false, error: 'Beat shot not found' });
      }

      try {
        const result = await generateFrameCut(
          beatShotId,
          framePointId ?? null,
          cameraDirection,
          model,
        );
        return reply.send({ success: true, data: result });
      } catch (err) {
        request.log.error(err, 'Frame cut generation failed');
        return reply.status(500).send({
          success: false,
          error: err instanceof Error ? err.message : 'Generation failed',
        });
      }
    },
  );

  // ── GET /frame-cuts/:beatShotId ───────────────────────────────────────
  app.get<{ Params: { beatShotId: string } }>(
    '/frame-cuts/:beatShotId',
    async (request, reply) => {
      const cuts = await getFrameCuts(request.params.beatShotId);
      return reply.send({ success: true, data: cuts });
    },
  );

  // ── DELETE /frame-cuts/:id ────────────────────────────────────────────
  app.delete<{ Params: { id: string } }>(
    '/frame-cuts/:id',
    async (request, reply) => {
      const [row] = await db
        .select({ id: frameCuts.id, beatShotId: frameCuts.beatShotId })
        .from(frameCuts)
        .where(eq(frameCuts.id, request.params.id))
        .limit(1);

      if (!row) {
        return reply.status(404).send({ success: false, error: 'Frame cut not found' });
      }

      if (!(await verifyBeatShotOwnership(row.beatShotId, request.jwtUser.id))) {
        return reply.status(403).send({ success: false, error: 'Access denied' });
      }

      await deleteFrameCut(row.id);
      return reply.send({ success: true });
    },
  );
}
