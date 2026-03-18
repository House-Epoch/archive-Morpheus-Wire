/**
 * Reference Image Routes — ◈WD-3
 *
 * GET  /sources/:id/reference-images              — list by source, filterable
 * GET  /reference-images/:id                      — single node detail
 * POST /sources/:id/reference-images/generate     — trigger generation pipeline
 * DELETE /reference-images/:id                    — remove from DB + Supabase storage
 * POST /projects/:id/references/tag-all           — tag all reference images in project
 * POST /projects/:id/references/:referenceImageId/tag — tag a single reference image
 */

import type { FastifyInstance } from 'fastify';
import { eq, and } from 'drizzle-orm';
import { db } from '../db/index.js';
import { referenceImages, sources, projects } from '../db/schema.js';
import { authenticate } from '../middleware/auth.js';
import {
  generateReferenceImage,
  type ReferenceImageContext,
} from '../services/image-generator.js';
import { deleteImage } from '../services/image-storage.js';
import { tagAllReferences, tagSingleReference } from '../services/reference-tagger.js';

const VALID_CONTEXTS: ReferenceImageContext[] = ['entity_portrait', 'scene_frame', 'standalone'];

/** Verify the source belongs to the authenticated user. Returns sourceId or null. */
async function verifySourceOwnership(
  sourceId: string,
  userId: string,
): Promise<boolean> {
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

/**
 * Extract Supabase storage path from a public URL for deletion.
 * Format: https://<project>.supabase.co/storage/v1/object/public/<bucket>/<path>
 * Returns { bucket, path } or null if the URL doesn't match.
 */
function parseSupabaseStorageUrl(url: string): { bucket: string; path: string } | null {
  try {
    const match = url.match(/\/storage\/v1\/object\/public\/([^/]+)\/(.+)$/);
    if (!match) return null;
    return { bucket: match[1], path: match[2] };
  } catch {
    return null;
  }
}

export async function referenceImageRoutes(app: FastifyInstance): Promise<void> {
  app.addHook('preHandler', authenticate);

  // ── GET /sources/:id/reference-images ───────────────────────────────
  app.get<{
    Params: { id: string };
    Querystring: { context?: string; entityId?: string; pointId?: string; isReady?: string };
  }>(
    '/sources/:id/reference-images',
    async (request, reply) => {
      const sourceId = request.params.id;
      const { context, entityId, pointId, isReady } = request.query;

      if (!(await verifySourceOwnership(sourceId, request.jwtUser.id))) {
        return reply.status(404).send({ success: false, error: 'Source not found' });
      }

      const conditions = [eq(referenceImages.sourceId, sourceId)];

      if (context) {
        if (!VALID_CONTEXTS.includes(context as ReferenceImageContext)) {
          return reply.status(400).send({
            success: false,
            error: `Invalid context. Must be one of: ${VALID_CONTEXTS.join(', ')}`,
          });
        }
        conditions.push(eq(referenceImages.context, context as ReferenceImageContext));
      }

      if (entityId) {
        conditions.push(eq(referenceImages.entityId, entityId));
      }

      if (pointId) {
        conditions.push(eq(referenceImages.pointId, pointId));
      }

      if (isReady !== undefined) {
        conditions.push(eq(referenceImages.isReady, isReady === 'true'));
      }

      const rows = await db
        .select()
        .from(referenceImages)
        .where(and(...conditions));

      return reply.send({ success: true, data: rows });
    },
  );

  // ── GET /reference-images/:id ────────────────────────────────────────
  app.get<{ Params: { id: string } }>(
    '/reference-images/:id',
    async (request, reply) => {
      const [row] = await db
        .select()
        .from(referenceImages)
        .where(eq(referenceImages.id, request.params.id))
        .limit(1);

      if (!row) {
        return reply.status(404).send({ success: false, error: 'Reference image not found' });
      }

      if (!(await verifySourceOwnership(row.sourceId, request.jwtUser.id))) {
        return reply.status(403).send({ success: false, error: 'Access denied' });
      }

      return reply.send({ success: true, data: row });
    },
  );

  // ── POST /sources/:id/reference-images/generate ──────────────────────
  app.post<{
    Params: { id: string };
    Body: {
      context: ReferenceImageContext;
      entityId?: string;
      pointId?: string;
      customPrompt?: string;
      aspectRatio?: string;
    };
  }>(
    '/sources/:id/reference-images/generate',
    async (request, reply) => {
      const sourceId = request.params.id;
      const { context, entityId, pointId, customPrompt, aspectRatio } =
        request.body as {
          context: ReferenceImageContext;
          entityId?: string;
          pointId?: string;
          customPrompt?: string;
          aspectRatio?: string;
        };

      if (!context || !VALID_CONTEXTS.includes(context)) {
        return reply.status(400).send({
          success: false,
          error: `context is required. Must be one of: ${VALID_CONTEXTS.join(', ')}`,
        });
      }

      if (!(await verifySourceOwnership(sourceId, request.jwtUser.id))) {
        return reply.status(404).send({ success: false, error: 'Source not found' });
      }

      try {
        const result = await generateReferenceImage({
          sourceId,
          context,
          entityId,
          pointId,
          customPrompt,
          aspectRatio,
        });

        // Fire-and-forget auto-tag on the newly generated reference image
        if (result?.id) {
          tagSingleReference(result.id).catch((err) =>
            request.log.warn(err, 'Auto-tag failed for reference image %s', result.id),
          );
        }

        return reply.send({ success: true, data: result });
      } catch (err) {
        request.log.error(err, 'Reference image generation failed');
        return reply.status(500).send({
          success: false,
          error: err instanceof Error ? err.message : 'Generation failed',
        });
      }
    },
  );

  // ── DELETE /reference-images/:id ─────────────────────────────────────
  app.delete<{ Params: { id: string } }>(
    '/reference-images/:id',
    async (request, reply) => {
      const [row] = await db
        .select()
        .from(referenceImages)
        .where(eq(referenceImages.id, request.params.id))
        .limit(1);

      if (!row) {
        return reply.status(404).send({ success: false, error: 'Reference image not found' });
      }

      if (!(await verifySourceOwnership(row.sourceId, request.jwtUser.id))) {
        return reply.status(403).send({ success: false, error: 'Access denied' });
      }

      // Attempt to remove from Supabase storage (best-effort)
      const storageRef = parseSupabaseStorageUrl(row.imageUrl);
      if (storageRef) {
        try {
          await deleteImage(storageRef.bucket, storageRef.path);
        } catch (err) {
          request.log.warn(err, 'Storage deletion failed — removing DB record anyway');
        }
      }

      await db.delete(referenceImages).where(eq(referenceImages.id, row.id));

      return reply.send({ success: true });
    },
  );

  // ── POST /projects/:id/references/tag-all ─────────────────────────
  app.post<{ Params: { id: string } }>(
    '/projects/:id/references/tag-all',
    async (request, reply) => {
      const projectId = request.params.id;

      const [project] = await db
        .select({ id: projects.id })
        .from(projects)
        .where(and(eq(projects.id, projectId), eq(projects.userId, request.jwtUser.id)))
        .limit(1);

      if (!project) {
        return reply.status(404).send({ success: false, error: 'Project not found' });
      }

      try {
        const result = await tagAllReferences(projectId);
        return reply.send({ success: true, data: result });
      } catch (err) {
        request.log.error(err, 'Tag-all references failed');
        return reply.status(500).send({
          success: false,
          error: err instanceof Error ? err.message : 'Tagging failed',
        });
      }
    },
  );

  // ── POST /projects/:id/references/:referenceImageId/tag ───────────
  app.post<{ Params: { id: string; referenceImageId: string } }>(
    '/projects/:id/references/:referenceImageId/tag',
    async (request, reply) => {
      const { id: projectId, referenceImageId } = request.params;

      const [project] = await db
        .select({ id: projects.id })
        .from(projects)
        .where(and(eq(projects.id, projectId), eq(projects.userId, request.jwtUser.id)))
        .limit(1);

      if (!project) {
        return reply.status(404).send({ success: false, error: 'Project not found' });
      }

      try {
        const result = await tagSingleReference(referenceImageId);
        return reply.send({ success: true, data: result });
      } catch (err) {
        request.log.error(err, 'Tag single reference failed');
        return reply.status(500).send({
          success: false,
          error: err instanceof Error ? err.message : 'Tagging failed',
        });
      }
    },
  );
}
