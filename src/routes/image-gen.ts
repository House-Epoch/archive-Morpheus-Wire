/**
 * Image Generation Routes
 *
 * POST /api/entities/:id/generate-portrait  — entity portrait via glyph prompt
 * POST /api/points/:id/generate-frame       — scene frame with ref stacking
 * POST /api/projects/:id/generate-cover      — cinematic project cover
 */

import type { FastifyInstance } from 'fastify';
import { eq, and } from 'drizzle-orm';
import { db } from '../db/index.js';
import { entities, points, projects, sources } from '../db/schema.js';
import { authenticate } from '../middleware/auth.js';
import {
  generateEntityPortrait,
  generateSceneFrame,
  generateProjectCover,
} from '../services/image-generator.js';
import {
  set_reference_model,
  get_reference_model,
  REFERENCE_MODELS,
} from '../services/replicate.js';

export async function imageGenRoutes(app: FastifyInstance): Promise<void> {
  app.addHook('preHandler', authenticate);

  // ── POST /entities/:id/generate-portrait ────────────────────────
  app.post<{ Params: { id: string } }>(
    '/entities/:id/generate-portrait',
    async (request, reply) => {
      const entityId = request.params.id;

      // Load entity and verify ownership (skip noise/rejected entities)
      const [entity] = await db
        .select({ id: entities.id, sourceId: entities.sourceId, isNoise: entities.isNoise })
        .from(entities)
        .where(eq(entities.id, entityId))
        .limit(1);

      if (!entity) {
        return reply.status(404).send({ success: false, error: 'Entity not found' });
      }

      if (entity.isNoise) {
        return reply.status(400).send({ success: false, error: 'Cannot generate portrait for a rejected entity' });
      }

      const [source] = await db
        .select({ id: sources.id, projectId: sources.projectId })
        .from(sources)
        .where(eq(sources.id, entity.sourceId))
        .limit(1);

      if (!source) {
        return reply.status(404).send({ success: false, error: 'Source not found' });
      }

      const [project] = await db
        .select({ id: projects.id })
        .from(projects)
        .where(and(eq(projects.id, source.projectId), eq(projects.userId, request.jwtUser.id)))
        .limit(1);

      if (!project) {
        return reply.status(403).send({ success: false, error: 'Access denied' });
      }

      try {
        const result = await generateEntityPortrait(entityId, entity.sourceId);
        return reply.send({
          success: true,
          data: {
            imageUrl: result.imageUrl,
            prompt: result.prompt,
            glyphCount: result.glyphCount,
          },
        });
      } catch (err) {
        request.log.error(err, 'Portrait generation failed');
        return reply.status(500).send({
          success: false,
          error: err instanceof Error ? err.message : 'Generation failed',
        });
      }
    },
  );

  // ── POST /points/:id/generate-frame ─────────────────────────────
  app.post<{
    Params: { id: string };
    Body: { sceneIndex?: number };
  }>(
    '/points/:id/generate-frame',
    async (request, reply) => {
      const pointId = request.params.id;
      const sceneIndex = (request.body as { sceneIndex?: number })?.sceneIndex ?? 0;

      // Load point and verify ownership
      const [point] = await db
        .select({ id: points.id, sourceId: points.sourceId })
        .from(points)
        .where(eq(points.id, pointId))
        .limit(1);

      if (!point) {
        return reply.status(404).send({ success: false, error: 'Point not found' });
      }

      const [source] = await db
        .select({ id: sources.id, projectId: sources.projectId })
        .from(sources)
        .where(eq(sources.id, point.sourceId))
        .limit(1);

      if (!source) {
        return reply.status(404).send({ success: false, error: 'Source not found' });
      }

      const [project] = await db
        .select({ id: projects.id })
        .from(projects)
        .where(and(eq(projects.id, source.projectId), eq(projects.userId, request.jwtUser.id)))
        .limit(1);

      if (!project) {
        return reply.status(403).send({ success: false, error: 'Access denied' });
      }

      try {
        const result = await generateSceneFrame(point.sourceId, pointId, sceneIndex);
        return reply.send({
          success: true,
          data: {
            imageUrl: result.imageUrl,
            prompt: result.prompt,
            glyphCount: result.glyphCount,
          },
        });
      } catch (err) {
        request.log.error(err, 'Scene frame generation failed');
        return reply.status(500).send({
          success: false,
          error: err instanceof Error ? err.message : 'Generation failed',
        });
      }
    },
  );

  // ── GET /reference-model — current active model ─────────────────
  app.get('/reference-model', async (_request, reply) => {
    const model = get_reference_model();
    return reply.send({
      success: true,
      data: {
        active: model.name,
        promptStyle: model.promptStyle,
        usesImageInput: model.usesImageInput,
        defaultWidth: model.defaultWidth,
        defaultHeight: model.defaultHeight,
      },
      available: Object.keys(REFERENCE_MODELS),
    });
  });

  // ── PUT /reference-model — swap model ──────────────────────────
  app.put<{ Body: { model: string } }>(
    '/reference-model',
    async (request, reply) => {
      const { model } = request.body as { model: string };
      if (!model) {
        return reply.status(400).send({ success: false, error: 'model key required' });
      }
      try {
        set_reference_model(model);
        const active = get_reference_model();
        return reply.send({
          success: true,
          data: { active: active.name, key: model },
        });
      } catch (err) {
        return reply.status(400).send({
          success: false,
          error: err instanceof Error ? err.message : 'Invalid model',
        });
      }
    },
  );

  // ── POST /projects/:id/generate-cover ───────────────────────────
  app.post<{ Params: { id: string } }>(
    '/projects/:id/generate-cover',
    async (request, reply) => {
      const projectId = request.params.id;

      // Verify ownership
      const [project] = await db
        .select({ id: projects.id })
        .from(projects)
        .where(and(eq(projects.id, projectId), eq(projects.userId, request.jwtUser.id)))
        .limit(1);

      if (!project) {
        return reply.status(404).send({ success: false, error: 'Project not found' });
      }

      try {
        const result = await generateProjectCover(projectId);
        return reply.send({
          success: true,
          data: {
            imageUrl: result.imageUrl,
            prompt: result.prompt,
            glyphCount: result.glyphCount,
          },
        });
      } catch (err) {
        request.log.error(err, 'Cover generation failed');
        return reply.status(500).send({
          success: false,
          error: err instanceof Error ? err.message : 'Generation failed',
        });
      }
    },
  );
}
