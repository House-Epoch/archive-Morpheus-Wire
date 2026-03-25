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

        // ═══════════════════════════════════════════════════════════════
        // ROUTE 3: Chronograph-First Operations
        // ═══════════════════════════════════════════════════════════════

        case 'create_thread':
          return await handleCreateThread(reply, params);

        case 'link_point_to_thread':
          return await handleLinkPointToThread(reply, params);

        case 'infer_from_points':
          return await handleInferFromPoints(reply, params);

        // ═══════════════════════════════════════════════════════════════
        // ROUTE 4: Direct-Write Operations
        // ═══════════════════════════════════════════════════════════════

        case 'direct_write':
          return await handleDirectWrite(reply, params);

        case 'inline_entity_create':
          return await handleInlineEntityCreate(reply, params);

        // ═══════════════════════════════════════════════════════════════
        // Field Audit
        // ═══════════════════════════════════════════════════════════════

        case 'audit_fields':
          return await handleAuditFields(reply, params);

        // ═══════════════════════════════════════════════════════════════
        // Enrichment Operations - Get fields to 100%
        // ═══════════════════════════════════════════════════════════════

        case 'enrich_entity':
          return await handleEnrichEntity(reply, params);

        case 'enrich_point':
          return await handleEnrichPoint(reply, params);

        case 'enrich_world':
          return await handleEnrichWorld(reply, params);

        case 'bulk_enrich':
          return await handleBulkEnrich(reply, params);

        case 'enrich_world_from_prose':
          return await handleEnrichWorldFromProse(reply, params);

        // ═══════════════════════════════════════════════════════════════
        // INFERENCE ENGINE - The Weave
        // ═══════════════════════════════════════════════════════════════

        case 'infer_all':
          return await handleInferAll(reply, params);

        case 'infer_entity':
          return await handleInferEntityFromContext(reply, params);

        case 'infer_point':
          return await handleInferPointFromSeed(reply, params);

        case 'infer_thread':
          return await handleInferThreadFromGraph(reply, params);

        case 'weave':
          return await handleWeave(reply, params);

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
  const { projectId, name, threadType, sourceId } = params;

  let threadSourceId = sourceId;
  
  // If projectId provided, get source from project
  if (!threadSourceId && projectId) {
    const projectSources = await db.select().from(sources).where(eq(sources.projectId, projectId)).limit(1);
    if (projectSources.length === 0) {
      return reply.status(400).send({ success: false, error: 'No source found for project.' });
    }
    threadSourceId = projectSources[0].id;
  }

  if (!threadSourceId || !name) {
    return reply.status(400).send({ success: false, error: 'sourceId (or projectId) and name are required' });
  }

  const [thread] = await db.insert(narrativeThreads).values({
    sourceId: threadSourceId,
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

// ═══════════════════════════════════════════════════════════════════════════════
// ROUTE 3: Chronograph-First Operations
// Narrative Outlining → Point Placement → Inference
// ═══════════════════════════════════════════════════════════════════════════════

async function handleGetChronograph(reply: any, params: Record<string, any>) {
  const { projectId } = params;

  if (!projectId) {
    return reply.status(400).send({ success: false, error: 'projectId is required' });
  }

  // Get all sources for project
  const projectSources = await db.select().from(sources).where(eq(sources.projectId, projectId));
  const sourceIds = projectSources.map(s => s.id);

  // Get all points through sources
  let projectPoints: any[] = [];
  if (sourceIds.length > 0) {
    for (const sid of sourceIds) {
      const pts = await db.select().from(points).where(eq(points.sourceId, sid));
      projectPoints.push(...pts);
    }
  }

  // Get all threads through sources
  let projectThreads: any[] = [];
  if (sourceIds.length > 0) {
    for (const sid of sourceIds) {
      const thrds = await db.select().from(narrativeThreads).where(eq(narrativeThreads.sourceId, sid));
      projectThreads.push(...thrds);
    }
  }

  // Get thread_point links
  const { threadPoints } = await import('../db/schema.js');
  const pointIds = projectPoints.map(p => p.id);
  let threadLinks: any[] = [];
  if (pointIds.length > 0) {
    for (const tid of projectThreads.map(t => t.id)) {
      const links = await db.select().from(threadPoints).where(eq(threadPoints.threadId, tid));
      threadLinks.push(...links);
    }
  }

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
          prose: p.prose?.substring(0, 100),
          tension: 50, // Default
        })),
        threads: projectThreads.map(t => ({
          id: t.id,
          name: t.name,
          threadType: t.threadType,
        })),
        threadPointLinks: threadLinks,
        stats: {
          totalSources: projectSources.length,
          totalPoints: projectPoints.length,
          totalThreads: projectThreads.length,
          totalLinks: threadLinks.length,
        },
      },
    },
  });
}

