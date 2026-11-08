import { z } from 'zod';
import { audioTools } from './audio.js';
import { CUSTOM_TOOLS } from './custom-spatial.js';
import { assemblyJobTools } from '../compose/jobs.js';
import { composeTools } from './compose.js';
import { executionTools } from './execution.js';
import { doctrineTools } from './doctrine.js';
import { flagTools } from './flags.js';
import { graphNoteTools } from './graph-notes.js';
import { mediaTools } from './media.js';
import { schemas } from './schemas.js';
import { systemTools } from './system.js';
import { trailerTools } from './trailer.js';
import { reviewTools, waveTools } from './waves.js';

export const UI_URI = 'ui://morpheus-wire/workspace.html';

// Morpheus Wire is the media layer (docs/samo 08 §4): required media waves, media and links, the provider job loop, flags
// audio and the compositors (sheets, director board, style transfer, assembly). The graph, projects, workspaces, documents and node writes are Story Atom's tools.
const BASE = [...systemTools, ...doctrineTools, ...mediaTools, ...executionTools, ...waveTools, ...CUSTOM_TOOLS, ...reviewTools, ...flagTools, ...graphNoteTools, ...audioTools, ...composeTools, ...assemblyJobTools, ...trailerTools];
export const TOOLS = BASE.map(t => {
  if (!t.input && !schemas[t.name]) throw Error('Missing schema for ' + t.name);
  return { ...t, input: t.input || schemas[t.name], scopes: [t.scope].flat().filter(Boolean) };
});
export const toolByName = name => TOOLS.find(t => t.name === name) || null;

// Upload and preview tools only make sense where the inline widget can hold a file and a signed URL.
// They are refused, not only hidden, on every other surface.
export const APP_ONLY = new Set(['reserve_media_upload', 'finalize_media_upload', 'select_media', 'refresh_media_preview']);
// Listed and callable on the inline app, or on a surface whose host allows the tool by name (hosts.js allow).
export const appOnlyAllowed = (name, profile) => !APP_ONLY.has(name) || profile.surface === 'inline_app' || (profile.allow_tools || []).includes(name);
// What a one-call-per-turn host sees besides the macros.
const BATCHED = new Set(['service_status', 'get_profile', 'get_media_delivery', 'list_media_providers', 'get_agent_policy', 'get_skill', 'get_workflow_contract', 'get_stage_doctrine',
  'list_workflow_instructions', 'read_workflow_instruction', 'list_media', 'link_node_media', 'list_node_media', 'import_style_reference', 'import_exploration_image', ...executionTools.map(t => t.name), ...waveTools.map(t => t.name), ...reviewTools.map(t => t.name),
  ...flagTools.map(t => t.name), ...graphNoteTools.map(t => t.name), ...audioTools.map(t => t.name), ...composeTools.map(t => t.name), ...assemblyJobTools.map(t => t.name), ...trailerTools.map(t => t.name), ...CUSTOM_TOOLS.map(t => t.name)]);

export function toolsFor(profile) {
  return TOOLS.filter(t => {
    if (t.macro && profile.orchestrate !== 'server_batched') return false;
    if (profile.orchestrate === 'server_batched' && !t.macro && !BATCHED.has(t.name)) return false;
    if (!appOnlyAllowed(t.name, profile)) return false;
    if (t.mutation && profile.reasoning === 'read_only') return false;
    return true;
  });
}

const INVOKING = { link_node_media: ['Linking the media…', 'Media linked'], list_media: ['Loading media…', 'Media loaded'],
  request_wave_approval: ['Preparing the approval…', 'Waiting for APPROVE'] };

// uiUri: the versioned widget address (UI_URI with a content hash), so hosts that cache by address load new builds.
// Descriptions describe rather than instruct: ChatGPT flags imperative tool descriptions as "Suspicious Instruction".
const PICK_FIRST = ' Works on the Story Atom project chosen in this conversation.';
const describe = t => t.description + (t.mutation && t.input?.shape?.project_id ? PICK_FIRST : '');

// The single place MCP annotations are built for every tool this service advertises (also bridged by Story Atom as morpheus_*).
// Hosts skip the per-call approval prompt only for readOnlyHint:true. A read-only tool is never destructive; a repeatable write is idempotent.
const NOT_IDEMPOTENT = new Set(['reserve_media_upload']);
export const annotationsFor = t => {
  const readOnlyHint = Boolean(t.readOnly) && !t.mutation;
  return { title: t.title, readOnlyHint, destructiveHint: readOnlyHint ? false : Boolean(t.destructive),
    idempotentHint: readOnlyHint || !NOT_IDEMPOTENT.has(t.name), openWorldHint: Boolean(t.openWorld) };
};

export function descriptor(t, profile, { icon, uiUri = UI_URI } = {}) {
  const securitySchemes = t.scopes.length || t.name !== 'service_status' ? [{ type: 'oauth2', scopes: t.scopes }] : [{ type: 'noauth' }];
  const meta = { securitySchemes, ...(t.fileParams ? { 'openai/fileParams': t.fileParams } : {}) };
  let entry = false;
  if (profile.surface === 'inline_app') {
    if (t.ui) {
      meta.ui = { resourceUri: uiUri };
      meta['ui/resourceUri'] = uiUri;
      meta['openai/outputTemplate'] = uiUri;
      if (INVOKING[t.name]) [meta['openai/toolInvocation/invoking'], meta['openai/toolInvocation/invoked']] = INVOKING[t.name];
    }
    if (t.ui && t.entrypoints) { meta['openai/ui'] = { entrypoints: t.entrypoints.map(type => ({ type })) }; entry = true; }
    if (t.ui || t.widget) meta['openai/widgetAccessible'] = true;
    if (APP_ONLY.has(t.name) && !(profile.allow_tools || []).includes(t.name)) meta.ui = { ...meta.ui, visibility: ['app'] };
  }
  return {
    name: t.name,
    title: t.title,
    description: describe(t),
    inputSchema: z.toJSONSchema(t.inputFor ? t.inputFor(profile) : t.input, { target: 'draft-7', io: 'input' }),
    annotations: annotationsFor(t),
    securitySchemes,
    ...(entry && icon ? { icons: [icon] } : {}),
    _meta: meta,
  };
}
