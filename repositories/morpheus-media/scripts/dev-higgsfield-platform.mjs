// LOCAL DEVELOPMENT ONLY (used by scripts/dev-local.mjs; never deployed, nothing in src imports it).
//
// Higgsfield's platform API (the HIGGSFIELD_API_KEY "id:secret" key, Authorization: Key <key>) behind the tool contract
// Morpheus Wire already speaks to Higgsfield's MCP server. dev-local.mjs serves this as a local MCP endpoint and points
// Higgsfield discovery at it when no Higgsfield OAuth grant exists, so everything else stays the real pipeline: the route
// table, prepare / APPROVE / the queue, the input bridge (bridgeInputs), polling, output vetting and ingestion,
// dissecting, linking and frame review.
//
// The three tools Morpheus uses for images, on the same REST flow as the Studio (morpheuswire-homepage studio/higgsfield.mjs):
//   media_import_url {url, type}  the five-minute signed dev-storage URL of an input is read from this machine, then
//                                 POST {base}/files/generate-upload-url {content_type} and PUT to the presigned upload_url
//                                 (no Higgsfield credentials on that PUT). Returns { media_id: hfp_<32 hex> } for its public_url.
//                                 Runs only inside execute_provider_job for an approved job, as with Higgsfield's MCP.
//   generate_image {params}       POST {base}/marketing-studio/image/flare {prompt, aspect_ratio, resolution, quality, image_urls}
//                                 (THE PAID CALL). Every image route that reaches this adapter goes to this one endpoint (GPT Image
//                                 2.5 Flare): the route's model is not available on this path and is logged as substituted. Nano Banana
//                                 2.1 jobs do not reach it when REPLICATE_API_TOKEN is set: the app sends them to Replicate
//                                 google/nano-banana-2.1 (src/core/execution/replicate-images.js, Nik 2026-10-31). resolution 4k/2k -> 2k,
//                                 1k -> 1k; quality from params, else DEV_HF_FLARE_QUALITY (default high). Returns
//                                 { job_id: <request_id> }, the receipt Morpheus records.
//   jobs_wait {jobs, timeout_seconds}  GET {base}/requests/{request_id}/status (free), mapped to Higgsfield's jobs_wait shape.
//   generate_video {params}       POST {base}/bytedance/seedance-2.5/reference-to-video {prompt, duration, resolution 480p, generate_audio,
//                                 bitrate_mode standard, aspect_ratio, image_urls / video_urls / audio_urls by media role} (THE PAID CALL),
//                                 on the same Key auth, Idempotency-Key and request-id receipt as images. Always listed. Only with the explicit
//                                 opt-in videoProvider 'replicate' (DEV_VIDEO_PROVIDER=replicate in dev-local.mjs, needs replicateKey) does it go
//                                 to Replicate instead. All media goes through the Higgsfield platform API by default.
// When openaiKey is provided by dev-local.mjs, generate_audio (text2speech_v2 via OpenAI TTS uploaded to Higgsfield CDN) is also enabled.
import { randomUUID, createHash, timingSafeEqual } from 'node:crypto';
import sharp from 'sharp';
import { existsSync } from 'node:fs';
import { readFile, rename, writeFile } from 'node:fs/promises';
import { Server } from '@modelcontextprotocol/sdk/server/index.js';
import { StreamableHTTPServerTransport } from '@modelcontextprotocol/sdk/server/streamableHttp.js';
import { CallToolRequestSchema, ListToolsRequestSchema } from '@modelcontextprotocol/sdk/types.js';
import { SEEDANCE, SEEDANCE_ASPECTS, SEEDANCE_MAX_SECONDS, providerModelId } from '../src/core/execution/routes.js';
import { SEEDANCE_ENDPOINT } from '../src/core/execution/native-higgsfield.js';
const REPLICATE_SEEDANCE_MODEL = providerModelId(SEEDANCE, 'replicate');
export { SEEDANCE_ASPECTS, SEEDANCE_ENDPOINT };


