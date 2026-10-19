/**
 * Board Generation Routes
 *
 * POST /api/projects/:projectId/boards/generate          — submit board generation job
 * GET  /api/projects/:projectId/boards/runs/:runId        — poll board run status
 * GET  /api/projects/:projectId/boards/runs               — list board runs for project
 * POST /api/projects/:projectId/boards/points/:pointId/regenerate — regenerate single frame
 * GET  /api/projects/:projectId/boards/frames             — list frames with images
 * POST /api/projects/:projectId/boards/export             — submit board export job
 * GET  /api/projects/:projectId/boards/export/:jobId/status — poll export job status
 */

import type { FastifyInstance } from 'fastify';
import { eq, and, desc, isNotNull, or } from 'drizzle-orm';
import { z } from 'zod';
import { db } from '../db/index.js';
import { projects, points, sources, boardRuns, jobs } from '../db/schema.js';
import { authenticate } from '../middleware/auth.js';
import { getBoardQueue } from '../jobs/board-worker.js';
import { exportBoards } from '../services/board-export.js';

/** Verify the project belongs to the authenticated user. Returns project or null. */
async function verifyProjectOwnership(
  projectId: string,
  userId: string,
): Promise<{ id: string } | null> {
  const [project] = await db
    .select({ id: projects.id })
    .from(projects)
    .where(and(eq(projects.id, projectId), eq(projects.userId, userId)))
    .limit(1);
  return project ?? null;
}

const generateSchema = z.object({
  sourceId: z.string().uuid(),
  model: z.enum(['flux_2_pro', 'nano_banana_2']),
  mode: z.enum(['draft', 'final']),
  pointFilter: z.array(z.string().uuid()).optional(),
  aspectRatio: z.string().optional(),
});

const regenerateSchema = z.object({
  model: z.enum(['flux_2_pro', 'nano_banana_2']),
});

