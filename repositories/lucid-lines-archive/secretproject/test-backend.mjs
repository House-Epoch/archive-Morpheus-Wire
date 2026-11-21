/**
 * HTTP Bridge Backend — standalone Node.js server that mirrors
 * all Electron IPC handlers so the renderer can run in a browser.
 *
 * Usage:  node test-backend.mjs
 * Port:   3200
 *
 * Provides debug logging with colored output for every operation.
 */
import 'dotenv/config';      // Load .env (XAI_API_KEY for Grok)
import http from 'node:http';
import path from 'node:path';
import fs from 'node:fs';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));

// Log LLM-related env vars
console.log(`[ENV] XAI_API_KEY: ${process.env.XAI_API_KEY ? '✓ set (' + process.env.XAI_API_KEY.slice(0,8) + '...)' : '✗ NOT SET'}`);
console.log('[ENV] LLM client: Grok (grok-4-1-fast via xAI API)');

// ─── Engine imports ──────────────────────────────────────
import {
  initDatabase,
  migrateSchema,
  insertProject,
  getProject,
  createPointTables,
  getAllCharacters,
  getAllLocations,
  getAllFactions,
  getAllProps,
  getAllNarratives,
  getAllStructure,
  getWorldParams,
  getEntityProfiles,
  getGraphSignals,
  getBibleSummary,
  parseScript,
  runDiscoverPipeline,
  runResolve,
  runGraphEngine,
  runWorldSynthesis,
  runProfile,
  runNarrativeEngine,
  insertCharacter,
  insertLocation,
  insertFaction,
  insertProp,
  insertNarrative,
  insertEntityRegistration,
  insertWorldParams,
} from '@lucidlines/engine';
import Database from 'better-sqlite3';

// ─── Paths ──────────────────────────────────────────────
const APPDATA = process.env.APPDATA || path.join(process.env.HOME || '', '.config');
const PROJECTS_DIR = path.join(APPDATA, 'lucidlines-ai', 'projects');
const STORY_PATH = path.join(__dirname, 'test-story.md');
const PORT = 3200;

// ─── DB State ───────────────────────────────────────────
let activeDb = null;
let activeProjectId = null;
let activeProjectDir = null;

// ─── SSE Clients (for pipeline progress) ────────────────
let sseClients = [];

// ─── Logging ────────────────────────────────────────────
const C = {
  reset: '\x1b[0m',
  red: '\x1b[31m',
  green: '\x1b[32m',
  yellow: '\x1b[33m',
  blue: '\x1b[34m',
  magenta: '\x1b[35m',
  cyan: '\x1b[36m',
  gray: '\x1b[90m',
  bold: '\x1b[1m',
  bgRed: '\x1b[41m',
  bgGreen: '\x1b[42m',
  bgYellow: '\x1b[43m',
};

function ts() {
  return new Date().toLocaleTimeString('en-US', { hour12: false, fractionalSecondDigits: 3 });
}

function log(level, tag, msg, data) {
  const colors = { info: C.cyan, warn: C.yellow, error: C.red, ok: C.green, debug: C.gray, stage: C.magenta };
  const c = colors[level] || C.reset;
  const prefix = `${C.gray}[${ts()}]${C.reset} ${c}${C.bold}[${tag}]${C.reset}`;
  console.log(`${prefix} ${msg}`);
  if (data !== undefined) {
    const str = typeof data === 'string' ? data : JSON.stringify(data, null, 2);
    for (const line of str.split('\n')) {
      console.log(`${C.gray}  │ ${line}${C.reset}`);
    }
  }
}

function logError(tag, msg, err) {
  log('error', tag, `${C.bgRed} ERROR ${C.reset} ${msg}`);
  if (err) {
    console.log(`${C.red}  │ ${err.message}${C.reset}`);
    if (err.stack) {
      for (const line of err.stack.split('\n').slice(1, 5)) {
        console.log(`${C.gray}  │ ${line.trim()}${C.reset}`);
      }
    }
  }
}

