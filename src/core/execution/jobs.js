import { providerById } from '../providers.js';
import { toolContractHash, validateProviderArguments } from './provider-session.js';
import { EXTEND_TAIL_SECONDS, VIDEO_MODELS, VIDEO_RESOLUTION, routeOf, tablePrice } from './routes.js';
import { bridgeInputs, dispatchArguments, expectedKind, ioFor, mediasField, pollStatuses, receiptJobIds } from './provider-io.js';
import { extensionOf } from './provider-output.js';
import { afterLink, generationInput } from './links.js';
import { STILL_MISSING, compareDialogue, extensionPrompt } from './dialogue.js';
import { dissectAfterIngest } from '../compose/service.js';

// Generations cut at known lines after they are stored (04 OUTPUT + DISSECT): a cast turnaround and its edits by default;
// a prop grid and a storyboard say what their cells are when they are prepared.
export const TURNAROUND_ROUTES = new Set(['cast_turnaround', 'identity_variant', 'cast_state', 'person_age', 'wardrobe', 'condition']);
const dissectFor = p => p.dissect ?? (TURNAROUND_ROUTES.has(p.route) ? { kind: 'turnaround' } : null);

const fail = (message, status = 400) => Object.assign(Error(message), { status });
// Structured events go through ctx.obs (set by createApp); callers without it get a silent logger.
const QUIET = { info() {}, error: () => null };
const obsOf = ctx => ctx.obs ?? QUIET;
const execute = (ctx, action, p) => ctx.repo.execution(ctx.owner, action, p);
const providerFor = id => providerById(id) || (() => { throw fail('invalid_request'); })();
const enabled = ctx => { if (!ctx.config.executionEnabled) throw fail('provider_dispatch_disabled', 503); };
// Story Atom down (07): nothing new starts while it is unreachable; running jobs still finish and their results are held.
const storyAtomUp = ctx => { if (ctx.storyAtom?.isDown()) throw fail('story_atom_unavailable', 503); };

export function jobView(job) {
  return {
    kind: 'morpheus.provider_job/v2', job_id: job.job_id, project_id: job.project_id, workspace_id: job.workspace_id ?? null, version: job.version,
    state: job.state, provider: job.spec.provider, route: job.spec.route, tool: job.spec.tool, manifest_hash: job.manifest_hash,
    output_key: job.output_key ?? null, superseded_by: job.superseded_by ?? null, extension_of: job.extension_of ?? null,
    approval_expires_at: job.approval_expires_at, reconciliation_due: job.reconciliation_due,
    error_code: job.error_code, provider_reported_error: job.response?.isError === true,
    inputs: (job.spec.inputs || []).length, inputs_bound: (job.inputs_bound || []).map(({ ordinal, role, media_id, source }) => ({ ordinal, role, media_id, source })),
    association: job.spec.association || null, wave_id: job.wave_id || null, item_key: job.item_key || null,
    // A transport response is NOT media. Only ingested outputs are persisted.
    media_persisted: (job.outputs || []).some(o => o.status === 'ready'),
    media: (job.outputs || []).filter(o => o.status === 'ready').map(o => ({ media_id: o.media_id, mime_type: o.mime_type, size: o.size, sha256: o.sha256 })),
  };
}
export const jobResult = (job, extra = {}) => ({ data: { ...jobView(job), ...extra },
  meta: { 'mw/execution': { ...job, owner_user_id: undefined, lease_id: undefined } },
  summary: `Provider job ${job.job_id}: ${job.state}.` });

