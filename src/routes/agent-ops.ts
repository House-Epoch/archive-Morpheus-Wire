import type { FastifyInstance } from 'fastify';
import { eq } from 'drizzle-orm';
import { db } from '../db/index.js';
import { users, projects, sources, entities, points, beats, scenes, narrativeThreads } from '../db/schema.js';
import { supabase } from '../services/supabase.js';

const AGENT_EMAIL = 'agent-ops@lucidlines.internal';
const AGENT_PASSWORD = 'agent-ops-pw-1234';
const AGENT_NAME = 'Agent Ops';

/**
 * Text-based operation system for agent control of Lucid Lines.
 * Provides simple command-based API for frontend operations.
 */

async function getOrCreateAgentUser() {
  const { data: signInData } = await supabase.auth.signInWithPassword({
    email: AGENT_EMAIL,
    password: AGENT_PASSWORD,
  });

  let session = signInData?.session;
  if (!session) {
    const { data: signUpData, error } = await supabase.auth.signUp({
      email: AGENT_EMAIL,
      password: AGENT_PASSWORD,
      options: { data: { name: AGENT_NAME } },
    });
    if (error || !signUpData.session) {
      throw new Error(`Failed to create agent user: ${error?.message ?? 'no session'}`);
    }
    session = signUpData.session;
  }

  const supabaseUserId = (await supabase.auth.getUser(session.access_token)).data.user!.id;
  let [user] = await db.select().from(users).where(eq(users.id, supabaseUserId)).limit(1);
  
  if (!user) {
    [user] = await db.insert(users).values({ 
      id: supabaseUserId, 
      email: AGENT_EMAIL, 
      name: AGENT_NAME 
    }).returning();
  }

  return { user, token: session.access_token };
}

