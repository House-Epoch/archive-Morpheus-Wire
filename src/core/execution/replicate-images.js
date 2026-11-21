// Nano Banana 2.1 on Replicate, the Morpheus Wallet's picture engine. Nik's 2026-10-31 rule ("ALL Nano Banana 2.1 image calls go through
// REPLICATE") was replaced by the owner ruling of 2026-11-11: with Higgsfield as the provider, the picture runs on the person's Higgsfield
// (jobs.js imageDispatch); Replicate makes the Wallet's pictures and any shape Higgsfield lacks. Every call sends BOTH Google web search and Google image search grounding ON, under
// the model's own input names (schema GET /v1/models/google/nano-banana-2.1, latest_version.openapi_schema, checked 2026-10-31):
//   prompt, image_input [uri] (up to 14), aspect_ratio, resolution 1K | 2K | 4K, google_search, image_search, output_format jpg | png.
// The output is one URI on replicate.delivery (already in the Higgsfield output host list, provider-output.js).
//
// A job sent here is marked spec.dispatch 'replicate' at prepare (a Wallet job, or a Higgsfield job whose shape Higgsfield lacks; jobs.js
// imageDispatch); only the submission, its inputs and its polling go to Replicate. A job prepared before 2026-11-11 keeps its frozen dispatch.
// Inputs: the five-minute signed URL bridgeInputs makes is read here and uploaded to Replicate's file store (POST /v1/files), so the
// model never fetches a private or loopback address. The binding keeps the file id (a provider value, like a Higgsfield media id);
// the model reads it as https://api.replicate.com/v1/files/<id>. The prediction is created without waiting (no Prefer: wait) and polled with
// GET /v1/predictions/{id}, which reads only. Not configured: null, and nano routes keep their Higgsfield dispatch.
import { NANO, ZIMAGE, providerModelId } from './routes.js';
// The provider-side model ids live in the routes.js MODELS registry (Phase 8); this adapter carries none of its own.
export const REPLICATE_NANO_MODEL = providerModelId(NANO, 'replicate');

export const REPLICATE_ASPECTS = Object.freeze(['match_input_image', '1:1', '1:4', '1:8', '2:3', '3:2', '3:4', '4:1', '4:3', '4:5', '5:4', '8:1', '9:16', '16:9', '21:9']);
// Z-Image Turbo: the native route for a picture with NO input image (the style reference, exploration), as the web Studio does
// (cloud-studio studio/explore-images.mjs). Input: prompt, width, height, output_format. Replicate's per-image price by size (checked 2026-10-31).
export const REPLICATE_ZIMAGE_MODEL = providerModelId(ZIMAGE, 'replicate');
export const zImageUsd = ([w, h]) => (w * h <= 500000 ? 0.0025 : w * h <= 1000000 ? 0.005 : 0.01);
const RESOLUTIONS = Object.freeze({ '1k': '1K', '2k': '2K', '4k': '4K' });
const API = 'https://api.replicate.com/v1';
const PREDICTION = /^[a-z0-9]{10,64}$/;
// A Replicate file id (live 2026-10-31: base64 of a uuid plus the extension, e.g. 'NTJj...ZTZm.png'); within the binding value rule.
const FILE_ID = /^[A-Za-z0-9_.-]{1,128}$/;
export const fileUrl = id => API + '/files/' + id;
const fail = (message, status = 502, details) => Object.assign(Error(message), { status, ...(details ? { details } : {}) });
// A rejected server key (401/403, e.g. an invalid or expired token) is named, with the fix, instead of a bare status code.
const AUTH = new Set([401, 403]);
const authFailed = status => fail('native_provider_auth_failed', 502, { engine: 'replicate', status });

// A job frozen for Replicate never falls back to another provider: without the token it is refused, before any claim.
export function viaReplicate(ctx, spec) {
  if (spec?.dispatch !== 'replicate') return false;
  if (!ctx.replicate) throw fail('replicate_not_configured', 503);
  return true;
}
export const isPredictionId = id => typeof id === 'string' && PREDICTION.test(id);