export async function providerTools(ctx, provider) {
  return ctx.providers.session(providerFor(provider), ctx.owner, session => session.tools());
}
// One level of a JSON schema: the named property, also inside an object branch of anyOf/oneOf (Higgsfield's params is
// "an object or a string").
const objectBranches = s => [s, ...(s?.anyOf || []), ...(s?.oneOf || [])].filter(x => x && (x.type === 'object' || x.properties));
const child = (s, key) => objectBranches(s).map(x => x.properties?.[key]).find(Boolean) || null;
const allowsKey = (s, key) => objectBranches(s).some(x => x.properties?.[key] || (x.additionalProperties !== undefined && x.additionalProperties !== false));
export function promptSchema(schema, field) {
  let s = schema;
  for (const key of field.split('.')) { s = child(s, key); if (!s) return null; }
  return s;
}
// Writes value at a dotted path, copying each object on the way so the caller's arguments are not changed.
export function setPath(args, field, value) {
  const keys = field.split('.'), out = { ...args };
  let at = out;
  for (const key of keys.slice(0, -1)) { at[key] = at[key] && typeof at[key] === 'object' && !Array.isArray(at[key]) ? { ...at[key] } : {}; at = at[key]; }
  at[keys.at(-1)] = value;
  return out;
}
const VIDEO_TOOL = /video/i;
// Video renders at 480p standard bitrate unless the person asked for more: Higgsfield video models default to 720p.
export function applyVideoDefaults(tool, args, field, { allowAbove = false } = {}) {
  const path = field.split('.').slice(0, -1);
  const container = path.reduce((o, k) => (o && typeof o === 'object' ? o[k] : undefined), args);
  const isVideo = VIDEO_TOOL.test(tool.name) || VIDEO_MODELS.has(container?.model);
  if (!isVideo || !container || typeof container !== 'object') return args;
  const at = key => [...path, key].join('.');
  if (container.resolution != null && container.resolution !== VIDEO_RESOLUTION && !allowAbove) throw fail('video_resolution_above_default');
  if (container.bitrate_mode === 'high' && !allowAbove) throw fail('video_resolution_above_default');
  const containerSchema = path.reduce((s, k) => (s ? child(s, k) : null), tool.inputSchema);
  if (container.resolution != null || !allowsKey(containerSchema, 'resolution')) return args;
  return setPath(args, at('resolution'), VIDEO_RESOLUTION);
}

// The prompt is code-filled from the route's template (04: schema → media, no agent judgement); it is written at
// prompt_field. Inputs are Morpheus media; an input with a tagged copy is replaced by it (generation gets tagged copies).
export async function prepareProviderJob(ctx, p) {
  const route = routeOf(p.route);
  if (!route) throw fail('invalid_request');
  const dissect = dissectFor(p);
  if (['storyboard', 'prop_grid'].includes(p.route) && dissect?.kind !== p.route) throw fail(p.route + '_dissect_required');
  const tool = (await providerTools(ctx, p.provider)).find(t => t.name === p.tool);
  if (!tool) throw fail('provider_tool_not_found', 404);
  if (promptSchema(tool.inputSchema, p.prompt_field)?.type !== 'string') throw fail('provider_prompt_field_invalid');
  let args = applyVideoDefaults(tool, setPath(p.arguments, p.prompt_field, p.prompt.trim()), p.prompt_field, { allowAbove: p.allow_above_480p === true });
  const inputs = [];
  for (const i of p.inputs || []) inputs.push({ role: i.role, media_id: await generationInput(ctx, p.project_id, i.media_id) });
  const medias_field = inputs.length ? mediasField(p.prompt_field) : null;
  if (inputs.length) {
    ioFor(p.provider);
    if (promptSchema(tool.inputSchema, medias_field)?.type !== 'array') throw fail('provider_medias_field_invalid');
    if (medias_field.split('.').reduce((o, k) => (o && typeof o === 'object' ? o[k] : undefined), args) !== undefined) throw fail('provider_medias_conflict');
    args = setPath(args, medias_field, inputs.map(i => ({ role: i.role, value: i.media_id })));
  }
  validateProviderArguments(tool, args);
  const wave = p.wave_id ? { wave_id: p.wave_id, item_key: p.item_key } : {};
  const job = await execute(ctx, 'prepare', { project_id: p.project_id, idempotency_key: p.idempotency_key, ...wave,
    ...(p.workspace_id ? { workspace_id: p.workspace_id } : {}), ...(p.output_key ? { output_key: p.output_key } : {}), spec: {
      kind: 'morpheus.provider_request/v2', provider: p.provider, route: p.route, tool: p.tool, tool_description: tool.description || '',
      arguments: args, schema_hash: toolContractHash(tool),
      ...(inputs.length ? { inputs, medias_field } : {}), ...(p.association ? { association: p.association } : {}),
      ...(p.dialogue?.length ? { dialogue: p.dialogue } : {}), ...(p.tag_details ? { tag_details: p.tag_details } : {}),
      ...(dissect ? { dissect } : {}),
    } });
  const credits = tablePrice(args.params || {});
  obsOf(ctx).info('media.job', { step: 'prepare', job_id: job.job_id, provider: p.provider, route: p.route, state: job.state, ...(credits == null ? {} : { credits }) });
  return jobResult(job);
}