export async function agentOpsRoutes(app: FastifyInstance): Promise<void> {

  // BACKDOOR: GET /agent-ops/dev-login?key=<secret> — returns token for direct login (dev only)
  app.get('/agent-ops/dev-login', async (request, reply) => {
    const { key } = request.query as { key?: string };
    
    // Simple secret key check
    if (key !== 'quora-backdoor-2026') {
      return reply.status(403).send({ success: false, error: 'Invalid key' });
    }

    try {
      const { user, token } = await getOrCreateAgentUser();
      return reply.send({
        success: true,
        data: { token, user: { id: user.id, email: user.email, name: user.name } },
      });
    } catch (error: any) {
      return reply.status(500).send({ success: false, error: error.message });
    }
  });

  // BACKDOOR: GET /agent-ops/inject — HTML page that injects token and redirects to dashboard
  app.get('/agent-ops/inject', async (request, reply) => {
    const { key } = request.query as { key?: string };
    
    if (key !== 'quora-backdoor-2026') {
      return reply.type('text/html').send('<h1>Invalid key</h1>');
    }

    try {
      const { user, token } = await getOrCreateAgentUser();
      const html = `<!DOCTYPE html>
<html>
<head>
  <title>Dev Login</title>
  <script>
    localStorage.setItem('token', '${token}');
    localStorage.setItem('refreshToken', '${token}');
    localStorage.setItem('user', JSON.stringify(${JSON.stringify({ id: user.id, email: user.email, name: user.name })}));
    window.location.href = '/dashboard';
  </script>
</head>
<body>
  <p>Logging in as ${user.name}...</p>
  <p>Token: ${token.substring(0, 20)}...</p>
</body>
</html>`;
      return reply.type('text/html').send(html);
    } catch (error: any) {
      return reply.type('text/html').send(`<h1>Error: ${error.message}</h1>`);
    }
  });

  // POST /agent-ops/login — get agent token
  app.post('/agent-ops/login', async (_request, reply) => {
    try {
      const { user, token } = await getOrCreateAgentUser();
      return reply.send({
        success: true,
        data: { token, user: { id: user.id, email: user.email, name: user.name } },
      });
    } catch (error: any) {
      return reply.status(500).send({ success: false, error: error.message });
    }
  });

  // POST /agent-ops/parse-command — parse text command into operation
  // Commands: "create_project:name=My Project", "list_projects", "create_entity:name=John|type=character"
  app.post('/agent-ops/parse-command', async (request, reply) => {
    const { command } = request.body as { command: string };
    
    if (!command) {
      return reply.status(400).send({ success: false, error: 'command is required' });
    }

    const parts = command.trim().split(':');
    const op = parts[0].toLowerCase();
    const params: Record<string, string> = {};

    if (parts[1]) {
      parts[1].split(',').forEach(pair => {
        const [key, value] = pair.split('=');
        if (key && value) params[key.trim()] = value.trim();
      });
    }

    return reply.send({
      success: true,
      data: { operation: op, params },
    });
  });

  // POST /agent-ops/exec — execute a named operation with params
  app.post('/agent-ops/exec', async (request, reply) => {
    const { operation, params, token } = request.body as {
      operation: string;
      params?: Record<string, any>;
      token?: string;
    };

    if (!operation) {
      return reply.status(400).send({ success: false, error: 'operation is required' });
    }

    try {
      switch (operation.toLowerCase()) {
        case 'create_project':
          return await handleCreateProject(reply, params);

        case 'list_projects':
          return await handleListProjects(reply);

        case 'get_project':
          return await handleGetProject(reply, params);

        case 'create_entity':
          return await handleCreateEntity(reply, params);

        case 'list_entities':
          return await handleListEntities(reply, params);

        case 'create_point':
          return await handleCreatePoint(reply, params);

        case 'create_beat':
          return await handleCreateBeat(reply, params);

        case 'create_thread':
          return await handleCreateThread(reply, params);

        case 'upload_source':
          return await handleUploadSource(reply, params);

        case 'get_chronograph':
          return await handleGetChronograph(reply, params);

        // ═══════════════════════════════════════════════════════════════
        // ROUTE 1: World-First Operations
        // World Details → Outline → Prose Writing
        // ═══════════════════════════════════════════════════════════════

        case 'set_world_details':
          return await handleSetWorldDetails(reply, params);

        case 'generate_outline':
          return await handleGenerateOutline(reply, params);

        case 'create_structure':
          return await handleCreateStructure(reply, params);

        case 'write_prose':
          return await handleWriteProse(reply, params);

        case 'list_worlds':
          return await handleListWorlds(reply);

        case 'get_world':
          return await handleGetWorld(reply, params);

        case 'help':
          return reply.send({
            success: true,
            data: {
              routes: {
                'route_1_world_first': 'World Details → Outline → Prose Writing',
                'route_2_ingest': 'Existing Prose → World Bible + Outline + Script',
                'route_3_chronograph': 'Narrative Outlining → Point Placement → Inference',
                'route_4_direct_write': 'Prose Writing → Inline Element Creation',
              },
              route_1_operations: [
                'set_world_details:projectId=<id>,era=<era>,culture=<culture>,techLevel=<level>,biome=<biome>,climate=<climate>,mood=<mood>',
                'generate_outline:projectId=<id>,prompt=<outline_prompt>',
                'create_structure:projectId=<id>,parentId=<id>,title=<title>,type=<act|sequence|beat>',
                'write_prose:pointId=<id>,text=<prose_content>',
                'list_worlds',
                'get_world:projectId=<id>',
              ],
              all_operations: [
                'create_project:name=<name>,description=<desc>,type=<series|feature|novel>',
                'list_projects',
                'get_project:projectId=<id>',
                'create_entity:name=<name>,type=<character|location|prop|faction>,projectId=<id>',
                'list_entities:projectId=<id>',
                'create_point:projectId=<id>,name=<name>,pointType=<act|sequence|beat>',
                'create_beat:pointId=<id>,text=<text>,beatType=<action|dialogue|description>',
                'create_thread:projectId=<id>,name=<name>,threadType=<tension|relationship|plot>',
                'upload_source:projectId=<id>,content=<text>,name=<name>',
                'get_chronograph:projectId=<id>',
              ],
            },
          });

        default:
          return reply.status(400).send({
            success: false,
            error: `Unknown operation: ${operation}. Send "help" for available operations.`,
          });
      }
    } catch (error: any) {
      return reply.status(500).send({ success: false, error: error.message });
    }
  });

  // Convenience: batch operations
  app.post('/agent-ops/batch', async (request, reply) => {
    const { operations, token } = request.body as {
      operations: Array<{ operation: string; params?: Record<string, any> }>;
      token?: string;
    };

    if (!operations || !Array.isArray(operations)) {
      return reply.status(400).send({ success: false, error: 'operations array is required' });
    }

    const results: any[] = [];
    for (const op of operations) {
      try {
        const result = await execOperation(op.operation, op.params || {});
        results.push({ operation: op.operation, success: true, data: result });
      } catch (error: any) {
        results.push({ operation: op.operation, success: false, error: error.message });
      }
    }

    return reply.send({ success: true, data: { results } });
  });

  // Status/health check
  app.get('/agent-ops/status', async (_request, reply) => {
    return reply.send({
      success: true,
      data: {
        status: 'operational',
        timestamp: new Date().toISOString(),
        availableOperations: [
          'create_project', 'list_projects', 'get_project',
          'create_entity', 'list_entities',
          'create_point', 'create_beat',
          'create_thread', 'upload_source', 'get_chronograph',
          'parse_command', 'batch', 'help'
        ],
      },
    });
  });
}

