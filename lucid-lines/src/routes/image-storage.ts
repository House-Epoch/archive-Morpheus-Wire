/**
 * Image Storage Routes
 *
 * POST   /entities/:id/images   — upload entity image (multipart)
 * GET    /entities/:id/images   — list entity images
 * DELETE /images/:id            — delete image from storage + DB
 * POST   /projects/:id/cover    — upload project cover image (multipart)
 * GET    /projects/:id/cover    — get project cover image URL
 */

import type { FastifyInstance } from 'fastify';
import { eq, and } from 'drizzle-orm';
import { db } from '../db/index.js';
import { entities, entityImages, projects, sources } from '../db/schema.js';
import { authenticate } from '../middleware/auth.js';
import {
  uploadEntityImage,
  uploadProjectCover,
  deleteImage,
} from '../services/image-storage.js';
import { extractAppearanceFromImage } from '../services/appearance-extractor.js';

const IMAGE_MIMES = new Set(['image/png', 'image/jpeg', 'image/webp', 'image/gif']);

export async function imageStorageRoutes(app: FastifyInstance): Promise<void> {
  app.addHook('preHandler', authenticate);

  // --- Entity Images ---

  // POST /entities/:id/images
  app.post<{ Params: { id: string } }>(
    '/entities/:id/images',
    async (request, reply) => {
      const entityId = request.params.id;

      // Verify entity exists and user owns it
      const [entity] = await db
        .select({ id: entities.id, sourceId: entities.sourceId })
        .from(entities)
        .where(eq(entities.id, entityId))
        .limit(1);
      if (!entity) {
        return reply.status(404).send({ success: false, error: 'Entity not found' });
      }

      if (!entity.sourceId) {
        return reply.status(400).send({ success: false, error: 'Entity has no linked source' });
      }

      const [source] = await db
        .select({ projectId: sources.projectId })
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
        return reply.status(403).send({ success: false, error: 'Forbidden' });
      }

      const file = await request.file();
      if (!file) {
        return reply.status(400).send({ success: false, error: 'No file provided' });
      }

      if (!IMAGE_MIMES.has(file.mimetype)) {
        return reply.status(400).send({
          success: false,
          error: `Unsupported MIME type. Accepted: ${[...IMAGE_MIMES].join(', ')}`,
        });
      }

      const buffer = await file.toBuffer();
      const imageType = (file.fields as Record<string, any>)?.imageType?.value || 'reference';
      const validTypes = ['profile', 'reference'] as const;
      const resolvedType = validTypes.includes(imageType) ? imageType : 'reference';

      const imageUrl = await uploadEntityImage(entityId, buffer, file.mimetype);

      const [row] = await db
        .insert(entityImages)
        .values({
          entityId,
          imageUrl,
          imageType: resolvedType as 'profile' | 'reference',
        })
        .returning();

      return reply.send({ success: true, data: row });
    },
  );

  // GET /entities/:id/images
  app.get<{ Params: { id: string } }>(
    '/entities/:id/images',
    async (request, reply) => {
      const entityId = request.params.id;

      const rows = await db
        .select()
        .from(entityImages)
        .where(eq(entityImages.entityId, entityId));

      return reply.send({ success: true, data: rows });
    },
  );

  // DELETE /images/:id
  app.delete<{ Params: { id: string } }>(
    '/images/:id',
    async (request, reply) => {
      const imageId = request.params.id;

      const [image] = await db
        .select()
        .from(entityImages)
        .where(eq(entityImages.id, imageId))
        .limit(1);
      if (!image) {
        return reply.status(404).send({ success: false, error: 'Image not found' });
      }

      // Verify ownership through entity → source → project chain
      const [entity] = await db
        .select({ sourceId: entities.sourceId })
        .from(entities)
        .where(eq(entities.id, image.entityId))
        .limit(1);
      if (entity && entity.sourceId) {
        const [source] = await db
          .select({ projectId: sources.projectId })
          .from(sources)
          .where(eq(sources.id, entity.sourceId))
          .limit(1);
        if (source) {
          const [project] = await db
            .select({ id: projects.id })
            .from(projects)
            .where(and(eq(projects.id, source.projectId), eq(projects.userId, request.jwtUser.id)))
            .limit(1);
          if (!project) {
            return reply.status(403).send({ success: false, error: 'Forbidden' });
          }
        }
      }

      // Extract storage path from URL to delete from Supabase
      try {
        const url = new URL(image.imageUrl);
        // Supabase public URLs: .../storage/v1/object/public/{bucket}/{path}
        const match = url.pathname.match(/\/storage\/v1\/object\/public\/([^/]+)\/(.+)/);
        if (match) {
          await deleteImage(match[1], match[2]);
        }
      } catch {
        // If URL parsing fails, still delete from DB
      }

      await db.delete(entityImages).where(eq(entityImages.id, imageId));

      return reply.send({ success: true, data: { deletedId: imageId } });
    },
  );

  // --- Extract Appearance from Image ---

  // POST /entities/:id/images/:imageId/extract
  app.post<{ Params: { id: string; imageId: string } }>(
    '/entities/:id/images/:imageId/extract',
    async (request, reply) => {
      const { id: entityId, imageId } = request.params;

      // Verify entity exists and user owns it
      const [entity] = await db
        .select({ id: entities.id, sourceId: entities.sourceId })
        .from(entities)
        .where(eq(entities.id, entityId))
        .limit(1);
      if (!entity) {
        return reply.status(404).send({ success: false, error: 'Entity not found' });
      }

      if (!entity.sourceId) {
        return reply.status(400).send({ success: false, error: 'Entity has no linked source' });
      }

      const [source] = await db
        .select({ projectId: sources.projectId })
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
        return reply.status(403).send({ success: false, error: 'Forbidden' });
      }

      // Get image URL from entity_images
      const [image] = await db
        .select({ imageUrl: entityImages.imageUrl })
        .from(entityImages)
        .where(and(eq(entityImages.id, imageId), eq(entityImages.entityId, entityId)))
        .limit(1);
      if (!image) {
        return reply.status(404).send({ success: false, error: 'Image not found' });
      }

      try {
        const extracted = await extractAppearanceFromImage(entityId, image.imageUrl);
        return reply.send({ success: true, data: extracted });
      } catch (err) {
        const message = err instanceof Error ? err.message : 'Extraction failed';
        request.log.error({ err }, 'Appearance extraction failed');
        return reply.status(500).send({ success: false, error: message });
      }
    },
  );

  // --- Project Cover ---

  // POST /projects/:id/cover
  app.post<{ Params: { id: string } }>(
    '/projects/:id/cover',
    async (request, reply) => {
      const projectId = request.params.id;

      const [project] = await db
        .select()
        .from(projects)
        .where(and(eq(projects.id, projectId), eq(projects.userId, request.jwtUser.id)))
        .limit(1);
      if (!project) {
        return reply.status(404).send({ success: false, error: 'Project not found' });
      }

      const file = await request.file();
      if (!file) {
        return reply.status(400).send({ success: false, error: 'No file provided' });
      }

      if (!IMAGE_MIMES.has(file.mimetype)) {
        return reply.status(400).send({
          success: false,
          error: `Unsupported MIME type. Accepted: ${[...IMAGE_MIMES].join(', ')}`,
        });
      }

      const buffer = await file.toBuffer();
      const coverUrl = await uploadProjectCover(projectId, buffer, file.mimetype);

      await db
        .update(projects)
        .set({ coverImageUrl: coverUrl, updatedAt: new Date() })
        .where(eq(projects.id, projectId));

      return reply.send({ success: true, data: { coverImageUrl: coverUrl } });
    },
  );

  // GET /projects/:id/cover
  app.get<{ Params: { id: string } }>(
    '/projects/:id/cover',
    async (request, reply) => {
      const projectId = request.params.id;

      const [project] = await db
        .select({ coverImageUrl: projects.coverImageUrl })
        .from(projects)
        .where(and(eq(projects.id, projectId), eq(projects.userId, request.jwtUser.id)))
        .limit(1);
      if (!project) {
        return reply.status(404).send({ success: false, error: 'Project not found' });
      }

      return reply.send({
        success: true,
        data: { coverImageUrl: project.coverImageUrl },
      });
    },
  );
}
