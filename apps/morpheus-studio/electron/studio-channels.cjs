// Every studio operation, shared by the Electron main process and the Vite dev
// bridge so the two can never drift. Each channel takes one object argument;
// `ctx.progress` receives pipeline progress where the host can deliver it.
const fs = require('node:fs');
const path = require('node:path');
const { runJsonProcess, stopAllProcesses, verifiedWorkspace, registerVerifiedProject, localMediaFile } = require('./local-projects.cjs');
const { createLocalPipeline } = require('./local-pipeline.cjs');
const { createDirectorChat } = require('./director-chat.cjs');
const { createHiggsfieldAuth } = require('./higgsfield-auth.cjs');
const { recipeSummary, runSetup } = require('./cli-setup.cjs');
const { engineStatus, runEngineSetup } = require('./engine.cjs');
const { createMediaApproval } = require('./media-approval.cjs');

// The demo's identity (pipeline/demo_project.py DEMO_ID).
const DEMO_PROJECT_ID = 'proj_d3e0a11ce5a1';

function createStudioChannels({ repoRoot, python, settingsFile, workspaceDb, projectsRoot, scanRepoProjects, packaged = false, chatTimeout }) {
  const activeProjectDirs = new Map();
  const engine = (args, options = {}) => runJsonProcess(python(), ['-B', ...args], {
    cwd: repoRoot,
    ...options,
    env: { ...(workspaceDb ? { MORPHEUS_LOCAL_WORKSPACE_DB: workspaceDb } : {}), ...(options.env || {}) },
  });
  const registry = (args) => engine(['-m', 'core.local_workspace_registry', '--database', workspaceDb, ...args]);

  async function inspect(projectDirs, includeContents = false) {
    if (!Array.isArray(projectDirs) || projectDirs.length < 1 || projectDirs.length > 8 ||
        projectDirs.some(dir => typeof dir !== 'string' || !dir)) {
      throw new Error('Select an existing project directory.');
    }
    const result = await engine(['-m', 'core.project_identity', '--batch', ...(includeContents ? [] : ['--identity-only']), '--', ...projectDirs]);
    if (!Array.isArray(result?.items) || result.items.length !== projectDirs.length) {
      throw new Error('Local identity inspection returned invalid data.');
    }
    return result.items;
  }

  async function recordOpen(inspection) {
    const resolved = registerVerifiedProject(activeProjectDirs, inspection);
    const receipt = await registry(['record-open', '--project-path', resolved, '--project-id', inspection.identity.projectId]);
    if (path.resolve(String(receipt?.projectPath || '')).toLowerCase() !== resolved.toLowerCase() ||
        receipt?.projectId !== inspection.identity.projectId) {
      throw new Error('Local project open could not be saved to the workspace catalog.');
    }
  }

  async function workspace(inspection) {
    if (inspection?.outcome !== 'ok') throw new Error('An existing project identity is required.');
    const snapshot = await engine(['-m', 'cli.morpheus_cli', 'workspace', inspection.path], { maxStdoutBytes: 48 * 1024 * 1024, timeoutMs: 120000 });
    return verifiedWorkspace(inspection, snapshot);
  }

  async function verifiedPath(projectDir) {
    const [inspection] = await inspect([projectDir]);
    if (inspection?.outcome !== 'ok') throw new Error('Open an existing local project first.');
    return inspection;
  }

  async function listProjects() {
    const found = new Map();
    const add = (dir) => {
      if (typeof dir !== 'string' || !dir || !fs.existsSync(dir)) return;
      found.set(path.resolve(dir).toLowerCase(), path.resolve(dir));
    };
    const catalog = await registry(['list']).catch(() => []);
    for (const item of Array.isArray(catalog) ? catalog : []) add(item?.projectPath);
    for (const dir of activeProjectDirs.values()) add(dir);
    for (const base of [projectsRoot(), scanRepoProjects ? path.join(repoRoot, 'projects') : null]) {
      if (!base || !fs.existsSync(base)) continue;
      for (const entry of fs.readdirSync(base, { withFileTypes: true })) {
        const candidate = path.join(base, entry.name);
        if (entry.isDirectory() && (fs.existsSync(path.join(candidate, 'project.json')) || fs.existsSync(path.join(candidate, 'project_manifest.json')))) add(candidate);
      }
    }
    const projects = [];
    const dirs = [...found.values()];
    for (let offset = 0; offset < dirs.length; offset += 8) {
      let inspections;
      try { inspections = await inspect(dirs.slice(offset, offset + 8)); } catch { continue; }
      for (let index = 0; index < inspections.length; index += 3) {
        const cards = await Promise.all(inspections.slice(index, index + 3).map(async (inspection) => {
          if (inspection.outcome !== 'ok') return null;
          try {
            const snapshot = await workspace(inspection);
            registerVerifiedProject(activeProjectDirs, inspection);
            return snapshot.project;
          } catch { return null; }
        }));
        projects.push(...cards.filter(Boolean));
      }
    }
    return projects;
  }
  let listing = null;

  const pipeline = createLocalPipeline({
    python, cwd: repoRoot, database: workspaceDb,
    verifyProject: async (projectDir) => {
      const [inspection] = await inspect([projectDir]);
      if (inspection?.outcome === 'ok') await recordOpen(inspection);
      return inspection;
    },
    finishCancelled: (runId) => registry(['finish-outline-run', '--run-id', runId, '--state', 'cancelled', '--error', 'Cancelled from the studio.']),
  });
  const chat = createDirectorChat({
    python, cwd: repoRoot, database: workspaceDb, timeoutSeconds: chatTimeout,
    verifyProjectPath: async (projectDir) => (await verifiedPath(projectDir)).path,
  });
  const higgsfield = createHiggsfieldAuth((live) => engine(['-m', 'cli.morpheus_cli', 'adapters', 'higgsfield-status', '--json', ...(live ? ['--live'] : [])]));

  const mediaApproval = createMediaApproval({engine, verifiedPath});
  const videoEditor = require('./video-editor.cjs');
  const renderJobs = new Map();
  const handlers = {
    'graph:open': async ({ projectDir, operation = 'open_workspace' }) => {
      if (!['open_workspace','service_status','get_connection_status','verify_workspace'].includes(operation)) throw new Error('Unknown graph host read.');
      const inspection = await verifiedPath(projectDir);
      await recordOpen(inspection);
      return engine(['-m', 'contracts.local_ui'], { input: JSON.stringify({ projectDir: inspection.path, operation }) });
    },
    'video:read': async ({ projectDir }) => videoEditor.readTimeline((await verifiedPath(projectDir)).path),
    'video:save': async ({ projectDir, timeline, expectedRevision }) => videoEditor.saveTimeline((await verifiedPath(projectDir)).path, timeline, expectedRevision),
    'video:render': async ({ projectDir }) => {
      const root = (await verifiedPath(projectDir)).path;
      if (renderJobs.has(root)) throw new Error('A render is already running for this project.');
      const job = videoEditor.renderTimeline(root).finally(() => renderJobs.delete(root));
      renderJobs.set(root, job);
      return job;
    },
    'video:tasks': async ({ projectDir }) => {
      const root = (await verifiedPath(projectDir)).path;
      const file = require('./local-projects.cjs').containedProjectFile(root, 'chat/session.json');
      if (!file) return [];
      const tasks = JSON.parse(fs.readFileSync(file, 'utf8')).tasks || [];
      return Array.isArray(tasks) ? tasks : Object.values(tasks);
    },
    'media:cards': (args) => mediaApproval.list(args),
    'media:confirm': (args) => mediaApproval.confirm(args),
    'project:listLocal': () => {
      // Concurrent shelf loads share one scan; every later scan reads fresh files.
      listing = listing || listProjects().finally(() => { listing = null; });
      return listing;
    },
    'project:read': async ({ projectDir }) => (await inspect([projectDir], true))[0],
    'project:workspace': async ({ projectDir }) => {
      const inspection = await verifiedPath(projectDir);
      const snapshot = await workspace(inspection);
      await recordOpen(inspection);
      return snapshot;
    },
    'project:init': async (options = {}) => {
      const explicit = typeof options.targetDir === 'string' && options.targetDir && !['undefined', 'null'].includes(options.targetDir);
      const args = ['-m', 'cli.morpheus_cli', 'init', explicit ? options.targetDir : 'auto',
        '--name', options.name || 'Untitled', '--scope', options.scope || 'film', '--style', options.style || 'live_clear', '--json'];
      if (options.prompt) args.push('--prompt-stdin');
      const result = await engine(args, { input: options.prompt });
      if (!result?.ok || typeof result.root !== 'string') throw new Error('Project creation returned no valid local folder.');
      return { ...result, targetDir: result.root };
    },

    'pipeline:runStage': async ({ projectDir, stage, authorized, redo, provider, model, effort }, ctx = {}) => {
      if (provider) {
        await engine(['-m', 'cli.morpheus_cli', 'chat', 'use-model',
          '--provider', String(provider), '--model', String(model || ''), '--effort', String(effort || '')]).catch(() => undefined);
      }
      return pipeline.run({ projectDir, stage, mediaAuthorized: authorized === true, redo }, ctx.progress || (() => {}));
    },
    'pipeline:getRunState': ({ projectDir }) => pipeline.state(projectDir),
    'pipeline:cancel': ({ runId }) => pipeline.cancel(runId),
    // The CLI that writes the story (World stage); the director chat picks its own model.
    'story-model:get': () => registry(['get-global-model-config']),
    'story-model:set': ({ expectedRevision, providerId, modelId, reasoningEffort }) =>
      registry(['set-global-model-config', '--provider-id', providerId, '--model-id', modelId,
        '--reasoning-effort', reasoningEffort, '--expected-revision', String(expectedRevision ?? 0)]),

    'chat:models': () => chat.models(),
    // The top-bar choice is the one model: chat, Story Atom and the directors all run on it.
    'chat:useModel': ({ provider, model, effort }) => engine(['-m', 'cli.morpheus_cli', 'chat', 'use-model',
      '--provider', String(provider), '--model', String(model || ''), '--effort', String(effort || '')]),
    'chat:history': ({ projectDir }) => chat.history(projectDir),
    'chat:open': request => chat.open(request),
    'chat:attach': ({ projectDir, files }) => chat.attach(projectDir, files),
    'chat:upload': ({ projectDir, items }) => chat.upload(projectDir, items),
    'chat:cover': ({ projectDir, path: relativePath }) => chat.cover(projectDir, relativePath),
    'chat:coverRequest': ({ projectDir, prompt, useIngredients }) => chat.coverRequest(projectDir, { prompt, useIngredients }),
    'chat:record': (request) => chat.record(request),
    'chat:send': (request) => chat.send(request),

    'adapters:setupRecipes': () => recipeSummary(),
    'adapters:setup': ({ id, step }) => runSetup(String(id), String(step)),
    // Sign-in state of each agent CLI, and the long-lived credentials kept in ~/.morpheuswire/cli.env.
    'adapters:cliAuth': () => engine(['-m', 'cli.morpheus_cli', 'adapters', 'cli-auth', '--json'], { timeoutMs: 120000 }),
    'adapters:saveCredential': ({ key, value }) => {
      if (typeof value !== 'string' || !value.trim()) throw new Error('Paste the token first.');
      return engine(['-m', 'cli.morpheus_cli', 'adapters', 'save-credential', '--key', String(key)], { input: value });
    },
    'adapters:forgetCredential': ({ key }) => engine(['-m', 'cli.morpheus_cli', 'adapters', 'forget-credential', '--key', String(key)]),
    'adapters:testLLM': ({ engine: provider }) => engine(['-m', 'cli.morpheus_cli', 'adapters', 'test-llm', String(provider), '--json'], { timeoutMs: 120000 }),
    'adapters:higgsfieldStatus': ({ live } = {}) => higgsfield.status(live === true),
    'adapters:higgsfieldAccount': async () => {
      try {
        return await engine(['-m', 'cli.morpheus_cli', 'adapters', 'higgsfield-account', '--json']);
      } catch (error) {
        if (/Install the official @higgsfield\/cli/i.test(String(error?.message || error))) {
          return { connected: false, status: 'disconnected', reason: 'CLI not installed' };
        }
        throw error;
      }
    },
    'adapters:higgsfieldRoutes': () => engine(['-m', 'cli.morpheus_cli', 'adapters', 'higgsfield-routes', '--json']),
    'adapters:higgsfieldLogin': () => higgsfield.start(),
    'adapters:higgsfieldCancel': ({ sessionId }) => higgsfield.cancel(sessionId),

    'settings:get': () => engine(['-m', 'cli.morpheus_cli', 'settings', 'get', '--json']),
    'settings:save': ({ settings }) => {
      fs.mkdirSync(path.dirname(settingsFile), { recursive: true });
      fs.writeFileSync(settingsFile, JSON.stringify(settings ?? {}, null, 2), 'utf8');
      return { ok: true, path: settingsFile };
    },
    'engine:status': async () => ({
      engine: await engineStatus({ python: python(), root: repoRoot }),
      packaged,
      projectsDir: projectsRoot() ?? path.join(repoRoot, 'projects'),
      settingsPath: settingsFile,
    }),
    'engine:setup': () => runEngineSetup(repoRoot),
    // Harbor Light, the demo the tour opens: copied once into the projects folder from the bundle
    // the installer ships (resources/demo) or, in development, the one build:demo prepares.
    'demo:ensure': () => {
      // A Harbor Light the studio already knows (a copy from another projects folder, say a
      // development run) is the one to open: a second copy would share its identity.
      const known = activeProjectDirs.get(DEMO_PROJECT_ID);
      if (known && fs.existsSync(path.join(known, 'project.json'))) return { ok: true, path: known, installed: false };
      const bundle = packaged
        ? path.join(repoRoot, '..', 'demo', 'harbor_light')
        : path.join(repoRoot, 'apps', 'morpheus-studio', 'build', 'demo', 'harbor_light');
      const target = path.join(projectsRoot() ?? path.join(repoRoot, 'projects'), 'harbor_light_demo');
      return engine(['-m', 'pipeline.demo_project', 'install', bundle, target, '--json'], { timeoutMs: 180000 });
    },
  };

  return {
    handlers,
    // Project media URLs resolve only to files inside verified project folders.
    mediaFile: (url) => localMediaFile(activeProjectDirs, url),
    // Stop everything this studio started (running stages, engine and model CLI calls, sign-in),
    // so a restart comes back clean and a quit leaves nothing running.
    dispose: async () => {
      higgsfield.dispose();
      await Promise.allSettled([pipeline.stopAll(), stopAllProcesses()]);
    },
  };
}

module.exports = { createStudioChannels };
