/**
 * Image Generation Routes
 *
 * POST /api/entities/:id/generate-portrait  — entity portrait via glyph prompt
 * POST /api/points/:id/generate-frame       — scene frame with ref stacking
 * POST /api/projects/:id/generate-cover      — cinematic project cover
 */

import type { FastifyInstance } from 'fastify';
import { eq, and, inArray, asc } from 'drizzle-orm';
import { db } from '../db/index.js';
import { entities, points, projects, sources, beatShots } from '../db/schema.js';
import { uploadReferenceImage } from '../services/image-storage.js';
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

  // ── POST /projects/:id/regenerate-portraits ────────────────────
  // Regenerates all non-noise entity portraits for a project.
  // Intended for use after switching media style so images match the new style.
  app.post<{ Params: { id: string } }>(
    '/projects/:id/regenerate-portraits',
    async (request, reply) => {
      const projectId = request.params.id;

      // Verify ownership
      const [project] = await db
        .select({ id: projects.id, mediaStyle: projects.mediaStyle })
        .from(projects)
        .where(and(eq(projects.id, projectId), eq(projects.userId, request.jwtUser.id)))
        .limit(1);

      if (!project) {
        return reply.status(404).send({ success: false, error: 'Project not found' });
      }

      // Get all project sources
      const projectSources = await db
        .select({ id: sources.id })
        .from(sources)
        .where(eq(sources.projectId, projectId));

      if (projectSources.length === 0) {
        return reply.send({ success: true, data: { regenerated: 0, failed: 0 } });
      }

      // Get all non-noise entities across project sources
      const sourceIds = projectSources.map((s) => s.id);
      const projectEntities = await db
        .select({ id: entities.id, sourceId: entities.sourceId, name: entities.name })
        .from(entities)
        .where(and(
          inArray(entities.sourceId, sourceIds),
          eq(entities.isNoise, false),
        ));

      let regenerated = 0;
      let failed = 0;
      const errors: string[] = [];

      // Generate portraits sequentially to avoid overloading the API
      for (const entity of projectEntities) {
        try {
          await generateEntityPortrait(entity.id, entity.sourceId);
          regenerated++;
        } catch (err) {
          failed++;
          errors.push(`${entity.name}: ${err instanceof Error ? err.message : 'unknown'}`);
          request.log.error(err, `Portrait regen failed for ${entity.name}`);
        }
      }

      return reply.send({
        success: true,
        data: {
          mediaStyle: project.mediaStyle,
          total: projectEntities.length,
          regenerated,
          failed,
          errors: errors.length > 0 ? errors : undefined,
        },
      });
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

  // ── POST /sources/:id/generate-frames — batch glyph-pipeline frame generation ──
  // Takes an array of beat point IDs, runs generateSceneFrame() (full glyph prompt
  // + legend + character refs → nano banana 2) for each, saves to beatShots table.
  app.post<{
    Params: { id: string };
    Body: { pointIds: string[]; mode?: 'draft' | 'build' };
  }>(
    '/sources/:id/generate-frames',
    async (request, reply) => {
      const sourceId = request.params.id;
      const { pointIds, mode = 'draft' } = request.body ?? {};

      if (!Array.isArray(pointIds) || pointIds.length === 0) {
        return reply.status(400).send({ success: false, error: 'pointIds array required' });
      }

      // Verify ownership
      const [source] = await db
        .select({ id: sources.id, projectId: sources.projectId })
        .from(sources)
        .where(eq(sources.id, sourceId))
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

      // Verify all points belong to this source
      const targetPoints = await db
        .select({ id: points.id, title: points.title, ordinal: points.ordinal })
        .from(points)
        .where(and(eq(points.sourceId, sourceId), inArray(points.id, pointIds)))
        .orderBy(asc(points.ordinal));

      if (targetPoints.length === 0) {
        return reply.send({ success: true, data: { generated: 0, results: [] } });
      }

      // Generate frames sequentially to avoid overwhelming Replicate rate limits
      const results: Array<{ pointId: string; imageUrl: string; prompt: string; status: string }> = [];
      const errors: string[] = [];

      for (const tp of targetPoints) {
        try {
          const result = await generateSceneFrame(sourceId, tp.id, tp.ordinal ?? 0, mode);

          // Download and upload to Supabase for permanent storage
          const imgResp = await fetch(result.imageUrl, { signal: AbortSignal.timeout(60_000) });
          if (!imgResp.ok) throw new Error(`Failed to download: HTTP ${imgResp.status}`);
          const imgBuffer = Buffer.from(await imgResp.arrayBuffer());
          const mimeType = imgResp.headers.get('content-type') ?? 'image/jpeg';
          const supabaseUrl = await uploadReferenceImage(sourceId, tp.id, imgBuffer, mimeType);

          // Save to beatShots table
          await db.insert(beatShots).values({
            pointId: tp.id,
            sourceId,
            prompt: result.prompt,
            modelId: mode === 'build' ? 'nano_banana_pro' : 'pimage',
            status: 'complete',
            imageUrl: supabaseUrl,
          });

          results.push({ pointId: tp.id, imageUrl: supabaseUrl, prompt: result.prompt, status: 'complete' });
        } catch (err) {
          const msg = err instanceof Error ? err.message : 'Generation failed';
          errors.push(`${tp.title ?? tp.id}: ${msg}`);
          request.log.error(err, `Frame generation failed for point ${tp.id}`);
          results.push({ pointId: tp.id, imageUrl: '', prompt: '', status: 'error' });
        }
      }

      return reply.send({
        success: true,
        data: {
          generated: results.filter(r => r.status === 'complete').length,
          total: targetPoints.length,
          results,
          errors: errors.length > 0 ? errors : undefined,
        },
      });
    },
  );

  // ── POST /sources/:id/generate-insert — draft mode quick insert generation ──
  // Generates a variation of the adjacent beat: new angle, close-up, or custom prompt.
  app.post<{
    Params: { id: string };
    Body: { afterCardId: string; type: 'angle' | 'closeup' | 'custom'; customPrompt?: string };
  }>(
    '/sources/:id/generate-insert',
    async (request, reply) => {
      const sourceId = request.params.id;
      const { afterCardId, type, customPrompt } = request.body ?? {};

      if (!afterCardId || !type) {
        return reply.status(400).send({ success: false, error: 'afterCardId and type required' });
      }

      // Find the beat shot for the adjacent card to derive context
      const [adjacentShot] = await db
        .select()
        .from(beatShots)
        .where(eq(beatShots.id, afterCardId))
        .limit(1);

      // If no beat shot found, try by pointId
      let basePrompt = '';
      let pointId = adjacentShot?.pointId ?? '';

      if (adjacentShot?.prompt) {
        basePrompt = adjacentShot.prompt;
      }

      // Load point data for context
      if (pointId) {
        const [point] = await db
          .select({ summary: points.summary, prose: points.prose, title: points.title })
          .from(points)
          .where(eq(points.id, pointId))
          .limit(1);
        if (point && !basePrompt) {
          basePrompt = point.summary ?? point.prose?.slice(0, 400) ?? point.title ?? '';
        }
      }

      // Build the variation prompt
      let prompt: string;
      const { set_media_type } = await import('../context_engine/glyphs/auto-prompter.js');
      const mediaPrefix = set_media_type(null);

      if (type === 'custom' && customPrompt?.trim()) {
        prompt = `${mediaPrefix}, ${customPrompt.trim()}, cinematic, no text, no watermark`;
      } else if (type === 'closeup') {
        prompt = `${mediaPrefix}, extreme close-up shot, shallow depth of field, ${basePrompt.slice(0, 300)}, no text, no watermark`;
      } else {
        // 'angle' — new camera angle of same scene
        prompt = `${mediaPrefix}, alternative camera angle, different perspective, ${basePrompt.slice(0, 300)}, no text, no watermark`;
      }

      try {
        const { callReferenceModel } = await import('../services/replicate.js');
        const result = await callReferenceModel(prompt, 768, 1280);

        if (!result.success || !result.outputUrl) {
          return reply.send({ success: false, error: result.error ?? 'Generation failed' });
        }

        // Upload to Supabase
        const imgResp = await fetch(result.outputUrl, { signal: AbortSignal.timeout(60_000) });
        if (!imgResp.ok) throw new Error(`Download failed: HTTP ${imgResp.status}`);
        const imgBuffer = Buffer.from(await imgResp.arrayBuffer());
        const mimeType = imgResp.headers.get('content-type') ?? 'image/jpeg';
        const supabaseUrl = await uploadReferenceImage(sourceId, `insert-${Date.now()}`, imgBuffer, mimeType);

        return reply.send({
          success: true,
          data: { imageUrl: supabaseUrl, prompt },
        });
      } catch (err) {
        request.log.error(err, 'Insert generation failed');
        return reply.send({
          success: false,
          error: err instanceof Error ? err.message : 'Generation failed',
        });
      }
    },
  );
}