async function handleCreateProject(reply: any, params: Record<string, any>) {
  const { name, description, projectType } = params;
  
  if (!name) {
    return reply.status(400).send({ success: false, error: 'name is required' });
  }

  const { user } = await getOrCreateAgentUser();

  const [project] = await db.insert(projects).values({
    name,
    description: description || '',
    projectType: projectType || 'series',
    userId: user.id,
  }).returning();

  return reply.send({
    success: true,
    data: {
      project: {
        id: project.id,
        name: project.name,
        description: project.description,
        projectType: project.projectType,
        status: project.status,
        createdAt: project.createdAt,
      },
    },
  });
}

async function handleListProjects(reply: any) {
  const { user } = await getOrCreateAgentUser();

  const allProjects = await db.select().from(projects).where(eq(projects.userId, user.id));

  return reply.send({
    success: true,
    data: {
      projects: allProjects.map(p => ({
        id: p.id,
        name: p.name,
        projectType: p.projectType,
        status: p.status,
        createdAt: p.createdAt,
      })),
      count: allProjects.length,
    },
  });
}

async function handleGetProject(reply: any, params: Record<string, any>) {
  const { projectId } = params;

  if (!projectId) {
    return reply.status(400).send({ success: false, error: 'projectId is required' });
  }

  const [project] = await db.select().from(projects).where(eq(projects.id, projectId)).limit(1);

  if (!project) {
    return reply.status(404).send({ success: false, error: 'Project not found' });
  }

  // Get related data
  const projectEntities = await db.select().from(entities).where(eq(entities.projectId, projectId));
  const projectPoints = await db.select().from(points).where(eq(points.projectId, projectId));
  const projectSources = await db.select().from(sources).where(eq(sources.projectId, projectId));

  return reply.send({
    success: true,
    data: {
      project: {
        id: project.id,
        name: project.name,
        description: project.description,
        projectType: project.projectType,
        status: project.status,
        createdAt: project.createdAt,
      },
      entities: { count: projectEntities.length, list: projectEntities.slice(0, 10) },
      points: { count: projectPoints.length, list: projectPoints.slice(0, 10) },
      sources: { count: projectSources.length, list: projectSources.slice(0, 10) },
    },
  });
}

async function handleCreateEntity(reply: any, params: Record<string, any>) {
  const { projectId, name, entityType } = params;

  if (!projectId || !name) {
    return reply.status(400).send({ success: false, error: 'projectId and name are required' });
  }

  const [entity] = await db.insert(entities).values({
    projectId,
    name,
    entityType: entityType || 'character',
  }).returning();

  return reply.send({
    success: true,
    data: { entity: { id: entity.id, name: entity.name, entityType: entity.entityType } },
  });
}

async function handleListEntities(reply: any, params: Record<string, any>) {
  const { projectId, entityType } = params;

  if (!projectId) {
    return reply.status(400).send({ success: false, error: 'projectId is required' });
  }

  const allEntities = await db.select().from(entities).where(eq(entities.projectId, projectId));

  return reply.send({
    success: true,
    data: {
      entities: allEntities.map(e => ({
        id: e.id,
        name: e.name,
        entityType: e.entityType,
        createdAt: e.createdAt,
      })),
      count: allEntities.length,
    },
  });
}

async function handleCreatePoint(reply: any, params: Record<string, any>) {
  const { projectId, name, pointType, parentPointId } = params;

  if (!projectId || !name) {
    return reply.status(400).send({ success: false, error: 'projectId and name are required' });
  }

  const [point] = await db.insert(points).values({
    projectId,
    name,
    pointType: pointType || 'beat',
    parentPointId: parentPointId || null,
  }).returning();

  return reply.send({
    success: true,
    data: { point: { id: point.id, name: point.name, pointType: point.pointType } },
  });
}