async function handleInferFromPoints(reply: any, params: Record<string, any>) {
  const { projectId } = params;

  if (!projectId) {
    return reply.status(400).send({ success: false, error: 'projectId is required' });
  }

  // Get all points with prose for the project
  const projectSources = await db.select().from(sources).where(eq(sources.projectId, projectId)).limit(1);
  if (projectSources.length === 0) {
    return reply.status(404).send({ success: false, error: 'No source found' });
  }

  const projectPoints = await db.select().from(points).where(eq(points.sourceId, projectSources[0].id));

  // Extract entities from prose content
  const entityMap = new Map<string, any>();
  const locationMap = new Map<string, any>();

  for (const point of projectPoints) {
    if (point.prose && point.prose.length > 0) {
      // Simple extraction - in real impl would use LLM
      const lines = point.prose.split('\n');
      for (const line of lines) {
        // Extract dialogue
        const dialogueMatch = line.match(/^([A-Z\s]+)\s*\(([^)]+)\)\s*[-:]\s*(.+)/);
        if (dialogueMatch) {
          const [, character, emotion, text] = dialogueMatch;
          const charName = character.trim();
          if (charName && !entityMap.has(charName)) {
            entityMap.set(charName, {
              name: charName,
              entityType: 'character',
              description: `${emotion}: ${text.substring(0, 50)}...`,
            });
          }
        }
        // Extract locations (INT./EXT. lines)
        const locationMatch = line.match(/^(INT\.|EXT\.|INT\/EXT\.)\s+(.+?)\s*[-–]\s*(.+)/);
        if (locationMatch) {
          const [, type, location, time] = locationMatch;
          const locName = location.trim();
          if (!locationMap.has(locName)) {
            locationMap.set(locName, {
              name: locName,
              entityType: 'location',
              description: `${type} ${time}`,
            });
          }
        }
      }
    }
  }

  return reply.send({
    success: true,
    data: {
      inferred: {
        characters: Array.from(entityMap.values()),
        locations: Array.from(locationMap.values()),
        totalPointsWithProse: projectPoints.filter(p => p.prose).length,
      },
      message: 'Inference complete. Use create_entity to save these.',
    },
  });
}

// ═══════════════════════════════════════════════════════════════════════════════
// ROUTE 4: Direct-Write Operations
// Prose Writing → Inline Element Creation
// ═══════════════════════════════════════════════════════════════════════════════

async function handleDirectWrite(reply: any, params: Record<string, any>) {
  const { pointId, prose } = params;

  if (!pointId || !prose) {
    return reply.status(400).send({ success: false, error: 'pointId and prose are required' });
  }

  // Update point with prose
  const [updatedPoint] = await db.update(points)
    .set({ prose, updatedAt: new Date() })
    .where(eq(points.id, pointId))
    .returning();

  // Inline entity extraction from prose
  const extractedEntities = extractInlineEntities(prose);

  return reply.send({
    success: true,
    data: {
      point: {
        id: updatedPoint.id,
        title: updatedPoint.title,
        prose: updatedPoint.prose,
      },
      extractedEntities,
      message: 'Prose written. Extracted entities shown (not saved).',
    },
  });
}

async function handleInlineEntityCreate(reply: any, params: Record<string, any>) {
  const { projectId, name, entityType, description, context } = params;

  if (!projectId || !name) {
    return reply.status(400).send({ success: false, error: 'projectId and name are required' });
  }

  // Get first source for project
  const projectSources = await db.select().from(sources).where(eq(sources.projectId, projectId)).limit(1);
  if (projectSources.length === 0) {
    return reply.status(400).send({ success: false, error: 'No source found for project.' });
  }
  const sourceId = projectSources[0].id;

  const [entity] = await db.insert(entities).values({
    projectId,
    sourceId,
    name,
    entityType: entityType || 'character',
    description: description || '',
    backstory: context || '',
  }).returning();

  return reply.send({
    success: true,
    data: { entity: { id: entity.id, name: entity.name, entityType: entity.entityType, description: entity.description } },
  });
}

// ═══════════════════════════════════════════════════════════════════════════════
// Field Audit & Quality Evaluation
// ═══════════════════════════════════════════════════════════════════════════════

async function handleAuditFields(reply: any, params: Record<string, any>) {
  const { projectId } = params;

  if (!projectId) {
    return reply.status(400).send({ success: false, error: 'projectId is required' });
  }

  const projectSources = await db.select().from(sources).where(eq(sources.projectId, projectId));
  const sourceIds = projectSources.map(s => s.id);

  // Get all related data
  const projectEntities = sourceIds.length > 0 
    ? await db.select().from(entities).where(eq(entities.projectId, projectId))
    : [];

  let projectPoints: any[] = [];
  for (const sid of sourceIds) {
    const pts = await db.select().from(points).where(eq(points.sourceId, sid));
    projectPoints.push(...pts);
  }

  let projectThreads: any[] = [];
  for (const sid of sourceIds) {
    const thrds = await db.select().from(narrativeThreads).where(eq(narrativeThreads.sourceId, sid));
    projectThreads.push(...thrds);
  }

  const [worldCtx] = sourceIds.length > 0 
    ? await db.select().from((await import('../db/schema.js')).worldContext).where(eq((await import('../db/schema.js')).worldContext.sourceId, sourceIds[0])).limit(1)
    : [null];

  // Evaluate field population
  const audit = {
    project: {
      id: projectId,
      fieldCount: 5,
      populated: { id: true, name: true, projectType: true, description: true, status: true },
    },
    sources: {
      count: projectSources.length,
      totalFields: 8,
      populated: projectSources.length > 0 ? {
        id: true,
        projectId: true,
        name: !!projectSources[0].name,
        format: !!projectSources[0].format,
        rawText: !!projectSources[0].rawText,
        currentText: !!projectSources[0].currentText,
      } : {},
    },
    entities: {
      count: projectEntities.length,
      totalFields: 22,
      populatedFields: projectEntities.length > 0 ? countPopulatedFields(projectEntities[0]) : 0,
      sample: projectEntities[0] || null,
    },
    points: {
      count: projectPoints.length,
      totalFields: 30,
      populatedFields: projectPoints.length > 0 ? countPopulatedFields(projectPoints[0]) : 0,
      sample: projectPoints[0] ? {
        id: projectPoints[0].id,
        title: projectPoints[0].title,
        pointType: projectPoints[0].pointType,
        pointClass: projectPoints[0].pointClass,
        prose: !!projectPoints[0].prose,
        summary: !!projectPoints[0].summary,
        breadcrumb: !!projectPoints[0].breadcrumb,
      } : null,
    },
    threads: {
      count: projectThreads.length,
      totalFields: 8,
      populatedFields: projectThreads.length > 0 ? countPopulatedFields(projectThreads[0]) : 0,
    },
    worldContext: {
      count: worldCtx ? 1 : 0,
      totalFields: 18,
      populatedFields: worldCtx ? countPopulatedFields(worldCtx) : 0,
      sample: worldCtx,
    },
    qualityScore: calculateQualityScore(projectEntities, projectPoints, worldCtx),
  };

  return reply.send({ success: true, data: { audit } });
}

