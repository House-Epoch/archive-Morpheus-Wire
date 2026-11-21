// The two halves of provider execution that move media: inputs into the provider before dispatch, outputs back into
// Morpheus after it. Both run through the owner's own provider session; neither can submit paid work.
//
// Inputs. A provider's generate_* tools take a provider media id or a prior provider job id in params.medias[].value,
// never a Morpheus media_id. A prepared job freezes its Morpheus inputs (spec.inputs); when an approved job is executed,
// each input is bound to a provider value before the claim: the provider job id that made it, when the asset was itself
// ingested from a job on that provider, otherwise a media id from importing a fresh five-minute signed URL. Import spends
// no credits and needs no approval of its own: it only runs inside execute_provider_job for an approved, unexpired job,
// so no asset leaves Morpheus unless the person approved the job that carries it, and it runs seconds before dispatch.
//
// Outputs. The provider's async job is polled with its fixed status tool (Higgsfield jobs_wait), never with the job's own
// tool, so polling cannot spend and needs no new approval. Finished results are downloaded through provider-output.js,
// stored in the private mwcp-media bucket and finalized with provenance and the job's frozen association.

import { validateProviderArguments } from './provider-session.js';
import { generationCopy, nodeRequired, notLinked, tagLinkFor } from "./links.js";
// A link handed to a provider is fetched during the same call: it stays short, unlike the owner's links.
const PROVIDER_LINK_TTL_SECONDS = 300;

const fail = (message, status = 502) => Object.assign(Error(message), { status });

export const PROVIDER_IO = Object.freeze({
  higgsfield: { importTool: 'media_import_url', pollTool: 'jobs_wait', maxJobs: 12, maxWaitSeconds: 10 },
});
export const ioFor = provider => PROVIDER_IO[provider] || (() => { throw fail('provider_io_unsupported', 400); })();

const ID = /^[A-Za-z0-9_.:-]{1,128}$/;
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
export const kindOf = mime => String(mime || '').split('/')[0];
export const expectedKind = tool => (/video/i.test(tool) ? 'video' : /audio|speech|voice|tts/i.test(tool) ? 'audio' : /image/i.test(tool) ? 'image' : null);

// A tool result's data: structuredContent, else the first text block that parses as a JSON object.
export function payloadOf(result) {
  if (result?.structuredContent && typeof result.structuredContent === 'object') return result.structuredContent;
  for (const c of result?.content || []) {
    if (c?.type !== 'text') continue;
    try { const v = JSON.parse(c.text); if (v && typeof v === 'object') return v; } catch {}
  }
  return null;
}

// ---------------------------------------------------------------- inputs
export const mediasField = promptField => [...promptField.split('.').slice(0, -1), 'medias'].join('.');

export function importedId(result) {
  if (!result || result.isError) throw fail('provider_import_failed');
  const p = payloadOf(result);
  const id = [p?.media_id, p?.media?.id, p?.id].find(v => typeof v === 'string' && ID.test(v));
  if (!id) throw fail('provider_import_failed');
  return id;
}

// A clean original that carries a tag role (reference, icon, state, sheet, style_ref) is never bound to the provider's own
// copy of it, which is untagged. Its name-tagged copy is stamped now under the node the input names, stored as a short-
// lived object for this job only, imported, and removed. It is never a media row.
// Binds every frozen input of an approved job to a provider value and returns the bindings, in input order.
// upload(url) -> value replaces the provider's import tool (a Replicate job: the bytes go to Replicate's file store, replicate-images.js);
// then no input is bound to a provider job id, which only the provider that made it can read.
// A native Higgsfield job (server key) keeps its imported inputs in the adapter's memory, so they are imported anew at every dispatch
// (fresh) and never taken from a job id of another account.
export async function bridgeInputs(ctx, session, tools, job, execute, { upload = null } = {}) {
  const inputs = job.spec.inputs || [];
  if (!inputs.length) return [];
  const fresh = Boolean(job.spec.native) && !upload;
  if (!fresh && (job.inputs_bound || []).length === inputs.length) return job.inputs_bound;
  const io = ioFor(job.spec.provider);
  const importTool = () => {
    const tool = tools.find(t => t.name === io.importTool);
    if (!tool) throw fail('provider_tool_not_found', 404);
    return tool;
  };
  const importValue = async args => {
    if (upload) return upload(args.url);
    validateProviderArguments(importTool(), args);
    return importedId(await session.call(io.importTool, args));
  };
  const bindings = [];
  for (const [ordinal, input] of inputs.entries()) {
    const known = fresh ? null : (job.inputs_bound || []).find(b => b.ordinal === ordinal);
    if (known) { bindings.push(known); continue; }
    const asset = await ctx.repo.media(ctx.owner, 'media_capability', { project_id: job.project_id, media_id: input.media_id });
    if (asset.status !== 'ready') throw fail('media_not_ready', 409);
    const tag = asset.variant === 'clean' && asset.needs_tag ? await tagLinkFor(ctx, job.project_id, input.node, input.media_id, { also: job.workspace_id ? [job.workspace_id] : [] }) : null;
    if (asset.variant === 'clean' && asset.needs_tag && !tag) {
      if (input.node) throw notLinked(ctx, { node: input.node, role: input.role, media_id: input.media_id });
      throw nodeRequired(ctx, { role: input.role, media_id: input.media_id });
    }
    if (tag) {
      const copy = await generationCopy(ctx, job.project_id, input.media_id, { role: tag.role, node: tag.node ?? input.node, label: tag.label ?? undefined });
      const path = `${job.project_id}/${input.media_id}/gen-${job.job_id}-${ordinal}.png`;
      await ctx.repo.store(path, copy.bytes, copy.mime_type);
      let value;
      try {
        value = await importValue({ url: await ctx.repo.preview(path, PROVIDER_LINK_TTL_SECONDS), type: kindOf(copy.mime_type) });
      } finally { await removeCopy(ctx, job, path, input); }
      bindings.push({ role: input.role, media_id: input.media_id, value, source: 'imported' });
      continue;
    }
    // Made by a recorded job on this provider: the provider already holds it under that job id.
    if (!upload && !job.spec.native && asset.provider === job.spec.provider && asset.provider_job_id && UUID.test(asset.provider_job_id)) {
      bindings.push({ role: input.role, media_id: input.media_id, value: asset.provider_job_id, source: 'provider_job' });
      continue;
    }
    // Signed for five minutes and imported at once: the provider fetches it during this call.
    const value = await importValue({ url: await ctx.repo.preview(asset.object_path, PROVIDER_LINK_TTL_SECONDS), type: kindOf(asset.mime_type) });
    bindings.push({ role: input.role, media_id: input.media_id, value, source: 'imported' });
  }
  const bound = await execute(ctx, 'bind_inputs', { project_id: job.project_id, job_id: job.job_id, bindings });
  return fresh ? bindings : bound.inputs_bound;
}

