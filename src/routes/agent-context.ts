import type { FastifyInstance } from 'fastify';
import {
  assembleAllContext,
  assembleShelf,
  assembleShelvesById,
  writeContextFile,
  searchContext,
} from '../lib/context-assembler.js';

export async function agentContextRoutes(app: FastifyInstance): Promise<void> {
  // GET /agent/context/search?q=keyword — must be registered before /:shelf to avoid collision
  app.get<{ Querystring: { q?: string } }>('/agent/context/search', async (request, reply) => {
    const q = request.query.q?.trim();
    if (!q) {
      return reply.status(400).send({ success: false, error: 'Missing query param: q' });
    }
    const results = await searchContext(q);
    return { success: true, query: q, results };
  });

  // GET /agent/context/assemble?shelves=00,10,30 — assemble specific shelves
  app.get<{ Querystring: { shelves?: string } }>('/agent/context/assemble', async (request, reply) => {
    const raw = request.query.shelves;
    if (!raw) {
      return reply.status(400).send({ success: false, error: 'Missing query param: shelves' });
    }
    const prefixes = raw.split(',').map((s) => s.trim()).filter(Boolean);
    const payloads = await assembleShelvesById(prefixes);
    return { success: true, shelves: prefixes, context: payloads };
  });

  // GET /agent/context — all context in order
  app.get('/agent/context', async (_request, _reply) => {
    const context = await assembleAllContext();
    return { success: true, context };
  });

  // GET /agent/context/:shelf — single shelf
  app.get<{ Params: { shelf: string } }>('/agent/context/:shelf', async (request, reply) => {
    const { shelf } = request.params;
    // Prevent path traversal
    if (shelf.includes('..') || shelf.includes('/')) {
      return reply.status(400).send({ success: false, error: 'Invalid shelf name' });
    }
    const payload = await assembleShelf(shelf);
    if (!payload) {
      return reply.status(404).send({ success: false, error: `Shelf not found: ${shelf}` });
    }
    return { success: true, context: payload };
  });

  // POST /agent/context/:shelf — write/update a file in a shelf
  app.post<{
    Params: { shelf: string };
    Body: { filename: string; content: string };
  }>('/agent/context/:shelf', async (request, reply) => {
    const { shelf } = request.params;
    const { filename, content } = request.body ?? {};

    if (!filename || typeof filename !== 'string') {
      return reply.status(400).send({ success: false, error: 'Body must include: filename (string)' });
    }
    if (typeof content !== 'string') {
      return reply.status(400).send({ success: false, error: 'Body must include: content (string)' });
    }

    // Prevent path traversal
    if (filename.includes('/') || filename.includes('..') || shelf.includes('..')) {
      return reply.status(400).send({ success: false, error: 'Invalid filename or shelf' });
    }

    await writeContextFile(shelf, filename, content);
    app.log.info({ shelf, filename }, 'agent-context: wrote context file');
    return reply.status(200).send({ success: true, shelf, filename });
  });
}
