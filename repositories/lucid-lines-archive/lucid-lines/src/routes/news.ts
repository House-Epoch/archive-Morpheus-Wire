import type { FastifyInstance } from 'fastify';
import { eq, and, sql } from 'drizzle-orm';
import { z } from 'zod';
import { db } from '../db/index.js';
import { newsPosts, newsReads } from '../db/schema.js';
import { authenticate } from '../middleware/auth.js';

const createPostSchema = z.object({
  title: z.string().min(1).max(255),
  version: z.string().max(20).optional(),
  category: z.enum(['update', 'feature', 'fix', 'known_issue', 'note']).optional(),
  body: z.string().min(1),
  tags: z.string().optional(),
  pinned: z.boolean().optional(),
});

export async function newsRoutes(app: FastifyInstance): Promise<void> {
  // GET /news — all posts with per-user read status
  app.get('/news', { preHandler: [authenticate] }, async (request, reply) => {
    const userId = request.jwtUser.id;

    const posts = await db
      .select({
        id: newsPosts.id,
        title: newsPosts.title,
        version: newsPosts.version,
        category: newsPosts.category,
        body: newsPosts.body,
        tags: newsPosts.tags,
        pinned: newsPosts.pinned,
        createdAt: newsPosts.createdAt,
        readAt: newsReads.readAt,
      })
      .from(newsPosts)
      .leftJoin(
        newsReads,
        and(eq(newsReads.postId, newsPosts.id), eq(newsReads.userId, userId)),
      )
      .orderBy(sql`${newsPosts.pinned} DESC, ${newsPosts.createdAt} DESC`);

    const data = posts.map((p) => ({ ...p, read: p.readAt !== null }));

    return reply.send({ success: true, data });
  });

  // GET /news/unread-count
  app.get('/news/unread-count', { preHandler: [authenticate] }, async (request, reply) => {
    const userId = request.jwtUser.id;

    const [result] = await db
      .select({ count: sql<number>`count(*)::int` })
      .from(newsPosts)
      .where(
        sql`${newsPosts.id} NOT IN (
          SELECT ${newsReads.postId} FROM ${newsReads} WHERE ${newsReads.userId} = ${userId}
        )`,
      );

    return reply.send({ success: true, data: { count: result?.count ?? 0 } });
  });

  // POST /news/:id/read — mark a single post as read (upsert)
  app.post('/news/:id/read', { preHandler: [authenticate] }, async (request, reply) => {
    const { id } = request.params as { id: string };
    const userId = request.jwtUser.id;

    await db
      .insert(newsReads)
      .values({ userId, postId: id })
      .onConflictDoNothing();

    return reply.send({ success: true });
  });

  // POST /news/mark-all-read — mark every post as read for the current user
  app.post('/news/mark-all-read', { preHandler: [authenticate] }, async (request, reply) => {
    const userId = request.jwtUser.id;

    const allPosts = await db.select({ id: newsPosts.id }).from(newsPosts);

    if (allPosts.length > 0) {
      await db
        .insert(newsReads)
        .values(allPosts.map((p) => ({ userId, postId: p.id })))
        .onConflictDoNothing();
    }

    return reply.send({ success: true });
  });

  // POST /news — system endpoint, protected by API key
  app.post('/news', async (request, reply) => {
    const systemKey = (request.headers as Record<string, string | undefined>)['x-system-key'];
    if (!process.env.SYSTEM_API_KEY || systemKey !== process.env.SYSTEM_API_KEY) {
      return reply.status(403).send({ success: false, error: 'Forbidden' });
    }

    const parsed = createPostSchema.safeParse(request.body);
    if (!parsed.success) {
      return reply.status(400).send({
        success: false,
        error: parsed.error.issues.map((i) => i.message).join(', '),
      });
    }

    const { title, version, category, body, tags, pinned } = parsed.data;

    const [post] = await db
      .insert(newsPosts)
      .values({
        title,
        version,
        category: category ?? 'update',
        body,
        tags,
        pinned: pinned ?? false,
      })
      .returning();

    return reply.status(201).send({ success: true, data: post });
  });
}