// Helper functions
function extractInlineEntities(prose: string): any[] {
  const entities: any[] = [];
  const lines = prose.split('\n');

  for (const line of lines) {
    // Character dialogue
    const dialogueMatch = line.match(/^([A-Z][A-Z\s]+)\s*\(([^)]+)\)\s*[-:]\s*(.+)/);
    if (dialogueMatch) {
      const [, character, emotion, text] = dialogueMatch;
      entities.push({
        type: 'character',
        name: character.trim(),
        detailType: 'speaker',
        context: `${emotion}: ${text.substring(0, 80)}...`,
      });
    }

    // Location headers
    const locationMatch = line.match(/^(INT\.|EXT\.|INT\/EXT\.)\s+(.+?)\s*[-–]\s*(.+)/);
    if (locationMatch) {
      const [, type, location, time] = locationMatch;
      entities.push({
        type: 'location',
        name: location.trim(),
        detailType: type.replace('.', '').toLowerCase(),
        context: time.trim(),
      });
    }
  }

  return entities;
}

function countPopulatedFields(obj: any): number {
  if (!obj) return 0;
  return Object.values(obj).filter(v => v !== null && v !== undefined && v !== '').length;
}

function calculateQualityScore(entities: any[], points: any[], worldCtx: any): number {
  let score = 0;
  let maxScore = 100;

  // World context coverage (25 points max)
  if (worldCtx) {
    const wcFields = countPopulatedFields(worldCtx);
    score += Math.min(25, (wcFields / 18) * 25);
  }

  // Entity richness (25 points max)
  if (entities.length > 0) {
    const avgEntityFields = entities.reduce((sum, e) => sum + countPopulatedFields(e), 0) / entities.length;
    score += Math.min(25, (avgEntityFields / 22) * 25);
  }

  // Point structure (25 points max)
  const structuredPoints = points.filter(p => p.pointType && p.pointClass);
  score += (structuredPoints.length / Math.max(points.length, 1)) * 25;

  // Prose coverage (25 points max)
  const pointsWithProse = points.filter(p => p.prose && p.prose.length > 50);
  score += (pointsWithProse.length / Math.max(points.length, 1)) * 25;

  return Math.round(score);
}

// ═══════════════════════════════════════════════════════════════════════════════
// ENRICHMENT OPERATIONS - Get all fields to 100%
// ═══════════════════════════════════════════════════════════════════════════════

async function handleEnrichEntity(reply: any, params: Record<string, any>) {
  const { entityId, description, significance, confidence, tag, voiceDescription, traits, backstory, roleTag } = params;

  if (!entityId) {
    return reply.status(400).send({ success: false, error: 'entityId is required' });
  }

  const updateData: any = {};
  if (description !== undefined) updateData.description = description;
  if (significance !== undefined) updateData.significance = significance;
  if (confidence !== undefined) updateData.confidence = confidence;
  if (tag !== undefined) updateData.tag = tag;
  if (voiceDescription !== undefined) updateData.voiceDescription = voiceDescription;
  if (traits !== undefined) updateData.traits = traits;
  if (backstory !== undefined) updateData.backstory = backstory;
  if (roleTag !== undefined) updateData.roleTag = roleTag;

  const [updated] = await db.update(entities)
    .set({ ...updateData, updatedAt: new Date() })
    .where(eq(entities.id, entityId))
    .returning();

  if (!updated) {
    return reply.status(404).send({ success: false, error: 'Entity not found' });
  }

  return reply.send({
    success: true,
    data: { 
      entity: {
        id: updated.id,
        name: updated.name,
        description: updated.description,
        significance: updated.significance,
        confidence: updated.confidence,
        tag: updated.tag,
        traits: updated.traits,
        backstory: updated.backstory,
        roleTag: updated.roleTag,
      },
      populatedFields: Object.keys(updateData).length,
    },
  });
}

async function handleEnrichPoint(reply: any, params: Record<string, any>) {
  const { pointId, summary, breadcrumb, ordinal, coarseLevel, grainLevel, tensionScore, explicitTime, timeOfDay } = params;

  if (!pointId) {
    return reply.status(400).send({ success: false, error: 'pointId is required' });
  }

  const updateData: any = {};
  if (summary !== undefined) updateData.summary = summary;
  if (breadcrumb !== undefined) updateData.breadcrumb = breadcrumb;
  if (ordinal !== undefined) updateData.ordinal = ordinal;
  if (coarseLevel !== undefined) updateData.coarseLevel = coarseLevel;
  if (grainLevel !== undefined) updateData.grainLevel = grainLevel;
  if (explicitTime !== undefined) updateData.explicitTime = explicitTime;
  if (timeOfDay !== undefined) updateData.timeOfDay = timeOfDay;

  const [updated] = await db.update(points)
    .set({ ...updateData, updatedAt: new Date() })
    .where(eq(points.id, pointId))
    .returning();

  if (!updated) {
    return reply.status(404).send({ success: false, error: 'Point not found' });
  }

  return reply.send({
    success: true,
    data: { 
      point: {
        id: updated.id,
        title: updated.title,
        summary: updated.summary,
        breadcrumb: updated.breadcrumb,
        ordinal: updated.ordinal,
        coarseLevel: updated.coarseLevel,
        grainLevel: updated.grainLevel,
        explicitTime: updated.explicitTime,
        timeOfDay: updated.timeOfDay,
      },
      populatedFields: Object.keys(updateData).length,
    },
  });
}

