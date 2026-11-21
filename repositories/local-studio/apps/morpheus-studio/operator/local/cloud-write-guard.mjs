// Local-mode guard for the Morpheus Wire (mw) cloud client (D12: local has zero touch to the cloud database; D14: Story Atom runs
// locally, so sa and sdk never reach the cloud from local mode and are not wrapped here).
//
// Audit map (logs/port-lead/STATUS.md, D12.4) and how each item is handled under D14:
//   #1-#9   sa story_atom_* writes (projects, start, pregraph, confirm, workspace, graph note, change, cover, states)
//           -> local Story Atom (vendored, loopback, SQLite store). Not this file's job.
//   #10     mw link_node_media (tools.mjs, create-cover.mjs, fill-fields.mjs)
//           -> REDIRECT: guardCloudClient calls local.linkNodeMedia(args) and returns an MCP success shape.
//   #11     mw reserve_media_upload + PUT + finalize_media_upload (media.mjs uploadMedia)
//           -> REDIRECT: reserve_media_upload and finalize_media_upload call local.saveMedia(args). Media stays in the D9 folder.
//   #12     mw import_exploration_image -> REDIRECT to local.saveMedia(args).
//           mw compose_style_sheet, set_master_audio -> BLOCK (isError local_mode_unavailable).
//   #13     mw request_wave_approval, submit_review, prepare_wave_item -> BLOCK (isError local_mode_unavailable).
//   #14     mw approve_storyboard (tools.mjs -> server.mjs mediaTools) -> BLOCK (isError local_mode_unavailable).
//   #15     sdk story_atom_approve / story_atom_press (waves.mjs) -> local Story Atom, approval stays local. Not this file's job.
//   #16     mw POST /providers/<x>/start (server.mjs) -> BLOCK via isCloudWritePath ({ blocked: true, reason }).
//   #17     mw provider jobs prepare_provider_job, execute_provider_job, cancel_provider_job, collect_provider_job and the
//           direct POST /internal/job_approve press (images.mjs, dormant) -> BLOCK (tools) and isCloudWritePath (press).
//   #18     gateway OAuth (connector.mjs) -> stays. Authentication only, no project data.
//   #19     POST /studio-api/serve/explore-images -> stays. Stateless; no cloud write.
//
// Reads: reads of the person's own cloud media and read-only helpers pass through in local mode to the mw client, which carries the
// person's Morpheus Wire OAuth bearer (LOCAL_READ_TOOLS: list_media, get_media_delivery, list_node_media, get_workspace_audio,
// get_skill, get_agent_policy). Wave, review and provider-job reads (read_wave, review_results, read_provider_job) belong to cloud
// write flows and stay blocked (fail closed). A read never writes; no write ever passes, whatever the tool.
//
// Unknown tools (not in MW_READ_TOOLS, MW_WRITE_TOOLS or the redirect table) are blocked (fail closed) with a log line.
// Log lines carry service, tool and action only. Arguments and error messages are never logged or returned to the person.
// Errors are returned as MCP results (isError), never thrown, so the chat can tell the person.

const defaultLog = line => console.log(JSON.stringify(line));

/** Every mw tool the operator calls that writes to the cloud (audit #10-#14, #16, #17). */
export const MW_WRITE_TOOLS = new Set([
  'link_node_media',
  'reserve_media_upload',
  'finalize_media_upload',
  'import_exploration_image',
  'compose_style_sheet',
  'set_master_audio',
  'request_wave_approval',
  'submit_review',
  'prepare_wave_item',
  'approve_storyboard',
  'prepare_provider_job',
  'execute_provider_job',
  'cancel_provider_job',
  'collect_provider_job', // polls and ingests the provider result into cloud storage: classified as a write (fail closed)
  'delete_project_media',
  'plan_trailer',
  'save_trailer_plan',
  'set_workspace_corrections',
]);