function sendSSE(event, data) {
  const payload = `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`;
  for (const client of sseClients) {
    try { client.write(payload); } catch { /* dead client */ }
  }
}

// ─── DB Helpers ─────────────────────────────────────────
function ensureProjectsDir() {
  if (!fs.existsSync(PROJECTS_DIR)) {
    fs.mkdirSync(PROJECTS_DIR, { recursive: true });
    log('info', 'DB', `Created projects dir: ${PROJECTS_DIR}`);
  }
}

function getProjectDir(projectId) {
  return path.join(PROJECTS_DIR, projectId);
}

function openProjectDb(projectId) {
  if (activeDb) {
    try { activeDb.close(); } catch { /* */ }
  }
  const projectDir = getProjectDir(projectId);
  if (!fs.existsSync(projectDir)) throw new Error(`Project dir not found: ${projectDir}`);
  const dbPath = path.join(projectDir, 'project.db');
  log('info', 'DB', `Opening DB: ${dbPath}`);
  const db = new Database(dbPath);
  db.pragma('journal_mode = WAL');
  db.pragma('foreign_keys = ON');
  activeDb = db;
  activeProjectId = projectId;
  activeProjectDir = projectDir;
  log('ok', 'DB', `Project "${projectId}" opened`);
  return db;
}

function readProjectMeta(projectId) {
  const metaPath = path.join(getProjectDir(projectId), 'meta.json');
  if (!fs.existsSync(metaPath)) return null;
  try { return JSON.parse(fs.readFileSync(metaPath, 'utf-8')); } catch { return null; }
}

function safeQuery(label, fn) {
  try {
    const result = fn();
    log('debug', 'QUERY', `${label} → ${Array.isArray(result) ? result.length + ' rows' : 'ok'}`);
    return result;
  } catch (err) {
    logError('QUERY', `${label} failed`, err);
    return null;
  }
}