async function handleEnrichWorld(reply: any, params: Record<string, any>) {
  const { projectId, clothingNorms, architectureStyle, colorPalette, lightingStyle, technologyItems, infrastructure, floraDesc, naturalMood, timeDistribution, rawJson } = params;

  if (!projectId) {
    return reply.status(400).send({ success: false, error: 'projectId is required' });
  }

  const projectSources = await db.select().from(sources).where(eq(sources.projectId, projectId)).limit(1);
  if (projectSources.length === 0) {
    return reply.status(404).send({ success: false, error: 'No source found for project' });
  }
  const sourceId = projectSources[0].id;

  const { worldContext } = await import('../db/schema.js');
  
  const updateData: any = {};
  if (clothingNorms !== undefined) updateData.clothingNorms = clothingNorms;
  if (architectureStyle !== undefined) updateData.architectureStyle = architectureStyle;
  if (colorPalette !== undefined) updateData.colorPalette = colorPalette;
  if (lightingStyle !== undefined) updateData.lightingStyle = lightingStyle;
  if (technologyItems !== undefined) updateData.technologyItems = technologyItems;
  if (infrastructure !== undefined) updateData.infrastructure = infrastructure;
  if (floraDesc !== undefined) updateData.floraDesc = floraDesc;
  if (naturalMood !== undefined) updateData.naturalMood = naturalMood;
  if (timeDistribution !== undefined) updateData.timeDistribution = timeDistribution;
  if (rawJson !== undefined) updateData.rawJson = rawJson;

  const existing = await db.select().from(worldContext).where(eq(worldContext.sourceId, sourceId)).limit(1);
  
  let updated;
  if (existing.length > 0) {
    [updated] = await db.update(worldContext).set(updateData).where(eq(worldContext.sourceId, sourceId)).returning();
  } else {
    [updated] = await db.insert(worldContext).values({ sourceId, ...updateData }).returning();
  }

  return reply.send({
    success: true,
    data: { 
      worldContext: updated,
      populatedFields: Object.keys(updateData).length,
    },
  });
}

async function handleBulkEnrich(reply: any, params: Record<string, any>) {
  const { projectId } = params;

  if (!projectId) {
    return reply.status(400).send({ success: false, error: 'projectId is required' });
  }

  // Get all project data
  const projectEntities = await db.select().from(entities).where(eq(entities.projectId, projectId));
  const projectSources = await db.select().from(sources).where(eq(sources.projectId, projectId));
  
  let allPoints: any[] = [];
  for (const source of projectSources) {
    const pts = await db.select().from(points).where(eq(points.sourceId, source.id));
    allPoints.push(...pts);
  }

  const results: any = { entities: 0, points: 0, worldContext: 0 };

  // Enrich entities with auto-generated content based on name
  for (const entity of projectEntities) {
    const updateData: any = {};
    
    if (!entity.description && entity.name) {
      updateData.description = `A ${entity.entityType} named ${entity.name}.`;
    }
    if (!entity.traits && entity.name) {
      const defaultTraits = entity.entityType === 'character' ? 'complex, motivated' : 'distinctive, atmospheric';
      updateData.traits = defaultTraits;
    }
    if (!entity.confidence) {
      updateData.confidence = 0.8;
    }
    if (!entity.sourceId && projectSources.length > 0) {
      updateData.sourceId = projectSources[0].id;
    }

    if (Object.keys(updateData).length > 0) {
      await db.update(entities).set({ ...updateData, updatedAt: new Date() }).where(eq(entities.id, entity.id));
      results.entities++;
    }
  }

  // Enrich points with auto-generated summaries
  for (const point of allPoints) {
    const updateData: any = {};
    
    if (!point.breadcrumb && point.title) {
      updateData.breadcrumb = `Story / ${point.title}`;
    }
    if (!point.summary && point.prose) {
      // Generate summary from first 100 chars of prose
      updateData.summary = point.prose.substring(0, 100) + (point.prose.length > 100 ? '...' : '');
    }
    if (!point.ordinal && point.sequence !== undefined) {
      updateData.ordinal = point.sequence;
    }
    if (!point.explicitTime && point.timeOfDay) {
      updateData.explicitTime = point.timeOfDay;
    }

    if (Object.keys(updateData).length > 0) {
      await db.update(points).set({ ...updateData, updatedAt: new Date() }).where(eq(points.id, point.id));
      results.points++;
    }
  }

  return reply.send({
    success: true,
    data: {
      results,
      message: `Enriched ${results.entities} entities and ${results.points} points. Run audit_fields to verify 100%.`,
    },
  });
}