// The model input for a job's Higgsfield-shaped params ({ model, prompt, aspect_ratio, resolution, medias }) and its input file URLs.
// thinking_level has no Replicate field and is not sent. A ratio the model does not take is refused before anything is submitted.
export function nanoBananaInput(params, imageUrls = []) {
  if (typeof params?.prompt !== 'string' || !params.prompt.trim()) throw fail('prompt_required', 400);
  const resolution = RESOLUTIONS[String(params.resolution || '1k').toLowerCase()];
  if (!resolution) throw fail('resolution_unsupported', 400, { resolution: params.resolution });
  const aspect_ratio = params.aspect_ratio ?? (imageUrls.length ? 'match_input_image' : '1:1');
  if (!REPLICATE_ASPECTS.includes(aspect_ratio)) throw fail('aspect_ratio_unsupported', 400, { aspect_ratio });
  if (imageUrls.length > 14) throw fail('too_many_inputs', 400, { inputs: imageUrls.length });
  // Search grounding is ON unless the params say search: false (Nik 2026-10-31: every call sends both). Live run 2026-11-11: every
  // google/nano-banana-2.1 prediction sent with grounding off failed on Replicate's side (RefreshError invalid_grant, Invalid JWT
  // Signature) while every grounded one succeeded, so turning it off per route (WP6) stopped cast sheets and storyboard frames.
  const search = params.search !== false;
  return { prompt: params.prompt, ...(imageUrls.length ? { image_input: imageUrls } : {}), aspect_ratio, resolution,
    google_search: search, image_search: search, output_format: 'png' };
}

// The model's image_input for a job's bound inputs (params.medias[].value, Replicate file ids), in input order.
export const inputUrls = params => (params?.medias || []).map(m => (FILE_ID.test(String(m?.value)) ? fileUrl(m.value) : (() => { throw fail('input_unavailable', 400); })()));

// The receipt recorded on the job, in the tool-result shape the rest of execution reads (payloadOf).
export function replicateReceipt(prediction) {
  const data = { job_id: prediction.id, provider: 'replicate', model: REPLICATE_NANO_MODEL, status: prediction.status || 'starting' };
  return { structuredContent: data, content: [{ type: 'text', text: JSON.stringify(data) }] };
}

// One prediction as a poll status: { job_id, state: done | failed | running, urls, status, metrics }.
export function predictionStatus(id, prediction) {
  const status = String(prediction?.status || 'unknown').toLowerCase();
  const metrics = prediction?.metrics ?? null;
  if (status === 'succeeded') {
    const urls = [prediction.output].flat().filter(u => typeof u === 'string' && u.startsWith('https://')).slice(0, 4);
    return { job_id: id, state: 'done', urls, status, metrics };
  }
  if (status === 'failed' || status === 'canceled') return { job_id: id, state: 'failed', status, metrics, error: typeof prediction?.error === 'string' ? prediction.error.slice(0, 300) : null };
  return { job_id: id, state: 'running', status, metrics };
}