export async function executeProviderJob(ctx, p) {
  enabled(ctx);
  const existing = await execute(ctx, 'read', p);
  // Never re-submit a previously claimed request, including an unknown outcome.
  if (['dispatching', 'response_received', 'needs_reconciliation', 'cancelled', 'ingested', 'provider_failed'].includes(existing.state)) return jobResult(existing);
  if (existing.state !== 'approved') throw Object.assign(fail('APPROVAL_REQUIRED', 403), { details: { reason: 'This job waits for the APPROVE widget; a chat yes is not approval' } });
  storyAtomUp(ctx);
  const provider = providerFor(existing.spec.provider);
  return ctx.providers.session(provider, ctx.owner, async session => {
    const tools = await session.tools();
    const tool = tools.find(t => t.name === existing.spec.tool);
    if (!tool || toolContractHash(tool) !== existing.spec.schema_hash) throw fail('provider_contract_changed', 409);
    validateProviderArguments(tool, existing.spec.arguments);
    // Inputs reach the provider only now, for an approved job, seconds before dispatch (signed URLs last five minutes).
    const bindings = await bridgeInputs(ctx, session, tools, existing, execute);
    const args = dispatchArguments(existing.spec, bindings);
    validateProviderArguments(tool, args);
    // Credentials, tool discovery, input binding and argument checks all happen BEFORE claiming.
    const claimed = await execute(ctx, 'claim', { project_id: p.project_id, job_id: p.job_id, expected_version: p.expected_version });
    try {
      const response = await session.call(claimed.spec.tool, args);
      obsOf(ctx).info('media.job', { step: 'submit', job_id: p.job_id, provider: existing.spec.provider, provider_job_id: receiptJobIds(response).slice(0, 8) });
      return jobResult(await execute(ctx, 'response', { project_id: p.project_id, job_id: p.job_id, lease_id: claimed.lease_id, response }));
    } catch (error) {
      obsOf(ctx).error('media.job_failed', error, { job_id: p.job_id, step: 'submit', provider: existing.spec.provider });
      // Once submitted, even a timeout might have spent credits. Do not infer failure or retry.
      try {
        return jobResult(await execute(ctx, 'uncertain', { project_id: p.project_id, job_id: p.job_id, lease_id: claimed.lease_id }));
      } catch (recordError) {
        obsOf(ctx).error('media.job_failed', recordError, { job_id: p.job_id, step: 'record_uncertain', provider: existing.spec.provider });
        return { data: { ...jobView(claimed), reconciliation_required: true, receipt_persistence: 'unconfirmed' },
          summary: 'Submission outcome could not be recorded. Do not resubmit; read this job and reconcile it after the lease expires.' };
      }
    }
  });
}

// A job state change seen by collect (from -> to), as one info event.
const moved = (ctx, job, from) => { if (job.state !== from) obsOf(ctx).info('media.job', { job_id: job.job_id, step: 'collect', from, to: job.state, provider: job.spec.provider }); return job; };
const flagFailure = (ctx, job, code) => {
  obsOf(ctx).error('media.job_failed', new Error(code), { job_id: job.job_id, step: 'collect', provider: job.spec.provider, route: job.spec.route });
  return ctx.storyAtom.raiseFlag(ctx.owner, { project_id: job.project_id, kind: 'provider_failure', node: job.spec.association?.node ?? null,
    message: 'The ' + (job.spec.route || 'media') + ' job ' + job.job_id + ' failed at the provider (' + code + '). Nothing was linked.' });
};

