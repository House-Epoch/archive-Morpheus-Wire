import type { FastifyInstance } from 'fastify';
import { eq, and, max, desc } from 'drizzle-orm';
import { z } from 'zod';
import { db } from '../db/index.js';
import { sources, projects, sourceVersions } from '../db/schema.js';
import { authenticate } from '../middleware/auth.js';
import { parseScriptAuto } from '../context_engine/extraction/scene-parser.js';

const createSourceSchema = z.object({
  name: z.string().min(1).max(255),
  format: z.enum(['screenplay', 'markdown_script', 'prose', 'document', 'lore']),
  rawText: z.string().optional(),
});

const updateSourceSchema = z.object({
  rawText: z.string(),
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

  async function verifySourceAccess(sourceId: string, userId: string): Promise<{ source: typeof sources.$inferSelect } | null> {
    const [source] = await db
      .select()
      .from(sources)
      .where(eq(sources.id, sourceId))
      .limit(1);
    if (!source) return null;
    const hasAccess = await verifyProjectAccess(source.projectId, userId);
    if (!hasAccess) return null;
    return { source };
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
      const parts = request.files();
      const textSegments: string[] = [];
      const filenames: string[] = [];

      for await (const file of parts) {
        const buffer = await file.toBuffer();
        const text = buffer.toString('utf-8');
        filenames.push(file.filename || 'untitled');
        textSegments.push(text);
      }

      if (textSegments.length === 0) {
        return reply.status(400).send({ success: false, error: 'No files provided' });
      }

      // Single file: use as-is. Multiple files: concatenate with separators.
      const rawText =
        textSegments.length === 1
          ? textSegments[0]
          : textSegments
              .map((t, i) => `--- ${filenames[i]} ---\n${t}`)
              .join('\n\n');

      const name =
        filenames.length === 1
          ? filenames[0]
          : `${filenames[0]} (+${filenames.length - 1} more)`;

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

  // PUT /sources/:id — auto-save: update currentText (raw_text is immutable after upload),
  // create version snapshot, run lightweight parse.
  app.put<{ Params: { id: string } }>('/sources/:id', async (request, reply) => {
    const { id } = request.params;

    const accessed = await verifySourceAccess(id, request.jwtUser.id);
    if (!accessed) {
      return reply.status(404).send({ success: false, error: 'Source not found' });
    }

    const parsed = updateSourceSchema.safeParse(request.body);
    if (!parsed.success) {
      return reply.status(400).send({
        success: false,
        error: parsed.error.issues.map((i) => i.message).join(', '),
      });
    }

    const { rawText } = parsed.data;
    const tokenCount = Math.ceil(rawText.length / 4);

    // Write to currentText — the live writer version. rawText remains the immutable original.
    const [updatedSource] = await db
      .update(sources)
      .set({ currentText: rawText, tokenCount, updatedAt: new Date() })
      .where(eq(sources.id, id))
      .returning();

    // Determine next version number
    const [maxResult] = await db
      .select({ maxVersion: max(sourceVersions.versionNumber) })
      .from(sourceVersions)
      .where(eq(sourceVersions.sourceId, id));

    const nextVersion = (maxResult?.maxVersion ?? 0) + 1;

    // Insert version snapshot (content preview truncated to 500 chars for storage efficiency)
    await db.insert(sourceVersions).values({
      sourceId: id,
      versionNumber: nextVersion,
      content: rawText,
    });

    // Lightweight scene parse (no LLM, pure regex)
    let parseResult: { sceneCount: number; entities: string[]; beats: Array<{ index: number; sceneNumber: number; heading: string; characters: string[] }> };
    try {
      const [, scenes] = parseScriptAuto(rawText);
      const allChars = [...new Set(scenes.flatMap((s) => s.characters_present))];
      parseResult = {
        sceneCount: scenes.length,
        entities: allChars.slice(0, 20),
        beats: scenes.map((s, i) => ({
          index: i,
          sceneNumber: s.scene_number,
          heading: s.scene_heading,
          characters: s.characters_present,
        })),
      };
    } catch {
      parseResult = { sceneCount: 0, entities: [], beats: [] };
    }

    return reply.send({
      success: true,
      data: { source: updatedSource, parseResult },
    });
  });

  // GET /sources/:id/versions — list version history
  app.get<{ Params: { id: string } }>('/sources/:id/versions', async (request, reply) => {
    const { id } = request.params;

    const accessed = await verifySourceAccess(id, request.jwtUser.id);
    if (!accessed) {
      return reply.status(404).send({ success: false, error: 'Source not found' });
    }

    const versions = await db
      .select({
        id: sourceVersions.id,
        versionNumber: sourceVersions.versionNumber,
        createdAt: sourceVersions.createdAt,
        contentPreview: sourceVersions.content,
      })
      .from(sourceVersions)
      .where(eq(sourceVersions.sourceId, id))
      .orderBy(desc(sourceVersions.versionNumber));

    // Trim content to preview
    const versionsWithPreview = versions.map((v) => ({
      ...v,
      contentPreview: v.contentPreview?.slice(0, 150) ?? '',
    }));

    return reply.send({ success: true, data: versionsWithPreview });
  });

  // POST /sources/:id/revert/:versionId — revert to a specific version
  app.post<{ Params: { id: string; versionId: string } }>(
    '/sources/:id/revert/:versionId',
    async (request, reply) => {
      const { id, versionId } = request.params;

      const accessed = await verifySourceAccess(id, request.jwtUser.id);
      if (!accessed) {
        return reply.status(404).send({ success: false, error: 'Source not found' });
      }

      const [version] = await db
        .select()
        .from(sourceVersions)
        .where(and(eq(sourceVersions.id, versionId), eq(sourceVersions.sourceId, id)))
        .limit(1);

      if (!version) {
        return reply.status(404).send({ success: false, error: 'Version not found' });
      }

      // Revert writes to currentText — rawText (immutable original) is never overwritten.
      const [updatedSource] = await db
        .update(sources)
        .set({
          currentText: version.content,
          tokenCount: Math.ceil(version.content.length / 4),
          updatedAt: new Date(),
        })
        .where(eq(sources.id, id))
        .returning();

      // Create a new version snapshot recording the revert
      const [maxResult] = await db
        .select({ maxVersion: max(sourceVersions.versionNumber) })
        .from(sourceVersions)
        .where(eq(sourceVersions.sourceId, id));

      const nextVersion = (maxResult?.maxVersion ?? 0) + 1;

      await db.insert(sourceVersions).values({
        sourceId: id,
        versionNumber: nextVersion,
        content: version.content,
        diff: `Reverted to v${version.versionNumber}`,
      });

      return reply.send({ success: true, data: { source: updatedSource, revertedTo: version.versionNumber } });
    },
  );
}