// ─── IPC Channel Handlers ───────────────────────────────
const handlers = {
  // ── Project ──
  'project:list': async () => {
    ensureProjectsDir();
    const entries = fs.readdirSync(PROJECTS_DIR, { withFileTypes: true });
    const list = entries
      .filter(e => e.isDirectory())
      .map(e => {
        const meta = readProjectMeta(e.name);
        return {
          id: e.name,
          name: meta?.name ?? e.name.replace(/-/g, ' '),
          path: getProjectDir(e.name),
          scope: meta?.scope,
          createdAt: meta?.createdAt ?? new Date().toISOString(),
        };
      });
    log('info', 'PROJECT', `Listed ${list.length} projects`);
    return list;
  },

  'project:create': async (params) => {
    ensureProjectsDir();
    const { name, scope, pitchIdea } = params;
    const id = name.toLowerCase().replace(/\s+/g, '-').replace(/[^a-z0-9-]/g, '');
    const projectDir = getProjectDir(id);

    log('info', 'PROJECT', `Creating project "${name}" (id: ${id}, scope: ${scope})`);

    if (!fs.existsSync(projectDir)) fs.mkdirSync(projectDir, { recursive: true });

    // Write metadata
    const meta = { id, name, scope, createdAt: new Date().toISOString(), pitchIdea };
    fs.writeFileSync(path.join(projectDir, 'meta.json'), JSON.stringify(meta, null, 2));

    // Init DB
    const dbPath = path.join(projectDir, 'project.db');
    const db = initDatabase(dbPath);
    migrateSchema(db);
    insertProject(db, name, null, scope, null);
    createPointTables(db);

    // Set as active
    if (activeDb) try { activeDb.close(); } catch { /* */ }
    activeDb = db;
    activeProjectId = id;
    activeProjectDir = projectDir;

    log('ok', 'PROJECT', `Project "${name}" created at ${projectDir}`);
    return { id, name, scope, createdAt: meta.createdAt };
  },

  'project:open': async (projectId) => {
    openProjectDb(projectId);
    createPointTables(activeDb);
    const dbProject = getProject(activeDb);
    const meta = readProjectMeta(projectId);
    return {
      id: projectId,
      name: dbProject?.name ?? meta?.name ?? projectId.replace(/-/g, ' '),
      scope: dbProject?.scope ?? meta?.scope,
      createdAt: meta?.createdAt,
    };
  },

  'project:close': async () => {
    if (activeDb) {
      try { activeDb.close(); } catch { /* */ }
      log('info', 'DB', `Closed project ${activeProjectId}`);
    }
    activeDb = null;
    activeProjectId = null;
    activeProjectDir = null;
  },

  'project:metadata': async () => {
    if (!activeProjectId) throw new Error('No project open');
    const meta = readProjectMeta(activeProjectId);
    return { id: activeProjectId, name: meta?.name, scope: meta?.scope, createdAt: meta?.createdAt };
  },

  // ── Entities ──
  'entity:characters': async () => activeDb ? safeQuery('characters', () => getAllCharacters(activeDb)) ?? [] : [],
  'entity:locations': async () => activeDb ? safeQuery('locations', () => getAllLocations(activeDb)) ?? [] : [],
  'entity:factions': async () => activeDb ? safeQuery('factions', () => getAllFactions(activeDb)) ?? [] : [],
  'entity:props': async () => activeDb ? safeQuery('props', () => getAllProps(activeDb)) ?? [] : [],
  'entity:narratives': async () => activeDb ? safeQuery('narratives', () => getAllNarratives(activeDb)) ?? [] : [],
  'entity:structure': async () => activeDb ? safeQuery('structure', () => getAllStructure(activeDb)) ?? [] : [],
  'entity:worldParams': async () => activeDb ? safeQuery('worldParams', () => getWorldParams(activeDb)) ?? null : null,
  'entity:characterDetail': async (name) => {
    if (!activeDb) return null;
    const profiles = safeQuery(`profiles(${name})`, () => getEntityProfiles(activeDb, name));
    return profiles?.length ? { name, profiles } : null;
  },
  'entity:profiles': async (entityName) => activeDb ? safeQuery(`profiles(${entityName})`, () => getEntityProfiles(activeDb, entityName)) ?? [] : [],
  'entity:graphSignals': async () => activeDb ? safeQuery('graphSignals', () => getGraphSignals(activeDb)) ?? [] : [],
  'entity:bibleSummary': async () => {
    if (!activeDb) return { characters: 0, locations: 0, factions: 0, props: 0, narratives: 0, structure: 0, characterRelationships: 0, factionRelationships: 0, coOccurrences: 0, totalTokens: 0, totalDurationMs: 0 };
    return safeQuery('bibleSummary', () => getBibleSummary(activeDb));
  },

  // ── Entity mutations ──
  'entity:create': async (type, data) => {
    if (!activeDb) throw new Error('No DB open');
    const fns = { character: insertCharacter, location: insertLocation, faction: insertFaction, prop: insertProp, narrative: insertNarrative };
    const fn = fns[type];
    if (!fn) throw new Error(`Unknown entity type: ${type}`);
    fn(activeDb, data);
    log('ok', 'ENTITY', `Created ${type}: ${data.name}`);
    return { ok: true };
  },
  'entity:updateWorldParams': async (params) => {
    if (!activeDb) throw new Error('No DB open');
    insertWorldParams(activeDb, params);
    log('ok', 'ENTITY', `Updated world params: ${Object.keys(params).length} fields`);
    return { ok: true };
  },

  // ── Narrative (direct SQL) ──
  'narrative:tensionCurve': async () => {
    if (!activeDb) return [];
    return safeQuery('tensionCurve', () => activeDb.prepare('SELECT * FROM tension_curve ORDER BY position_pct').all()) ?? [];
  },
  'narrative:emotionalThroughline': async () => {
    if (!activeDb) return [];
    return safeQuery('emotionalThroughline', () => activeDb.prepare('SELECT * FROM emotional_throughline ORDER BY position_pct').all()) ?? [];
  },
  'narrative:pacingRhythm': async () => {
    if (!activeDb) return [];
    return safeQuery('pacingRhythm', () => activeDb.prepare('SELECT * FROM pacing_rhythm ORDER BY position_pct').all()) ?? [];
  },
  'narrative:anchors': async () => {
    if (!activeDb) return [];
    return safeQuery('anchors', () => activeDb.prepare('SELECT * FROM narrative_anchors ORDER BY story_pct').all()) ?? [];
  },
  'narrative:sceneBeats': async () => {
    if (!activeDb) return [];
    return safeQuery('sceneBeats', () => activeDb.prepare('SELECT * FROM scene_beats ORDER BY scene_index').all()) ?? [];
  },
  'narrative:characterArcs': async () => {
    if (!activeDb) return [];
    return safeQuery('characterArcs', () => activeDb.prepare('SELECT * FROM character_arcs ORDER BY entity_name').all()) ?? [];
  },
  'narrative:storyRoles': async () => {
    if (!activeDb) return [];
    return safeQuery('storyRoles', () => activeDb.prepare('SELECT * FROM story_roles ORDER BY confidence DESC').all()) ?? [];
  },
  'narrative:conflictPairs': async () => {
    if (!activeDb) return [];
    return safeQuery('conflictPairs', () => activeDb.prepare('SELECT * FROM conflict_pairs ORDER BY intensity DESC').all()) ?? [];
  },
  'narrative:thematicThreads': async () => {
    if (!activeDb) return [];
    return safeQuery('thematicThreads', () => activeDb.prepare('SELECT * FROM thematic_threads ORDER BY theme_name').all()) ?? [];
  },
  'narrative:profile': async () => {
    if (!activeDb) return [];
    return safeQuery('narrativeProfile', () => activeDb.prepare('SELECT * FROM narrative_profile ORDER BY field_index').all()) ?? [];
  },

  // ── Files (browser backdoor) ──
  'files:openDialog': async () => {
    // In browser mode, return the test story path
    const storyPath = STORY_PATH.replace(/\\/g, '/');
    log('info', 'FILES', `Returning test story path: ${storyPath}`);
    return [storyPath];
  },

  // ── Engine (pipeline) ──
  'engine:pipeline': async (scriptPath) => {
    if (!activeDb) throw new Error('No project database is open');
    if (!activeProjectId || !activeProjectDir) throw new Error('No active project');

    const errors = [];
    const completedStages = [];
    let entityCount = 0, graphNodes = 0, worldFields = 0, narrativePoints = 0;

    const STAGES = ['parse', 'discover', 'resolve', 'insert-entities', 'graph', 'world-synthesis', 'profile', 'narrative'];

    function progress(stageIdx, message) {
      const p = { stage: STAGES[stageIdx], stageIndex: stageIdx, totalStages: 8, message, percent: Math.round(((stageIdx + 1) / 8) * 100) };
      log('stage', 'PIPELINE', `[${stageIdx + 1}/8] ${STAGES[stageIdx]}: ${message}`);
      sendSSE('engine:progress', p);
      return p;
    }

    try {
      // ── Stage 0: Parse ──
      progress(0, 'Parsing script...');
      const t0 = Date.now();
      const parsed = await parseScript(scriptPath);
      const scriptText = parsed.segments.map(s => s.content).join('\n\n');
      log('ok', 'PIPELINE', `Parse complete: ${parsed.segments.length} segments, ${scriptText.length} chars (${Date.now() - t0}ms)`);
      completedStages.push('parse');

      // Copy script to project dir
      const destPath = path.join(activeProjectDir, 'script' + path.extname(scriptPath));
      fs.copyFileSync(scriptPath, destPath);
      log('debug', 'PIPELINE', `Script copied to ${destPath}`);

      // ── Stage 1: Discover ──
      progress(1, 'Discovering entities...');
      const t1 = Date.now();
      const outputDir = path.join(activeProjectDir, 'discover');
      fs.mkdirSync(outputDir, { recursive: true });
      const discovered = await runDiscoverPipeline(scriptPath, outputDir, { concurrency: 5, minMentions: 2 });
      log('ok', 'PIPELINE', `Discover complete: ${discovered.roster?.length ?? 0} candidates (${Date.now() - t1}ms)`);
      if (discovered.roster?.length) {
        for (const r of discovered.roster.slice(0, 10)) {
          log('debug', 'PIPELINE', `  candidate: "${r.name}" mentions=${r.mentionCount}`);
        }
        if (discovered.roster.length > 10) log('debug', 'PIPELINE', `  ... and ${discovered.roster.length - 10} more`);
      }
      completedStages.push('discover');

      // ── Stage 2: Resolve ──
      progress(2, 'Resolving entity types...');
      const t2 = Date.now();
      const resolved = await runResolve(discovered.roster, discovered.cleanText, { concurrency: 3 });
      const confirmed = resolved.audit?.confirmed ?? [];
      log('ok', 'PIPELINE', `Resolve complete: ${confirmed.length} confirmed entities (${Date.now() - t2}ms)`);
      for (const e of confirmed.slice(0, 15)) {
        log('debug', 'PIPELINE', `  ✓ ${e.name} → ${e.deducedType} (conf=${e.confidence}, mentions=${e.mentionCount})`);
      }
      if (resolved.audit?.rejected?.length) {
        log('warn', 'PIPELINE', `  ${resolved.audit.rejected.length} entities rejected`);
        for (const r of resolved.audit.rejected.slice(0, 5)) {
          log('debug', 'PIPELINE', `  ✗ ${r.name} → ${r.deducedType} (${r.reason || 'no reason'})`);
        }
      }
      completedStages.push('resolve');

      // ── Stage 3: Insert Entities ──
      progress(3, 'Populating world bible...');
      const t3 = Date.now();
      for (const entity of confirmed) {
        try {
          const eType = entity.deducedType;
          insertEntityRegistration(activeDb, entity.name, eType, entity.confidence, entity.mentionCount, [], 'pipeline');
          switch (eType) {
            case 'character': insertCharacter(activeDb, { id: entity.name, name: entity.name, role: null }); break;
            case 'location': insertLocation(activeDb, { id: entity.name, name: entity.name, type: null }); break;
            case 'faction': insertFaction(activeDb, { id: entity.name, name: entity.name, type: null }); break;
            case 'prop': insertProp(activeDb, { id: entity.name, name: entity.name, type: null }); break;
            default:
              if (eType !== 'noise' && eType !== 'partial') {
                insertNarrative(activeDb, { id: entity.name, name: entity.name, type: eType });
              }
              break;
          }
          entityCount++;
        } catch (err) {
          log('debug', 'PIPELINE', `  skip duplicate: ${entity.name} (${err.message})`);
        }
      }
      log('ok', 'PIPELINE', `Insert complete: ${entityCount} entities (${Date.now() - t3}ms)`);
      completedStages.push('insert-entities');

      // ── Stage 4: Graph ──
      progress(4, 'Building story graph...');
      const t4 = Date.now();
      const graphResult = await runGraphEngine(activeDb, scriptText, 'source');
      graphNodes = graphResult.nodeCount;
      log('ok', 'PIPELINE', `Graph complete: ${graphNodes} nodes, ${graphResult.edgeCount ?? '?'} edges (${Date.now() - t4}ms)`);
      completedStages.push('graph');

      // ── Stage 5: World Synthesis ──
      progress(5, 'Synthesizing world parameters...');
      const t5 = Date.now();
      const worldResult = await runWorldSynthesis(activeDb, scriptText);
      worldFields = worldResult.fieldsPopulated;
      log('ok', 'PIPELINE', `World synthesis complete: ${worldFields} fields populated (${Date.now() - t5}ms)`);
      completedStages.push('world-synthesis');

      // ── Stage 6: Profile ──
      progress(6, 'Enriching entity profiles...');
      const t6 = Date.now();
      const polishedEntities = confirmed
        .filter(e => ['character', 'location', 'faction', 'prop'].includes(e.deducedType))
        .map(e => ({
          name: e.name, confirmedType: e.deducedType, confidence: e.confidence,
          mentionCount: e.mentionCount, fields: {}, aliases: [], relationships: [],
        }));
      await runProfile(activeDb, scriptText, polishedEntities, { concurrency: 10 });
      log('ok', 'PIPELINE', `Profile complete: ${polishedEntities.length} entities enriched (${Date.now() - t6}ms)`);
      completedStages.push('profile');

      // ── Stage 7: Narrative ──
      progress(7, 'Running narrative analysis...');
      const t7 = Date.now();
      const narResult = await runNarrativeEngine(activeDb, scriptText);
      narrativePoints = (narResult.tensionPoints ?? 0) + (narResult.anchors ?? 0) + (narResult.sceneBeats ?? 0);
      log('ok', 'PIPELINE', `Narrative complete: ${narrativePoints} data points (${Date.now() - t7}ms)`);
      log('debug', 'PIPELINE', `  tension=${narResult.tensionPoints}, anchors=${narResult.anchors}, beats=${narResult.sceneBeats}`);
      completedStages.push('narrative');

      sendSSE('engine:complete', { success: true });

      log('ok', 'PIPELINE', `━━━ ALL 8 STAGES COMPLETE ━━━`);
      log('ok', 'PIPELINE', `  Entities: ${entityCount} | Graph: ${graphNodes} | World: ${worldFields} | Narrative: ${narrativePoints}`);

      return { success: true, stages: completedStages, errors, stats: { entities: entityCount, graphNodes, worldFields, narrativePoints } };
    } catch (err) {
      logError('PIPELINE', `Failed at stage ${completedStages.length}: ${STAGES[completedStages.length] || 'unknown'}`, err);
      errors.push(err.message);
      sendSSE('engine:error', { error: err.message, stage: completedStages.length });
      return { success: false, stages: completedStages, errors, stats: { entities: entityCount, graphNodes, worldFields, narrativePoints } };
    }
  },

  'engine:graph': async (mode) => {
    if (!activeDb || !activeProjectDir) throw new Error('No active project');
    const scriptFile = findScriptFile(activeProjectDir);
    if (!scriptFile) throw new Error('No script file in project');
    const scriptText = fs.readFileSync(scriptFile, 'utf-8');
    return runGraphEngine(activeDb, scriptText, mode);
  },

  'engine:narrative': async () => {
    if (!activeDb || !activeProjectDir) throw new Error('No active project');
    const scriptFile = findScriptFile(activeProjectDir);
    if (!scriptFile) throw new Error('No script file in project');
    const scriptText = fs.readFileSync(scriptFile, 'utf-8');
    return runNarrativeEngine(activeDb, scriptText);
  },

  'engine:detectChanges': async () => {
    return { dirty: { graph: false, temporal: false, narrative: false, narrativeLLM: false }, changes: [], ledgerIds: [] };
  },

  'engine:react': async () => {
    return { recomputed: [] };
  },

  // ── Account ──
  'account:preferences': async () => ({}),
  'account:setPreference': async () => ({ ok: true }),

  // ── Export ──
  'export:worldBible': async () => 'World bible export placeholder',
  'export:profiles': async () => 'Profiles export placeholder',
  'export:outline': async () => 'Outline export placeholder',

  // ── Save ──
  'save:commit': async () => ({ ok: true }),
  'save:pending': async () => 0,

  // ── Context / Prompt / Continuity (stubs) ──
  'context:resolve': async () => ({ strategy: 'stub', chunks: [], tokenCount: 0 }),
  'context:clearCache': async () => ({ ok: true }),
  'prompt:generate': async () => [],
  'prompt:single': async () => null,
  'continuity:check': async () => [],
  'continuity:suggestFixes': async () => [],

  // ── Points (stubs for now) ──
  'point:create': async () => ({ id: 'stub' }),
  'point:children': async () => [],
  'point:get': async () => null,
  'point:byTier': async () => [],
  'point:signaled': async () => [],
  'point:update': async () => ({ ok: true }),
  'point:delete': async () => ({ ok: true }),
  'point:reorder': async () => ({ ok: true }),
  'point:signal': async () => ({ ok: true }),
  'point:unsignal': async () => ({ ok: true }),
  'point:ancestors': async () => [],
};