/** Every mw tool the operator calls that only reads (see the header for which of them pass in local mode). */
export const MW_READ_TOOLS = new Set([
  'get_media_delivery',
  'list_media',
  'list_node_media',
  'get_workspace_audio',
  'get_skill',
  'get_agent_policy',
  'read_wave',
  'review_results',
  'read_provider_job',
]);

/** Reads that may pass through to the mw client in local mode (the person's own cloud media and read-only helpers, read with OAuth). */
export const LOCAL_READ_TOOLS = new Set([
  'list_media',
  'get_media_delivery',
  'list_node_media',
  'get_workspace_audio',
  'get_skill',
  'get_agent_policy',
]);

// Writes answered locally instead of blocked. The value is the local handler name on the `local` argument.
const REDIRECT = Object.freeze({
  link_node_media: 'linkNodeMedia',
  reserve_media_upload: 'saveMedia',
  finalize_media_upload: 'saveMedia',
  import_exploration_image: 'saveMedia',
  delete_project_media: 'deleteProjectMedia',
  plan_trailer: 'planTrailer',
  save_trailer_plan: 'saveTrailerPlan',
  set_workspace_corrections: 'setWorkspaceCorrections',
});

const OPTIONAL_LOCAL = Object.freeze({
  request_wave_approval: 'requestWaveApproval',
  read_wave: 'readWave',
  prepare_wave_item: 'prepareWaveItem',
  review_results: 'reviewResults',
  submit_review: 'submitReview',
  approve_storyboard: 'approveStoryboard',
  compose_director_board: 'composeDirectorBoard',
  start_assembly: 'startAssembly',
  set_master_audio: 'setMasterAudio',
});
const _UNUSED_REDIRECT_END = Object.freeze({
});

const LOCAL_TAG = Object.freeze({ ok: true, local: true });

const blockedResult = tool => ({
  isError: true,
  content: [{ type: 'text', text: 'local_mode_unavailable: ' + tool + ' needs the cloud; Local Studio keeps all data local (D12).' }],
});

const unknownResult = () => ({
  isError: true,
  content: [{ type: 'text', text: 'local_mode_unavailable: this Morpheus Wire tool is not allowed in Local Studio (D12).' }],
});

// A failed generation (image_generation_failed, video_generation_failed) is named as such, so the chat can tell the person what
// failed; any other local failure stays a storage failure. Only the code is passed on, never the error's message or detail.
const GENERATION_FAILED = /^[a-z]+_generation_failed$/;
const localErrorResult = (tool, error) => ({
  isError: true,
  content: [{ type: 'text', text: GENERATION_FAILED.test(String(error?.code ?? ''))
    ? 'generation_failed: ' + tool + ' (' + error.code + '); nothing was stored.'
    : 'local_write_failed: ' + tool + ' could not be stored locally.' }],
});

// A local success in the MCP result shape. The local handler's own fields come first; ok and local are always set.
const localSuccess = (tool, out) => {
  const fields = out && typeof out === 'object' && !Array.isArray(out) ? out : { value: out ?? null };
  return {
    content: [{ type: 'text', text: 'Stored locally (' + tool + ').' }],
    structuredContent: { ...fields, ...LOCAL_TAG },
  };
};

const knownTool = name => MW_WRITE_TOOLS.has(name) || MW_READ_TOOLS.has(name) || Boolean(OPTIONAL_LOCAL[name]);
const safeName = name => (typeof name === 'string' && knownTool(name) ? name : 'unknown_tool');

/**
 * Wrap the mw client for local mode. Returns the same object for any service other than 'mw'.
 *   local: { linkNodeMedia(args), saveMedia(args) } - local handlers; a missing handler blocks its tools (fail closed).
 *   localReads: Set of read tool names allowed through to the cloud client in local mode (default: LOCAL_READ_TOOLS).
 * The result keeps the client's tools and instructions and exposes call(name, args).
 */
