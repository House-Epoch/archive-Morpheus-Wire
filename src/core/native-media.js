import { z } from 'zod';
import { inlineMedia, inlineDeliveries } from './inline-media.js';
import { descriptor, toolByName } from './tools/index.js';
import { SCOPES } from './config.js';
import { isUserId } from './ids.js';

// Only native production handlers. Graph writes, OAuth/admin, approval
// and arbitrary provider calls are deliberately absent from this boundary.
export const NATIVE_MEDIA_TOOLS = Object.freeze([
  "delete_project_media",
  "get_agent_policy",
  "get_skill",
  "get_workflow_contract",
  "get_stage_doctrine",
  "list_workflow_instructions",
  "read_workflow_instruction",
  "list_media_providers",
  "list_media",
  "list_node_media",
  "get_media_delivery",
  "reserve_media_upload",
  "finalize_media_upload",
  "link_node_media",
  "unlink_node_media",
  "import_style_reference",
  "import_exploration_image",
  "import_audio",
  "get_workspace_audio",
  "set_master_audio",
  "set_clip_audio",
  "start_assembly",
  "read_assembly",
  "list_provider_tools",
  "get_provider_tool_schema",
  "prepare_provider_job",
  "prepare_wave_item",
  "retry_failed_image_job",
  "link_stored_result",
  "read_provider_job",
  "execute_provider_job",
  "collect_provider_job",
  "cancel_provider_job",
  "recover_provider_job",
  "get_execution_updates",
  "request_wave_approval",
  "read_wave",
  "review_results",
  "submit_review",
  "approve_storyboard",
  "plan_boards",
  "plan_trailer",
  "import_workspace_media",
  "compose_board_sheets",
  "compose_director_board",
  "prepare_style_transfer",
  "compose_style_sheet",
  "generate_style_reference",
  "explore_image",
  "generate_all",
  "request_image_edit",
  "send_graph_note",
  "export_comic_bundle",
  "plan_timeline_edit",
  "render_timeline_edit",
  "custom_world",
  "custom_scene"
]);
const allowed = new Set(NATIVE_MEDIA_TOOLS);
const profile = Object.freeze({surface:'chat_exposed',orchestrate:'autonomous_loop',reasoning:'read_write'});
const scopesSchema = z.array(z.enum(SCOPES)).max(SCOPES.length);
export const nativeMediaRequest = z.discriminatedUnion('action', [
  z.object({action:z.literal('catalog'),scopes:scopesSchema}).strict(),
  // selected_provider (optional, owner decision 2026-11-11 D2): the account's selection, when a caller already has it. Leaving it out is
  // normal: this service reads the selection itself (execution/native.js accountProvider). A call that names a provider uses that one.
  z.object({action:z.literal('call'),scopes:scopesSchema,name:z.string().min(1).max(100),arguments:z.record(z.string(),z.unknown()).default({}),
    selected_provider:z.enum(['higgsfield','runway','morpheus_wallet']).optional()}).strict(),
]);
const fail=(message,status)=>{throw Object.assign(Error(message),{status});};
function permitted(name,scopes){
  if(!allowed.has(name))fail('unknown_tool',404);
  const tool=toolByName(name);
  if(!tool)fail('unknown_tool',404);
  if(tool.scopes.some(s=>!scopes.includes(s)))fail('invalid_scope',403);
  return tool;
}
export function nativeMediaCatalog(scopes){
  scopesSchema.parse(scopes);
  return {contract:'morpheus.native-media/v1',tools:NATIVE_MEDIA_TOOLS.flatMap(name=>{
    const tool=toolByName(name);
    return tool && tool.scopes.every(s=>scopes.includes(s))?[descriptor(tool,profile)]:[];
  })};
}
export async function callNativeMedia(deps,{owner,scopes,selectedProvider=null},name,args={}){
  if(!isUserId(owner))fail('unauthorized',401);
  scopesSchema.parse(scopes);
  const tool=permitted(name,scopes),input=tool.input.parse(args);
  // Original handlers retain their owner-scoped repositories, Story Atom
  // handoffs, schema checks and mandatory approved-job/one-time press gates.
  const ctx={...deps,owner,identity:{owner,scopes},profile,...(selectedProvider?{selectedProvider}:{})};
  const {blocks,...ran}=await tool.run(ctx,input);
  const result=ran;
  // Story Atom's bridge forwards a top-level content array (image blocks) next to data, summary and meta.
  const content=await inlineMedia(ctx,tool,input,blocks?{...result,blocks}:result);
  const deliveries=content.length?await inlineDeliveries(ctx,tool,input,result):[];
  return content.length?{...result,content,...(deliveries.length?{deliveries}:{})}:result;
}