// After response_received: poll the provider's own job (its read-only status tool, so no spend and no new approval),
// then download, verify, store and finalize every result, linked with the job's frozen association (in request order:
// a slower older job lands in version history, never over a newer one). Then hand the links to Story Atom (held while it
// is unreachable), keep a tagged copy of image references, and check a clip's dialogue.
export async function collectProviderJob(ctx, p) {
  let job = await execute(ctx, 'read', p);
  const link = p.link !== false;
  if (job.state === 'provider_failed' || job.state === 'ingested') return jobResult(job);
  if (job.state !== 'response_received') throw fail('invalid_state', 409);
  const io = ioFor(job.spec.provider);
  const ids = receiptJobIds(job.response).slice(0, io.maxJobs);
  if (!ids.length) {
    if (job.response?.isError) { job = moved(ctx, await execute(ctx, 'ingest_fail', { project_id: p.project_id, job_id: job.job_id, error_code: 'provider_reported_error' }), 'response_received'); await flagFailure(ctx, job, 'provider_reported_error'); return jobResult(job); }
    throw fail('provider_receipt_unrecognized', 502);
  }
  const statuses = await ctx.providers.session(providerFor(job.spec.provider), ctx.owner, async session => {
    const poll = (await session.tools()).find(t => t.name === io.pollTool);
    if (!poll) throw fail('provider_tool_not_found', 404);
    const args = { jobs: ids.map((job_id, index) => ({ index, job_id })), timeout_seconds: Math.min(p.wait_seconds ?? 0, io.maxWaitSeconds) };
    validateProviderArguments(poll, args);
    return pollStatuses(await session.call(io.pollTool, args), ids);
  });
  const running = statuses.filter(s => s.state === 'running');
  if (running.length) {
    return { ...jobResult(job, { provider_status: 'running', provider_jobs: statuses.map(({ job_id, state }) => ({ job_id, state })), poll_after_seconds: 10 }),
      summary: `The provider is still working (${running.length} of ${statuses.length} running). Nothing is stored yet.` };
  }
  const outputs = statuses.flatMap(s => (s.state === 'done' ? s.urls.map((url, n) => ({ provider_job_id: n ? s.job_id + ':' + n : s.job_id, url })) : []));
  if (!outputs.length) {
    const code = statuses.some(s => s.state === 'done') ? 'provider_output_missing' : 'provider_job_failed';
    job = moved(ctx, await execute(ctx, 'ingest_fail', { project_id: p.project_id, job_id: job.job_id, error_code: code }), 'response_received');
    await flagFailure(ctx, job, code);
    return jobResult(job);
  }
  const kind = expectedKind(job.spec.tool);
  const media = [], links = [], files = [];
  let associationError = null;
  for (const [k, out] of outputs.entries()) {
    const file = await ctx.outputs(job.spec.provider, out.url, { expectedKind: kind });
    const slot = await execute(ctx, 'ingest_reserve', { project_id: p.project_id, job_id: job.job_id, provider_job_id: out.provider_job_id,
      filename: 'output_' + k + '.' + extensionOf(file.mime), mime_type: file.mime, size: file.size });
    if (!slot.media_id) break; // another collector finished this job
    if (slot.status === 'pending') await ctx.repo.store(slot.object_path, file.bytes, file.mime);
    const done = await execute(ctx, 'ingest_finalize', { project_id: p.project_id, job_id: job.job_id, media_id: slot.media_id, sha256: file.sha256,
      width: file.width, height: file.height, source_host: file.source_host, link: link && k === 0 });
    if (done.association_error) associationError = done.association_error;
    if (done.association?.links) links.push(...done.association.links);
    media.push(slot.media_id);
    files.push({ media_id: slot.media_id, ...file });
  }
  job = moved(ctx, media.length ? await execute(ctx, 'ingest_complete', { project_id: p.project_id, job_id: job.job_id, media_ids: media }) : await execute(ctx, 'read', p), 'response_received');
  const after = links.length ? await afterLink(ctx, p.project_id, links, { label: job.spec.association?.label }) : { held: false, tagged: [] };
  if (associationError) obsOf(ctx).error('media.job_failed', new Error(associationError), { job_id: job.job_id, step: 'link', provider: job.spec.provider });
  if (associationError) await ctx.storyAtom.raiseFlag(ctx.owner, { project_id: p.project_id, kind: 'link_failed', node: job.spec.association?.node ?? null,
    message: 'The result of job ' + job.job_id + ' was stored but could not be linked (' + associationError + ').' });
  let dissected = null;
  // Stored without linking (link false): nothing is cut or linked either; the crops follow when it is linked and cut later.
  if (job.spec.dissect && link && files[0] && job.state === 'ingested') {
    try { dissected = await dissectAfterIngest(ctx, job, files[0]); }
    catch (error) {
      obsOf(ctx).error('media.job_failed', error, { job_id: job.job_id, step: 'dissect', provider: job.spec.provider });
      await ctx.storyAtom.raiseFlag(ctx.owner, { project_id: p.project_id, kind: 'dissect_failed', node: job.spec.association?.node ?? null,
        message: 'The result of job ' + job.job_id + ' was stored but could not be cut at its known lines (' + error.message + ').' });
      dissected = { error: error.message };
    }
  }
  const dialogue = ['clip', 'clip_extend'].includes(job.spec.route) && files[0] ? await checkClipDialogue(ctx, job, files[0]) : null;
  return { ...jobResult(job, { association_error: associationError, links_held: after.held, dialogue, dissected }),
    summary: `Stored ${media.length} verified output${media.length === 1 ? '' : 's'}${links.length ? (after.held ? '; links held until Story Atom is back' : ' and linked them') : ''}.` };
}

