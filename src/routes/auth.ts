import type { FastifyInstance } from 'fastify';
import { eq } from 'drizzle-orm';
import { z } from 'zod';
import { db } from '../db/index.js';
import { users } from '../db/schema.js';
import { authenticate } from '../middleware/auth.js';
import { supabase } from '../services/supabase.js';

const registerSchema = z.object({
  email: z.string().email(),
  password: z.string().min(6),
  name: z.string().optional(),
});

const loginSchema = z.object({
  email: z.string().email(),
  password: z.string(),
});

/**
 * Upsert a local user record synced with Supabase Auth.
 * Uses the Supabase user ID as the local primary key.
 */
async function upsertLocalUser(supabaseUserId: string, email: string, name?: string) {
  const [existing] = await db
    .select()
    .from(users)
    .where(eq(users.id, supabaseUserId))
    .limit(1);

  if (existing) {
    return existing;
  }

  const [created] = await db
    .insert(users)
    .values({ id: supabaseUserId, email, name })
    .returning();

  return created;
}

export async function authRoutes(app: FastifyInstance): Promise<void> {
  // POST /auth/register
  app.post('/auth/register', async (request, reply) => {
    const parsed = registerSchema.safeParse(request.body);
    if (!parsed.success) {
      return reply.status(400).send({
        success: false,
        error: parsed.error.issues.map((i) => i.message).join(', '),
      });
    }

    const { email, password, name } = parsed.data;

    const { data, error } = await supabase.auth.signUp({
      email,
      password,
      options: {
        data: { name: name || '' },
      },
    });

    if (error) {
      const status = error.message.includes('already registered') ? 409 : 400;
      return reply.status(status).send({ success: false, error: error.message });
    }

    if (!data.user || !data.session) {
      return reply.status(400).send({
        success: false,
        error: 'Registration succeeded but no session returned. Check Supabase email confirmation settings.',
      });
    }

    // Sync local user record
    const localUser = await upsertLocalUser(data.user.id, email, name);

    return reply.status(201).send({
      success: true,
      data: {
        user: { id: localUser.id, email: localUser.email, name: localUser.name },
        token: data.session.access_token,
        refreshToken: data.session.refresh_token,
      },
    });
  });

  // POST /auth/login
  app.post('/auth/login', async (request, reply) => {
    const parsed = loginSchema.safeParse(request.body);
    if (!parsed.success) {
      return reply.status(400).send({
        success: false,
        error: parsed.error.issues.map((i) => i.message).join(', '),
      });
    }

    const { email, password } = parsed.data;

    const { data, error } = await supabase.auth.signInWithPassword({
      email,
      password,
    });

    if (error) {
      // Do not leak whether email exists; keep message stable for UI
      return reply.status(401).send({ success: false, error: 'Invalid email or password' });
    }

    if (!data.session?.access_token) {
      return reply.status(401).send({
        success: false,
        error: 'Login succeeded but no session was returned. Check email confirmation settings in Supabase.',
      });
    }

    // Sync local user record
    const name = data.user.user_metadata?.name as string | undefined;
    try {
      const localUser = await upsertLocalUser(data.user.id, email, name);

      return reply.send({
        success: true,
        data: {
          user: { id: localUser.id, email: localUser.email, name: localUser.name },
          token: data.session.access_token,
          refreshToken: data.session.refresh_token,
        },
      });
    } catch (dbErr) {
      request.log.error({ err: dbErr }, 'Failed to sync local user after login');
      return reply.status(500).send({
        success: false,
        error: 'Signed in with auth provider but failed to sync account. Please try again.',
      });
    }
  });

  // POST /auth/refresh — exchange refresh token for new access token
  app.post('/auth/refresh', async (request, reply) => {
    const { refreshToken } = request.body as { refreshToken?: string };

    if (!refreshToken) {
      return reply.status(400).send({ success: false, error: 'refreshToken is required' });
    }

    const { data, error } = await supabase.auth.refreshSession({ refresh_token: refreshToken });

    if (error || !data.session) {
      return reply.status(401).send({ success: false, error: 'Invalid or expired refresh token' });
    }

    return reply.send({
      success: true,
      data: {
        token: data.session.access_token,
        refreshToken: data.session.refresh_token,
      },
    });
  });

  // GET /auth/me
  app.get('/auth/me', { preHandler: [authenticate] }, async (request, reply) => {
    const [user] = await db
      .select({
        id: users.id,
        email: users.email,
        name: users.name,
        createdAt: users.createdAt,
      })
      .from(users)
      .where(eq(users.id, request.jwtUser.id))
      .limit(1);

    if (!user) {
      return reply.status(404).send({ success: false, error: 'User not found' });
    }

    return reply.send({ success: true, data: user });
  });
}
