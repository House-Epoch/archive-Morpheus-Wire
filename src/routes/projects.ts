import type { FastifyInstance } from 'fastify';
import { eq, and } from 'drizzle-orm';
import { z } from 'zod';
import { db } from '../db/index.js';
import { projects, sources, jobs } from '../db/schema.js';
import { authenticate } from '../middleware/auth.js';
import { getBootstrapQueue } from '../jobs/queue.js';

const createProjectSchema = z.object({
  name: z.string().min(1).max(255),
  description: z.string().optional(),
  projectType: z.enum(['series', 'feature', 'short_film', 'comic', 'comic_book', 'novel']).optional().default('series'),
  pitchText: z.string().optional(),
  fileContent: z.string().optional(),
  fileName: z.string().optional(),
});

const updateProjectSchema = z.object({
  name: z.string().min(1).max(255).optional(),
  description: z.string().optional(),
  status: z.enum(['bootstrap', 'active', 'archived']).optional(),
  projectType: z.enum(['series', 'feature', 'short_film', 'comic', 'comic_book', 'novel']).optional(),
  mediaStyle: z.string().max(50).optional(),
});

const patchProjectSchema = z.object({
  projectType: z.enum(['series', 'feature', 'short_film', 'comic', 'comic_book', 'novel']).optional(),
  mediaStyle: z.string().max(50).optional(),
}).refine((d) => d.projectType !== undefined || d.mediaStyle !== undefined, {
  message: 'At least one field (projectType or mediaStyle) is required',
});

export async function projectRoutes(app: FastifyInstance): Promise<void> {
  // All project routes require auth
  app.addHook('preHandler', authenticate);

  // GET /projects
  app.get('/projects', async (request, reply) => {
    const userProjects = await db
      .select()
      .from(projects)
      .where(eq(projects.userId, request.jwtUser.id))
      .orderBy(projects.createdAt);

    return reply.send({ success: true, data: userProjects });
  });

  // GET /projects/:id
  app.get<{ Params: { id: string } }>('/projects/:id', async (request, reply) => {
    const { id } = request.params;

    const [project] = await db
      .select()
      .from(projects)
      .where(and(eq(projects.id, id), eq(projects.userId, request.jwtUser.id)))
      .limit(1);

    if (!project) {
      return reply.status(404).send({ success: false, error: 'Project not found' });
    }

    return reply.send({ success: true, data: project });
  });

  // POST /projects — enhanced: accepts projectType, pitchText, fileContent
  // If pitchText or fileContent provided, auto-creates source and triggers bootstrap
  app.post('/projects', async (request, reply) => {
    const parsed = createProjectSchema.safeParse(request.body);
    if (!parsed.success) {
      return reply.status(400).send({
        success: false,
        error: parsed.error.issues.map((i) => i.message).join(', '),
      });
    }

    const { name, description, projectType, pitchText, fileContent, fileName } = parsed.data;

    const [project] = await db
      .insert(projects)
      .values({
        name,
        description,
        projectType: projectType ?? 'series',
        userId: request.jwtUser.id,
      })
      .returning();

    // If no source content, return project only
    const sourceText = pitchText || fileContent;
    if (!sourceText) {
      return reply.status(201).send({ success: true, data: { project } });
    }

    // Auto-create source from pitch/file content
    const sourceName = fileName || (pitchText ? 'Pitch' : 'Imported Source');
    const tokenCount = Math.ceil(sourceText.length / 4);

    const [source] = await db
      .insert(sources)
      .values({ projectId: project.id, name: sourceName, format: 'document', rawText: sourceText, tokenCount })
      .returning();

    // Create job record and enqueue bootstrap pipeline
    const [job] = await db
      .insert(jobs)
      .values({ projectId: project.id, jobType: 'bootstrap', status: 'pending' })
      .returning();

    const queue = getBootstrapQueue();
    await queue.add('bootstrap-phase1', {
      sourceId: source.id,
      jobId: job.id,
      projectId: project.id,
      projectTitle: project.name,
    });

    return reply.status(201).send({ success: true, data: { project, source, job } });
  });

  // PUT /projects/:id
  app.put<{ Params: { id: string } }>('/projects/:id', async (request, reply) => {
    const { id } = request.params;
    const parsed = updateProjectSchema.safeParse(request.body);
    if (!parsed.success) {
      return reply.status(400).send({
        success: false,
        error: parsed.error.issues.map((i) => i.message).join(', '),
      });
    }

    const [existing] = await db
      .select({ id: projects.id })
      .from(projects)
      .where(and(eq(projects.id, id), eq(projects.userId, request.jwtUser.id)))
      .limit(1);

    if (!existing) {
      return reply.status(404).send({ success: false, error: 'Project not found' });
    }

    const [updated] = await db
      .update(projects)
      .set({ ...parsed.data, updatedAt: new Date() })
      .where(eq(projects.id, id))
      .returning();

    return reply.send({ success: true, data: updated });
  });

  // PATCH /projects/:id — partial update (e.g. projectType)
  app.patch<{ Params: { id: string } }>('/projects/:id', async (request, reply) => {
    const { id } = request.params;
    const parsed = patchProjectSchema.safeParse(request.body);
    if (!parsed.success) {
      return reply.status(400).send({
        success: false,
        error: parsed.error.issues.map((i) => i.message).join(', '),
      });
    }

    const [existing] = await db
      .select({ id: projects.id })
      .from(projects)
      .where(and(eq(projects.id, id), eq(projects.userId, request.jwtUser.id)))
      .limit(1);

    if (!existing) {
      return reply.status(404).send({ success: false, error: 'Project not found' });
    }

    const [updated] = await db
      .update(projects)
      .set({ ...parsed.data, updatedAt: new Date() })
      .where(eq(projects.id, id))
      .returning();

    return reply.send({ success: true, data: updated });
  });

  // DELETE /projects/:id
  app.delete<{ Params: { id: string } }>('/projects/:id', async (request, reply) => {
    const { id } = request.params;

    const [existing] = await db
      .select({ id: projects.id })
      .from(projects)
      .where(and(eq(projects.id, id), eq(projects.userId, request.jwtUser.id)))
      .limit(1);

    if (!existing) {
      return reply.status(404).send({ success: false, error: 'Project not found' });
    }

    await db.delete(projects).where(eq(projects.id, id));

    return reply.send({ success: true, data: { deletedId: id } });
  });
}