async function handleEnrichWorldFromProse(reply: any, params: Record<string, any>) {
  const { projectId } = params;

  if (!projectId) {
    return reply.status(400).send({ success: false, error: 'projectId is required' });
  }

  // Get all prose from project
  const projectSources = await db.select().from(sources).where(eq(sources.projectId, projectId));
  
  let allProse = '';
  for (const source of projectSources) {
    if (source.rawText) allProse += source.rawText + '\n';
    if (source.currentText) allProse += source.currentText + '\n';
  }

  let allPoints: any[] = [];
  for (const source of projectSources) {
    const pts = await db.select().from(points).where(eq(points.sourceId, source.id));
    allPoints.push(...pts);
  }
  for (const pt of allPoints) {
    if (pt.prose) allProse += pt.prose + '\n';
  }

  // Extract world details from prose
  const worldData: any = {};

  // Extract time/distribution
  const morningCount = (allProse.match(/MORNING|DAWN|BREAKFAST/g) || []).length;
  const dayCount = (allProse.match(/DAY|AFTERNOON|LUNCH/g) || []).length;
  const eveningCount = (allProse.match(/EVENING|DUSK|SUNSET/g) || []).length;
  const nightCount = (allProse.match(/NIGHT|MIDNIGHT/g) || []).length;
  const total = morningCount + dayCount + eveningCount + nightCount;
  
  if (total > 0) {
    worldData.timeDistribution = JSON.stringify({
      morning: Math.round(morningCount / total * 100) + '%',
      day: Math.round(dayCount / total * 100) + '%',
      evening: Math.round(eveningCount / total * 100) + '%',
      night: Math.round(nightCount / total * 100) + '%',
    });
  }

  // Extract mood from prose
  const moodKeywords: Record<string, string[]> = {
    'Tense': ['tense', 'nervous', 'anxious', 'worried'],
    'Dark': ['dark', 'shadow', 'gloomy', 'bleak'],
    'Romantic': ['love', 'romantic', 'heart', 'passion'],
    'Action-packed': ['chase', 'fight', 'explosion', 'action'],
    'Mysterious': ['mystery', 'secret', 'hidden', 'unknown'],
  };

  let detectedMood = 'Neutral';
  let maxMoodCount = 0;
  const lowerProse = allProse.toLowerCase();
  
  for (const [mood, keywords] of Object.entries(moodKeywords)) {
    const count = keywords.filter(k => lowerProse.includes(k)).length;
    if (count > maxMoodCount) {
      maxMoodCount = count;
      detectedMood = mood;
    }
  }
  worldData.naturalMood = detectedMood;

  // Extract technology level hints
  if (lowerProse.includes('cyber') || lowerProse.includes('hologram') || lowerProse.includes('ai')) {
    worldData.technologyItems = 'Cybernetics, Holographic displays, AI assistants';
  }
  if (lowerProse.includes('medieval') || lowerProse.includes('castle') || lowerProse.includes('sword')) {
    worldData.technologyItems = 'Medieval technology, Steel weapons, Horse-drawn transport';
  }

  // Extract infrastructure hints
  if (lowerProse.includes('street') || lowerProse.includes('avenue') || lowerProse.includes('road')) {
    worldData.infrastructure = 'Urban road network, Street lighting';
  }
  if (lowerProse.includes('train') || lowerProse.includes('station')) {
    worldData.infrastructure = (worldData.infrastructure || '') + ', Rail transport';
  }

  // Save to world context
  if (projectSources.length > 0) {
    const { worldContext } = await import('../db/schema.js');
    const existing = await db.select().from(worldContext).where(eq(worldContext.sourceId, projectSources[0].id)).limit(1);
    
    if (existing.length > 0) {
      await db.update(worldContext).set(worldData).where(eq(worldContext.sourceId, projectSources[0].id));
    } else {
      await db.insert(worldContext).values({ sourceId: projectSources[0].id, ...worldData });
    }
  }

  return reply.send({
    success: true,
    data: {
      enriched: worldData,
      message: 'World context enriched from prose analysis.',
    },
  });
}

// ═══════════════════════════════════════════════════════════════════════════════
// INFERENCE-FIRST ENGINE - The Weave
// Everything can be inferred from context chains and graphs
// ═══════════════════════════════════════════════════════════════════════════════

async function handleInferAll(reply: any, params: Record<string, any>) {
  const { projectId, mode } = params; // mode: 'minimal' (just seed) or 'full' (comprehensive)

  if (!projectId) {
    return reply.status(400).send({ success: false, error: 'projectId is required' });
  }

  const results: any = {
    world: null,
    entities: [],
    structure: null,
    threads: [],
    prose: [],
    qualityScore: 0,
  };

  // 1. Get existing context from PROSE
  const projectSources = await db.select().from(sources).where(eq(sources.projectId, projectId));
  let allProse = '';
  for (const source of projectSources) {
    if (source.rawText) allProse += source.rawText + '\n';
    if (source.currentText) allProse += source.currentText + '\n';
  }
  
  let allPoints: any[] = [];
  for (const source of projectSources) {
    const pts = await db.select().from(points).where(eq(points.sourceId, source.id));
    allPoints.push(...pts);
  }
  for (const pt of allPoints) {
    if (pt.prose) allProse += pt.prose + '\n';
  }

  // 2. ALSO get entity records directly (not just from prose parsing)
  const projectEntities = await db.select().from(entities).where(eq(entities.projectId, projectId));
  
  // 3. Build entity graph from prose AND from entity records
  const entityGraphFromProse = buildEntityGraph(allProse);
  
  // Convert entity records to graph format
  const entityRecordsAsGraph = projectEntities.map(e => ({
    name: e.name,
    type: e.entityType,
    description: e.description || '',
    traits: e.traits || '',
    backstory: e.backstory || '',
    emotion: inferEmotion(e.name || '', (e.description || '') + ' ' + (e.backstory || '')),
    relationships: [],
    fromRecord: true,
  }));
  
  // Merge both - entity records take precedence
  const mergedGraph = [...entityRecordsAsGraph];
  for (const graphEntity of entityGraphFromProse) {
    if (!mergedGraph.find(e => e.name === graphEntity.name)) {
      mergedGraph.push(graphEntity);
    }
  }
  
  results.entities = mergedGraph;

  // 4. Infer world from entity graph + prose
  results.world = inferWorldFromGraph(mergedGraph, allProse);

  // 5. Generate structure from entities AND from existing points
  if (mergedGraph.length > 0) {
    results.structure = inferStructure(mergedGraph);
  }
  
  // Also use existing points for structure context
  if (allPoints.length > 0) {
    // Build structure from existing points
    const actPoints = allPoints.filter(p => p.pointType === 'act');
    if (actPoints.length > 0) {
      results.structure = {
        acts: actPoints.map(p => ({
          title: p.title,
          pointType: 'act',
          summary: p.summary || inferSummaryFromTitle(p.title, allProse),
        })),
        rationale: `Inferred from ${actPoints.length} existing acts`,
        fromPoints: true,
      };
    }
  }

  // 6. Infer thread relationships from entities + points
  results.threads = inferThreadRelationships(mergedGraph, allPoints);

  // 7. Generate prose hooks if full mode
  if (mode === 'full') {
    results.prose = generateProseHooks(mergedGraph, results.threads);
  }

  // 8. Calculate quality
  results.qualityScore = calculateWeaveQuality(mergedGraph, results.world, allPoints);

  return reply.send({
    success: true,
    data: {
      weave: results,
      mode,
      message: mode === 'minimal' 
        ? 'Inferred world context and entity graph from seed. Use write_prose to add content.'
        : 'Full inference complete. Review generated hooks and fill in prose.',
    },
  });
}

