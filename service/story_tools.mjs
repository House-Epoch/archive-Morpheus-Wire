// Owner-scoped Story Atom host tools. Server authentication alone supplies owner_user_id.
import { readFileSync } from 'node:fs';
import { createPipelineRuntime, reinforceResponse } from './pipeline.mjs';
import { reinforce } from './schema_mode.mjs';
import * as defaultForms from './node_forms.mjs';
import { kindOf, isNodeId, isTimePointId } from './level_contract.mjs';
import { startUploadedRun, startSourceRun } from './file-start.mjs';
import { startTool } from './tool-contract.mjs';
import { createWorkspaceService } from './workspace_storage.mjs';

const fail = code => { throw Object.assign(new Error(code), { code }); };
const canonical = value => typeof value === 'string' && /^[a-z][a-z0-9]*(?:_[a-z0-9]+)*$/.test(value);
const titleOf = value => String(value || '').normalize('NFKD').replace(/[\u0300-\u036f]/g, '').toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '');
const string = { type: 'string' }, project = { project_id: string }, run = { ...project, run: string };
const descriptor = (name, description, properties, required = [], write = false) => ({ name, description,
  inputSchema: { type: 'object', properties, required, additionalProperties: false },
  annotations: { readOnlyHint: !write, destructiveHint: name === 'story_atom_change', idempotentHint: !write, openWorldHint: false },
  requiredScopes: [write ? 'projects:write' : 'projects:read'] });
const sourceTool = name => ({ ...structuredClone(startTool), name,
  description: startTool.description + ' Include the active workspace_id so new moments append only to that workspace.',
  inputSchema: { ...structuredClone(startTool.inputSchema), properties: { ...project, workspace_id: string, ...structuredClone(startTool.inputSchema.properties) },
    required: ['project_id'], additionalProperties: false },
  annotations: { readOnlyHint: false, destructiveHint: false, idempotentHint: false, openWorldHint: false }, requiredScopes: ['projects:write'] });
export const STORY_TOOLS = Object.freeze([
  descriptor('create_project', 'Create a Story Atom project for this chat. Start another chat for another project.', { title: string }, ['title'], true),
  descriptor('open_project', 'Open an owned project, or omit project_id to list your projects for selection. Keep this chat on one project.', project),
  descriptor('close_project', 'Close the project in this conversation. The core, sources, workspaces and media remain stored.', project, ['project_id']),
  sourceTool('story_atom_start'), sourceTool('story_atom_add_source'),
  descriptor('story_atom_next', 'Poll source preparation or receive the durable preloaded form for the current stage.', run, ['project_id', 'run'], true),
  descriptor('story_atom_submit', 'Submit the exact issued form with only its permitted text fields filled. Use its continue or done control.', { ...run, answer: { type: 'object' } }, ['project_id', 'run', 'answer'], true),
  descriptor('story_atom_runs', 'List runs belonging to the selected project.', project, ['project_id']),
  descriptor('story_atom_skill', 'Read the exact Story House role, operational steps and reinforcement.', project),
  descriptor('story_atom_find', 'Search the selected graph with verbatim source, or select workspace or style_library scope to read stored output choices.', { ...project, scope: { type: 'string', enum: ['graph', 'workspace', 'style_library'] }, workspace_id: string, query: string, type: string, level: string, from: string, to: string }, ['project_id']),
  descriptor('story_atom_node', 'Read a graph node, its relationships and its verbatim source moments.', { ...project, id: string }, ['project_id', 'id']),
  descriptor('story_atom_window', 'Read a range in the core timeline with its nodes and exact source text.', { ...project, from: string, to: string }, ['project_id', 'from', 'to']),
  descriptor('story_atom_source', 'Read the stored source words for selected time points, or a stored source.', { ...project, time_points: { type: 'array', items: string }, source_id: string }, ['project_id']),
  descriptor('story_atom_change', 'Use target workspace to create, update or delete an output through its issued form. Graph changes use a run and the same form-only loop. States are handled only by Confirm States.', { ...run, target: { type: 'string', enum: ['graph', 'workspace'] }, workspace_id: string, answer: { type: 'object' } }, ['project_id'], true),
]);

