import { providerById } from '../providers.js';
import { composeGenerationPrompt, defaultMediaStyleForScope, EXECUTION_SOURCE, resolveMediaStylePrefix } from './media-style.js';
import { toolContractHash, validateProviderArguments } from './provider-session.js';
import { VIDEO_MODELS, VIDEO_RESOLUTION } from './plates.js';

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
    // A transport response is NOT an asset or a stage completion. Inspection/ingestion comes separately.
    asset_persisted: false, stage_completed: false,
  };
}
export const jobResult = job => ({ data: jobView(job),
  meta: { 'mw/execution': { ...job, owner_user_id: undefined, lease_id: undefined } },
  summary: `Provider job ${job.id}: ${job.state}. No production stage has been marked complete.` });

export async function providerTools(ctx, provider) {
  return ctx.providers.session(providerFor(provider), ctx.identity.owner, session => session.tools());
}
export async function compileProjectPrompt(ctx, p) {
  const project = await ctx.ws.gateway('open_project', { project_id: p.project_id });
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
  // Speech is not a picture: an audio tool's prompt is the authored line, without the project's media-style sentence.
  const audio = AUDIO_TOOL.test(tool.name);
  const compiled = audio ? { ...(await compileProjectPrompt(ctx, p)), prompt: p.details.trim() } : await compileProjectPrompt(ctx, p);
  // There is no guessed mapping of generic prompts to provider-specific schemas: prompt_field names the exact string
  // property, top level (prompt) or nested (params.prompt for Higgsfield).
  if (promptSchema(tool.inputSchema, p.prompt_field)?.type !== 'string') throw fail('provider_prompt_field_invalid');
  const args = applyVideoDefaults(tool, setPath(p.arguments, p.prompt_field, compiled.prompt), p.prompt_field, { allowAbove: p.allow_above_480p === true });
  validateProviderArguments(tool, args);
  const job = await execute(ctx, 'prepare', { project_id: p.project_id, idempotency_key: p.idempotency_key, spec: {
    kind: 'morpheus.provider_request/v1', provider: p.provider, stage: p.stage, tool: p.tool,
    tool_description: tool.description || '', arguments: args, schema_hash: toolContractHash(tool),
    source_commit: EXECUTION_SOURCE.commit, story_revision: compiled.project.story_revision,
    project_revision: compiled.project.revision, style_prefix: compiled.style,
    cost: { status: 'unquoted', automatic_approval: false },
  } });
  return jobResult(job);
}
export async function executeProviderJob(ctx, p) {
  enabled(ctx);
  const existing = await execute(ctx, 'read', p);
  // Never re-submit a previously claimed request, including an unknown outcome.
  if (['dispatching', 'response_received', 'needs_reconciliation', 'cancelled'].includes(existing.state)) return jobResult(existing);
  if (existing.state !== 'approved') throw Object.assign(fail('APPROVAL_REQUIRED', 403), { details: { approval_channel: 'confirmed_browser_session' } });
  const provider = providerFor(existing.spec.provider);
  return ctx.providers.session(provider, ctx.identity.owner, async session => {
    const tool = (await session.tools()).find(t => t.name === existing.spec.tool);
    if (!tool || toolContractHash(tool) !== existing.spec.schema_hash) throw fail('provider_contract_changed', 409);
    validateProviderArguments(tool, existing.spec.arguments);
    // Refreshing credentials, discovering tools and validating arguments happen BEFORE claiming.
    // A concurrent caller cannot win this compare-and-swap as well.
    const claimed = await execute(ctx, 'claim', p);
    try {
      const response = await session.call(claimed.spec.tool, claimed.spec.arguments);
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
export const readProviderJob = async (ctx, p) => jobResult(await execute(ctx, 'read', p));
export const cancelProviderJob = async (ctx, p) => jobResult(await execute(ctx, 'cancel', p));
export const recoverProviderJob = async (ctx, p) => jobResult(await execute(ctx, 'recover', p));
export const executionUpdates = async (ctx, p) => ({ data: await execute(ctx, 'events', p),
  summary: 'Committed execution events. Advance the cursor only after applying them; read changed jobs for their current state.' });
