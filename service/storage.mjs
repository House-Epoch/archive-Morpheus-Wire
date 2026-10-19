// SAMO persistence boundary, 01 §§4/5/7, 02 v0.3, 03 §2, 07, 09.
// Internal server API. Callers pass authenticated SA identity and code-compiled forms.
// Never expose arbitrary RPC arguments, owner identifiers, or this module to widgets.
import { createHash } from 'node:crypto';
import { isTimePointId, buildTimePointId } from './level_contract.mjs';
import { validateGraphChanges as validateSharedGraphChanges } from './graph_validator.mjs';

const plain = value => value !== null && typeof value === 'object' && !Array.isArray(value);
const error = (code, details) => Object.assign(new Error(code), { code, ...(details ? { details } : {}) });
const id = (value, prefix) => {
 if (typeof value !== 'string' || !/^[a-z][a-z0-9]*(?:_[a-z0-9]+)*$/.test(value) || (prefix && !value.startsWith(prefix + '_'))) throw error('INVALID_CANONICAL_IDENTIFIER');
 return value;
};
const integer = (value, label) => {
 if (!Number.isSafeInteger(value) || value < 0) throw error('INVALID_' + label);
 return value;
};
const canonical = value => Array.isArray(value) ? value.map(canonical) : plain(value)
 ? Object.fromEntries(Object.keys(value).sort().map(key => [key, canonical(value[key])])) : value;
export const submissionHash = value => createHash('sha256').update(JSON.stringify(canonical(value))).digest('hex');
const textHash = value => createHash('sha256').update(value).digest('hex');

// Standard PostgREST RPC transport, with explicit errors and no token/body logging.
export function createSupabaseRpc({ url, secret, fetch: request = globalThis.fetch }) {
 if (!url || !secret) throw error('STORAGE_NOT_CONFIGURED');
 const origin = new URL(url);
 if (origin.protocol !== 'https:' && !(origin.protocol === 'http:' && ['localhost', '127.0.0.1'].includes(origin.hostname))) throw error('INVALID_STORAGE_ORIGIN');
 return async (name, args) => {
  if (!/^sa_[a-z_]+$/.test(name)) throw error('INVALID_STORAGE_OPERATION');
  const response = await request(new URL('/rest/v1/rpc/' + name, origin), {
   method: 'POST', headers: { apikey: secret, ...(!secret.startsWith('sb_secret_') ? { Authorization: 'Bearer ' + secret } : {}), 'Content-Type': 'application/json' },
   body: JSON.stringify(args), signal: AbortSignal.timeout(15000),
  });
  const result = await response.json().catch(() => null);
  if (!response.ok) throw Object.assign(error(result?.message || 'STORAGE_REQUEST_FAILED'), { database_code: result?.code, status: response.status });
  return result;
 };
}

// Source slices retain the exact characters between the first and last word of each moment.
export function segmentSource(text, startIndex = 1, startOrder = 0) {
 if (typeof text !== 'string') throw error('EMPTY_SOURCE');
 const words = [...text.matchAll(/\S+/gu)];
 if (!words.length) throw error('EMPTY_SOURCE');
 integer(startIndex, 'TIME_POINT_INDEX'); integer(startOrder, 'TIMELINE_ORDER');
 if (!startIndex) throw error('INVALID_TIME_POINT_INDEX');
 const points = [];
 for (let offset = 0; offset < words.length; offset += 25) {
  const end = Math.min(offset + 25, words.length), first = words[offset], last = words[end - 1];
  const startCharacter = first.index, endCharacter = last.index + last[0].length;
  points.push({ id: buildTimePointId(startIndex + points.length), source_ordinal: points.length,
   timeline_order: startOrder + points.length, text: text.slice(startCharacter, endCharacter),
   source_span: { start_word: offset, end_word: end, start_character: startCharacter, end_character: endCharacter } });
 }
 return points;
}

// The forms and persistence boundary use one structural validator and one parent table.
export function validateGraphChanges(graph, changes, context = {}) {
 const result=validateSharedGraphChanges(graph,changes,context);
 if (!result.accepted) throw error(result.flags[0]?.code?.toUpperCase() || 'GRAPH_VALIDATION_FAILED',{flags:result.flags});
 return result.nodes;
}

