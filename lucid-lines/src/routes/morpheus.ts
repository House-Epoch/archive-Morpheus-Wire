/**
 * Morpheus LLM Writer Routes
 *
 * REST endpoints for the 4 Morpheus generation strategies + a debug context
 * preview endpoint. All routes require authentication.
 */

import type { FastifyInstance } from 'fastify';
import { eq, and } from 'drizzle-orm';
import { z } from 'zod';
import { db } from '../db/index.js';
import { points, sources, projects } from '../db/schema.js';
import { authenticate } from '../middleware/auth.js';
import {
  generateCP2Outline,
  generateCP1Sequential,
  generateGP1Parallel,
  generateGP2Edit,
  buildMorpheusContext,
} from '../services/morpheus.js';

// ─── Request schemas ──────────────────────────────────────────────────────────

const cp2OutlineSchema = z.object({
  sourceId: z.string().uuid(),
});

const cp1SequentialSchema = z.object({
  cp2PointId: z.string().uuid(),
});

const gp1ParallelSchema = z.object({
  cp1PointId: z.string().uuid(),
});

const gp2EditSchema = z.object({
  gp2PointId: z.string().uuid(),
  instruction: z.string().min(1).max(2000),
});

// ─── Access helpers ───────────────────────────────────────────────────────────

async function verifySourceAccess(sourceId: string, userId: string): Promise<boolean> {
  const result = await db
    .select({ id: sources.id })
    .from(sources)
    .innerJoin(projects, eq(sources.projectId, projects.id))
    .where(and(eq(sources.id, sourceId), eq(projects.userId, userId)))
    .limit(1);
  return result.length > 0;
}

async function getSourceIdForPoint(pointId: string): Promise<string | null> {
  const [pt] = await db
    .select({ sourceId: points.sourceId })
    .from(points)
    .where(eq(points.id, pointId))
    .limit(1);
  return pt?.sourceId ?? null;
}

// ─── Route registration ───────────────────────────────────────────────────────

export async function morpheusRoutes(app: FastifyInstance): Promise<void> {
  app.addHook('preHandler', authenticate);

  /**
   * POST /morpheus/generate/cp2-outline
   * Body: { sourceId: string }
   * Reads the CP3 root summary + world context, generates CP2 structural outlines.
   */
  app.post('/morpheus/generate/cp2-outline', async (request, reply) => {
    const parsed = cp2OutlineSchema.safeParse(request.body);
    if (!parsed.success) {
      return reply.status(400).send({
        success: false,
        error: parsed.error.issues.map((i) => i.message).join(', '),
      });
    }

    const { sourceId } = parsed.data;

    if (!(await verifySourceAccess(sourceId, request.jwtUser.id))) {
      return reply.status(404).send({ success: false, error: 'Source not found' });
    }

    try {
      const outlines = await generateCP2Outline(sourceId);
      return reply.send({ success: true, data: { outlines } });
    } catch (error) {
      request.log.error(error);
      return reply.status(500).send({
        success: false,
        error: error instanceof Error ? error.message : 'Generation failed',
      });
    }
  });

  /**
   * POST /morpheus/generate/cp1-sequential
   * Body: { cp2PointId: string }
   * Sequentially generates CP1 outlines for a CP2 container with rolling context.
   */
  app.post('/morpheus/generate/cp1-sequential', async (request, reply) => {
    const parsed = cp1SequentialSchema.safeParse(request.body);
    if (!parsed.success) {
      return reply.status(400).send({
        success: false,
        error: parsed.error.issues.map((i) => i.message).join(', '),
      });
    }

    const { cp2PointId } = parsed.data;
    const sourceId = await getSourceIdForPoint(cp2PointId);

    if (!sourceId || !(await verifySourceAccess(sourceId, request.jwtUser.id))) {
      return reply.status(404).send({ success: false, error: 'Point not found' });
    }

    try {
      const outlines = await generateCP1Sequential(cp2PointId);
      return reply.send({ success: true, data: { outlines } });
    } catch (error) {
      request.log.error(error);
      return reply.status(500).send({
        success: false,
        error: error instanceof Error ? error.message : 'Generation failed',
      });
    }
  });

  /**
   * POST /morpheus/generate/gp1-parallel
   * Body: { cp1PointId: string }
   * Generates GP1 scene headings in parallel calls, each with the full breadcrumb chain.
   */
  app.post('/morpheus/generate/gp1-parallel', async (request, reply) => {
    const parsed = gp1ParallelSchema.safeParse(request.body);
    if (!parsed.success) {
      return reply.status(400).send({
        success: false,
        error: parsed.error.issues.map((i) => i.message).join(', '),
      });
    }

    const { cp1PointId } = parsed.data;
    const sourceId = await getSourceIdForPoint(cp1PointId);

    if (!sourceId || !(await verifySourceAccess(sourceId, request.jwtUser.id))) {
      return reply.status(404).send({ success: false, error: 'Point not found' });
    }

    try {
      const outlines = await generateGP1Parallel(cp1PointId);
      return reply.send({ success: true, data: { outlines } });
    } catch (error) {
      request.log.error(error);
      return reply.status(500).send({
        success: false,
        error: error instanceof Error ? error.message : 'Generation failed',
      });
    }
  });

  /**
   * POST /morpheus/generate/gp2-edit
   * Body: { gp2PointId: string, instruction: string }
   * Applies a user instruction to a GP2 beat with full breadcrumb + sibling context.
   */
  app.post('/morpheus/generate/gp2-edit', async (request, reply) => {
    const parsed = gp2EditSchema.safeParse(request.body);
    if (!parsed.success) {
      return reply.status(400).send({
        success: false,
        error: parsed.error.issues.map((i) => i.message).join(', '),
      });
    }

    const { gp2PointId, instruction } = parsed.data;
    const sourceId = await getSourceIdForPoint(gp2PointId);

    if (!sourceId || !(await verifySourceAccess(sourceId, request.jwtUser.id))) {
      return reply.status(404).send({ success: false, error: 'Point not found' });
    }

    try {
      const result = await generateGP2Edit(gp2PointId, instruction);
      return reply.send({ success: true, data: result });
    } catch (error) {
      request.log.error(error);
      return reply.status(500).send({
        success: false,
        error: error instanceof Error ? error.message : 'Generation failed',
      });
    }
  });

  /**
   * GET /morpheus/context/:pointId
   * Preview the full context chain Morpheus would use for a given point.
   * Debug endpoint — returns ancestors, world XML, and self.
   */
  app.get<{ Params: { pointId: string } }>(
    '/morpheus/context/:pointId',
    async (request, reply) => {
      const { pointId } = request.params;
      const sourceId = await getSourceIdForPoint(pointId);

      if (!sourceId || !(await verifySourceAccess(sourceId, request.jwtUser.id))) {
        return reply.status(404).send({ success: false, error: 'Point not found' });
      }

      try {
        const context = await buildMorpheusContext(pointId);
        return reply.send({ success: true, data: context });
      } catch (error) {
        request.log.error(error);
        return reply.status(500).send({
          success: false,
          error: error instanceof Error ? error.message : 'Failed to build context',
        });
      }
    },
  );
}
