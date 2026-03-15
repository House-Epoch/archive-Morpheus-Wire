import type { FastifyRequest, FastifyReply } from 'fastify';
import type { JwtPayload } from '../types/index.js';

declare module 'fastify' {
  interface FastifyRequest {
    jwtUser: JwtPayload;
  }
}

declare module '@fastify/jwt' {
  interface FastifyJWT {
    payload: JwtPayload;
    user: JwtPayload;
  }
}

export async function authenticate(
  request: FastifyRequest,
  reply: FastifyReply,
): Promise<void> {
  try {
    const decoded = await request.jwtVerify<JwtPayload>();
    request.jwtUser = decoded;
  } catch (err) {
    reply.status(401).send({ success: false, error: 'Unauthorized' });
  }
}