// The short-lived generation copy is deleted once the provider has taken it. A failed delete is flagged, never a failed job.
async function removeCopy(ctx, job, path, input) {
  try { await ctx.repo.remove(path); }
  catch {
    try { await ctx.storyAtom?.raiseFlag(ctx.owner, { project_id: job.project_id, kind: 'tagging_failed', node: input.node ?? null,
      message: 'A temporary generation copy could not be removed from storage. It holds no media record and is not linked; it can be deleted by hand.' }); } catch {}
  }
}

// The arguments actually sent: the frozen arguments with each input's placeholder replaced by its bound provider value.
export function dispatchArguments(spec, bindings) {
  if (!spec.inputs?.length) return spec.arguments;
  const keys = spec.medias_field.split('.'), out = structuredClone(spec.arguments);
  let at = out;
  for (const key of keys.slice(0, -1)) at = at[key];
  at[keys.at(-1)] = bindings.map(b => ({ role: b.role, value: b.value }));
  return out;
}

// What the provider itself reported spending on this job, passed through as it sent it (Rule-Clear-Authority detail 8:
// Higgsfield and Runway track their own amounts; Morpheus Wire shows them and keeps no sum of its own). The top-level
// fields of the receipt whose names speak of credits, cost, price, charge or balance; null when the provider sent none.
const AMOUNT_FIELD = /credit|cost|price|charge|balance/i;
export function providerReportedAmount(response) {
  const p = payloadOf(response);
  if (!p || typeof p !== 'object') return null;
  const fields = Object.entries(p).filter(([key, value]) => AMOUNT_FIELD.test(key) && ['number', 'string'].includes(typeof value));
  return fields.length ? Object.fromEntries(fields) : null;
}

// ---------------------------------------------------------------- outputs
// The provider job ids a generate_* receipt names (job_id, jobs[].job_id, job_ids[], results[].job_id), at most twelve.
export function receiptJobIds(response) {
  const p = payloadOf(response);
  if (!p) return [];
  const ids = [];
  const add = v => { if (typeof v === 'string' && UUID.test(v) && !ids.includes(v)) ids.push(v); };
  add(p.job_id);
  for (const list of [p.jobs, p.results, p.generations]) if (Array.isArray(list)) for (const j of list) typeof j === 'string' ? add(j) : add(j?.job_id ?? j?.id);
  if (Array.isArray(p.job_ids)) p.job_ids.forEach(add);
  if (!ids.length) add(p.id);
  return ids.slice(0, 12);
}

const DONE = new Set(['completed', 'complete', 'succeeded', 'success', 'done', 'finished', 'ready']);
const FAILED = new Set(['failed', 'error', 'lookup_failed', 'cancelled', 'canceled', 'nsfw', 'rejected', 'expired', 'timeout', 'timed_out']);
const urlOf = v => (typeof v === 'string' ? v : v?.url ?? v?.raw?.url ?? null);
// Result URLs of one finished job: the full results, never thumbnails or previews.
function resultUrls(entry) {
  const list = [];
  const add = v => { const u = urlOf(v); if (typeof u === 'string' && u.startsWith('https://') && !list.includes(u)) list.push(u); };
  for (const key of ['results', 'result_urls', 'urls', 'outputs']) if (Array.isArray(entry[key])) entry[key].forEach(add);
  if (!list.length) for (const key of ['result_url', 'url', 'output_url', 'result', 'media_url', 'video_url', 'image_url', 'audio_url']) add(entry[key]);
  return list.slice(0, 4);
}
// jobs_wait: { jobs: [{ index, job_id, status, ... }], all_terminal }. Each requested job is done, failed or still running.
export function pollStatuses(result, ids) {
  if (!result || result.isError) throw fail('provider_poll_failed');
  const p = payloadOf(result);
  if (!Array.isArray(p?.jobs)) throw fail('provider_poll_failed');
  return ids.map((job_id, index) => {
    const e = p.jobs.find(x => x?.job_id === job_id) || p.jobs.find(x => x?.index === index);
    const status = String(e?.status || '').toLowerCase();
    if (DONE.has(status)) return { job_id, state: 'done', urls: resultUrls(e) };
    // The provider's own reason, when its status entry carries one: it reaches the job view and the flag (jobs.js providerErrorOf).
    if (FAILED.has(status)) {
      const why = [e?.error, e?.error_message, e?.message, e?.reason, e?.detail].find(v => typeof v === 'string' && v.trim());
      return { job_id, state: 'failed', status, ...(why ? { error: why.trim().slice(0, 300) } : {}) };
    }
    return { job_id, state: 'running', status: status || 'unknown' };
  });
}
