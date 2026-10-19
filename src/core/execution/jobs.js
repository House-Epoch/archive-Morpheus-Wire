import { providerById } from '../providers.js';
import { composeGenerationPrompt, defaultMediaStyleForScope, EXECUTION_SOURCE, resolveMediaStylePrefix } from './media-style.js';
import { toolContractHash, validateProviderArguments } from './provider-session.js';
import { VIDEO_MODELS, VIDEO_RESOLUTION } from './plates.js';
import { bridgeInputs, dispatchArguments, expectedKind, ioFor, mediasField, pollStatuses, receiptJobIds } from './provider-io.js';
import { extensionOf } from './provider-output.js';

const fail = (message, status = 400) => Object.assign(Error(message), { status });
const execute = (ctx, action, p) => ctx.repo.execution(ctx.token, ctx.resource, action, p);
const providerFor = id => providerById(id) || (() => { throw fail('invalid_request'); })();
const enabled = ctx => { if (!ctx.config.executionEnabled) throw fail('provider_dispatch_disabled', 503); };

export function jobView(job) {
  return {
    kind: 'morpheus.provider_job/v1', job_id: job.id, project_id: job.project_id, version: job.version,
    state: job.state, provider: job.spec.provider, stage: job.spec.stage, tool: job.spec.tool,
    manifest_hash: job.manifest_hash, source_commit: job.spec.source_commit,
    story_revision: job.spec.story_revision, source_current: job.source_current,
    approval_expires_at: job.approval_expires_at, reconciliation_due: job.reconciliation_due,
    error_code: job.error_code, provider_reported_error: job.response?.isError === true,
    inputs: (job.spec.inputs || []).length, inputs_bound: (job.inputs_bound || []).map(({ ordinal, role, asset_id, source }) => ({ ordinal, role, asset_id, source })),
    association: job.spec.association || null,
    wave_id: job.wave_id || null, item_key: job.item_key || null, reserved_credits: job.reserved_credits ?? null,
    // A transport response is NOT an asset or a stage completion. Only ingested outputs are persisted media.
    asset_persisted: (job.outputs || []).some(o => o.status === 'ready'),
    assets: (job.outputs || []).filter(o => o.status === 'ready').map(o => ({ asset_id: o.asset_id, mime_type: o.mime_type, size: o.size, sha256: o.sha256 })),
    stage_completed: false,
  };
}
export const jobResult = (job, extra = {}) => ({ data: { ...jobView(job), ...extra },
  meta: { 'mw/execution': { ...job, owner_user_id: undefined, lease_id: undefined } },
  summary: `Provider job ${job.id}: ${job.state}. No production stage has been marked complete.` });