export function guardCloudClient({ service, client, local = {}, log = defaultLog, localReads = LOCAL_READ_TOOLS } = {}) {
  if (service !== 'mw') return client;
  const emit = (tool, action, reason) => log({ ts: new Date().toISOString(), event: 'cloud_write_guard', service: 'mw', tool: safeName(tool), action, reason });

  async function call(name, args) {
    const tool = typeof name === 'string' ? name : '';
    if (OPTIONAL_LOCAL[tool] && typeof local[OPTIONAL_LOCAL[tool]] === 'function') {
      emit(tool, 'redirected', OPTIONAL_LOCAL[tool]);
      try { return localSuccess(tool, await local[OPTIONAL_LOCAL[tool]](args)); }
      catch (error) { return localErrorResult(tool, error); }
    }
    if (REDIRECT[tool]) {
      const handler = local[REDIRECT[tool]];
      if (typeof handler !== 'function') { emit(tool, 'blocked', 'no_local_handler'); return blockedResult(tool); }
      emit(tool, 'redirected', REDIRECT[tool]);
      try { return localSuccess(tool, await handler(args)); }
      catch (error) { return localErrorResult(tool, error); }
    }
    if (MW_WRITE_TOOLS.has(tool)) { emit(tool, 'blocked', 'cloud_write'); return blockedResult(tool); }
    if (MW_READ_TOOLS.has(tool)) {
      if (localReads.has(tool)) return client.call(name, args);
      emit(tool, 'blocked', 'cloud_read');
      return blockedResult(tool);
    }
    emit(tool, 'blocked', 'unknown_tool');
    return unknownResult();
  }

  return { ...client, call };
}

/**
 * Classify a direct fetch to the Morpheus Wire origin. Returns { blocked: true, reason } for a cloud write, else { blocked: false }.
 * Blocked: POST /providers/<x>/start (audit #16), POST /internal/job_approve (audit #17 press), any other non-GET or HEAD request
 * under /providers (fail closed), and any non-GET or HEAD request to another mw path. GET /providers/* reads connection status.
 * Pass the mw path or URL only, never a Story Atom or SDK URL. When `log` is given, one line is written for a blocked call.
 */
export function isCloudWritePath(method, url, log = null) {
  const verb = String(method ?? 'GET').toUpperCase();
  let path;
  try { path = new URL(String(url ?? ''), 'http://mw.invalid').pathname; }
  catch { path = null; }
  const verdict = (reason) => {
    if (typeof log === 'function') log({ ts: new Date().toISOString(), event: 'cloud_write_guard', service: 'mw', route: reason, action: 'blocked' });
    return { blocked: true, reason };
  };
  if (path === null) return verdict('unparsed_url');
  if (/^\/internal\/job_approve\/?$/.test(path)) return verdict('provider_job_press');
  if (/^\/providers\/[^/]+\/start\/?$/.test(path)) return verdict('provider_connection_start');
  const readVerb = verb === 'GET' || verb === 'HEAD';
  if (!readVerb) return verdict(path.startsWith('/providers') ? 'providers_write' : 'mw_write_method');
  return { blocked: false };
}

/**
 * Local-mode stand-in for the Morpheus Wire Approve press (images.mjs makeJobPress, audit #17). The press is never called: the
 * returned function refuses every call through isCloudWritePath('POST', '/internal/job_approve') and throws a coded error.
 * It throws instead of resolving on purpose: images.mjs runJob treats only a thrown press as "not approved" (nothing submitted); a
 * resolved value without a version would be read as an approval. `press` is accepted so the call can wrap makeJobPress(...) in one line.
 */
export function guardJobPress(press, log = defaultLog) {
  return async function blockedPress() {
    const verdict = isCloudWritePath('POST', '/internal/job_approve', log);
    throw Object.assign(new Error('provider_job_press_blocked'), { code: 'provider_job_press_blocked', reason: verdict.reason });
  };
}