export async function boardRoutes(app: FastifyInstance): Promise<void> {
  app.addHook('preHandler', authenticate);

  // ── POST /projects/:projectId/boards/generate ─────────────────────
  app.post<{ Params: { projectId: string } }>(
    '/projects/:projectId/boards/generate',
    async (request, reply) => {
      const { projectId } = request.params;

      const project = await verifyProjectOwnership(projectId, request.jwtUser.id);
      if (!project) {
        return reply.status(404).send({ success: false, error: 'Project not found' });
      }

      const parsed = generateSchema.safeParse(request.body);
      if (!parsed.success) {
        return reply.status(400).send({
          success: false,
          error: parsed.error.issues.map((i) => i.message).join(', '),
        });
      }

      const { sourceId, model, mode, pointFilter, aspectRatio } = parsed.data;

      // Verify source belongs to this project
      const [source] = await db
        .select({ id: sources.id })
        .from(sources)
        .where(and(eq(sources.id, sourceId), eq(sources.projectId, projectId)))
        .limit(1);

      if (!source) {
        return reply.status(404).send({ success: false, error: 'Source not found in this project' });
      }

      // Create board_runs record
      const [run] = await db
        .insert(boardRuns)
        .values({
          projectId,
          sourceId,
          model,
          mode,
          status: 'pending',
          totalFrames: 0,
          completedFrames: 0,
          failedFrames: 0,
          config: { aspectRatio, pointFilter },
        })
        .returning();

      // Submit job to BullMQ
      const queue = getBoardQueue();
      await queue.add('board-run', {
        runId: run.id,
        projectId,
        sourceId,
        model,
        mode,
        pointFilter,
        aspectRatio,
      });

      return reply.status(202).send({
        success: true,
        data: { runId: run.id, status: 'pending' },
      });
    },
  );

  // ── GET /projects/:projectId/boards/runs/:runId ───────────────────
  app.get<{ Params: { projectId: string; runId: string } }>(
    '/projects/:projectId/boards/runs/:runId',
    async (request, reply) => {
      const { projectId, runId } = request.params;

      const project = await verifyProjectOwnership(projectId, request.jwtUser.id);
      if (!project) {
        return reply.status(404).send({ success: false, error: 'Project not found' });
      }

      const [run] = await db
        .select()
        .from(boardRuns)
        .where(and(eq(boardRuns.id, runId), eq(boardRuns.projectId, projectId)))
        .limit(1);

      if (!run) {
        return reply.status(404).send({ success: false, error: 'Board run not found' });
      }

      return reply.send({ success: true, data: run });
    },
  );

  // ── GET /projects/:projectId/boards/runs ──────────────────────────
  app.get<{ Params: { projectId: string } }>(
    '/projects/:projectId/boards/runs',
    async (request, reply) => {
      const { projectId } = request.params;

      const project = await verifyProjectOwnership(projectId, request.jwtUser.id);
      if (!project) {
        return reply.status(404).send({ success: false, error: 'Project not found' });
      }

      const runs = await db
        .select()
        .from(boardRuns)
        .where(eq(boardRuns.projectId, projectId))
        .orderBy(desc(boardRuns.createdAt));

      return reply.send({ success: true, data: runs });
    },
  );

  // ── POST /projects/:projectId/boards/points/:pointId/regenerate ───
  app.post<{ Params: { projectId: string; pointId: string } }>(
    '/projects/:projectId/boards/points/:pointId/regenerate',
    async (request, reply) => {
      const { projectId, pointId } = request.params;

      const project = await verifyProjectOwnership(projectId, request.jwtUser.id);
      if (!project) {
        return reply.status(404).send({ success: false, error: 'Project not found' });
      }

      const parsed = regenerateSchema.safeParse(request.body);
      if (!parsed.success) {
        return reply.status(400).send({
          success: false,
          error: parsed.error.issues.map((i) => i.message).join(', '),
        });
      }

      // Verify point belongs to a source in this project
      const [point] = await db
        .select({ id: points.id, sourceId: points.sourceId })
        .from(points)
        .where(eq(points.id, pointId))
        .limit(1);

      if (!point) {
        return reply.status(404).send({ success: false, error: 'Point not found' });
      }

      const [source] = await db
        .select({ id: sources.id })
        .from(sources)
        .where(and(eq(sources.id, point.sourceId), eq(sources.projectId, projectId)))
        .limit(1);

      if (!source) {
        return reply.status(404).send({ success: false, error: 'Point not found in this project' });
      }

      // Submit single-frame regeneration job
      const queue = getBoardQueue();
      await queue.add('board-frame-regen', {
        projectId,
        sourceId: point.sourceId,
        pointId,
        model: parsed.data.model,
      });

      return reply.send({ success: true });
    },
  );

  // ── GET /projects/:projectId/boards/frames ────────────────────────
  app.get<{
    Params: { projectId: string };
    Querystring: { sourceId: string };
  }>(
    '/projects/:projectId/boards/frames',
    async (request, reply) => {
      const { projectId } = request.params;
      const { sourceId } = request.query;

      if (!sourceId) {
        return reply.status(400).send({ success: false, error: 'sourceId query parameter required' });
      }

      const project = await verifyProjectOwnership(projectId, request.jwtUser.id);
      if (!project) {
        return reply.status(404).send({ success: false, error: 'Project not found' });
      }

      // Verify source belongs to project
      const [source] = await db
        .select({ id: sources.id })
        .from(sources)
        .where(and(eq(sources.id, sourceId), eq(sources.projectId, projectId)))
        .limit(1);

      if (!source) {
        return reply.status(404).send({ success: false, error: 'Source not found in this project' });
      }

      // Return points that have board or draft images
      const frames = await db
        .select({
          id: points.id,
          title: points.title,
          ordinal: points.ordinal,
          pointType: points.pointType,
          grainLevel: points.grainLevel,
          boardImageUrl: points.boardImageUrl,
          draftImageUrl: points.draftImageUrl,
        })
        .from(points)
        .where(
          and(
            eq(points.sourceId, sourceId),
            or(isNotNull(points.boardImageUrl), isNotNull(points.draftImageUrl)),
          ),
        )
        .orderBy(points.ordinal);

      return reply.send({ success: true, data: frames });
    },
  );

  // ── POST /projects/:projectId/boards/export ─────────────────────────
  const exportSchema = z.object({
    sourceId: z.string().uuid(),
    format: z.enum(['webp', 'png_zip', 'jpeg_zip', 'pdf', 'mp4']),
    resolution: z.enum(['480p', '720p', '1080p', '4k']).default('1080p'),
    quality: z.enum(['low', 'medium', 'high']).default('medium'),
    aspectRatio: z.enum(['16:9', '9:16', '1:1', '4:5']).default('16:9'),
  });

  app.post<{ Params: { projectId: string } }>(
    '/projects/:projectId/boards/export',
    async (request, reply) => {
      const { projectId } = request.params;

      const project = await verifyProjectOwnership(projectId, request.jwtUser.id);
      if (!project) {
        return reply.status(404).send({ success: false, error: 'Project not found' });
      }

      const parsed = exportSchema.safeParse(request.body);
      if (!parsed.success) {
        return reply.status(400).send({
          success: false,
          error: parsed.error.issues.map((i) => i.message).join(', '),
        });
      }

      const { sourceId, format, resolution, quality, aspectRatio } = parsed.data;

      // Verify source belongs to this project
      const [source] = await db
        .select({ id: sources.id })
        .from(sources)
        .where(and(eq(sources.id, sourceId), eq(sources.projectId, projectId)))
        .limit(1);

      if (!source) {
        return reply.status(404).send({ success: false, error: 'Source not found in this project' });
      }

      const exportConfig = { sourceId, format, resolution, quality, aspectRatio };

      // For single-image formats, run inline and return URL directly
      if (format === 'webp') {
        const result = await exportBoards(sourceId, { format, resolution, quality, aspectRatio });
        return reply.send({ success: true, data: { url: result.url } });
      }

      // For heavy exports (zip, pdf, mp4), run async via BullMQ
      const [job] = await db
        .insert(jobs)
        .values({
          projectId,
          jobType: 'board-export',
          status: 'pending',
          result: { config: exportConfig },
        })
        .returning();

      const queue = getBoardQueue();
      await queue.add('board-export', {
        jobId: job.id,
        projectId,
        ...exportConfig,
      });

      return reply.status(202).send({
        success: true,
        data: { jobId: job.id, status: 'processing' },
      });
    },
  );

  // ── GET /projects/:projectId/boards/export/:jobId/status ────────────
  app.get<{ Params: { projectId: string; jobId: string } }>(
    '/projects/:projectId/boards/export/:jobId/status',
    async (request, reply) => {
      const { projectId, jobId } = request.params;

      const project = await verifyProjectOwnership(projectId, request.jwtUser.id);
      if (!project) {
        return reply.status(404).send({ success: false, error: 'Project not found' });
      }

      const [job] = await db
        .select()
        .from(jobs)
        .where(
          and(
            eq(jobs.id, jobId),
            eq(jobs.projectId, projectId),
            eq(jobs.jobType, 'board-export'),
          ),
        )
        .limit(1);

      if (!job) {
        return reply.status(404).send({ success: false, error: 'Export job not found' });
      }

      const result = job.result as Record<string, unknown> | null;

      return reply.send({
        success: true,
        data: {
          jobId: job.id,
          status: job.status,
          url: result?.url ?? null,
          error: job.error,
        },
      });
    },
  );
}
