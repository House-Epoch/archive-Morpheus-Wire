import type { FastifyRequest, FastifyReply } from 'fastify';
import type { JwtPayload } from '../types/index.js';
import { supabase } from '../services/supabase.js';

declare module 'fastify' {
  interface FastifyRequest {
    jwtUser: JwtPayload;
  }
}

/**
 * Authenticate requests by verifying the Supabase access token.
 * Extracts the Bearer token from the Authorization header and
 * validates it against Supabase Auth.
 */
export async function authenticate(
  request: FastifyRequest,
  reply: FastifyReply,
): Promise<void> {
  try {
    const authHeader = request.headers.authorization;
    if (!authHeader?.startsWith('Bearer ')) {
      return reply.status(401).send({ success: false, error: 'Unauthorized' });
    }

    const token = authHeader.slice(7);

    const { data, error } = await supabase.auth.getUser(token);

    if (error || !data.user) {
      return reply.status(401).send({ success: false, error: 'Unauthorized' });
    }

    request.jwtUser = {
      id: data.user.id,
      email: data.user.email!,
    };
  } catch (err) {
    return reply.status(401).send({ success: false, error: 'Unauthorized' });
  }
}
