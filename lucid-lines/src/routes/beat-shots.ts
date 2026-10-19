/**
 * Beat Shot Routes — ◈SBD-BS
 *
 * POST   /sources/:id/beats/:beatId/generate-shot  — trigger on-demand beat shot generation
 * GET    /beat-shots/:pointId                       — list beat shots for a GP2 beat
 * DELETE /beat-shots/:id                            — remove a beat shot record
 */

import type { FastifyInstance } from 'fastify';
import { and, eq } from 'drizzle-orm';
import { db } from '../db/index.js';
import { beatShots, sources, projects, points } from '../db/schema.js';
import { authenticate } from '../middleware/auth.js';
import { generateBeatShot, getBeatShot, deleteBeatShot } from '../services/beat-shot.js';
import { analyzeGeneratedImage } from '../services/image-qa.js';
import { runPromptTest, type PromptTestParams } from '../services/prompt-test-harness.js';

/** Verify the source belongs to the authenticated user. */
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

export async function beatShotRoutes(app: FastifyInstance): Promise<void> {
  app.addHook('preHandler', authenticate);

  // ── POST /sources/:id/beats/:beatId/generate-shot ────────────────────
  app.post<{
    Params: { id: string; beatId: string };
    Body: { prompt: string; model?: string };
  }>(
    '/sources/:id/beats/:beatId/generate-shot',
    async (request, reply) => {
      const sourceId = request.params.id;
      const pointId = request.params.beatId;
      const { prompt, model } = request.body as { prompt: string; model?: string };

      if (!prompt) {
        return reply.status(400).send({ success: false, error: 'prompt is required' });
      }

      if (!(await verifySourceOwnership(sourceId, request.jwtUser.id))) {
        return reply.status(404).send({ success: false, error: 'Source not found' });
      }

      // Confirm the beat point belongs to this source
      const [point] = await db
        .select({ id: points.id })
        .from(points)
        .where(and(eq(points.id, pointId), eq(points.sourceId, sourceId)))
        .limit(1);

      if (!point) {
        return reply.status(404).send({ success: false, error: 'Beat not found' });
      }

      try {
        const result = await generateBeatShot(pointId, sourceId, prompt, model);
        return reply.send({ success: true, data: result });
      } catch (err) {
        request.log.error(err, 'Beat shot generation failed');
        return reply.status(500).send({
          success: false,
          error: err instanceof Error ? err.message : 'Generation failed',
        });
      }
    },
  );

  // ── GET /beat-shots/:pointId ─────────────────────────────────────────
  app.get<{ Params: { pointId: string } }>(
    '/beat-shots/:pointId',
    async (request, reply) => {
      const shots = await getBeatShot(request.params.pointId);
      return reply.send({ success: true, data: shots });
    },
  );

  // ── DELETE /beat-shots/:id ───────────────────────────────────────────
  app.delete<{ Params: { id: string } }>(
    '/beat-shots/:id',
    async (request, reply) => {
      const [row] = await db
        .select()
        .from(beatShots)
        .where(eq(beatShots.id, request.params.id))
        .limit(1);

      if (!row) {
        return reply.status(404).send({ success: false, error: 'Beat shot not found' });
      }

      if (!(await verifySourceOwnership(row.sourceId, request.jwtUser.id))) {
        return reply.status(403).send({ success: false, error: 'Access denied' });
      }

      await deleteBeatShot(row.id);
      return reply.send({ success: true });
    },
  );

  // ── POST /beat-shots/:id/analyze — on-demand QA analysis ────────────────
  app.post<{ Params: { id: string } }>(
    '/beat-shots/:id/analyze',
    async (request, reply) => {
      const [shot] = await db
        .select()
        .from(beatShots)
        .where(eq(beatShots.id, request.params.id))
        .limit(1);

      if (!shot) {
        return reply.status(404).send({ success: false, error: 'Beat shot not found' });
      }

      if (!(await verifySourceOwnership(shot.sourceId, request.jwtUser.id))) {
        return reply.status(403).send({ success: false, error: 'Access denied' });
      }

      if (!shot.imageUrl) {
        return reply.status(400).send({ success: false, error: 'Beat shot has no image to analyze' });
      }

      try {
        const qaResult = await analyzeGeneratedImage({
          imageUrl: shot.imageUrl,
          prompt: shot.prompt ?? '',
          beatShotId: shot.id,
          model: shot.modelId ?? 'unknown',
        });

        await db
          .update(beatShots)
          .set({ qaResult })
          .where(eq(beatShots.id, shot.id));

        return reply.send({ success: true, data: qaResult });
      } catch (err) {
        request.log.error(err, 'QA analysis failed');
        return reply.status(500).send({
          success: false,
          error: err instanceof Error ? err.message : 'Analysis failed',
        });
      }
    },
  );

  // ── POST /beat-shots/test-prompt-modes ───────────────────────────────────
  // Dual prompt test harness (◈OUI-20): generates two beat shots for a given
  // point using nano-banana-2, comparing NL vs glyph-context prompt modes,
  // and returns a PromptTestResult with QA scores, winner, and a report path.
  app.post<{ Body: PromptTestParams }>(
    '/beat-shots/test-prompt-modes',
    async (request, reply) => {
      const { pointId, sourceId, projectType } = request.body as PromptTestParams;

      if (!pointId || !sourceId || !projectType) {
        return reply.status(400).send({
          success: false,
          error: 'pointId, sourceId, and projectType are required',
        });
      }

      if (!(await verifySourceOwnership(sourceId, request.jwtUser.id))) {
        return reply.status(404).send({ success: false, error: 'Source not found' });
      }

      // Confirm the point belongs to this source
      const [point] = await db
        .select({ id: points.id })
        .from(points)
        .where(and(eq(points.id, pointId), eq(points.sourceId, sourceId)))
        .limit(1);

      if (!point) {
        return reply.status(404).send({ success: false, error: 'Point not found' });
      }

      try {
        const result = await runPromptTest({ pointId, sourceId, projectType });
        return reply.send({ success: true, data: result });
      } catch (err) {
        request.log.error(err, 'Prompt test harness failed');
        return reply.status(500).send({
          success: false,
          error: err instanceof Error ? err.message : 'Prompt test failed',
        });
      }
    },
  );
}
