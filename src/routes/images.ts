/**
 * Image Analysis Routes
 *
 * POST /sources/:id/analyze-image  — multipart image upload → ImageAnalysis + entities
 */

import type { FastifyInstance } from 'fastify';
import { eq, and } from 'drizzle-orm';
import { db } from '../db/index.js';
import { sources, projects, entities, entityFields } from '../db/schema.js';
import { authenticate } from '../middleware/auth.js';
import { analyzeImage } from '../context_engine/ingestion/image-analyzer.js';
import { imageAnalysisToEntities } from '../context_engine/ingestion/image-to-entities.js';

const IMAGE_EXTENSIONS = new Set(['.png', '.jpg', '.jpeg', '.webp', '.gif', '.bmp']);

function isImageFile(filename: string): boolean {
  const ext = filename.toLowerCase().slice(filename.lastIndexOf('.'));
  return IMAGE_EXTENSIONS.has(ext);
}

export async function imageRoutes(app: FastifyInstance): Promise<void> {
  app.addHook('preHandler', authenticate);

  // Verify source ownership
  async function verifySourceAccess(sourceId: string, userId: string) {
    const [source] = await db
      .select()
      .from(sources)
      .where(eq(sources.id, sourceId))
      .limit(1);
    if (!source) return null;

    const [project] = await db
      .select({ id: projects.id })
      .from(projects)
      .where(and(eq(projects.id, source.projectId), eq(projects.userId, userId)))
      .limit(1);
    if (!project) return null;

    return source;
  }

  // POST /sources/:id/analyze-image
  app.post<{ Params: { id: string } }>(
    '/sources/:id/analyze-image',
    async (request, reply) => {
      const { id } = request.params;

      const source = await verifySourceAccess(id, request.jwtUser.id);
      if (!source) {
        return reply.status(404).send({ success: false, error: 'Source not found' });
      }

      // Expect multipart upload
      const file = await request.file();
      if (!file) {
        return reply.status(400).send({ success: false, error: 'No image file provided' });
      }

      if (!isImageFile(file.filename)) {
        return reply.status(400).send({
          success: false,
          error: `Unsupported file type. Accepted: ${[...IMAGE_EXTENSIONS].join(', ')}`,
        });
      }

      const buffer = await file.toBuffer();

      // Analyze with Replicate Isaac .01
      const analysis = await analyzeImage(buffer);

      // Convert to entity profiles and persist
      const entityProfiles = imageAnalysisToEntities(analysis);
      const persistedEntities: Array<{ id: string; name: string; entityType: string }> = [];

      for (const profile of entityProfiles) {
        const [inserted] = await db
          .insert(entities)
          .values({
            projectId: source.projectId,
            sourceId: id,
            name: profile.name,
            entityType: profile.entityType as 'character' | 'location' | 'prop' | 'world' | 'world_detail',
            mentionCount: profile.mentions.length,
            confidence: profile.lowConfidence ? 0.3 : 0.8,
          })
          .returning({ id: entities.id, name: entities.name, entityType: entities.entityType });

        persistedEntities.push(inserted);

        // Persist appearance fields for characters
        if (profile.entityType === 'character' && profile.actorHint) {
          await db.insert(entityFields).values({
            entityId: inserted.id,
            fieldName: 'actorHint',
            fieldValue: profile.actorHint,
          });
        }

        // Store raw evidence
        if (profile.mentions[0]?.text) {
          await db.insert(entityFields).values({
            entityId: inserted.id,
            fieldName: 'imageEvidence',
            fieldValue: profile.mentions[0].text,
          });
        }
      }

      return reply.send({
        success: true,
        data: {
          analysis,
          entities: persistedEntities,
          fileName: file.filename,
        },
      });
    },
  );
}