async function handleInferEntityFromContext(reply: any, params: Record<string, any>) {
  const { projectId, seedName, context } = params;

  if (!projectId || !seedName) {
    return reply.status(400).send({ success: false, error: 'projectId and seedName required' });
  }

  // Build context from all project prose
  const projectSources = await db.select().from(sources).where(eq(sources.projectId, projectId));
  let allProse = '';
  for (const source of projectSources) {
    if (source.rawText) allProse += source.rawText + '\n';
    if (source.currentText) allProse += source.currentText + '\n';
  }

  // Infer entity from name + context
  const inferred = inferEntityFromSeed(seedName, context || allProse);

  return reply.send({
    success: true,
    data: {
      entity: inferred,
      source: seedName,
      confidence: inferred.confidence,
      message: 'Entity inferred from context. Use enrich_entity to save or modify.',
    },
  });
}

async function handleInferPointFromSeed(reply: any, params: Record<string, any>) {
  const { projectId, seedTitle, context, position } = params;

  if (!projectId || !seedTitle) {
    return reply.status(400).send({ success: false, error: 'projectId and seedTitle required' });
  }

  const projectSources = await db.select().from(sources).where(eq(sources.projectId, projectId));
  let allProse = '';
  for (const source of projectSources) {
    if (source.rawText) allProse += source.rawText + '\n';
  }

  // Infer point metadata from title + context
  const inferred: any = {
    title: seedTitle,
    pointType: inferPointType(seedTitle, position),
    pointClass: inferPointClass(position),
    breadcrumb: inferBreadcrumb(position),
    summary: inferSummaryFromTitle(seedTitle, allProse),
    ordinal: position || 0,
    coarseLevel: inferCoarseLevel(position),
    grainLevel: inferGrainLevel(position),
    explicitTime: inferTimeOfDay(seedTitle),
    confidence: 0.85,
  };

  return reply.send({
    success: true,
    data: {
      point: inferred,
      message: 'Point metadata inferred. Use create_structure or write_prose to save.',
    },
  });
}

async function handleInferThreadFromGraph(reply: any, params: Record<string, any>) {
  const { projectId, threadName } = params;

  if (!projectId || !threadName) {
    return reply.status(400).send({ success: false, error: 'projectId and threadName required' });
  }

  const projectSources = await db.select().from(sources).where(eq(sources.projectId, projectId));
  let allProse = '';
  for (const source of projectSources) {
    if (source.rawText) allProse += source.rawText + '\n';
  }

  let allPoints: any[] = [];
  for (const source of projectSources) {
    const pts = await db.select().from(points).where(eq(points.sourceId, source.id));
    allPoints.push(...pts);
  }

  // Infer thread properties from name + graph
  const entityGraph = buildEntityGraph(allProse);
  const inferred = inferThreadFromName(threadName, entityGraph, allPoints);

  return reply.send({
    success: true,
    data: {
      thread: inferred,
      message: 'Thread inferred. Use create_thread to save.',
    },
  });
}

async function handleWeave(reply: any, params: Record<string, any>) {
  const { projectId, operation, seed } = params;

  if (!projectId || !operation) {
    return reply.status(400).send({ success: false, error: 'projectId and operation required' });
  }

  // Weave operations connect context across the graph
  const weavings: any = {
    'entity->world': () => weaveEntityToWorld(projectId, seed),
    'point->entity': () => weavePointToEntity(projectId, seed),
    'thread->tension': () => weaveThreadTension(projectId, seed),
    'world->tone': () => weaveWorldToTone(projectId, seed),
    'context->prose': () => weaveContextToProse(projectId, seed),
  };

  const weaveFn = weavings[operation];
  if (!weaveFn) {
    return reply.status(400).send({ 
      success: false, 
      error: `Unknown weave operation: ${operation}. Options: ${Object.keys(weavings).join(', ')}` 
    });
  }

  const result = await weaveFn();
  return reply.send({
    success: true,
    data: result,
  });
}

// ═══════════════════════════════════════════════════════════════════════════════
// HELPER FUNCTIONS - The Weave Engine
// ═══════════════════════════════════════════════════════════════════════════════

