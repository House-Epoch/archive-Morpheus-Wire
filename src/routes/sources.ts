import type { FastifyInstance } from 'fastify';
import { eq, and } from 'drizzle-orm';
import { z } from 'zod';
import { db } from '../db/index.js';
import { sources, projects } from '../db/schema.js';
import { authenticate } from '../middleware/auth.js';

const createSourceSchema = z.object({
  name: z.string().min(1).max(255),
  format: z.enum(['screenplay', 'markdown_script', 'prose', 'document', 'lore']),
  rawText: z.string().optional(),
});

export async function sourceRoutes(app: FastifyInstance): Promise<void> {
  app.addHook('preHandler', authenticate);

  // Verify project ownership helper
  async function verifyProjectAccess(projectId: string, userId: string): Promise<boolean> {
    const [project] = await db
      .select({ id: projects.id })
      .from(projects)
      .where(and(eq(projects.id, projectId), eq(projects.userId, userId)))
      .limit(1);
    return !!project;
  }

  // POST /projects/:id/sources — file upload or text
  app.post<{ Params: { id: string } }>('/projects/:id/sources', async (request, reply) => {
    const projectId = request.params.id;

    if (!(await verifyProjectAccess(projectId, request.jwtUser.id))) {
      return reply.status(404).send({ success: false, error: 'Project not found' });
    }

    // Check if multipart file upload
    const contentType = request.headers['content-type'] || '';
    if (contentType.includes('multipart/form-data')) {
      const file = await request.file();
      if (!file) {
        return reply.status(400).send({ success: false, error: 'No file provided' });
      }

      const buffer = await file.toBuffer();
      const rawText = buffer.toString('utf-8');
      const name = file.filename || 'untitled';

      // Estimate token count (~4 chars per token)
      const tokenCount = Math.ceil(rawText.length / 4);

      const [source] = await db
        .insert(sources)
        .values({
          projectId,
          name,
          format: 'document',
          rawText,
          tokenCount,
        })
        .returning();

      return reply.status(201).send({ success: true, data: source });
    }

    // JSON body
    const parsed = createSourceSchema.safeParse(request.body);
    if (!parsed.success) {
      return reply.status(400).send({
        success: false,
        error: parsed.error.issues.map((i) => i.message).join(', '),
      });
    }

    const tokenCount = parsed.data.rawText
      ? Math.ceil(parsed.data.rawText.length / 4)
      : null;

    const [source] = await db
      .insert(sources)
      .values({
        projectId,
        name: parsed.data.name,
        format: parsed.data.format,
        rawText: parsed.data.rawText,
        tokenCount,
      })
      .returning();

    return reply.status(201).send({ success: true, data: source });
  });

  // GET /projects/:id/sources
  app.get<{ Params: { id: string } }>('/projects/:id/sources', async (request, reply) => {
    const projectId = request.params.id;

    if (!(await verifyProjectAccess(projectId, request.jwtUser.id))) {
      return reply.status(404).send({ success: false, error: 'Project not found' });
    }

    const projectSources = await db
      .select()
      .from(sources)
      .where(eq(sources.projectId, projectId))
      .orderBy(sources.createdAt);

    return reply.send({ success: true, data: projectSources });
  });

  // GET /sources/:id
  app.get<{ Params: { id: string } }>('/sources/:id', async (request, reply) => {
    const { id } = request.params;

    const [source] = await db
      .select()
      .from(sources)
      .where(eq(sources.id, id))
      .limit(1);

    if (!source) {
      return reply.status(404).send({ success: false, error: 'Source not found' });
    }

    // Verify ownership through project
    if (!(await verifyProjectAccess(source.projectId, request.jwtUser.id))) {
      return reply.status(404).send({ success: false, error: 'Source not found' });
    }

    return reply.send({ success: true, data: source });
  });
}