export function createStoryToolService({ storage, forms = defaultForms, runtime = createPipelineRuntime({ storage, forms }), workspaceService, bindProject, closeProject } = {}) {
  if (!storage) fail('STORAGE_NOT_CONFIGURED');
  const instructions = reinforce(readFileSync(new URL('../skill/AGENT.md', import.meta.url), 'utf8'));
  let failureSequence = 0;
  const sourceFor = (graph, identifiers) => {
    const selected = new Set(identifiers);
    return graph.time_points.filter(point => selected.has(point.id)).map(point => ({ id: point.id, text: point.text, source_span: point.source_span }));
  };
  const windowFor = (graph, from, to) => {
    if (!isTimePointId(from) || !isTimePointId(to)) fail('INVALID_TIME_POINT');
    const first = graph.time_points.findIndex(point => point.id === from), last = graph.time_points.findIndex(point => point.id === to);
    if (first < 0 || last < first) fail('INVALID_TIME_WINDOW');
    return graph.time_points.slice(first, last + 1);
  };
  const respond = async (value, scope) => {
    const response = typeof value === 'string' ? { instructions: value } : value;
    return reinforceResponse({ ...response, ...(scope?.project_id ? { open_flags: await storage.readFlags(scope) } : {}) });
  };
  const beginSource = async (scope, args, context) => {
    if ([args.text, args.file, args.source_path].filter(value => value !== undefined).length !== 1) fail('CHOOSE_ONE_SOURCE');
    const graph = await storage.readGraph(scope);
    const pipeline_kind = graph.time_points.length ? 'additional_source' : 'initial_source';
    const workspace_id = args.workspace_id || context.workspace_id;
    if (args.workspace_id && context.workspace_id && args.workspace_id !== context.workspace_id) fail('WORKSPACE_SCOPE_CONFLICT');
    if (workspace_id && !storage.readWorkspace) fail('WORKSPACE_STORAGE_NOT_CONFIGURED');
    const start = (input, options) => runtime.start(scope, { ...input, pipeline_kind, ...(workspace_id ? { workspace_id } : {}) }, options);
    if (args.file !== undefined) return startUploadedRun({ file: args.file, name: args.name, agent: context.agent }, { start });
    if (args.source_path !== undefined) return startSourceRun({ source_path: args.source_path, name: args.name, agent: context.agent }, { start, textOnly: true });
    return start({ text: args.text, name: args.name });
  };
  return Object.freeze({ tools: STORY_TOOLS, instructions, runtime,
    async call(name, args = {}, context = {}) {
      const tool = STORY_TOOLS.find(item => item.name === name);
      if (!tool) fail('UNKNOWN_TOOL');
      if (!canonical(context.owner_user_id) || !context.owner_user_id.startsWith('user_')) fail('AUTHENTICATION_REQUIRED');
      if (!args || typeof args !== 'object' || Array.isArray(args)) fail('INVALID_TOOL_ARGUMENTS');
      if (Object.hasOwn(args, 'owner_user_id') || Object.hasOwn(args, 'user_id')) fail('OWNERSHIP_FROM_AUTHENTICATION_ONLY');
      for (const key of Object.keys(args)) if (!Object.hasOwn(tool.inputSchema.properties, key)) fail('INVALID_TOOL_ARGUMENTS');
      for (const [key, definition] of Object.entries(tool.inputSchema.properties)) if (args[key] !== undefined && definition.type) {
        const valid = definition.type === 'array' ? Array.isArray(args[key]) : definition.type === 'object'
          ? args[key] && typeof args[key] === 'object' && !Array.isArray(args[key]) : typeof args[key] === definition.type;
        if (!valid) fail('INVALID_TOOL_ARGUMENTS');
      }
      const project_id = args.project_id || context.project_id;
      if (context.project_id && args.project_id && context.project_id !== args.project_id) fail('PROJECT_SCOPE_CONFLICT');
      for (const key of tool.inputSchema.required || []) if (args[key] === undefined && !(key === 'project_id' && project_id)) fail('MISSING_TOOL_ARGUMENT');
      const scope = { owner_user_id: context.owner_user_id, ...(project_id ? { project_id } : {}), ...(args.run ? { run_id: args.run } : {}) };
      let projectVerified = false;
      try {
        if (project_id) { await storage.assertProjectOwner(scope); projectVerified = true; }
        if (name === 'create_project') {
          if (context.project_id) fail('PROJECT_SCOPE_CONFLICT');
          const title = titleOf(args.title);
          if (!canonical(title)) fail('INVALID_PROJECT_TITLE');
          const epoch = Date.now();
          for (let sequence = 1; ; sequence++) {
            const id = 'project_' + epoch + '_' + String(sequence).padStart(4, '0');
            try {
              const created = await storage.createProject({ owner_user_id: scope.owner_user_id, project_id: id, title });
              if (bindProject) await bindProject(context, id);
              return respond({ project: created }, { ...scope, project_id: id });
            } catch (error) { if ((error.code || error.message) !== 'PROJECT_ALREADY_EXISTS') throw error; }
          }
        }
        if (name === 'open_project') {
          if (!project_id) return respond({ projects: await storage.listProjects(scope) });
          if (bindProject) await bindProject(context, project_id);
          return respond({ project: await storage.assertProjectOwner(scope) }, scope);
        }
        if (name === 'close_project') {
          if (closeProject) await closeProject(context, project_id);
          return respond({ project_id, closed: true }, scope);
        }
        if (name === 'story_atom_skill') return respond({ instructions }, project_id ? scope : null);
        if (!project_id) fail('MISSING_PROJECT');
        if (name === 'story_atom_start' || name === 'story_atom_add_source') return respond(await beginSource(scope, args, context), scope);
        if (name === 'story_atom_next') return respond(await runtime.next(scope), scope);
        if (name === 'story_atom_submit') return respond(await runtime.submit(scope, args.answer), scope);
        if (name === 'story_atom_runs') return respond({ runs: await storage.listRuns(scope) }, scope);
        if (name === 'story_atom_change') {
          const target = args.target || args.answer?.target || 'graph';
          if (!['graph', 'workspace'].includes(target)) fail('INVALID_CHANGE_TARGET');
          if (target === 'workspace') {
            if (args.run) fail('INVALID_WORKSPACE_ARGUMENTS');
            if (args.answer && args.workspace_id && args.answer.workspace_id !== args.workspace_id) fail('WORKSPACE_SCOPE_CONFLICT');
            const service = workspaceService || createWorkspaceService({ storage });
            return respond(args.answer ? await service.submit(scope, args.answer) : await service.issue(scope, args.workspace_id), scope);
          }
          if (args.workspace_id) fail('INVALID_CHANGE_TARGET');
          if (args.answer && !args.run) fail('FORM_RUN_REQUIRED');
          return respond(args.answer ? await runtime.submit(scope, args.answer) : args.run ? await runtime.next(scope) : await runtime.startChange(scope), scope);
        }
        if (name === 'story_atom_find' && args.scope && args.scope !== 'graph') {
          if (args.scope === 'workspace') return respond(args.workspace_id
            ? { workspace: await storage.readWorkspace({ ...scope, workspace_id: args.workspace_id }) }
            : { workspaces: (await storage.listWorkspaces(scope)).filter(workspace => !args.query || workspace.name.includes(args.query.toLowerCase())) }, scope);
          if (args.scope === 'style_library') return respond(await storage.readStyleLibrary(scope), scope);
          fail('INVALID_FIND_SCOPE');
        }
        if (name === 'story_atom_find' && args.workspace_id) fail('INVALID_FIND_SCOPE');
        const graph = await storage.readGraph(scope);
        if (name === 'story_atom_source') {
          if (args.source_id && args.time_points) fail('CHOOSE_ONE_SOURCE_SELECTOR');
          if (args.source_id) return respond({ source: await storage.readSource({ ...scope, source_id: args.source_id }) }, scope);
          if (!Array.isArray(args.time_points) || !args.time_points.length || args.time_points.some(id => !isTimePointId(id))) fail('INVALID_TIME_POINTS');
          const source = sourceFor(graph, args.time_points);
          if (source.length !== new Set(args.time_points).size) fail('TIME_POINT_NOT_FOUND');
          return respond({ source }, scope);
        }
        if (name === 'story_atom_node') {
          if (!isNodeId(args.id)) fail('INVALID_NODE_ID');
          const node = graph.nodes.find(value => value.id === args.id);
          if (!node) fail('NODE_NOT_FOUND');
          return respond({ node, source: sourceFor(graph, node.time_points) }, scope);
        }
        if (name === 'story_atom_window') {
          const time_points = windowFor(graph, args.from, args.to), selected = new Set(time_points.map(point => point.id));
          return respond({ time_points, nodes: graph.nodes.filter(node => node.time_points.some(id => selected.has(id))) }, scope);
        }
        if (name === 'story_atom_find') {
          let nodes = graph.nodes;
          if (args.type) { const kind = kindOf(args.type); if (!kind) fail('UNKNOWN_NODE_KIND'); nodes = nodes.filter(node => node.kind === kind.prefix); }
          if (args.level) { if (!/^L[1-6]$/.test(args.level)) fail('INVALID_LEVEL'); nodes = nodes.filter(node => kindOf(node.kind).level === args.level); }
          if (args.from || args.to) {
            if (!args.from || !args.to) fail('INVALID_TIME_WINDOW');
            const selected = new Set(windowFor(graph, args.from, args.to).map(point => point.id));
            nodes = nodes.filter(node => node.time_points.some(id => selected.has(id)));
          }
          if (args.query) { const query = args.query.toLowerCase(); nodes = nodes.filter(node => node.id.includes(query) || JSON.stringify(node.fields).toLowerCase().includes(query)); }
          return respond({ nodes, source: sourceFor(graph, nodes.flatMap(node => node.time_points)) }, scope);
        }
        fail('UNKNOWN_TOOL');
      } catch (error) {
        if (projectVerified) {
          const code = /^[A-Z][A-Z0-9_]*$/.test(error.code || error.message || '') ? error.code || error.message : 'STORY_TOOL_FAILED';
          await storage.raiseFlag({ ...scope, flag: { id: 'flag_story_tool_' + Date.now() + '_' + ++failureSequence,
            source: 'system', kind: 'tool_failure', target: project_id, message: code } });
        }
        throw error;
      }
    }
  });
}