// Whisper check of a rendered clip, and its ONE automatic dialogue extension (03).
export async function checkClipDialogue(ctx, job, file) {
  const timePoints = job.spec.dialogue || [];
  const record = (outcome, extra = {}) => execute(ctx, 'dialogue_check', { project_id: job.project_id, job_id: job.job_id, outcome, ...extra });
  if (!timePoints.some(tp => (tp.lines || []).length)) { await record('complete', { struck: timePoints.map(t => t.time_point) }); return { outcome: 'complete', struck: timePoints.map(t => t.time_point) }; }
  const flag = (kind, message, node = null) => ctx.storyAtom.raiseFlag(ctx.owner, { project_id: job.project_id, kind, node, message });
  let transcript;
  try {
    if (!ctx.transcribe) throw fail('transcription_unavailable', 503);
    transcript = await ctx.transcribe(file.bytes, file.mime);
  } catch (error) {
    await record('unavailable');
    await flag('dialogue_check_unavailable', 'The dialogue of clip ' + file.media_id + ' could not be checked (' + error.message + ').');
    return { outcome: 'unavailable' };
  }
  const result = compareDialogue(transcript, timePoints);
  if (result.complete) { await record('complete', { struck: result.struck }); return { outcome: 'complete', struck: result.struck }; }
  if (job.extension_of || job.spec.route === 'clip_extend') {
    await record('flagged', { struck: result.struck, missing: result.missing });
    await flag('dialogue_incomplete', STILL_MISSING, result.first_missing);
    return { outcome: 'flagged', struck: result.struck, missing: result.missing };
  }
  try {
    if (!ctx.trimTail) throw fail('trim_unavailable', 503);
    const tail = await ctx.trimTail(file.bytes, EXTEND_TAIL_SECONDS);
    const slot = await ctx.repo.media(ctx.owner, 'derive_clean_reserve', { project_id: job.project_id, of_media_id: file.media_id, kind: 'morpheus.clip_tail/v1',
      filename: 'tail.mp4', mime_type: 'video/mp4', size: tail.length });
    await ctx.repo.store(slot.object_path, tail, 'video/mp4');
    await ctx.repo.media(ctx.owner, 'derive_finalize', { project_id: job.project_id, media_id: slot.media_id });
    const route = routeOf('clip_extend');
    const params = { ...(job.spec.arguments.params || {}), ...route.args, model: route.model, prompt: extensionPrompt(result.remaining, job.spec.tag_details) };
    delete params.medias;
    const inputs = [{ role: route.video_role, media_id: slot.media_id }];
    const spec = { kind: 'morpheus.provider_request/v2', provider: job.spec.provider, route: 'clip_extend', tool: job.spec.tool, tool_description: job.spec.tool_description || '',
      arguments: { ...job.spec.arguments, params: { ...params, medias: inputs.map(i => ({ role: i.role, value: i.media_id })) } }, schema_hash: job.spec.schema_hash,
      inputs, medias_field: 'params.medias', dialogue: result.remaining, ...(job.spec.tag_details ? { tag_details: job.spec.tag_details } : {}),
      ...(job.spec.association ? { association: { ...job.spec.association, slot: 'clip_extension' } } : {}) };
    const extension = await execute(ctx, 'prepare_extension', { project_id: job.project_id, extension_of: job.job_id, idempotency_key: 'extend-' + job.job_id, spec });
    await record('extended', { struck: result.struck, missing: result.missing });
    return { outcome: 'extended', struck: result.struck, missing: result.missing, extension_job_id: extension.job_id };
  } catch (error) {
    await record('flagged', { struck: result.struck, missing: result.missing });
    await flag('dialogue_incomplete', 'The dialogue of clip ' + file.media_id + ' is incomplete from ' + result.first_missing + ' and the automatic extension could not start (' + error.message + ').', result.first_missing);
    return { outcome: 'flagged', struck: result.struck, missing: result.missing };
  }
}

export const readProviderJob = async (ctx, p) => jobResult(await execute(ctx, 'read', p));
export const cancelProviderJob = async (ctx, p) => jobResult(await execute(ctx, 'cancel', p));
export const recoverProviderJob = async (ctx, p) => jobResult(await execute(ctx, 'recover', p));
export const executionUpdates = async (ctx, p) => ({ data: await execute(ctx, 'events', p),
  summary: 'Committed execution events. Advance the cursor only after applying them; read changed jobs for their current state.' });
