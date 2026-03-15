import type { FastifyInstance } from 'fastify';
import { eq, and } from 'drizzle-orm';
import { z } from 'zod';
import { db } from '../db/index.js';
import { projects } from '../db/schema.js';
import { authenticate } from '../middleware/auth.js';

const createProjectSchema = z.object({
  name: z.string().min(1).max(255),
  description: z.string().optional(),
});

const updateProjectSchema = z.object({
  name: z.string().min(1).max(255).optional(),
  description: z.string().optional(),
  status: z.enum(['bootstrap', 'active', 'archived']).optional(),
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

  // POST /projects
  app.post('/projects', async (request, reply) => {
    const parsed = createProjectSchema.safeParse(request.body);
    if (!parsed.success) {
      return reply.status(400).send({
        success: false,
        error: parsed.error.issues.map((i) => i.message).join(', '),
      });
    }

    const [project] = await db
      .insert(projects)
      .values({
        ...parsed.data,
        userId: request.jwtUser.id,
      })
      .returning();

    return reply.status(201).send({ success: true, data: project });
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

    return reply.send({ success: true, data: { deleted: id } });
  });
}