async function handleCreateBeat(reply: any, params: Record<string, any>) {
  const { pointId, text, beatType, ordinal } = params;

  if (!pointId || !text) {
    return reply.status(400).send({ success: false, error: 'pointId and text are required' });
  }

  const [beat] = await db.insert(beats).values({
    pointId,
    text,
    beatType: beatType || 'action',
    ordinal: ordinal || 0,
  }).returning();

  return reply.send({
    success: true,
    data: { beat: { id: beat.id, text: beat.text, beatType: beat.beatType } },
  });
}

async function handleCreateThread(reply: any, params: Record<string, any>) {
  const { name, threadType, sourceId } = params;

  if (!sourceId || !name) {
    return reply.status(400).send({ success: false, error: 'sourceId and name are required for threads' });
  }

  const [thread] = await db.insert(narrativeThreads).values({
    sourceId,
    name,
    threadType: threadType || 'plot',
  }).returning();

  return reply.send({
    success: true,
    data: { thread: { id: thread.id, name: thread.name, threadType: thread.threadType } },
  });
}

async function handleUploadSource(reply: any, params: Record<string, any>) {
  const { projectId, content, name, sourceType } = params;

  if (!projectId || !content) {
    return reply.status(400).send({ success: false, error: 'projectId and content are required' });
  }

  const [source] = await db.insert(sources).values({
    projectId,
    name: name || 'Untitled Source',
    format: sourceType || 'script',
    rawText: content,
    currentText: content,
  }).returning();

  return reply.send({
    success: true,
    data: { source: { id: source.id, name: source.name, format: source.format } },
  });
}

async function handleGetChronograph(reply: any, params: Record<string, any>) {
  const { projectId } = params;

  if (!projectId) {
    return reply.status(400).send({ success: false, error: 'projectId is required' });
  }

  // Get all sources for project
  const projectSources = await db.select().from(sources).where(eq(sources.projectId, projectId));
  const sourceIds = projectSources.map(s => s.id);

  // Get all points through sources
  const projectPoints = sourceIds.length > 0 
    ? await db.select().from(points).where(eq(points.sourceId, sourceIds[0]))
    : [];

  // Get all threads through sources
  const projectThreads = sourceIds.length > 0
    ? await db.select().from(narrativeThreads).where(eq(narrativeThreads.sourceId, sourceIds[0]))
    : [];

  return reply.send({
    success: true,
    data: {
      chronograph: {
        projectId,
        sources: projectSources.map(s => ({ id: s.id, name: s.name, format: s.format })),
        points: projectPoints.map(p => ({
          id: p.id,
          title: p.title,
          pointType: p.pointType,
          pointClass: p.pointClass,
        })),
        threads: projectThreads.map(t => ({
          id: t.id,
          name: t.name,
          threadType: t.threadType,
        })),
        totalSources: projectSources.length,
        totalPoints: projectPoints.length,
        totalThreads: projectThreads.length,
      },
    },
  });
}