export function replicateImages(env, fetchImpl = globalThis.fetch, log = () => {}) {
  const token = env.REPLICATE_API_TOKEN;
  if (!token) return null;
  const auth = { Authorization: 'Bearer ' + token, Accept: 'application/json' };
  const read = async r => { const text = await r.text(); try { return text ? JSON.parse(text) : null; } catch { return null; } };
  return {
    model: REPLICATE_NANO_MODEL,
    // An input picture (a signed URL of Morpheus storage) into Replicate's file store; returns the file id.
    async upload(url) {
      const src = await fetchImpl(url, { redirect: 'error', signal: AbortSignal.timeout(60000) });
      if (!src.ok) throw fail('replicate_input_unreadable');
      const type = String(src.headers.get('content-type') || 'application/octet-stream').split(';')[0].trim();
      const form = new FormData();
      form.append('content', new Blob([await src.arrayBuffer()], { type }), 'input.' + (type.split('/')[1] || 'bin'));
      const r = await fetchImpl(API + '/files', { method: 'POST', headers: auth, body: form, redirect: 'error', signal: AbortSignal.timeout(60000) });
      const data = await read(r);
      if (AUTH.has(r.status)) throw authFailed(r.status);
      if (!r.ok || !FILE_ID.test(String(data?.id))) throw fail('replicate_upload_failed', 502, { status: r.status });
      return data.id;
    },
    // THE PAID CALL. A thrown network error or a 5xx is an unknown outcome: the caller records it uncertain and never resubmits.
    async submit(params) {
      const input = nanoBananaInput(params, inputUrls(params));
      const { prompt, image_input, ...shown } = input;
      log({ event: 'replicate_image_submit', model: REPLICATE_NANO_MODEL, route_model: params.model ?? null, input: { ...shown, prompt_chars: prompt.length, image_input: image_input?.length ?? 0 } });
      const r = await fetchImpl(API + '/models/' + REPLICATE_NANO_MODEL + '/predictions', { method: 'POST', redirect: 'error', signal: AbortSignal.timeout(45000),
        headers: { ...auth, 'Content-Type': 'application/json' }, body: JSON.stringify({ input }) });
      const data = await read(r);
      if (r.status >= 500) throw fail('replicate_unavailable', 502, { status: r.status });
      if (!r.ok || !isPredictionId(data?.id)) {
        log({ event: 'replicate_image_refused', status: r.status, detail: typeof data?.detail === 'string' ? data.detail.slice(0, 200) : null });
        // Nothing was made or charged: Replicate refused the request itself. A rejected key says so, and how to fix it.
        const error = AUTH.has(r.status) ? 'native_provider_auth_failed' : 'replicate_' + r.status;
        return { isError: true, content: [{ type: 'text', text: JSON.stringify({ error, ...(AUTH.has(r.status) ? { engine: 'replicate', status: r.status } : {}) }) }] };
      }
      log({ event: 'replicate_image_submitted', model: REPLICATE_NANO_MODEL, prediction_id: data.id, status: data.status ?? null });
      return replicateReceipt(data);
    },
    // ONE picture on any Replicate model, waited for (Prefer: wait=60, then polled with reads): { url, prediction_id, metrics }. THE PAID CALL:
    // a failed or unreadable prediction is an error here and is never resubmitted by this routine.
    async generate(model, input, { polls = 40, sleep = ms => new Promise(r => setTimeout(r, ms)) } = {}) {
      // Input pictures are counted, never logged (a data: URI put whole base64 images into the service log).
      const { prompt, image_input, ...shown } = input;
      log({ event: 'replicate_generate_submit', model, input: { ...shown, prompt_chars: String(prompt ?? '').length, ...(image_input ? { image_input: [image_input].flat().length } : {}) } });
      const r = await fetchImpl(API + '/models/' + model + '/predictions', { method: 'POST', redirect: 'error', signal: AbortSignal.timeout(90000),
        headers: { ...auth, 'Content-Type': 'application/json', Prefer: 'wait=60' }, body: JSON.stringify({ input }) });
      let data = await read(r);
      if (r.status >= 500) throw fail('replicate_unavailable', 502, { status: r.status });
      if (AUTH.has(r.status)) throw authFailed(r.status);
      if (!r.ok || !isPredictionId(data?.id)) throw fail('replicate_' + r.status, 502);
      for (let i = 0; i < polls && ['starting', 'processing'].includes(data.status); i++) {
        await sleep(1500);
        const g = await fetchImpl(API + '/predictions/' + encodeURIComponent(data.id), { headers: auth, redirect: 'error', signal: AbortSignal.timeout(20000) }).catch(() => null);
        if (g?.ok) data = (await read(g)) ?? data;
      }
      const s = predictionStatus(data.id, data);
      log({ event: 'replicate_generate_done', model, prediction_id: data.id, status: s.status, metrics: s.metrics });
      if (s.state !== 'done' || !s.urls.length) throw fail('replicate_generation_failed', 502, { status: s.status });
      return { url: s.urls[0], prediction_id: data.id, metrics: s.metrics, model };
    },
    // Reads only: a prediction that cannot be read is still running, never a failure.
    async statuses(ids) {
      return Promise.all(ids.map(async id => {
        let data = null;
        try {
          const r = await fetchImpl(API + '/predictions/' + encodeURIComponent(id), { headers: auth, redirect: 'error', signal: AbortSignal.timeout(20000) });
          data = r.ok ? await read(r) : null;
        } catch { data = null; }
        const s = predictionStatus(id, data ?? { status: 'unknown' });
        if (s.state !== 'running') log({ event: 'replicate_image_status', prediction_id: id, status: s.status, metrics: s.metrics, outputs: s.urls?.length ?? 0, error: s.error ?? null });
        return s;
      }));
    },
  };
}