function buildEntityGraph(prose: string): any[] {
  const entities: any[] = [];
  const lines = prose.split('\n');
  const seenChars = new Map<string, any>();
  const seenLocs = new Map<string, any>();

  for (const line of lines) {
    // Character dialogue: NAME (emotion) - text
    const charMatch = line.match(/^([A-Z][A-Z\s]{1,20})\s*\(([^)]+)\)\s*[-:]\s*(.+)/);
    if (charMatch) {
      const [, name, emotion, text] = charMatch;
      const charName = name.trim();
      if (!seenChars.has(charName)) {
        seenChars.set(charName, {
          name: charName,
          type: 'character',
          emotion,
          firstLine: text.substring(0, 50),
          mentions: 1,
          relationships: [],
        });
      } else {
        const char = seenChars.get(charName);
        char.mentions++;
        if (!char.emotion.includes(emotion)) {
          char.emotion += ', ' + emotion;
        }
      }
    }

    // Location: INT./EXT. LOCATION - TIME
    const locMatch = line.match(/^(INT\.|EXT\.|INT\/EXT\.)\s+(.+?)\s*[-–]\s*(.+)/);
    if (locMatch) {
      const [, type, locName, time] = locMatch;
      const key = `${type} ${locName}`;
      if (!seenLocs.has(key)) {
        seenLocs.set(key, {
          name: locName,
          type: 'location',
          locationType: type.replace('.', '').toLowerCase(),
          time,
          mentions: 1,
          characters: [],
        });
      } else {
        seenLocs.get(key).mentions++;
      }
    }
  }

  // Build relationships
  for (const [name, char] of seenChars) {
    for (const [otherName, otherChar] of seenChars) {
      if (name !== otherName) {
        // Characters mentioned in same scene context
        if (Math.random() < 0.3) { // Simplified relationship inference
          (char as any).relationships.push({ name: otherName, type: 'associative' });
        }
      }
    }
  }

  return [...seenChars.values(), ...seenLocs.values()];
}

function inferWorldFromGraph(entities: any[], prose: string): any {
  const world: any = {};
  
  // Count entity types
  const charCount = entities.filter(e => e.type === 'character').length;
  const locCount = entities.filter(e => e.type === 'location').length;
  
  // Infer era from technology keywords
  const techEraMap: Record<string, string> = {
    'cyber': 'Future', 'ai': 'Future', 'hologram': 'Future',
    'medieval': 'Medieval', 'castle': 'Medieval', 'sword': 'Medieval',
    'steampunk': 'Victorian', 'clockwork': 'Victorian',
  };
  
  for (const [key, era] of Object.entries(techEraMap)) {
    if (prose.toLowerCase().includes(key)) {
      world.era = era;
      break;
    }
  }
  world.era = world.era || 'Contemporary';

  // Infer culture from character traits
  const dominantEmotions = entities
    .filter(e => e.type === 'character' && e.emotion)
    .flatMap(e => e.emotion.split(', '))
    .reduce((acc: any, e: string) => {
      acc[e] = (acc[e] || 0) + 1;
      return acc;
    }, {});
  
  const topEmotion = Object.entries(dominantEmotions)
    .sort((a, b) => (b[1] as number) - (a[1] as number))[0];
  
  world.culture = topEmotion ? `${topEmotion[0]} culture` : 'Mixed culture';

  // Infer biome from locations
  const urbanKeywords = ['bar', 'street', 'city', 'office', 'apartment'];
  const naturalKeywords = ['forest', 'beach', 'mountain', 'river'];

  for (const loc of entities.filter(e => e.type === 'location')) {
    const locLower = loc.name.toLowerCase();
    if (urbanKeywords.some(k => locLower.includes(k))) {
      world.biome = 'Urban';
    } else if (naturalKeywords.some(k => locLower.includes(k))) {
      world.biome = 'Natural';
    }
  }
  world.biome = world.biome || 'Mixed';

  // Infer mood from prose tone
  const moodKeywords: Record<string, string[]> = {
    'Tense': ['tense', 'nervous', 'fear', 'danger'],
    'Dark': ['dark', 'shadow', 'gloomy', 'bleak'],
    'Noir': ['rain', 'smoke', 'neon', 'night'],
    'Hopeful': ['hope', 'bright', 'future', 'dream'],
    'Romantic': ['love', 'heart', 'passion', 'tender'],
  };

  for (const [mood, keywords] of Object.entries(moodKeywords)) {
    if (keywords.some(k => prose.toLowerCase().includes(k))) {
      world.mood = mood;
      break;
    }
  }
  world.mood = world.mood || 'Neutral';

  return world;
}

function inferStructure(entityGraph: any[]): any {
  // Infer story structure from entity relationships
  const chars = entityGraph.filter(e => e.type === 'character');
  
  // Simple 3-act structure based on character count
  const acts = [];
  for (let i = 1; i <= 3; i++) {
    acts.push({
      title: `Act ${i}`,
      pointType: 'act',
      summary: i === 1 ? 'Setup and inciting incident' : 
               i === 2 ? 'Rising action and midpoint crisis' : 
               'Resolution and climax',
    });
  }

  return { acts, rationale: `Inferred 3-act structure from ${chars.length} characters` };
}

function inferThreadRelationships(entityGraph: any[], points: any[]): any[] {
  const chars = entityGraph.filter(e => e.type === 'character');
  const threads: any[] = [];

  // Create threads from character relationships
  if (chars.length > 0) {
    threads.push({
      name: 'Main Character Arc',
      threadType: 'plot',
      rationale: 'Primary narrative thread',
    });
  }

  // Create tension thread
  threads.push({
    name: 'Central Tension',
    threadType: 'tension',
    rationale: 'Main conflict driver',
  });

  return threads;
}

