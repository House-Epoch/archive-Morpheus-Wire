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
import { MAX_OUTPUT_BYTES } from './provider-output.js';

const fail = (message, status = 502, reason) => Object.assign(Error(message), { status }, reason ? { details: { reason } } : {});

export const PROVIDER_IO = Object.freeze({
  higgsfield: { importTool: 'media_import_url', uploadTool: 'media_upload', confirmTool: 'media_confirm', pollTool: 'jobs_wait', maxJobs: 12, maxWaitSeconds: 10 },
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

function importedId(result) {
  if (!result || result.isError) throw fail('provider_import_failed', 502, 'import_error');
  const p = payloadOf(result);
  const id = [p?.media_id, p?.media?.id, p?.id].find(v => typeof v === 'string' && ID.test(v));
  if (!id) throw fail('provider_import_failed', 502, 'import_no_id');
  return id;
}

// A URL the provider can fetch: https to a non-loopback, non-private host.
const publicHttps = u => {
  try {
    const x = new URL(u);
    return x.protocol === 'https:' && !/^(localhost|\[?::1\]?|127\.|10\.|192\.168\.|169\.254\.|0\.0\.0\.0)/i.test(x.hostname) && !x.hostname.endsWith('.localhost');
  } catch { return false; }
};

// Presigned upload slot from media_upload: { upload_url | url | uploads[0] | files[0] } and its media id.
function uploadSlot(result) {
  if (!result || result.isError) throw fail('provider_import_failed', 502, 'upload_error');
  const p = payloadOf(result) || {};
  const cands = [p, p.uploads?.[0], p.files?.[0]].filter(c => c && typeof c === 'object');
  const url = cands.flatMap(c => [c.upload_url, c.url]).find(v => publicHttps(v));
  if (!url) throw fail('provider_import_failed', 502, 'upload_no_url');
  const id = cands.flatMap(c => [c.media_id, c.id]).find(v => typeof v === 'string' && ID.test(v));
  if (!id) throw fail('provider_import_failed', 502, 'upload_no_media_id');
  return { url, id };
}

// Uploads an asset's bytes through the provider's own upload flow: media_upload, PUT to the presigned URL, media_confirm.
async function uploadInput(ctx, session, tools, io, asset) {
  const upTool = tools.find(t => t.name === io.uploadTool), confirmTool = tools.find(t => t.name === io.confirmTool);
  if (!upTool || !confirmTool) throw fail('provider_tool_not_found', 404);
  const mime = asset.mime_type;
  const upArgs = { filename: String(asset.object_path).split('/').pop(), content_type: mime };
  validateProviderArguments(upTool, upArgs);
  const slot = uploadSlot(await session.call(io.uploadTool, upArgs));
  const bytes = Buffer.from(await ctx.repo.download(asset.object_path));
  if (bytes.length > MAX_OUTPUT_BYTES) throw fail('provider_import_failed', 502, 'upload_too_large');
  let res;
  try {
    res = await (ctx.fetch || globalThis.fetch)(slot.url, { method: 'PUT', headers: { 'content-type': mime }, body: bytes, redirect: 'error', signal: AbortSignal.timeout(30000) });
  } catch { throw fail('provider_import_failed', 502, 'upload_put_failed'); }
  if (!res.ok) throw fail('provider_import_failed', 502, 'upload_put_' + res.status);
  const confirmArgs = { type: kindOf(mime), media_id: slot.id };
  validateProviderArguments(confirmTool, confirmArgs);
  const confirmed = await session.call(io.confirmTool, confirmArgs);
  if (!confirmed || confirmed.isError) throw fail('provider_import_failed', 502, 'confirm_error');
  return slot.id;
}

// Binds every frozen input of an approved job to a provider value and returns the bindings, in input order.
export async function bridgeInputs(ctx, session, tools, job, execute) {
  const inputs = job.spec.inputs || [];
  if (!inputs.length) return [];
  if ((job.inputs_bound || []).length === inputs.length) return job.inputs_bound;
  const io = ioFor(job.spec.provider);
  const bindings = [];
  for (const [ordinal, input] of inputs.entries()) {
    const known = (job.inputs_bound || []).find(b => b.ordinal === ordinal);
    if (known) { bindings.push(known); continue; }
    const asset = await ctx.repo.media(ctx.owner, 'media_capability', { project_id: job.project_id, media_id: input.media_id });
    if (asset.status !== 'ready') throw fail('media_not_ready', 409);
    // Made by a recorded job on this provider: the provider already holds it under that job id.
    if (asset.provider === job.spec.provider && asset.provider_job_id && UUID.test(asset.provider_job_id)) {
      bindings.push({ role: input.role, media_id: input.media_id, value: asset.provider_job_id, source: 'provider_job' });
      continue;
    }
    const preview = await ctx.repo.preview(asset.object_path);
    let value, source;
    if (publicHttps(preview)) {
      const tool = tools.find(t => t.name === io.importTool);
      if (!tool) throw fail('provider_tool_not_found', 404);
      // Signed for five minutes and imported at once: the provider fetches it during this call.
      const args = { url: preview, type: kindOf(asset.mime_type) };
      validateProviderArguments(tool, args);
      value = importedId(await session.call(io.importTool, args)); source = 'imported';
    } else {
      // Local mode: the preview is a loopback address the provider cannot fetch, so the bytes are uploaded instead.
      value = await uploadInput(ctx, session, tools, io, asset); source = 'imported';   // the stored binding source set is provider_job | imported (mwcp_execution bind_inputs)
    }
    console.log(JSON.stringify({ event: 'provider_input_bound', job_id: job.job_id, ordinal, source, via: publicHttps(preview) ? 'import_url' : 'upload' }));
    bindings.push({ role: input.role, media_id: input.media_id, value, source });
  }
  const bound = await execute(ctx, 'bind_inputs', { project_id: job.project_id, job_id: job.job_id, bindings });
  return bound.inputs_bound;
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
    if (FAILED.has(status)) return { job_id, state: 'failed', status };
    return { job_id, state: 'running', status: status || 'unknown' };
  });
}
