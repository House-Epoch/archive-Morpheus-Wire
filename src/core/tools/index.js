import { z } from 'zod';
import { agentTaskTools } from './agent-tasks.js';
import { executionTools } from './execution.js';
import { doctrineTools } from './doctrine.js';
import { macroTools } from './macros.js';
import { mediaTools } from './media.js';
import { reasoningTools } from './reasoning.js';
import { schemas } from './schemas.js';
import { storyTools } from './story.js';
import { productionTools } from './production.js';
import { vaultTools } from './vault.js';
import { waveTools } from './waves.js';

export const UI_URI = 'ui://morpheus-wire/workspace.html';

// Same handler, a second name (docs/plans/cloud-story-atom-vault.md §5): write_story_node is graph_node, get_time_window is
// get_chr_window_graph.
const ALIASES = { write_story_node: ['graph_node', 'Write a story note'], get_time_window: ['get_chr_window_graph', 'Time window'] };
const BASE = [...reasoningTools, ...storyTools, ...vaultTools, ...doctrineTools, ...mediaTools, ...executionTools, ...waveTools, ...productionTools, ...agentTaskTools, ...macroTools];
const aliased = Object.entries(ALIASES).map(([name, [of, title]]) => {
  const t = BASE.find(x => x.name === of);
  return { ...t, name, title, input: t.input || schemas[of], alias_of: of };
});
export const TOOLS = [...BASE, ...aliased].map(t => {
  if (!t.input && !schemas[t.name]) throw Error('Missing schema for ' + t.name);
  return { ...t, input: t.input || schemas[t.name], scopes: [t.scope].flat().filter(Boolean) };
});
export const toolByName = name => TOOLS.find(t => t.name === name) || null;

// Upload and preview tools only make sense where the inline workspace can hold a file and a signed URL.
// They are refused, not only hidden, on every other surface.
export const APP_ONLY = new Set(['reserve_media_upload', 'finalize_media_upload', 'select_media', 'refresh_media_preview']);
// What a one-call-per-turn host sees besides the macros.
const BATCHED = new Set(['service_status', 'get_profile', 'list_projects', 'create_project', 'open_workspace', 'list_documents', 'read_document',
  'get_project_context', 'get_media_delivery', 'list_media_providers', 'get_agent_policy', 'get_agent_runner_status', 'get_skill', 'get_workflow_contract', 'get_stage_doctrine', 'list_workflow_instructions', 'read_workflow_instruction',
  'create_workflow_plan', 'read_workflow_plan', 'verify_workspace',
  'get_project_state', 'get_chr_window_graph', 'get_story_node', 'complete_stage', 'set_cut', 'link_node_media', ...executionTools.map(t => t.name),
  'vault_pack', 'get_time_window', 'complete_level', 'write_story_node', 'vault_at_time', 'vault_search', ...productionTools.map(t => t.name), ...waveTools.map(t => t.name), ...agentTaskTools.map(t => t.name)]);

export function toolsFor(profile) {
  return TOOLS.filter(t => {
    // Macros are for one-call-per-turn hosts, except run_graph_batch, the atomic batch write every host may use.
    if (t.macro && !t.allHosts && profile.orchestrate !== 'server_batched') return false;
    if (profile.orchestrate === 'server_batched' && !t.macro && !BATCHED.has(t.name)) return false;
    if (APP_ONLY.has(t.name) && profile.surface !== 'inline_app') return false;
    if (t.mutation && profile.reasoning === 'read_only') return false;
    return true;
  });
}

const INVOKING = { open_workspace: ['Opening the workspace…', 'Workspace ready'], graph_node: ['Updating the graph…', 'Graph updated'], link_node_media: ['Linking the image…', 'Image linked'], list_media: ['Loading media…', 'Media loaded'],
  get_chr_window_graph: ['Loading the timeline…', 'Timeline ready'], get_time_window: ['Loading the timeline…', 'Timeline ready'],
  write_story_node: ['Updating the graph…', 'Graph updated'], get_project_state: ['Reading the project…', 'Project ready'] };

// uiUri: the versioned workspace address (UI_URI with a content hash), so hosts that cache by address load new builds.
// Writes say which project they touch and where the choice comes from. Descriptions describe rather than instruct: ChatGPT
// flags imperative tool descriptions as "Suspicious Instruction". The behaviour rule itself is in the server instructions.
const PICK_FIRST = ' Writes to the project chosen in this conversation; open_workspace without project_id lists the projects to choose from.';
const NEW_ONLY = ' Makes a new project; the existing ones are listed by open_workspace without project_id.';
const describe = t => t.description + (t.name === 'create_project' ? NEW_ONLY : t.mutation && t.input?.shape?.project_id ? PICK_FIRST : '');

export function descriptor(t, profile, { icon, uiUri = UI_URI } = {}) {
  const securitySchemes = t.scopes.length || t.name !== 'service_status' ? [{ type: 'oauth2', scopes: t.scopes }] : [{ type: 'noauth' }];
  const meta = { securitySchemes };
  let entry = false;
  if (profile.surface === 'inline_app') {
    if (t.ui) {
      meta.ui = { resourceUri: uiUri };
      meta['ui/resourceUri'] = uiUri;
      meta['openai/outputTemplate'] = uiUri;
      if (INVOKING[t.name]) [meta['openai/toolInvocation/invoking'], meta['openai/toolInvocation/invoked']] = INVOKING[t.name];
    }
    // ChatGPT entrypoints (openai/mcp-extensions): "thread" puts the inspector in a conversation's side tab, beside
    // the chat; "global" adds it to the sidebar. Both open the tool with {} arguments.
    if (t.ui && t.entrypoints) { meta['openai/ui'] = { entrypoints: t.entrypoints.map(type => ({ type })) }; entry = true; }
    if (t.ui || t.widget) meta['openai/widgetAccessible'] = true;
    if (APP_ONLY.has(t.name)) meta.ui = { ...meta.ui, visibility: ['app'] };
  }
  return {
    name: t.name,
    title: t.title,
    description: describe(t),
    inputSchema: z.toJSONSchema(t.input, { target: 'draft-7', io: 'input' }),
    annotations: { title: t.title, readOnlyHint: Boolean(t.readOnly), destructiveHint: Boolean(t.destructive), idempotentHint: !t.mutation || t.name !== 'reserve_media_upload', openWorldHint: Boolean(t.openWorld) },
    securitySchemes,
    ...(entry && icon ? { icons: [icon] } : {}),
    _meta: meta,
  };
}