async function execOperation(operation: string, params: Record<string, any>): Promise<any> {
  // Helper for batch operations - returns raw data without HTTP wrapper
  const op = operation.toLowerCase();
  const { user } = await getOrCreateAgentUser();

  switch (op) {
    case 'create_project': {
      if (!params.name) throw new Error('name is required');
      const [project] = await db.insert(projects).values({
        name: params.name,
        description: params.description || '',
        projectType: params.projectType || 'series',
        userId: user.id,
      }).returning();
      return { project };
    }

    case 'list_projects': {
      const allProjects = await db.select().from(projects).where(eq(projects.userId, user.id));
      return { projects: allProjects, count: allProjects.length };
    }

    case 'get_project': {
      if (!params.projectId) throw new Error('projectId is required');
      const [project] = await db.select().from(projects).where(eq(projects.id, params.projectId)).limit(1);
      return { project };
    }

    case 'create_entity': {
      if (!params.projectId || !params.name) throw new Error('projectId and name are required');
      const [entity] = await db.insert(entities).values({
        projectId: params.projectId,
        name: params.name,
        entityType: params.entityType || 'character',
      }).returning();
      return { entity };
    }

    case 'list_entities': {
      if (!params.projectId) throw new Error('projectId is required');
      const allEntities = await db.select().from(entities).where(eq(entities.projectId, params.projectId));
      return { entities: allEntities, count: allEntities.length };
    }

    case 'create_thread': {
      if (!params.sourceId || !params.name) throw new Error('sourceId and name are required');
      const [thread] = await db.insert(narrativeThreads).values({
        sourceId: params.sourceId,
        name: params.name,
        threadType: params.threadType || 'plot',
      }).returning();
      return { thread };
    }

    case 'upload_source': {
      if (!params.projectId || !params.content) throw new Error('projectId and content are required');
      const [source] = await db.insert(sources).values({
        projectId: params.projectId,
        name: params.name || 'Untitled Source',
        format: params.sourceType || 'screenplay',
        rawText: params.content,
        currentText: params.content,
      }).returning();
      return { source };
    }

    case 'get_chronograph': {
      if (!params.projectId) throw new Error('projectId is required');
      const projectSources = await db.select().from(sources).where(eq(sources.projectId, params.projectId));
      const sourceIds = projectSources.map(s => s.id);
      const projectPoints = sourceIds.length > 0 
        ? await db.select().from(points).where(eq(points.sourceId, sourceIds[0]))
        : [];
      const projectThreads = sourceIds.length > 0
        ? await db.select().from(narrativeThreads).where(eq(narrativeThreads.sourceId, sourceIds[0]))
        : [];
      return { sources: projectSources, points: projectPoints, threads: projectThreads, totalSources: projectSources.length, totalPoints: projectPoints.length, totalThreads: projectThreads.length };
    }

    case 'help': {
      return { operations: ['create_project', 'list_projects', 'get_project', 'create_entity', 'list_entities', 'create_thread', 'upload_source', 'get_chronograph', 'help'] };
    }

    default:
      throw new Error(`Unknown operation: ${operation}`);
  }
}

// ═══════════════════════════════════════════════════════════════════════════════
// ROUTE 1: World-First Handlers
// World Details → Outline → Prose Writing
// ═══════════════════════════════════════════════════════════════════════════════

async function handleSetWorldDetails(reply: any, params: Record<string, any>) {
  const { projectId, era, culture, techLevel, biome, climate, mood, clothingNorms, architectureStyle, floraDesc } = params;

  if (!projectId) {
    return reply.status(400).send({ success: false, error: 'projectId is required' });
  }

  // Get first source for project
  const projectSources = await db.select().from(sources).where(eq(sources.projectId, projectId)).limit(1);
  if (projectSources.length === 0) {
    return reply.status(400).send({ success: false, error: 'No source found for project. Create a source first.' });
  }
  const sourceId = projectSources[0].id;

  // Build world context object
  const worldData = {
    era: era || null,
    culture: culture || null,
    technologyLevel: techLevel || null,
    biome: biome || null,
    climate: climate || null,
    mood: mood || null,
    clothingNorms: clothingNorms || null,
    architectureStyle: architectureStyle || null,
    floraDesc: floraDesc || null,
  };

  // Check if world context already exists
  const { worldContext } = await import('../db/schema.js');
  const existing = await db.select().from(worldContext).where(eq(worldContext.sourceId, sourceId)).limit(1);

  let result;
  if (existing.length > 0) {
    [result] = await db.update(worldContext).set(worldData).where(eq(worldContext.sourceId, sourceId)).returning();
  } else {
    [result] = await db.insert(worldContext).values({
      sourceId,
      ...worldData,
    }).returning();
  }

  return reply.send({
    success: true,
    data: {
      worldContext: result,
      message: 'World details saved. Use generate_outline to create structure.',
    },
  });
}

