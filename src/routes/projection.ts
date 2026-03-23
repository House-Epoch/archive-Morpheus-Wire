/**
 * PROJECTION ROUTES (Master Spec §26 — World Projection Loop)
 *
 * POST /projection/run           — trigger all projection analyses for a source
 * GET  /projection/results/:sid  — return projection results for a source
 * PATCH /projection/dismiss/:id  — dismiss a projection result
 * PATCH /projection/accept/:id   — convert suggested block to outline
 */

import type { FastifyInstance } from 'fastify';
import { eq, and } from 'drizzle-orm';
import { db } from '../db/index.js';
import { sources, projects, outlineBlocks } from '../db/schema.js';
import { projectionResults } from '../db/schema-v2.js';
import { authenticate } from '../middleware/auth.js';
import { runStoryProjection } from '../services/story-projection.js';
import { runOutlineSeeding, acceptSuggestedBlock, dismissProjectionResult } from '../services/outline-seeding.js';
import { runWorldResynthesis } from '../services/world-resynthesis.js';
import { runEntityArcInference } from '../services/entity-arc-inference.js';

// ── Helpers ──────────────────────────────────────────────────

async function verifySourceAccess(sourceId: string, userId: string): Promise<boolean> {
  const result = await db
    .select({ id: sources.id })
    .from(sources)
    .innerJoin(projects, eq(sources.projectId, projects.id))
    .where(and(eq(sources.id, sourceId), eq(projects.userId, userId)))
    .limit(1);
  return result.length > 0;
}

// ── Routes ───────────────────────────────────────────────────

export async function projectionRoutes(app: FastifyInstance): Promise<void> {
  app.addHook('preHandler', authenticate);

  // ─── POST /projection/run ──────────────────────────────────
  // Triggers full projection analysis pipeline for a source:
  //   1. Story projection (SQL gap/pacing analysis)
  //   2. Outline seeding (LLM-generated suggestions for gaps)
  //   3. World resynthesis (diff-aware world param update)
  //   4. Entity arc inference (character arc detection)

  app.post<{
    Body: { sourceId: string };
  }>('/projection/run', async (request, reply) => {
    const { sourceId } = request.body;

    if (!sourceId) {
      return reply.status(400).send({ success: false, error: 'sourceId is required' });
    }

    if (!(await verifySourceAccess(sourceId, request.jwtUser.id))) {
      return reply.status(404).send({ success: false, error: 'Source not found' });
    }

    try {
      // Run all analyses in parallel where possible
      const [projectionResult, worldResult, arcResult] = await Promise.all([
        runStoryProjection(sourceId),
        runWorldResynthesis(sourceId),
        runEntityArcInference(sourceId),
      ]);

      // Outline seeding depends on projection results being written first
      const seedingResult = await runOutlineSeeding(sourceId);

      return reply.send({
        success: true,
        data: {
          projection: projectionResult,
          seeding: seedingResult,
          world: worldResult,
          arcs: arcResult,
        },
      });
    } catch (err: any) {
      app.log.error(err, '[Projection] Run failed');
      return reply.status(500).send({
        success: false,
        error: err.message || 'Projection analysis failed',
      });
    }
  });

  // ─── GET /projection/results/:sourceId ─────────────────────
  // Returns all non-dismissed projection results for a source.

  app.get<{
    Params: { sourceId: string };
  }>('/projection/results/:sourceId', async (request, reply) => {
    const { sourceId } = request.params;

    if (!(await verifySourceAccess(sourceId, request.jwtUser.id))) {
      return reply.status(404).send({ success: false, error: 'Source not found' });
    }

    const results = await db
      .select()
      .from(projectionResults)
      .where(
        and(
          eq(projectionResults.sourceId, sourceId),
          eq(projectionResults.isDismissed, false),
        ),
      );

    return reply.send({ success: true, data: results });
  });

  // ─── PATCH /projection/dismiss/:id ─────────────────────────
  // Dismiss a projection result and delete its seeded block.

  app.patch<{
    Params: { id: string };
  }>('/projection/dismiss/:id', async (request, reply) => {
    const { id } = request.params;

    // Verify the result exists and user has access
    const [result] = await db
      .select({
        id: projectionResults.id,
        sourceId: projectionResults.sourceId,
      })
      .from(projectionResults)
      .where(eq(projectionResults.id, id))
      .limit(1);

    if (!result) {
      return reply.status(404).send({ success: false, error: 'Projection result not found' });
    }

    if (!(await verifySourceAccess(result.sourceId, request.jwtUser.id))) {
      return reply.status(404).send({ success: false, error: 'Source not found' });
    }

    try {
      await dismissProjectionResult(id);
      return reply.send({ success: true });
    } catch (err: any) {
      app.log.error(err, '[Projection] Dismiss failed');
      return reply.status(500).send({ success: false, error: err.message });
    }
  });

  // ─── PATCH /projection/accept/:id ──────────────────────────
  // Accept a suggested outline block — converts to regular outline.

  app.patch<{
    Params: { id: string };
  }>('/projection/accept/:id', async (request, reply) => {
    const { id } = request.params;

    // Verify the block exists and is in 'suggested' status
    const [block] = await db
      .select({
        id: outlineBlocks.id,
        sourceId: outlineBlocks.sourceId,
        status: outlineBlocks.status,
      })
      .from(outlineBlocks)
      .where(eq(outlineBlocks.id, id))
      .limit(1);

    if (!block) {
      return reply.status(404).send({ success: false, error: 'Outline block not found' });
    }

    if (block.status !== 'suggested') {
      return reply.status(400).send({ success: false, error: 'Block is not in suggested status' });
    }

    if (!(await verifySourceAccess(block.sourceId, request.jwtUser.id))) {
      return reply.status(404).send({ success: false, error: 'Source not found' });
    }

    try {
      await acceptSuggestedBlock(id);
      return reply.send({ success: true });
    } catch (err: any) {
      app.log.error(err, '[Projection] Accept failed');
      return reply.status(500).send({ success: false, error: err.message });
    }
  });
}