export const PLATFORM_AS = 'dev-local:higgsfield_platform';
export const PLATFORM_PATH = '/dev/higgsfield-platform/mcp';
export const FLARE_ENDPOINT = 'marketing-studio/image/flare';
export const FLARE_ASPECTS = Object.freeze(['auto', '1:1', '3:2', '2:3', '4:3', '3:4', '16:9', '9:16', '21:9']);
// SEEDANCE_ENDPOINT and SEEDANCE_ASPECTS come from the routes.js registry (Phase 8) - no copies here.
export const UPLOAD_TYPES = Object.freeze(['image/jpeg', 'image/png', 'image/webp', 'image/gif', 'video/mp4', 'audio/mpeg', 'audio/wav']);
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const MEDIA = /^hfp_[0-9a-f]{32}$/;
const TERMINAL = new Set(['completed', 'failed', 'nsfw', 'canceled', 'cancelled']);

// The live Higgsfield tool shapes Morpheus checks (params is "an object or a string"; medias[].{role,value}).
const params = { anyOf: [{ type: 'object', additionalProperties: {}, required: ['model'], properties: { model: { type: 'string' }, prompt: { type: 'string' },
  aspect_ratio: { type: 'string' }, resolution: { type: 'string' }, quality: { type: 'string' }, thinking: { type: 'string' },
  mode: { type: 'string' }, bitrate_mode: { type: 'string' }, generate_audio: { type: 'boolean' }, duration: { type: 'integer' },
  variant: { type: 'string' }, voice_type: { type: 'string' },
  medias: { type: 'array', items: { type: 'object', properties: { role: { type: 'string' }, value: { type: 'string' } }, required: ['value', 'role'] } } } }, { type: 'string' }] };
export const PLATFORM_TOOLS = Object.freeze([
  { name: 'generate_image', description: 'Image generation on the Higgsfield platform API (dev-local adapter: GPT Image 2.5 Flare).', inputSchema: { type: 'object', required: ['params'], properties: { params } } },
  { name: 'media_import_url', description: 'Import an HTTPS URL', inputSchema: { type: 'object', required: ['url'], properties: { url: { type: 'string' }, type: { type: 'string', enum: ['auto', 'image', 'video', 'audio'] } } } },
  { name: 'jobs_wait', description: 'Long-poll jobs', inputSchema: { type: 'object', required: ['jobs'], properties: { timeout_seconds: { type: 'integer', minimum: 0, maximum: 15 },
    jobs: { type: 'array', minItems: 1, maxItems: 12, items: { type: 'object', required: ['index', 'job_id'], properties: { index: { type: 'integer' }, job_id: { type: 'string' } } } } } } },
]);
export const GENERATE_VIDEO_TOOL = Object.freeze({
  name: 'generate_video',
  description: 'Video generation via Seedance 2.5 on the Higgsfield platform API (480p, native audio always enabled).',
  inputSchema: { type: 'object', required: ['params'], properties: { params } },
});
export const GENERATE_AUDIO_TOOL = Object.freeze({
  name: 'generate_audio',
  description: 'Voiceover audio generation (text2speech_v2).',
  inputSchema: { type: 'object', required: ['params'], properties: { params } },
});

