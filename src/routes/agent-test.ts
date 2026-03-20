import type { FastifyInstance } from 'fastify';
import { eq, and, inArray } from 'drizzle-orm';
import { readFileSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { db } from '../db/index.js';
import {
  users,
  projects,
  sources,
  jobs,
  entities,
  worldContext,
  points,
  narrativeThreads,
  entityGlyphs,
} from '../db/schema.js';
import { getBootstrapQueue } from '../jobs/queue.js';
import { supabase } from '../services/supabase.js';

const __filename = fileURLToPath(import.meta.url);
const __dirname = dirname(__filename);

const TEST_USER_EMAIL = 'agent-test@lucidlines.internal';
const TEST_USER_PASSWORD = 'test-agent-pw-1234';
const TEST_USER_NAME = 'Agent Test User';

let testScriptCache: string | null = null;

function getTestScript(): string {
  if (testScriptCache) return testScriptCache;
  try {
    const scriptPath = join(__dirname, '..', '..', 'archived', 'poc', 'testscripts', 'inter-knotted-s1.txt');
    const content = readFileSync(scriptPath, 'utf-8');
    testScriptCache = content.slice(0, 10000);
    return testScriptCache;
  } catch {
    return '(test script not found)';
  }
}

async function getOrCreateTestUser(_app: FastifyInstance) {
  // Try signing in first, create if doesn't exist
  let session: { access_token: string } | null = null;

  const { data: signInData } = await supabase.auth.signInWithPassword({
    email: TEST_USER_EMAIL,
    password: TEST_USER_PASSWORD,
  });

  if (signInData?.session) {
    session = signInData.session;
  } else {
    const { data: signUpData, error } = await supabase.auth.signUp({
      email: TEST_USER_EMAIL,
      password: TEST_USER_PASSWORD,
      options: { data: { name: TEST_USER_NAME } },
    });
    if (error || !signUpData.session) {
      throw new Error(`Failed to create test user: ${error?.message ?? 'no session'}`);
    }
    session = signUpData.session;
  }

  // Upsert local user
  const supabaseUserId = (await supabase.auth.getUser(session.access_token)).data.user!.id;
  let [user] = await db.select().from(users).where(eq(users.id, supabaseUserId)).limit(1);
  if (!user) {
    // Check if email already exists under a different id (e.g. from a previous run)
    [user] = await db.select().from(users).where(eq(users.email, TEST_USER_EMAIL)).limit(1);
  }
  if (!user) {
    [user] = await db
      .insert(users)
      .values({ id: supabaseUserId, email: TEST_USER_EMAIL, name: TEST_USER_NAME })
      .returning();
  }

  return { user, token: session.access_token };
}

export async function agentTestRoutes(app: FastifyInstance): Promise<void> {
  // POST /agent-test/login — auto-create or login test user, return token
  app.post('/agent-test/login', async (_request, reply) => {
    const { user, token } = await getOrCreateTestUser(app);
    return reply.send({
      success: true,
      data: { token, user: { id: user.id, email: user.email, name: user.name } },
    });
  });

  // POST /agent-test/create-project — create project with Inter Knotted script, returns { project, source, job, token }
  app.post('/agent-test/create-project', async (_request, reply) => {
    const { user, token } = await getOrCreateTestUser(app);
    const scriptContent = getTestScript();

    const [project] = await db
      .insert(projects)
      .values({
        userId: user.id,
        name: `Agent Test — Inter/Knotted S1 [${new Date().toISOString()}]`,
        description: 'Auto-created by agent-test endpoint',
        projectType: 'series',
        status: 'bootstrap',
      })
      .returning();

    const [source] = await db
      .insert(sources)
      .values({
        projectId: project.id,
        name: 'Inter Knotted S1',
        format: 'document',
        rawText: scriptContent,
      })
      .returning();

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

    return reply.status(201).send({ success: true, data: { project, source, job, token } });
  });

  // GET /agent-test/job/:id/status — get job status without auth
  app.get<{ Params: { id: string } }>('/agent-test/job/:id/status', async (request, reply) => {
    const [job] = await db.select().from(jobs).where(eq(jobs.id, request.params.id)).limit(1);
    if (!job) return reply.status(404).send({ success: false, error: 'Job not found' });
    return reply.send({ success: true, data: job });
  });

  // POST /agent-test/job/:id/confirm — auto-confirm all entities (keep all), trigger phase2
  app.post<{ Params: { id: string } }>('/agent-test/job/:id/confirm', async (request, reply) => {
    const [job] = await db.select().from(jobs).where(eq(jobs.id, request.params.id)).limit(1);
    if (!job) return reply.status(404).send({ success: false, error: 'Job not found' });
    if (job.status !== 'awaiting_confirmation') {
      return reply.status(400).send({
        success: false,
        error: `Job is not awaiting confirmation (status: ${job.status})`,
      });
    }

    const result = job.result as Record<string, unknown> | null;
    const sourceId = result?.sourceId as string | undefined;
    if (!sourceId) {
      return reply.status(400).send({ success: false, error: 'No sourceId in job result' });
    }

    const entityList = await db
      .select({
        id: entities.id,
        name: entities.name,
        entityType: entities.entityType,
        mentionCount: entities.mentionCount,
      })
      .from(entities)
      .where(and(eq(entities.sourceId, sourceId), eq(entities.isNoise, false)));

    const confirmedIds = entityList.map((e) => e.id);

    const queue = getBootstrapQueue();
    await queue.add('bootstrap-phase2', {
      sourceId,
      jobId: job.id,
      projectId: job.projectId,
      entityIds: confirmedIds,
    });

    await db
      .update(jobs)
      .set({
        status: 'running',
        stage: 'extract_points',
        progress: 0,
        result: { stage: 'extract_points', message: 'Phase 2 starting...' },
        updatedAt: new Date(),
      })
      .where(eq(jobs.id, job.id));

    return reply.send({ success: true, data: { confirmed: confirmedIds.length, entities: entityList } });
  });

  // GET /agent-test/project/:id/state — full project state without auth
  app.get<{ Params: { id: string } }>('/agent-test/project/:id/state', async (request, reply) => {
    const [project] = await db
      .select()
      .from(projects)
      .where(eq(projects.id, request.params.id))
      .limit(1);
    if (!project) return reply.status(404).send({ success: false, error: 'Project not found' });

    const sourceList = await db.select().from(sources).where(eq(sources.projectId, project.id));

    if (sourceList.length === 0) {
      return reply.send({
        success: true,
        data: { project, entities: [], worldContext: null, points: [], threads: [], glyphs: [] },
      });
    }

    const sourceId = sourceList[0].id;

    const [entityList, wcRows, pointList, threadList] = await Promise.all([
      db
        .select({
          id: entities.id,
          name: entities.name,
          entityType: entities.entityType,
          mentionCount: entities.mentionCount,
        })
        .from(entities)
        .where(and(eq(entities.sourceId, sourceId), eq(entities.isNoise, false))),
      db.select().from(worldContext).where(eq(worldContext.sourceId, sourceId)).limit(1),
      db
        .select({
          id: points.id,
          title: points.title,
          pointClass: points.pointClass,
          coarseLevel: points.coarseLevel,
        })
        .from(points)
        .where(eq(points.sourceId, sourceId)),
      db
        .select({ id: narrativeThreads.id, name: narrativeThreads.name, threadType: narrativeThreads.threadType })
        .from(narrativeThreads)
        .where(eq(narrativeThreads.sourceId, sourceId)),
    ]);

    let glyphList: Array<{ id: string; entityId: string; glyphId: string | null; glyphDomain: string | null }> = [];
    if (entityList.length > 0) {
      glyphList = await db
        .select({
          id: entityGlyphs.id,
          entityId: entityGlyphs.entityId,
          glyphId: entityGlyphs.glyphId,
          glyphDomain: entityGlyphs.glyphDomain,
        })
        .from(entityGlyphs)
        .where(inArray(entityGlyphs.entityId, entityList.map((e) => e.id)));
    }

    return reply.send({
      success: true,
      data: {
        project,
        entities: entityList,
        worldContext: wcRows[0] ?? null,
        points: pointList,
        threads: threadList,
        glyphs: glyphList,
      },
    });
  });

  // POST /agent-test/reset — delete all test user data
  app.post('/agent-test/reset', async (_request, reply) => {
    const [user] = await db
      .select({ id: users.id })
      .from(users)
      .where(eq(users.email, TEST_USER_EMAIL))
      .limit(1);

    if (!user) return reply.send({ success: true, data: { deleted: 0 } });

    const deleted = await db
      .delete(projects)
      .where(eq(projects.userId, user.id))
      .returning({ id: projects.id });

    return reply.send({ success: true, data: { deleted: deleted.length } });
  });

  // GET /agent-test/script — return truncated test script content
  app.get('/agent-test/script', async (_request, reply) => {
    const content = getTestScript();
    return reply.send({ success: true, data: { content, length: content.length } });
  });
}