export async function providerTools(ctx, provider) {
  return ctx.providers.session(providerFor(provider), ctx.identity.owner, session => session.tools());
}
export async function compileProjectPrompt(ctx, p, { includeStyle = true } = {}) {
  const project = await ctx.ws.gateway('open_project', { project_id: p.project_id });
  // SAMO 04 Video and 03 section 9: video inherits its rendered references, never a project media-style prefix.
  if (!includeStyle) return { project, style: '', prompt: p.preset ? p.preset + '\n' + p.details : p.details };
  const doc = await ctx.ws.readAll(p.project_id, 'source_files/onboarding_config.json');
  const onboarding = JSON.parse(doc.content);
  // The manifest's mediaStyle is the live choice (a root-span media_style note sets it); the onboarding copy is the first one.
  const style = resolveMediaStylePrefix(onboarding.mediaStylePrefix || onboarding.media_style_prefix,
    project.manifest.mediaStyle || onboarding.mediaStyle || defaultMediaStyleForScope(project.manifest.scope));
  return { project, style, prompt: composeGenerationPrompt(style, p.preset, p.details) };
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
function setPath(args, field, value) {
  const keys = field.split('.'), out = { ...args };
  let at = out;
  for (const key of keys.slice(0, -1)) { at[key] = at[key] && typeof at[key] === 'object' && !Array.isArray(at[key]) ? { ...at[key] } : {}; at = at[key]; }
  at[keys.at(-1)] = value;
  return out;
}
const AUDIO_TOOL = /audio|speech|voice|tts/i;
const VIDEO_TOOL = /video/i;
// Video renders at 480p standard bitrate unless the person asked for more: Higgsfield video models default to 720p.
export function applyVideoDefaults(tool, args, field, { allowAbove = false } = {}) {
  const path = field.split('.').slice(0, -1);
  const container = path.reduce((o, k) => (o && typeof o === 'object' ? o[k] : undefined), args);
  const isVideo = VIDEO_TOOL.test(tool.name) || VIDEO_MODELS.has(container?.model);
  if (!isVideo || !container || typeof container !== 'object') return args;
  const at = key => [...path, key].join('.');
  // Kling Omni Edit has no resolution; its tier is mode (std, pro, 4k) and it defaults to pro.
  if (container.model === 'kling_video_edit') {
    if (container.mode != null && container.mode !== 'std' && !allowAbove) throw fail('video_resolution_above_default');
    return container.mode != null ? args : setPath(args, at('mode'), 'std');
  }
  if (container.resolution != null && container.resolution !== VIDEO_RESOLUTION && !allowAbove) throw fail('video_resolution_above_default');
  if (container.bitrate_mode === 'high' && !allowAbove) throw fail('video_resolution_above_default');
  const containerSchema = path.reduce((s, k) => (s ? child(s, k) : null), tool.inputSchema);
  if (container.resolution != null || !allowsKey(containerSchema, 'resolution')) return args;
  return setPath(args, at('resolution'), VIDEO_RESOLUTION);
}

export async function prepareProviderJob(ctx, p) {
  const tool = (await providerTools(ctx, p.provider)).find(t => t.name === p.tool);
  if (!tool) throw fail('provider_tool_not_found', 404);
  // Speech keeps its authored line; video keeps its board-derived prompt. Neither receives a picture-style prefix.
  const audio = AUDIO_TOOL.test(tool.name);
  const container = p.prompt_field.split('.').slice(0, -1).reduce((value, key) => value?.[key], p.arguments);
  const video = VIDEO_TOOL.test(tool.name) || VIDEO_MODELS.has(container?.model);
  const compiled = await compileProjectPrompt(ctx, p, { includeStyle: !video });
  if (audio) compiled.prompt = p.details.trim();
  // There is no guessed mapping of generic prompts to provider-specific schemas: prompt_field names the exact string
  // property, top level (prompt) or nested (params.prompt for Higgsfield).
  if (promptSchema(tool.inputSchema, p.prompt_field)?.type !== 'string') throw fail('provider_prompt_field_invalid');
  let args = applyVideoDefaults(tool, setPath(p.arguments, p.prompt_field, compiled.prompt), p.prompt_field, { allowAbove: p.allow_above_480p === true });
  // Inputs are Morpheus assets. The service owns the medias list: each entry holds its asset_id until dispatch binds it to
  // a provider value, so the schema is checked with the list in place and the approved manifest names every input.
  const inputs = (p.inputs || []).map(({ role, asset_id }) => ({ role, asset_id }));
  const medias_field = inputs.length ? mediasField(p.prompt_field) : null;
  if (inputs.length) {
    ioFor(p.provider);
    if (promptSchema(tool.inputSchema, medias_field)?.type !== 'array') throw fail('provider_medias_field_invalid');
    if (medias_field.split('.').reduce((o, k) => (o && typeof o === 'object' ? o[k] : undefined), args) !== undefined) throw fail('provider_medias_conflict');
    args = setPath(args, medias_field, inputs.map(i => ({ role: i.role, value: i.asset_id })));
  }
  validateProviderArguments(tool, args);
  // Inside a wave the price was itemized and approved with the wave; the SQL admits the job and reserves the item's credits.
  const wave = p.wave_id ? { wave_id: p.wave_id, item_key: p.item_key } : {};
  const job = await execute(ctx, 'prepare', { project_id: p.project_id, idempotency_key: p.idempotency_key, ...wave, spec: {
    kind: 'morpheus.provider_request/v1', provider: p.provider, stage: p.stage, tool: p.tool,
    tool_description: tool.description || '', arguments: args, schema_hash: toolContractHash(tool),
    source_commit: EXECUTION_SOURCE.commit, story_revision: compiled.project.story_revision,
    project_revision: compiled.project.revision, style_prefix: compiled.style,
    cost: p.wave_id ? { status: 'wave_item', ...wave, automatic_approval: true } : { status: 'unquoted', automatic_approval: false },
    ...(inputs.length ? { inputs, medias_field } : {}), ...(p.association ? { association: p.association } : {}),
  } });
  return jobResult(job);
}
export async function executeProviderJob(ctx, p) {
  enabled(ctx);
  const existing = await execute(ctx, 'read', p);
  // Never re-submit a previously claimed request, including an unknown outcome.
  if (['dispatching', 'response_received', 'needs_reconciliation', 'cancelled', 'ingested', 'provider_failed'].includes(existing.state)) return jobResult(existing);
  if (existing.state !== 'approved') throw Object.assign(fail('APPROVAL_REQUIRED', 403), { details: { approval_channel: 'confirmed_browser_session' } });
  const provider = providerFor(existing.spec.provider);
  return ctx.providers.session(provider, ctx.identity.owner, async session => {
    const tools = await session.tools();
    const tool = tools.find(t => t.name === existing.spec.tool);
    if (!tool || toolContractHash(tool) !== existing.spec.schema_hash) throw fail('provider_contract_changed', 409);
    validateProviderArguments(tool, existing.spec.arguments);
    // Inputs reach the provider only now, for an approved job, seconds before dispatch (signed URLs last five minutes).
    const bindings = await bridgeInputs(ctx, session, tools, existing, execute);
    const args = dispatchArguments(existing.spec, bindings);
    validateProviderArguments(tool, args);
    // Refreshing credentials, discovering tools, binding inputs and validating arguments happen BEFORE claiming.
    // A concurrent caller cannot win this compare-and-swap as well.
    const claimed = await execute(ctx, 'claim', p);
    try {
      const response = await session.call(claimed.spec.tool, args);
      return jobResult(await execute(ctx, 'response', { project_id: p.project_id, job_id: p.job_id, lease_id: claimed.lease_id, response }));
    } catch {
      // Once submitted, even a timeout might have spent credits. Do not infer failure or retry.
      try {
        return jobResult(await execute(ctx, 'uncertain', { project_id: p.project_id, job_id: p.job_id, lease_id: claimed.lease_id }));
      } catch {
        // Persisted claim survives a DB outage. Explicit recovery after lease expiry records the uncertainty.
        return { data: { ...jobView(claimed), reconciliation_required: true, receipt_persistence: 'unconfirmed' },
          summary: 'Submission outcome could not be recorded. Do not resubmit; read this job and reconcile it after the lease expires.' };
      }
    }
  });
}
// After response_received: poll the provider's own job (its read-only status tool, so no spend and no new approval),
// then download, verify, store and finalize every finished result, linked with the job's frozen association unless the
// host links after inspection (link: false). Called again on an ingested job with link: true, it links the first output.
export async function collectProviderJob(ctx, p) {
  let job = await execute(ctx, 'read', p);
  // Reference images must be inspected and approved before an explicit link, which triggers deterministic identity tagging.
  const link = p.link !== false && !new Set(['reference','director_board','board_cell','shot_render']).has(job.spec?.association?.role);
  if (job.state === 'ingested') {
    if (!link || !job.spec.association || !job.outputs?.length) return jobResult(job);
    const linked = await execute(ctx, 'ingest_finalize', { project_id: p.project_id, job_id: job.id, asset_id: job.outputs[0].asset_id, link: true });
    return { ...jobResult(await execute(ctx, 'read', p), { association_error: linked.association_error || null }),
      summary: linked.association_error ? `Stored earlier; linking failed (${linked.association_error}).` : 'Linked the stored output with the job\'s association.' };
  }
  if (job.state === 'provider_failed') return jobResult(job);
  if (job.state !== 'response_received') throw fail('invalid_state', 409);
  const io = ioFor(job.spec.provider);
  const ids = receiptJobIds(job.response).slice(0, io.maxJobs);
  if (!ids.length) {
    if (job.response?.isError) return jobResult(await execute(ctx, 'ingest_fail', { project_id: p.project_id, job_id: job.id, error_code: 'provider_reported_error' }));
    throw fail('provider_receipt_unrecognized', 502);
  }
  const statuses = await ctx.providers.session(providerFor(job.spec.provider), ctx.identity.owner, async session => {
    const poll = (await session.tools()).find(t => t.name === io.pollTool);
    if (!poll) throw fail('provider_tool_not_found', 404);
    const args = { jobs: ids.map((job_id, index) => ({ index, job_id })), timeout_seconds: Math.min(p.wait_seconds ?? 0, io.maxWaitSeconds) };
    validateProviderArguments(poll, args);
    return pollStatuses(await session.call(io.pollTool, args), ids);
  });
  const running = statuses.filter(s => s.state === 'running');
  if (running.length) {
    return { ...jobResult(job, { provider_status: 'running', provider_jobs: statuses.map(({ job_id, state }) => ({ job_id, state })), poll_after_seconds: 10 }),
      summary: `The provider is still working (${running.length} of ${statuses.length} running). Nothing is stored yet; collect again in about ten seconds.` };
  }
  // One output per result URL; a second result of the same provider job gets a suffixed id (it cannot be reused as an input).
  const outputs = statuses.flatMap(s => (s.state === 'done' ? s.urls.map((url, n) => ({ provider_job_id: n ? s.job_id + ':' + n : s.job_id, url })) : []));
  if (!outputs.length) {
    const code = statuses.some(s => s.state === 'done') ? 'provider_output_missing' : 'provider_job_failed';
    return jobResult(await execute(ctx, 'ingest_fail', { project_id: p.project_id, job_id: job.id, error_code: code }));
  }
  const kind = expectedKind(job.spec.tool);
  const assets = [];
  let associationError = null;
  for (const [k, out] of outputs.entries()) {
    const file = await ctx.outputs(job.spec.provider, out.url, { expectedKind: kind });
    const slot = await execute(ctx, 'ingest_reserve', { project_id: p.project_id, job_id: job.id, provider_job_id: out.provider_job_id,
      filename: 'output-' + k + '.' + extensionOf(file.mime), mime_type: file.mime, size: file.size });
    if (!slot.asset_id) break; // another collector finished this job
    if (slot.status === 'pending') await ctx.repo.store(slot.object_path, file.bytes, file.mime);
    const done = await execute(ctx, 'ingest_finalize', { project_id: p.project_id, job_id: job.id, asset_id: slot.asset_id, sha256: file.sha256,
      width: file.width, height: file.height, source_host: file.source_host, link: link && k === 0 });
    if (done.association_error) associationError = done.association_error;
    assets.push(slot.asset_id);
  }
  job = assets.length ? await execute(ctx, 'ingest_complete', { project_id: p.project_id, job_id: job.id, asset_ids: assets }) : await execute(ctx, 'read', p);
  const failed = statuses.filter(s => s.state === 'failed').map(s => s.job_id);
  const linkNote = !job.spec.association ? '' : associationError ? `; linking failed (${associationError})` : link ? ' and linked the first with the job\'s association' : '; not linked yet (link after inspection)';
  return { ...jobResult(job, { association_error: associationError, failed_provider_jobs: failed }),
    summary: `Stored ${assets.length} verified output${assets.length === 1 ? '' : 's'} in Morpheus Wire${linkNote}. No production stage has been marked complete.` };
}
export const readProviderJob = async (ctx, p) => jobResult(await execute(ctx, 'read', p));
export const cancelProviderJob = async (ctx, p) => jobResult(await execute(ctx, 'cancel', p));
export const recoverProviderJob = async (ctx, p) => jobResult(await execute(ctx, 'recover', p));
export const executionUpdates = async (ctx, p) => ({ data: await execute(ctx, 'events', p),
  summary: 'Committed execution events. Advance the cursor only after applying them; read changed jobs for their current state.' });
