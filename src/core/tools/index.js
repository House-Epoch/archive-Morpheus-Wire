import { z } from 'zod';
import { executionTools } from './execution.js';
import { doctrineTools } from './doctrine.js';
import { macroTools } from './macros.js';
import { mediaTools } from './media.js';
import { reasoningTools } from './reasoning.js';
import { schemas } from './schemas.js';
import { storyTools } from './story.js';

export const UI_URI = 'ui://morpheus-wire/workspace.html';

export const TOOLS = [...reasoningTools, ...storyTools, ...doctrineTools, ...mediaTools, ...executionTools, ...macroTools].map(t => {
  if (!t.input && !schemas[t.name]) throw Error('Missing schema for ' + t.name);
  return { ...t, input: t.input || schemas[t.name], scopes: [t.scope].flat().filter(Boolean) };
});
export const toolByName = name => TOOLS.find(t => t.name === name) || null;

// Upload and preview tools only make sense where the inline workspace can hold a file and a signed URL.
// They are refused, not only hidden, on every other surface.
export const APP_ONLY = new Set(['reserve_media_upload', 'finalize_media_upload', 'select_media', 'refresh_media_preview']);
// What a one-call-per-turn host sees besides the macros.
const BATCHED = new Set(['service_status', 'get_profile', 'list_projects', 'create_project', 'open_workspace', 'list_documents', 'read_document',
  'get_project_context', 'get_media_delivery', 'list_media_providers', 'get_workflow_contract', 'get_stage_doctrine', 'verify_workspace',
  'get_project_state', 'get_chr_window_graph', 'get_story_node', 'complete_stage', 'set_cut', 'link_node_media', ...executionTools.map(t => t.name)]);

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
  get_chr_window_graph: ['Loading the timeline…', 'Timeline ready'], get_project_state: ['Reading the project…', 'Project ready'] };

// uiUri: the versioned workspace address (UI_URI with a content hash), so hosts that cache by address load new builds.
// Every write is for a project the person picked in this conversation; with none picked, the model opens the library and
// asks whether to start a new project or continue one, instead of writing into whichever project it guessed.
const PICK_FIRST = ' Only for a project the person picked in this conversation: if none is picked yet, call open_workspace without project_id ' +
  'first and ask whether to start a new project or continue an existing one.';
const NEW_ONLY = ' Create only after the person chose to start a new project (ask first when they bring an idea and projects exist).';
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