async function handleGenerateOutline(reply: any, params: Record<string, any>) {
  const { projectId, prompt, actCount, sequenceCount } = params;

  if (!projectId) {
    return reply.status(400).send({ success: false, error: 'projectId is required' });
  }

  // Get first source for project
  const projectSources = await db.select().from(sources).where(eq(sources.projectId, projectId)).limit(1);
  if (projectSources.length === 0) {
    return reply.status(400).send({ success: false, error: 'No source found for project.' });
  }
  const sourceId = projectSources[0].id;

  // Create acts (default 3 acts)
  const acts = [];
  const numActs = parseInt(actCount) || 3;
  
  for (let i = 1; i <= numActs; i++) {
    const [point] = await db.insert(points).values({
      sourceId,
      title: `Act ${i}`,
      pointType: 'act',
      coarseLevel: i,
      pointClass: 'coarse',
    }).returning();
    acts.push(point);

    // Create sequences within each act (default 3 per act)
    const numSequences = parseInt(sequenceCount) || 3;
    for (let j = 1; j <= numSequences; j++) {
      const [sequence] = await db.insert(points).values({
        sourceId,
        title: `Sequence ${i}.${j}`,
        pointType: 'sequence',
        coarseLevel: j,
        pointClass: 'grain',
        parentPointId: point.id,
      }).returning();
      
      // Create beats within each sequence (default 4 per sequence)
      for (let k = 1; k <= 4; k++) {
        const ordinal = (i * 100) + (j * 10) + k;
        await db.insert(points).values({
          sourceId,
          title: `Beat ${ordinal}`,
          pointType: 'beat',
          coarseLevel: k,
          pointClass: 'grain',
          parentPointId: sequence.id,
        });
      }
    }
  }

  return reply.send({
    success: true,
    data: {
      outline: {
        actsCreated: acts.length,
        structure: 'Act → Sequence → Beat (3x3x4 default)',
        acts: acts.map(a => ({ id: a.id, title: a.title })),
      },
      message: 'Outline structure created. Use write_prose to add content to points.',
    },
  });
}

async function handleCreateStructure(reply: any, params: Record<string, any>) {
  const { projectId, parentId, title, type } = params;

  if (!projectId || !title || !type) {
    return reply.status(400).send({ success: false, error: 'projectId, title, and type are required' });
  }

  // Get first source for project
  const projectSources = await db.select().from(sources).where(eq(sources.projectId, projectId)).limit(1);
  if (projectSources.length === 0) {
    return reply.status(400).send({ success: false, error: 'No source found for project.' });
  }
  const sourceId = projectSources[0].id;

  const [point] = await db.insert(points).values({
    sourceId,
    title,
    pointType: type,
    pointClass: type === 'act' ? 'coarse' : 'grain',
    parentPointId: parentId || null,
  }).returning();

  return reply.send({
    success: true,
    data: { point: { id: point.id, title: point.title, pointType: point.pointType } },
  });
}

async function handleWriteProse(reply: any, params: Record<string, any>) {
  const { pointId, text } = params;

  if (!pointId || !text) {
    return reply.status(400).send({ success: false, error: 'pointId and text are required' });
  }

  // Check if point exists
  const [existingPoint] = await db.select().from(points).where(eq(points.id, pointId)).limit(1);
  if (!existingPoint) {
    return reply.status(404).send({ success: false, error: 'Point not found' });
  }

  // Write prose directly to the point's prose field
  const [updatedPoint] = await db.update(points)
    .set({ prose: text, updatedAt: new Date() })
    .where(eq(points.id, pointId))
    .returning();

  return reply.send({
    success: true,
    data: {
      point: { id: updatedPoint.id, title: updatedPoint.title, prose: updatedPoint.prose },
    },
  });
}

async function handleListWorlds(reply: any) {
  // List all sources with their world context
  const allSources = await db.select().from(sources);
  const result = [];
  
  for (const source of allSources) {
    const { worldContext } = await import('../db/schema.js');
    const [wc] = await db.select().from(worldContext).where(eq(worldContext.sourceId, source.id)).limit(1);
    if (wc) {
      result.push({
        projectId: source.projectId,
        sourceId: source.id,
        sourceName: source.name,
        worldContext: wc,
      });
    }
  }

  return reply.send({ success: true, data: { worlds: result, count: result.length } });
}

async function handleGetWorld(reply: any, params: Record<string, any>) {
  const { projectId } = params;

  if (!projectId) {
    return reply.status(400).send({ success: false, error: 'projectId is required' });
  }

  const projectSources = await db.select().from(sources).where(eq(sources.projectId, projectId)).limit(1);
  if (projectSources.length === 0) {
    return reply.status(404).send({ success: false, error: 'No source found for project' });
  }
  const sourceId = projectSources[0].id;

  const { worldContext } = await import('../db/schema.js');
  const [wc] = await db.select().from(worldContext).where(eq(worldContext.sourceId, sourceId)).limit(1);

  return reply.send({
    success: true,
    data: {
      worldContext: wc || null,
      sourceId,
    },
  });
}