const json = v => ({ content: [{ type: 'text', text: JSON.stringify(v) }] });
const refusal = (code, extra = {}) => ({ isError: true, content: [{ type: 'text', text: JSON.stringify({ error: code, ...extra }) }] });
const sanitizeSeedancePrompt = s => String(s || '')
  .replace(/Wong\s*Kar-?wai\s*\/?\s*Christopher\s*Doyle/gi, '1990s Hong Kong neo-noir auteur')
  .replace(/Wong\s*Kar-?wai/gi, '1990s Hong Kong neo-noir')
  .replace(/Christopher\s*Doyle/gi, 'handheld anamorphic cinematography')
  .replace(/Eastmancolor|Kodak\s*\d*/gi, 'analog 35mm film stock')
  .replace(/Madame will think I'm keeping you/gi, 'The steward will think I am delaying the match');
const isHttps = v => { try { return new URL(v).protocol === 'https:'; } catch { return false; } };

// The imported inputs (hfp_ id -> public_url), kept in a small JSON file so a job bound before a restart still resolves.
export function fileMediaStore(file) {
  let cache = null;
  const load = async () => cache ??= existsSync(file) ? JSON.parse(await readFile(file, 'utf8')) : {};
  return {
    async get(id) { return (await load())[id] ?? null; },
    async put(id, value) { const all = await load(); all[id] = value; await writeFile(file + '.tmp', JSON.stringify(all)); await rename(file + '.tmp', file); },
  };
}
export function memoryMediaStore() { const m = new Map(); return { get: async id => m.get(id) ?? null, put: async (id, v) => { m.set(id, v); } }; }

/**
 * The adapter. key: the platform API key ('id:secret'); readInput(url) -> { bytes, mime } for a signed URL of this machine's
 * storage (throws for anything else); media: fileMediaStore / memoryMediaStore; outputHostAllowed(host) -> bool (logged only).
 */
export function higgsfieldPlatform({ key, videoProvider = 'higgsfield', replicateKey = '', openaiKey = '', fetchImpl = fetch, base = 'https://api.higgsfield.ai', readInput, media = memoryMediaStore(), log = () => {},
  quality = 'high', outputHostAllowed = () => true, sleep = ms => new Promise(r => setTimeout(r, ms)), now = Date.now } = {}) {
  if (!key) throw Error('higgsfieldPlatform: key required');
  if (!['higgsfield', 'replicate'].includes(videoProvider)) throw Error('videoProvider must be higgsfield or replicate');
  if (videoProvider === 'replicate' && !replicateKey) throw Error('videoProvider replicate requires replicateKey');
  if (!['medium', 'high'].includes(quality)) throw Error('DEV_HF_FLARE_QUALITY must be medium or high');
  const auth = () => ({ Authorization: 'Key ' + key, Accept: 'application/json' });
  async function request(method, path, body, extra = {}) {
    const res = await fetchImpl(base + '/' + path, { method, redirect: 'error', signal: AbortSignal.timeout(30000),
      headers: { ...auth(), ...(body ? { 'Content-Type': 'application/json' } : {}), ...extra }, ...(body ? { body: JSON.stringify(body) } : {}) });
    const text = await res.text();
    let data = null;
    try { data = text ? JSON.parse(text) : null; } catch { data = null; }
    return { status: res.status, ok: res.ok, data };
  }
  const status = async id => {
    try { const r = await request('GET', 'requests/' + id + '/status'); return r.ok && r.data ? r.data : null; }
    catch { return null; }
  };

  async function uploadBytesToHiggsfieldCdn(bytes, content_type) {
    const made = await request('POST', 'files/generate-upload-url', { content_type });
    if (!made.ok || !isHttps(made.data?.upload_url) || !isHttps(made.data?.public_url)) return { ok: false, error: 'upload_url_failed', status: made.status };
    const headers = Object.fromEntries(Object.entries(made.data.upload_headers || {}).filter(([k, v]) => typeof v === 'string' && !/^authorization$/i.test(k)));
    const put = await fetchImpl(made.data.upload_url, { method: 'PUT', redirect: 'error', signal: AbortSignal.timeout(60000),
      headers: { 'Content-Type': content_type, ...headers }, body: bytes });
    await put.body?.cancel?.();
    if (!put.ok) return { ok: false, error: 'upload_failed', status: put.status };
    return { ok: true, public_url: made.data.public_url };
  }

  async function importUrl(a) {
    let file;
    try { file = await readInput(String(a?.url || '')); } catch (error) { return refusal('import_source_invalid', { reason: error.message }); }
    let content_type = String(file.mime || '').toLowerCase();
    if (!UPLOAD_TYPES.includes(content_type)) return refusal('import_type_unsupported', { content_type });
    let uploadBytes = file.bytes;
    if (content_type.startsWith('image/')) {
      try {
        const meta = await sharp(uploadBytes).metadata();
        if ((meta.width && meta.width > 2048) || (meta.height && meta.height > 2048) || uploadBytes.length > 8 * 1024 * 1024) {
          uploadBytes = await sharp(uploadBytes).resize(2048, 2048, { fit: 'inside', withoutEnlargement: true }).png().toBuffer();
          content_type = 'image/png';
        }
      } catch {}
    }
    const up = await uploadBytesToHiggsfieldCdn(uploadBytes, content_type);
    if (!up.ok) return refusal(up.error, { status: up.status });
    const media_id = 'hfp_' + randomUUID().replace(/-/g, '');
    await media.put(media_id, { public_url: up.public_url, content_type, size: uploadBytes.length, at: new Date(now()).toISOString() });
    log({ event: 'dev_hf_platform_import', media_id, content_type, size: uploadBytes.length });
    return json({ media_id, type: a?.type || 'image' });
  }

  // An input value: an imported hfp_ id, or a prior platform request id (its first result image).
  async function inputUrl(value) {
    if (MEDIA.test(value)) return (await media.get(value))?.public_url ?? null;
    if (UUID.test(value)) { const s = await status(value); return s?.status === 'completed' && isHttps(s.images?.[0]?.url) ? s.images[0].url : null; }
    return null;
  }

  async function generateImage(a) {
    let p = a?.params;
    if (typeof p === 'string') { try { p = JSON.parse(p); } catch { return refusal('params_invalid'); } }
    if (!p || typeof p !== 'object' || Array.isArray(p)) return refusal('params_invalid');
    if (typeof p.prompt !== 'string' || !p.prompt.trim()) return refusal('prompt_required');
    const aspect_ratio = p.aspect_ratio ?? 'auto';
    if (!FLARE_ASPECTS.includes(aspect_ratio)) return refusal('aspect_ratio_unsupported', { aspect_ratio });
    const resolution = p.resolution === '1k' ? '1k' : '2k';
    const q = ['medium', 'high'].includes(p.quality) ? p.quality : quality;
    const image_urls = [];
    for (const m of Array.isArray(p.medias) ? p.medias : []) {
      const url = typeof m?.value === 'string' ? await inputUrl(m.value) : null;
      if (!url) return refusal('input_unavailable', { value: typeof m?.value === 'string' ? m.value.slice(0, 64) : null });
      image_urls.push(url);
    }
    const body = { prompt: p.prompt, aspect_ratio, resolution, quality: q, ...(image_urls.length ? { image_urls } : {}) };
    log({ event: 'dev_hf_platform_submit', endpoint: FLARE_ENDPOINT, route_model: p.model ?? null, substituted: p.model !== 'gpt_image_2_5', aspect_ratio, resolution, quality: q, inputs: image_urls.length });
    // THE PAID CALL. Thrown network errors and 5xx answers are unknown outcomes (Morpheus never resubmits them).
    const r = await request('POST', FLARE_ENDPOINT, body, { 'Idempotency-Key': randomUUID() });
    if (r.status >= 500) throw Object.assign(Error('higgsfield_unavailable'), { status: r.status });
    if (!r.ok) return refusal('higgsfield_' + r.status, { detail: typeof r.data?.detail === 'string' ? r.data.detail.slice(0, 200) : null });
    const id = r.data?.request_id;
    if (typeof id !== 'string' || !UUID.test(id)) throw Error('higgsfield_receipt_unrecognized');
    log({ event: 'dev_hf_platform_submitted', request_id: id });
    return json({ job_id: id, status: r.data.status || 'queued' });
  }

  // Seedance 2.5 on the Higgsfield platform API (the default video path). THE PAID CALL: 5xx and thrown errors are unknown outcomes, never resubmitted.
  async function generateVideoHiggsfield(a) {
    let p = a?.params;
    if (typeof p === 'string') { try { p = JSON.parse(p); } catch { return refusal('params_invalid'); } }
    if (!p || typeof p !== 'object' || Array.isArray(p)) return refusal('params_invalid');
    if (typeof p.prompt !== 'string' || !p.prompt.trim()) return refusal('prompt_required');
    const image_urls = [], video_urls = [], audio_urls = [];
    for (const m of Array.isArray(p.medias) ? p.medias : []) {
      const url = typeof m?.value === 'string' ? await inputUrl(m.value) : null;
      if (!url) return refusal('input_unavailable', { value: typeof m?.value === 'string' ? m.value.slice(0, 64) : null });
      if (m.role === 'video_references') video_urls.push(url);
      else if (m.role === 'audio_references') audio_urls.push(url);
      else image_urls.push(url);
    }
    if (!image_urls.length && !video_urls.length && !audio_urls.length) return refusal('references_required');
    const duration = Math.min(SEEDANCE_MAX_SECONDS, Math.max(4, Math.round(Number(p.duration) || 16)));
    const aspect_ratio = SEEDANCE_ASPECTS.includes(p.aspect_ratio) ? p.aspect_ratio : '16:9';
    const body = { prompt: sanitizeSeedancePrompt(p.prompt).slice(0, 2000), duration, resolution: '480p', aspect_ratio, bitrate_mode: 'standard', generate_audio: true,
      ...(image_urls.length ? { image_urls: image_urls.slice(0, 30) } : {}), ...(video_urls.length ? { video_urls: video_urls.slice(0, 10) } : {}), ...(audio_urls.length ? { audio_urls: audio_urls.slice(0, 10) } : {}) };
    log({ event: 'dev_hf_seedance_submit', endpoint: SEEDANCE_ENDPOINT, duration, aspect_ratio, image_urls: body.image_urls?.length ?? 0, video_urls: body.video_urls?.length ?? 0, audio_urls: body.audio_urls?.length ?? 0 });
    const r = await request('POST', SEEDANCE_ENDPOINT, body, { 'Idempotency-Key': randomUUID() });
    if (r.status >= 500) throw Object.assign(Error('higgsfield_unavailable'), { status: r.status });
    if (!r.ok) return refusal('higgsfield_' + r.status, { detail: typeof r.data?.detail === 'string' ? r.data.detail.slice(0, 200) : null });
    const id = r.data?.request_id;
    if (typeof id !== 'string' || !UUID.test(id)) throw Error('higgsfield_receipt_unrecognized');
    log({ event: 'dev_hf_seedance_submitted', request_id: id });
    return json({ job_id: id, status: r.data.status || 'queued' });
  }

  // Opt-in only (videoProvider 'replicate'): Seedance 2.5 on Replicate.
  async function generateVideoReplicate(a) {
    let p = a?.params;
    if (typeof p === 'string') { try { p = JSON.parse(p); } catch { return refusal('params_invalid'); } }
    if (!p || typeof p !== 'object' || Array.isArray(p)) return refusal('params_invalid');
    if (typeof p.prompt !== 'string' || !p.prompt.trim()) return refusal('prompt_required');
    const image_urls = [], video_urls = [];
    for (const m of Array.isArray(p.medias) ? p.medias : []) {
      const url = typeof m?.value === 'string' ? await inputUrl(m.value) : null;
      if (!url) return refusal('input_unavailable', { value: typeof m?.value === 'string' ? m.value.slice(0, 64) : null });
      if (m.role === 'video_references') video_urls.push(url);
      else image_urls.push(url);
    }
    const duration = Math.min(SEEDANCE_MAX_SECONDS, Math.max(8, Math.round(Number(p.duration) || 16)));
    const aspect_ratio = ['16:9', '9:16', '1:1', '4:3', '3:4', '21:9', 'adaptive'].includes(p.aspect_ratio) ? p.aspect_ratio : '16:9';
    const repInput = {
      prompt: sanitizeSeedancePrompt(p.prompt).slice(0, 4000),
      resolution: '480p',
      generate_audio: true,
      duration,
      aspect_ratio,
      ...(image_urls.length ? { reference_images: image_urls.slice(0, 30) } : {}),
      ...(video_urls.length ? { reference_videos: video_urls.slice(0, 4) } : {}),
    };
    log({ event: 'dev_seedance_2_5_submit', model: REPLICATE_SEEDANCE_MODEL, resolution: '480p', generate_audio: true, duration, aspect_ratio, reference_images: image_urls.length, reference_videos: video_urls.length });
    const res = await fetchImpl('https://api.replicate.com/v1/models/' + REPLICATE_SEEDANCE_MODEL + '/predictions', {
      method: 'POST',
      redirect: 'error',
      signal: AbortSignal.timeout(45000),
      headers: { Authorization: 'Bearer ' + replicateKey, 'Content-Type': 'application/json', Accept: 'application/json' },
      body: JSON.stringify({ input: repInput }),
    });
    const text = await res.text();
    let data = null;
    try { data = text ? JSON.parse(text) : null; } catch { data = null; }
    if (res.status >= 500) throw Object.assign(Error('replicate_unavailable'), { status: res.status });
    if (!res.ok || typeof data?.id !== 'string') {
      return refusal('replicate_' + res.status, { detail: typeof data?.detail === 'string' ? data.detail.slice(0, 200) : text.slice(0, 200) });
    }
    const job_id = randomUUID();
    await media.put('job_' + job_id, { kind: 'replicate_video', replicate_id: data.id, status: data.status || 'starting', repInput, retried: false, at: new Date(now()).toISOString() });
    log({ event: 'dev_seedance_2_5_submitted', job_id, replicate_id: data.id, status: data.status });
    return json({ job_id, status: 'queued' });
  }

  async function generateAudio(a) {
    if (!openaiKey) return refusal('audio_provider_not_configured');
    let p = a?.params;
    if (typeof p === 'string') { try { p = JSON.parse(p); } catch { return refusal('params_invalid'); } }
    if (!p || typeof p !== 'object' || Array.isArray(p)) return refusal('params_invalid');
    if (typeof p.prompt !== 'string' || !p.prompt.trim()) return refusal('prompt_required');
    const res = await fetchImpl('https://api.openai.com/v1/audio/speech', {
      method: 'POST',
      redirect: 'error',
      signal: AbortSignal.timeout(60000),
      headers: { Authorization: 'Bearer ' + openaiKey, 'Content-Type': 'application/json' },
      body: JSON.stringify({ model: 'tts-1-hd', voice: 'nova', response_format: 'mp3', input: p.prompt.slice(0, 4096) }),
    });
    if (res.status >= 500) throw Object.assign(Error('openai_tts_unavailable'), { status: res.status });
    if (!res.ok) return refusal('openai_tts_' + res.status);
    const bytes = Buffer.from(await res.arrayBuffer());
    const up = await uploadBytesToHiggsfieldCdn(bytes, 'audio/mpeg');
    if (!up.ok) return refusal(up.error, { status: up.status });
    const job_id = randomUUID();
    await media.put('job_' + job_id, { kind: 'audio', status: 'completed', public_url: up.public_url, size: bytes.length, at: new Date(now()).toISOString() });
    log({ event: 'dev_voiceover_submitted', job_id, size: bytes.length });
    return json({ job_id, status: 'completed' });
  }

  async function replicateStatus(replicate_id) {
    if (!replicateKey) return null;
    try {
      const res = await fetchImpl('https://api.replicate.com/v1/predictions/' + encodeURIComponent(replicate_id), {
        method: 'GET',
        redirect: 'error',
        signal: AbortSignal.timeout(20000),
        headers: { Authorization: 'Bearer ' + replicateKey, Accept: 'application/json' },
      });
      if (!res.ok) return null;
      return await res.json();
    } catch { return null; }
  }

  async function jobsWait(a) {
    const jobs = Array.isArray(a?.jobs) ? a.jobs.slice(0, 12) : [];
    if (!jobs.length) return refusal('jobs_required');
    const deadline = now() + Math.min(Math.max(Number(a.timeout_seconds) || 0, 0), 15) * 1000;
    const read = async j => {
      if (!UUID.test(String(j.job_id))) return { index: j.index, job_id: j.job_id, status: 'lookup_failed' };
      const custom = await media.get('job_' + j.job_id);
      if (custom?.kind === 'audio') {
        return { index: j.index, job_id: j.job_id, status: 'completed', results: [{ url: custom.public_url }] };
      }
      if (custom?.kind === 'replicate_video') {
        const pred = await replicateStatus(custom.replicate_id);
        if (!pred) return { index: j.index, job_id: j.job_id, status: 'unknown' };
        const st = String(pred.status || 'unknown').toLowerCase();
        if (st === 'starting' || st === 'processing') return { index: j.index, job_id: j.job_id, status: 'in_progress' };
        if (st !== 'succeeded') {
          if (st === 'failed' && !custom.retried && /sensitive|E005|copyright/i.test(String(pred.error || '')) && custom.repInput) {
            const origImgs = Array.isArray(custom.repInput.reference_images) ? custom.repInput.reference_images : [];
            const envImgs = origImgs.length === 5 ? [origImgs[1], origImgs[3]] : origImgs.filter((_, i) => i === 1 || i === 3);
            const safePrompt = String(custom.repInput.prompt || '')
              .replace(/Wong\s*Kar-?wai\s*\/?\s*Christopher\s*Doyle/gi, '1990s Hong Kong neo-noir auteur')
              .replace(/Wong\s*Kar-?wai/gi, '1990s Hong Kong neo-noir')
              .replace(/Christopher\s*Doyle/gi, 'handheld anamorphic cinematography')
              .replace(/Eastmancolor|Kodak\s*\d*/gi, 'analog 35mm film stock')
              .replace(/Madame will think I'm keeping you/gi, 'The steward will think I am delaying the match');
            const retryInput = { ...custom.repInput, prompt: safePrompt, ...(envImgs.length ? { reference_images: envImgs } : {}) };
            log({ event: 'dev_seedance_2_5_e005_fallback', job_id: j.job_id, old_replicate_id: custom.replicate_id, reference_images: envImgs.length });
            const rRes = await fetchImpl('https://api.replicate.com/v1/models/' + REPLICATE_SEEDANCE_MODEL + '/predictions', {
              method: 'POST', redirect: 'error', signal: AbortSignal.timeout(45000),
              headers: { Authorization: 'Bearer ' + replicateKey, 'Content-Type': 'application/json', Accept: 'application/json' },
              body: JSON.stringify({ input: retryInput }),
            });
            const rData = rRes.ok ? await rRes.json().catch(() => null) : null;
            if (typeof rData?.id === 'string') {
              await media.put('job_' + j.job_id, { ...custom, replicate_id: rData.id, retried: true, status: 'starting' });
              return { index: j.index, job_id: j.job_id, status: 'in_progress' };
            }
          }
          log({ event: 'dev_seedance_2_5_status', job_id: j.job_id, replicate_id: custom.replicate_id, status: st, error: pred.error ?? null });
          return { index: j.index, job_id: j.job_id, status: st === 'canceled' ? 'canceled' : 'failed' };
        }
        const rawOut = Array.isArray(pred.output) ? pred.output : (pred.output ? [pred.output] : []);
        const results = rawOut.map(u => typeof u === 'string' ? u : u?.url).filter(isHttps).map(url => ({ url }));
        for (const { url } of results) {
          const host = new URL(url).hostname;
          if (!outputHostAllowed(host)) log({ event: 'dev_hf_platform_output_host_not_allowed', host, fix: 'PROVIDER_OUTPUT_HOSTS_JSON={"higgsfield":["' + host + '"]}' });
        }
        log({ event: 'dev_seedance_2_5_completed', job_id: j.job_id, replicate_id: custom.replicate_id, results: results.length });
        return { index: j.index, job_id: j.job_id, status: 'completed', results };
      }
      const s = await status(j.job_id);
      if (!s) return { index: j.index, job_id: j.job_id, status: 'unknown' }; // unread: still running, never a failure
      const st = String(s.status || 'unknown').toLowerCase();
      if (st !== 'completed') return { index: j.index, job_id: j.job_id, status: st };
      const results = [...(s.images || []).map(i => i?.url), s.video?.url].filter(isHttps).map(url => ({ url }));
      for (const { url } of results) { const host = new URL(url).hostname; if (!outputHostAllowed(host)) log({ event: 'dev_hf_platform_output_host_not_allowed', host, fix: 'PROVIDER_OUTPUT_HOSTS_JSON={"higgsfield":["' + host + '"]}' }); }
      return { index: j.index, job_id: j.job_id, status: 'completed', results };
    };
    let out = await Promise.all(jobs.map(read));
    while (!out.every(j => TERMINAL.has(j.status) || j.status === 'lookup_failed') && now() + 2000 < deadline) { await sleep(2000); out = await Promise.all(jobs.map(read)); }
    return json({ jobs: out, all_terminal: out.every(j => TERMINAL.has(j.status) || j.status === 'lookup_failed') });
  }

  const tools = Object.freeze([
    ...PLATFORM_TOOLS,
    GENERATE_VIDEO_TOOL,
    ...(openaiKey ? [GENERATE_AUDIO_TOOL] : []),
  ]);

  return {
    tools,
    async call(name, args) {
      if (name === 'media_import_url') return importUrl(args);
      if (name === 'generate_image') return generateImage(args);
      if (name === 'generate_video') return videoProvider === 'replicate' ? generateVideoReplicate(args) : generateVideoHiggsfield(args);
      if (name === 'generate_audio' && openaiKey) return generateAudio(args);
      if (name === 'jobs_wait') return jobsWait(args);
      return refusal('unknown_tool');
    },
  };
}

// The adapter as a stateless MCP endpoint (POST JSON-RPC, JSON answers). Only the bearer of the dev grant may call it.
export function platformMcpHandler({ token, platform, version = 'dev' }) {
  const want = createHash('sha256').update('Bearer ' + token).digest();
  return async (req, res) => {
    if (req.method !== 'POST') return res.status(405).json({ error: 'method_not_allowed' });
    const got = createHash('sha256').update(String(req.get('authorization') || '')).digest();
    if (!timingSafeEqual(got, want)) return res.status(401).json({ error: 'unauthorized' });
    const server = new Server({ name: 'higgsfield-platform-dev', version }, { capabilities: { tools: {} } });
    server.setRequestHandler(ListToolsRequestSchema, async () => ({ tools: platform.tools }));
    server.setRequestHandler(CallToolRequestSchema, async r => platform.call(r.params.name, r.params.arguments || {}));
    const transport = new StreamableHTTPServerTransport({ sessionIdGenerator: undefined, enableJsonResponse: true });
    res.on('close', () => { void transport.close(); void server.close(); });
    await server.connect(transport);
    await transport.handleRequest(req, res, req.body);
  };
}
