// Extract input schemas from the actual frozen modules. Never substitute imports.
// Run with `node contracts/extract_story_atom_schemas.mjs` from the worktree.
import { readFileSync, writeFileSync } from 'node:fs';
import vm from 'node:vm';
import { pathToFileURL } from 'node:url';
import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';

const saRoot = 'D:/Luna Portal/Repos/StoryAtom/Story Atom/storyatom-cloud-mcp-build';
const saCommit = '7daa83ce17c476923e1b1dbf39bd0765e1af859b';
const inventory = JSON.parse(readFileSync('docs/local-rebuild/r0/PARITY_DIFF.json', 'utf8')).sources;
const moduleAt = (root, path) => import(pathToFileURL(`${root}/${path}`).href);
function verifySource(root, commit) {
  const git = (...args) => execFileSync('git', ['-C', root, ...args], {encoding:'utf8', windowsHide:true}).trim();
  if (git('rev-parse', 'HEAD') !== commit || git('status', '--porcelain', '--untracked-files=no'))
    throw new Error(`Frozen source is not clean at ${commit}: ${root}`);
}
verifySource(saRoot, saCommit);
const { TOOLS } = await moduleAt(saRoot, 'service/sa/tools.mjs');
const tools = Object.fromEntries(TOOLS.map(tool => [tool.name, tool.inputSchema]));
// SDK static aliases are another frozen, declarative schema block. Resolve
// their helpers exactly as above instead of assigning a permissive fallback.
const bridgePath = `${saRoot}/service/sdk/bridge.mjs`;
const bridgeText = readFileSync(bridgePath, 'utf8');
const aliasesStart = bridgeText.indexOf('const read = {');
const aliasesEnd = bridgeText.indexOf('const known =', aliasesStart);
if (aliasesStart < 0 || aliasesEnd < 0) throw new Error('Pinned SDK aliases not found');
const aliasContext = {};
vm.runInNewContext(`${bridgeText.slice(aliasesStart, aliasesEnd)}\nthis.__aliases = aliases;`, aliasContext, { timeout: 1000 });
for (const alias of aliasContext.__aliases) tools[alias.name] = alias.inputSchema;
const names = new Set([
  ...inventory['storyatom-cloud-mcp'].registeredTools,
  ...inventory['storyatom-sdk'].staticAliases,
  ...inventory['storyatom-sdk'].dynamicNativeMediaNames,
  ...inventory['morpheus-cloud-mcp'].registeredTools,
]);
const out = { sourceCommits: { storyAtom: saCommit, morpheus: inventory['morpheus-cloud-mcp'].commit }, tools: {} };
for (const name of [...names].sort()) out.tools[name] = {schemaResolved: true};
const localArgs = {
  action:'string', query:'string', node:'string', node_id:'string', target:'string', from:'string', to:'string',
  time_points:'array', text:'string', source:'string', source_text:'string', source_path:'string', sourcePath:'string',
  path:'string', relativePath:'string', name:'string', skill:'string', stage:'string', prefix:'string', run:'string', ticket:'string',
  payload:'object', fields:'object', changes:'object', forms:'object', job:'string', jobId:'string', job_id:'string',
  expectedRevision:'integer', sourceRevision:'integer', workspace_id:'string', project_id:'string', wave_id:'string',
  reservationId:'string', reservation_id:'string', manifest_hash:'string', expected_version:'integer', media_source_path:'string',
  prompt:'string', status:'string', reason:'string', id:'string', choices:'array'
};
const mwRoot = 'D:/Luna Portal/Repos/Morpheus/Morpheuswire/morpheus-cloud-mcp-build';
verifySource(mwRoot, inventory['morpheus-cloud-mcp'].commit);
const { TOOLS: mediaTools } = await moduleAt(mwRoot, 'src/core/tools/index.js');
const { z } = await moduleAt(mwRoot, 'node_modules/zod/index.js');
for (const tool of mediaTools) {
  const sourceSchema = z.toJSONSchema(tool.input, { target:'draft-7', io:'input' });
  out.tools[tool.name].sourceInputSchema = sourceSchema;
  out.tools[tool.name].sourcePath = 'src/core/tools/index.js#TOOLS';
  out.tools[tool.name].commit = inventory['morpheus-cloud-mcp'].commit;
  out.tools[tool.name].schemaResolved = true;
}
for (const [name, schema] of Object.entries(tools)) {
  out.tools[name].sourceInputSchema = schema;
  out.tools[name].sourcePath = TOOLS.some(t => t.name === name) ? 'service/sa/tools.mjs#TOOLS' : 'service/sdk/bridge.mjs#aliases';
  out.tools[name].commit = saCommit;
}
for (const [name, entry] of Object.entries(out.tools)) {
  if (!entry.sourceInputSchema) throw new Error(`Pinned schema unresolved: ${name}`);
}
// Stage forms are built by the pinned code, including L5 and all living-stage kinds.
const { STAGE_FORMS } = await moduleAt(saRoot, 'service/sa/pass.mjs');
const { buildForm } = await moduleAt(saRoot, 'service/sa/forms.mjs');
const { buildTimePointForm } = await moduleAt(saRoot, 'service/sa/time_points.mjs');
const { buildSemanticForm } = await moduleAt(saRoot, 'service/sa/semantics.mjs');
const { buildRetireForm } = await moduleAt(saRoot, 'service/sa/node-repair.mjs');
const { buildStateForm } = await moduleAt(saRoot, 'service/sa/states.mjs');
const { FLAG_FORM } = await moduleAt(saRoot, 'service/sa/flags.mjs');
const emptyGraph = {nodes:new Map(),timePoints:new Set()};
const specials = {time_point:()=>buildTimePointForm(),semantic_relation:()=>buildSemanticForm(emptyGraph),node_retire:()=>buildRetireForm(emptyGraph),state:()=>buildStateForm(),flag:()=>FLAG_FORM};
out.stageForms = STAGE_FORMS;
out.formDefinitions = Object.fromEntries([...new Set(Object.values(STAGE_FORMS).flat())].map(kind => [kind, specials[kind] ? specials[kind]() : buildForm(kind)]));
out.stageRequiredFields = Object.fromEntries(Object.entries(STAGE_FORMS).map(([stage,kinds]) => [stage,Object.fromEntries(kinds.map(kind => [kind,Object.entries(out.formDefinitions[kind].fields).filter(([,field])=>field.required).map(([name])=>name)]))]));
// Advertise only per-operation arguments, not a blanket bag of every tool's keys.
const localFields = {
  story_atom_projects:'action', story_atom_find:'query kind', story_atom_node:'node', story_atom_window:'from to', story_atom_source:'time_points',
  story_atom_start:'text source_path', story_atom_next:'', story_atom_submit:'job forms leaseId', story_atom_run:'run',
  story_atom_add_source:'text source source_text name id', story_atom_change:'node fields changes', story_atom_flags:'action reason message node status id',
  story_atom_workspace:'name id', story_atom_rebase:'sourceRevision choices', story_atom_approval:'action node', story_atom_approve:'action node',
  story_atom_frame_review:'node status', story_atom_press:'ticket payload', story_atom_skill:'name skill path',
  get_skill:'name skill path', get_agent_policy:'name path', get_stage_doctrine:'stage name', list_workflow_instructions:'prefix', read_workflow_instruction:'path',
  list_projects:'', open_project:'', open_workspace:'', verify_workspace:'', get_project_state:'', get_connection_status:'', service_status:'',
  get_profile:'', get_workflow_contract:'', get_approval_state:'node', get_frame_review_state:'node', list_documents:'', list_media:'node',
  list_media_providers:'', list_node_media:'node', get_media_delivery:'node', get_execution_updates:'', list_provider_tools:'', get_provider_tool_schema:'',
  read_wave:'wave_id', estimate_wave:'wave_id', rebase_choices:'',
  reserve_media_upload:'id name', finalize_media_upload:'reservationId reservation_id path sourcePath source_path',
  link_node_media:'node path relativePath', select_media:'node path', unlink_node_media:'link_id idempotency_key',
  refresh_media_preview:'node path', run_link_media:'node path', request_wave_approval:'wave_id',
  read_provider_job:'job jobId job_id', recover_provider_job:'job jobId job_id', collect_provider_job:'job jobId job_id', cancel_provider_job:'job jobId job_id',
  prepare_provider_job:'', execute_provider_job:'', import_style_reference:'path sourcePath source_path id node', prepare_style_transfer:'path sourcePath source_path id node',
  set_clip_audio:'node path', set_master_audio:'node path', plan_boards:'node prompt', compose_director_board:'node prompt', compose_board_sheets:'node prompt',
  assemble_workspace:'name id', raise_flag:'node reason message', frame_flag:'node reason message',
};
const readOnly = new Set('story_atom_projects story_atom_find story_atom_node story_atom_window story_atom_source story_atom_run story_atom_skill get_skill get_agent_policy get_stage_doctrine list_workflow_instructions read_workflow_instruction list_projects open_project open_workspace verify_workspace get_project_state get_connection_status service_status get_profile get_workflow_contract get_approval_state get_frame_review_state list_documents list_media list_media_providers list_node_media get_media_delivery get_execution_updates list_provider_tools get_provider_tool_schema read_wave estimate_wave rebase_choices read_provider_job recover_provider_job'.split(' '));
Object.assign(localArgs, {kind:'string',leaseId:'string',message:'string',link_id:'string',idempotency_key:'string'});
for (const [name, entry] of Object.entries(out.tools)) {
  if (!(name in localFields)) throw new Error(`Missing local contract for ${name}`);
  const keys = localFields[name].split(' ').filter(Boolean);
  const mutation = !readOnly.has(name) && !['story_atom_next','execute_provider_job','prepare_provider_job'].includes(name);
  if (mutation) keys.push('expectedRevision');
  const required = name === 'story_atom_submit' ? ['job','forms','leaseId'] : name === 'unlink_node_media' ? ['link_id','idempotency_key'] : [];
  entry.inputSchema = {type:'object',properties:Object.fromEntries(keys.map(key=>[key,{type:localArgs[key]}])),required,additionalProperties:false};
  if (name === 'unlink_node_media') Object.assign(entry.inputSchema.properties.idempotency_key, {minLength:8,maxLength:100});
  entry.localDeviations = [
    'sourceInputSchema preserves the frozen declaration; inputSchema describes only implemented local arguments.',
    'Project identity is bound to the selected directory; cloud auth, SDK widgets and media provider execution are not implemented by this dispatcher.',
    ...(mutation ? ['expectedRevision is required at the mutation boundary.'] : []),
    ...(name === 'story_atom_submit' ? ['leaseId binds the pending local job; forms and completion commit atomically.'] : []),
  ];
}
out.sourceFiles = Object.fromEntries(['package-lock.json','service/sa/tools.mjs','service/sdk/bridge.mjs','service/sa/pass.mjs','service/sa/forms.mjs','service/sa/time_points.mjs','service/sa/semantics.mjs','service/sa/node-repair.mjs','service/sa/states.mjs','service/sa/flags.mjs'].map(path => [path,createHash('sha256').update(readFileSync(`${saRoot}/${path}`)).digest('hex')]));
const serialized = `${JSON.stringify(out, null, 2)}\n`;
const destination = 'contracts/local-mcp/v1/story_atom_tool_schemas.json';
if (process.argv.includes('--check')) {
  if (readFileSync(destination, 'utf8').replaceAll('\r\n','\n') !== serialized) throw new Error('Snapshot differs from pinned source extraction');
} else writeFileSync(destination, serialized);
console.log(JSON.stringify({ names: names.size, sourceSchemas: Object.values(out.tools).filter(entry => entry.schemaResolved).length, unresolved: Object.values(out.tools).filter(entry => !entry.schemaResolved).length, output: 'contracts/local-mcp/v1/story_atom_tool_schemas.json' }));