export function createStorage({ rpc }) {
 if (typeof rpc !== 'function') throw error('STORAGE_NOT_CONFIGURED');
 const scope = args => ({ p_owner: id(args.owner_user_id, 'user'), p_project: id(args.project_id, 'project') });
 const runScope = args => ({ ...scope(args), p_run: id(args.run_id, 'run') });
 const accepted = result => { if (result?.rejected) throw error(result.rejected, result); return result; };
 const api = {
  createUser: ({ user_id, auth_subject }) => rpc('sa_create_user', { p_user: id(user_id,'user'), p_auth_subject: auth_subject }),
  userForSubject: ({ auth_subject }) => rpc('sa_user_for_subject', { p_auth_subject: auth_subject }),
  readUserBySubject: ({ auth_subject }) => rpc('sa_user_for_subject', { p_auth_subject: auth_subject }),
  assertProjectOwner: args => rpc('sa_assert_project_owner', scope(args)),
  createProject: args => rpc('sa_create_project', { ...scope(args), p_title: id(args.title) }),
  listProjects: args => rpc('sa_list_projects',{p_owner:id(args.owner_user_id,'user')}),
  listRuns: args => rpc('sa_list_runs',scope(args)),
  readFlags: args => rpc('sa_read_flags',scope(args)),
  readSource: args => rpc('sa_read_source',{...scope(args),p_source:id(args.source_id,'source')}),
  createWorkspace: args => {
   if (!Array.isArray(args.time_points) || args.time_points.some(point => !isTimePointId(point))) throw error('INVALID_TIME_POINTS');
   return rpc('sa_create_workspace', { ...scope(args), p_workspace:id(args.workspace_id,'workspace'), p_name:id(args.name), p_output:args.output, p_time_points:args.time_points });
  },
  openRun: args => rpc('sa_open_run', { ...runScope(args), p_name: id(args.name), p_pipeline_kind:args.pipeline_kind || 'initial_source' }),
  openFormRun: args => rpc('sa_open_form_run',{...runScope(args),p_name:id(args.name),p_pipeline:args.pipeline}),
  readRun: args => rpc('sa_read_run', runScope(args)),
  readSubmission: args => rpc('sa_read_submission',{...runScope(args),p_run_version:integer(args.expected_run_version,'RUN_VERSION')}),
  issueForm: async args => accepted(await rpc('sa_issue_form', { ...runScope(args),p_run_version:integer(args.expected_run_version,'RUN_VERSION'),p_job:integer(args.job_index,'JOB_INDEX'),p_form:args.form })),
  readGraph: args => rpc('sa_read_graph', scope(args)),
  readWorkspaceMediaContext: async args => accepted(await rpc('sa_workspace_media_context', { ...scope(args), p_workspace:id(args.workspace_id,'workspace') })),
  failSource: args => rpc('sa_source_failed', { ...runScope(args), p_code: args.code, p_message: args.message }),
  raiseFlag: args => rpc('sa_raise_storage_flag', { ...scope(args), p_flag: args.flag }),
  async completeSource(args) {
   const source = id(args.source_id,'source'),run = await api.readRun(args);
   for (let attempt=0;attempt<4;attempt++) {
    const graph = await api.readGraph(args), existing = graph.time_points;
    const start = Math.max(0,...existing.map(point => Number(point.id.slice('time_point_'.length))))+1;
    const order = Math.max(-1,...existing.map(point => point.timeline_order))+1;
    const points = segmentSource(args.text, start, order);
    const pipeline = args.buildPipeline ? await args.buildPipeline({kind:run.pipeline_kind,time_points:points}) : null;
    const result = await rpc('sa_source_ready', { ...runScope(args), p_source:source, p_text:args.text, p_hash:textHash(args.text), p_time_points:points,p_pipeline:pipeline,p_graph_revision:graph.revision });
    if (!result?.revalidate) return result;
   }
   throw error('SOURCE_CONTENTION');
  },
  // Accept code-compiled form changes. p_hash covers the user's original expected versions too.
  // Revalidation never updates those expectations, so a concurrent winner cannot be overwritten.
  async commitForm(args) {
   const common = runScope(args);
   const job = integer(args.job_index,'JOB_INDEX'), runVersion = integer(args.expected_run_version,'RUN_VERSION');
   if (!runVersion) throw error('INVALID_RUN_VERSION');
   const advance=args.advance===undefined?true:args.advance;
   if (typeof advance!=='boolean') throw error('INVALID_ADVANCE');
   const nodes = structuredClone(args.nodes), flags = structuredClone(args.flags || []),removals=structuredClone(args.removals || []),audit=structuredClone(args.audit || []);
   if (!Array.isArray(audit) || audit.some(item=>!plain(item) || !['merge','split','clear'].includes(item.operation))) throw error('INVALID_AUDIT');
   const validationContext={...structuredClone(args.validation_context || {}),removals};
   if (args.submitted_form!==undefined && !plain(args.submitted_form)) throw error('INVALID_FORM');
   const formHash=args.submitted_form===undefined?null:submissionHash(args.submitted_form);
   const hash = submissionHash({ run_id:args.run_id,job_index:job,expected_run_version:runVersion,nodes,flags,advance,removals,audit,validation_context:validationContext,form_hash:formHash });
   const commit = graphRevision => rpc('sa_commit_form', { ...common,p_job:job,p_hash:hash,p_run_version:runVersion,p_graph_revision:graphRevision,p_nodes:nodes,p_flags:flags,p_advance:advance,p_removals:removals,p_form_hash:formHash,p_audit:audit });
   // Resolve an accepted replay before validating against graph truth that may since have changed.
   const receipt=await rpc('sa_read_submission',{...common,p_run_version:runVersion});
   if (receipt) return accepted(await commit(0));
   for (let attempt=0;attempt<4;attempt++) {
    const graph = await api.readGraph(args);
    try { validateGraphChanges(graph,nodes,validationContext); }
    catch (problem) {
     for (const flag of problem.details?.flags || []) await api.raiseFlag({...args,flag});
     throw problem;
    }
    const result = await commit(graph.revision);
    if (!result?.revalidate) return accepted(result);
   }
   await api.raiseFlag({ ...args,flag:{id:'flag_graph_contention_'+args.run_id+'_'+job,source:'system',kind:'graph_contention',target:args.run_id,message:'Graph changed repeatedly while validating this form. Reload and retry.'} });
   throw error('GRAPH_CONTENTION');
  },
 };
 return Object.freeze(api);
}
