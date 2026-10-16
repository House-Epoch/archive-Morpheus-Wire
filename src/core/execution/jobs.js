import { providerById } from '../providers.js';
import { composeGenerationPrompt, defaultMediaStyleForScope, EXECUTION_SOURCE, resolveMediaStylePrefix } from './media-style.js';
import { toolContractHash, validateProviderArguments } from './provider-session.js';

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
export async function prepareProviderJob(ctx, p) {
  const compiled = await compileProjectPrompt(ctx, p);
  const tool = (await providerTools(ctx, p.provider)).find(t => t.name === p.tool);
  if (!tool) throw fail('provider_tool_not_found', 404);
  // There is no guessed mapping of generic prompts to provider-specific schemas.
  // This version accepts an explicit, top-level, string prompt field only.
  if (tool.inputSchema?.properties?.[p.prompt_field]?.type !== 'string') throw fail('provider_prompt_field_invalid');
  const args = { ...p.arguments, [p.prompt_field]: compiled.prompt };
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