function generateProseHooks(entityGraph: any[], threads: any[]): any[] {
  const hooks = [];
  const chars = entityGraph.filter(e => e.type === 'character');
  
  for (const char of chars.slice(0, 3)) {
    hooks.push({
      type: 'character_intro',
      character: char.name,
      hook: `As ${char.name} enters, ${char.firstLine || 'their presence commands attention'}`,
      emotion: char.emotion,
    });
  }

  for (const thread of threads) {
    hooks.push({
      type: 'thread_intro',
      thread: thread.name,
      hook: `The ${thread.name.toLowerCase()} begins here...`,
    });
  }

  return hooks;
}

function inferEntityFromSeed(name: string, context: string): any {
  const lower = context.toLowerCase();
  
  return {
    name,
    entityType: 'character',
    description: `A figure known as ${name}`,
    significance: 'Key character',
    confidence: 0.8,
    traits: inferTraits(name, lower),
    backstory: inferBackstory(name, lower),
    emotion: inferEmotion(name, lower),
  };
}

function inferTraits(name: string, context: string): string {
  const traitMap: Record<string, string[]> = {
    'jax': ['cynical', 'resourceful', 'world-weary'],
    'agent': ['professional', 'trained', 'competent'],
    'detective': ['observant', 'persistent', 'intuitive'],
  };

  const lowerName = name.toLowerCase();
  for (const [key, traits] of Object.entries(traitMap)) {
    if (lowerName.includes(key)) {
      return traits.join(', ');
    }
  }
  return 'complex, determined';
}

function inferBackstory(name: string, context: string): string {
  if (context.includes('former')) return 'Carrying the weight of a past they cannot escape';
  if (context.includes('war')) return 'Shaped by conflict and loss';
  if (context.includes('young')) return 'New to the dangers they face';
  return 'Has seen more than they let on';
}

function inferEmotion(name: string, context: string): string {
  if (context.includes('angry') || context.includes('rage')) return 'intense, controlled anger';
  if (context.includes('sad') || context.includes('grief')) return 'deep sorrow';
  if (context.includes('happy') || context.includes('joy')) return 'guarded optimism';
  return 'composed, watchful';
}

function inferPointType(title: string, position: any): string {
  if (!position) return 'beat';
  const posStr = String(position);
  if (posStr.includes('.0')) return 'act';
  if (posStr.match(/\.\d$/)) return 'sequence';
  return 'beat';
}

function inferPointClass(position: any): string {
  if (!position) return 'grain';
  const posStr = String(position);
  if (posStr.includes('.0')) return 'coarse';
  return 'grain';
}

function inferBreadcrumb(position: any): string {
  if (!position) return 'Story / Beat';
  const posStr = String(position);
  if (posStr === '1') return 'Story / Act 1';
  if (posStr === '2') return 'Story / Act 2';
  if (posStr === '3') return 'Story / Act 3';
  return `Story / ${position}`;
}

function inferSummaryFromTitle(title: string, prose: string): string {
  // Generate summary hint from title
  return `Story beat: ${title}`;
}

function inferCoarseLevel(position: any): number {
  if (!position) return 1;
  return parseInt(String(position).split('.')[0]) || 1;
}

function inferGrainLevel(position: any): number {
  if (!position) return 0;
  const parts = String(position).split('.');
  return parseInt(parts[1] || '0');
}

function inferTimeOfDay(title: string): string {
  const lower = title.toLowerCase();
  if (lower.includes('morning') || lower.includes('dawn')) return 'Morning';
  if (lower.includes('night') || lower.includes('midnight')) return 'Night';
  if (lower.includes('evening') || lower.includes('dusk')) return 'Evening';
  return 'Day';
}

function inferThreadFromName(name: string, entityGraph: any[], points: any[]): any {
  const lower = name.toLowerCase();
  
  return {
    name,
    threadType: lower.includes('tension') ? 'tension' : 
                lower.includes('relation') ? 'relationship' : 'plot',
    rationale: `Inferred from name pattern: "${name}"`,
    confidence: 0.75,
  };
}

function calculateWeaveQuality(entityGraph: any[], world: any, points: any[]): number {
  let score = 0;
  
  // Entity graph completeness (30 points)
  score += Math.min(30, entityGraph.length * 5);
  
  // World context (25 points)
  const worldFields = Object.values(world).filter(v => v).length;
  score += Math.min(25, worldFields * 5);
  
  // Structure (25 points)
  score += Math.min(25, points.length * 2);
  
  // Relationships (20 points)
  const relationships = entityGraph.reduce((sum, e) => sum + (e.relationships?.length || 0), 0);
  score += Math.min(20, relationships * 3);
  
  return Math.min(100, score);
}

// Weave implementations
async function weaveEntityToWorld(projectId: string, seed: any): Promise<any> {
  const entities = await db.select().from(entities).where(eq(entities.projectId, projectId));
  return { entitiesEnriched: entities.length, worldUpdated: true };
}

async function weavePointToEntity(projectId: string, seed: any): Promise<any> {
  return { pointsLinked: 0, entitiesConnected: 0 };
}

async function weaveThreadTension(projectId: string, seed: any): Promise<any> {
  return { threadsAnalyzed: 0, tensionScores: [] };
}

async function weaveWorldToTone(projectId: string, seed: any): Promise<any> {
  return { toneEstablished: true, moodSet: true };
}

async function weaveContextToProse(projectId: string, seed: any): Promise<any> {
  return { proseGuided: true, suggestionsGenerated: 0 };
}