function findScriptFile(projectDir) {
  for (const ext of ['.md', '.txt', '.pdf']) {
    const p = path.join(projectDir, 'script' + ext);
    if (fs.existsSync(p)) return p;
  }
  return null;
}

// ─── HTTP Server ────────────────────────────────────────
const server = http.createServer(async (req, res) => {
  // CORS
  res.setHeader('Access-Control-Allow-Origin', '*');
  res.setHeader('Access-Control-Allow-Methods', 'GET, POST, OPTIONS');
  res.setHeader('Access-Control-Allow-Headers', 'Content-Type');

  if (req.method === 'OPTIONS') {
    res.writeHead(204);
    res.end();
    return;
  }

  const url = new URL(req.url, `http://localhost:${PORT}`);

  // SSE endpoint for pipeline progress
  if (url.pathname === '/api/events') {
    res.writeHead(200, {
      'Content-Type': 'text/event-stream',
      'Cache-Control': 'no-cache',
      Connection: 'keep-alive',
    });
    sseClients.push(res);
    req.on('close', () => {
      sseClients = sseClients.filter(c => c !== res);
    });
    return;
  }

  // Health check
  if (url.pathname === '/api/health') {
    res.writeHead(200, { 'Content-Type': 'application/json' });
    res.end(JSON.stringify({ ok: true, projectId: activeProjectId, db: !!activeDb }));
    return;
  }

  // IPC bridge endpoint
  if (url.pathname === '/api/ipc' && req.method === 'POST') {
    let body = '';
    for await (const chunk of req) body += chunk;

    let parsed;
    try {
      parsed = JSON.parse(body);
    } catch {
      res.writeHead(400, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ error: 'Invalid JSON' }));
      return;
    }

    const { channel, args = [] } = parsed;
    log('info', 'IPC', `← ${channel}${args.length ? ' ' + JSON.stringify(args).substring(0, 100) : ''}`);

    const handler = handlers[channel];
    if (!handler) {
      log('warn', 'IPC', `Unknown channel: ${channel}`);
      res.writeHead(404, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ error: `Unknown channel: ${channel}` }));
      return;
    }

    try {
      const t = Date.now();
      const result = await handler(...args);
      const dt = Date.now() - t;
      const preview = JSON.stringify(result)?.substring(0, 200);
      log('ok', 'IPC', `→ ${channel} (${dt}ms) ${preview}`);
      res.writeHead(200, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ result }));
    } catch (err) {
      logError('IPC', `${channel} failed`, err);
      res.writeHead(500, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ error: err.message }));
    }
    return;
  }

  // 404
  res.writeHead(404, { 'Content-Type': 'application/json' });
  res.end(JSON.stringify({ error: 'Not found' }));
});

server.listen(PORT, () => {
  console.log('');
  console.log(`${C.bold}${C.cyan}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${C.reset}`);
  console.log(`${C.bold}  LucidLines HTTP Bridge Backend${C.reset}`);
  console.log(`${C.bold}${C.cyan}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${C.reset}`);
  console.log(`  Port:        ${C.green}${PORT}${C.reset}`);
  console.log(`  Projects:    ${PROJECTS_DIR}`);
  console.log(`  Test Story:  ${STORY_PATH}`);
  console.log(`  API:         http://localhost:${PORT}/api/ipc`);
  console.log(`  Health:      http://localhost:${PORT}/api/health`);
  console.log(`  Events:      http://localhost:${PORT}/api/events (SSE)`);
  console.log(`${C.bold}${C.cyan}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${C.reset}`);
  console.log('');
});
