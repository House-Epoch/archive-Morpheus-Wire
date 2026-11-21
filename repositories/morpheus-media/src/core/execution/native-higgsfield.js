// Morpheus Wire's OWN Higgsfield account, for the native video route (Nik D-20261031-122): when the person connected no Higgsfield of their
// own, Seedance clips are made with the server key HIGGSFIELD_API_KEY ("id:secret", sent as `Authorization: Key <key>` to the Higgsfield
// platform API; Higgsfield's MCP server answers 401 to this key). The platform API is put behind the SAME tool contract the person's MCP
// session speaks (generate_video, media_import_url, jobs_wait), so everything else is the one pipeline: prepare, APPROVE, the queue, the
// input bridge (provider-io.js bridgeInputs), polling, output vetting and ingestion. Only the credential source differs.
//   media_import_url {url, type}   the five-minute signed storage URL is read here, POST {base}/files/generate-upload-url {content_type} and PUT
//                                  to the presigned upload_url (no credentials on that PUT). Returns { media_id: hfp_<32 hex> }.
//   generate_video {params}        POST {base}/bytedance/seedance-2.5/reference-to-video (THE PAID CALL; 5xx / thrown errors are unknown outcomes).
//   jobs_wait {jobs, timeout}      GET {base}/requests/{request_id}/status (free), mapped to Higgsfield's jobs_wait shape.
// The key is only ever sent in the Authorization header; it is never logged or put in an error. Not configured: null.
import { randomUUID } from 'node:crypto';
import sharp from 'sharp';
import { SEEDANCE, SEEDANCE_ASPECTS, SEEDANCE_MAX_SECONDS, providerModelId } from './routes.js';
export { SEEDANCE_ASPECTS };

export const SEEDANCE_ENDPOINT = providerModelId(SEEDANCE, 'higgsfield_endpoint');
export const SEEDANCE_RESOLUTIONS = Object.freeze(['480p', '720p', '1080p', '4k']);
export const SEEDANCE_BITRATES = Object.freeze(['standard', 'high']);
export const UPLOAD_TYPES = Object.freeze(['image/jpeg', 'image/png', 'image/webp', 'image/gif', 'video/mp4', 'audio/mpeg', 'audio/wav']);
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const MEDIA = /^hfp_[0-9a-f]{32}$/;
const TERMINAL = new Set(['completed', 'failed', 'nsfw', 'canceled', 'cancelled']);
const MAX_INPUT_BYTES = 200 * 1024 * 1024;
const MEDIA_TTL_MS = 6 * 60 * 60 * 1000;

// The live Higgsfield tool shapes Morpheus checks (params is "an object or a string"; medias[].{role,value}).
// The text Seedance receives: the job's prompt, cut to the model's 2000-character limit. execution/jobs.js finalPromptOf reads the same function.
export const SEEDANCE_PROMPT_MAX = 2000;
export const seedancePrompt = prompt => String(prompt).slice(0, SEEDANCE_PROMPT_MAX);
const params = { anyOf: [{ type: 'object', additionalProperties: {}, required: ['model'], properties: { model: { type: 'string' }, prompt: { type: 'string' },
  aspect_ratio: { type: 'string' }, resolution: { type: 'string' }, mode: { type: 'string' }, bitrate_mode: { type: 'string' }, generate_audio: { type: 'boolean' },
  duration: { type: 'integer' },
  medias: { type: 'array', items: { type: 'object', properties: { role: { type: 'string' }, value: { type: 'string' } }, required: ['value', 'role'] } } } }, { type: 'string' }] };
export const NATIVE_VIDEO_TOOLS = Object.freeze([
  Object.freeze({ name: 'generate_video', description: 'Video generation via Seedance 2.5 on the Morpheus Wire Higgsfield account (480p, native audio).',
    inputSchema: { type: 'object', required: ['params'], properties: { params } } }),
  Object.freeze({ name: 'media_import_url', description: 'Import an HTTPS URL',
    inputSchema: { type: 'object', required: ['url'], properties: { url: { type: 'string' }, type: { type: 'string', enum: ['auto', 'image', 'video', 'audio'] } } } }),
  Object.freeze({ name: 'jobs_wait', description: 'Long-poll jobs', inputSchema: { type: 'object', required: ['jobs'], properties: { timeout_seconds: { type: 'integer', minimum: 0, maximum: 15 },
    jobs: { type: 'array', minItems: 1, maxItems: 12, items: { type: 'object', required: ['index', 'job_id'], properties: { index: { type: 'integer' }, job_id: { type: 'string' } } } } } } }),
]);

const json = v => ({ content: [{ type: 'text', text: JSON.stringify(v) }] });
const refusal = (code, extra = {}) => ({ isError: true, content: [{ type: 'text', text: JSON.stringify({ error: code, ...extra }) }] });
const isHttps = v => { try { return new URL(v).protocol === 'https:'; } catch { return false; } };

// Imported inputs (hfp_ id -> public_url) are kept in memory for a few hours: an input is imported seconds before its dispatch.
function mediaStore(now) {
  const m = new Map();
  return {
    get(id) { const v = m.get(id); if (v && now() - v.at > MEDIA_TTL_MS) { m.delete(id); return null; } return v ?? null; },
    put(id, value) { m.set(id, { ...value, at: now() }); },
  };
}

/** env: HIGGSFIELD_API_KEY. Returns null when it is not set, else { tools, call(name, args), session() }. */
export function nativeHiggsfield(env, fetchImpl = globalThis.fetch, log = () => {}, { base = 'https://api.higgsfield.ai', now = Date.now, sleep = ms => new Promise(r => setTimeout(r, ms)) } = {}) {
  const key = env.HIGGSFIELD_API_KEY;
  if (!key) return null;
  const media = mediaStore(now);
  async function request(method, path, body, extra = {}) {
    const res = await fetchImpl(base + '/' + path, { method, redirect: 'error', signal: AbortSignal.timeout(30000),
      headers: { Authorization: 'Key ' + key, Accept: 'application/json', ...(body ? { 'Content-Type': 'application/json' } : {}), ...extra }, ...(body ? { body: JSON.stringify(body) } : {}) });
    const text = await res.text();
    let data = null;
    try { data = text ? JSON.parse(text) : null; } catch { data = null; }
    return { status: res.status, ok: res.ok, data };
  }
  const status = async id => {
    try { const r = await request('GET', 'requests/' + id + '/status'); return r.ok && r.data ? r.data : null; }
    catch { return null; }
  };

  async function importUrl(a) {
    let file;
    try {
      const src = await fetchImpl(String(a?.url || ''), { redirect: 'error', signal: AbortSignal.timeout(60000) });
      if (!src.ok) return refusal('import_source_invalid', { status: src.status });
      file = { bytes: Buffer.from(await src.arrayBuffer()), mime: String(src.headers.get('content-type') || '').split(';')[0].trim().toLowerCase() };
    } catch { return refusal('import_source_invalid'); }
    if (file.bytes.length > MAX_INPUT_BYTES) return refusal('import_too_large');
    let content_type = file.mime, bytes = file.bytes;
    if (!UPLOAD_TYPES.includes(content_type)) return refusal('import_type_unsupported', { content_type });
    if (content_type.startsWith('image/')) {
      try {
        const meta = await sharp(bytes).metadata();
        if ((meta.width && meta.width > 2048) || (meta.height && meta.height > 2048) || bytes.length > 8 * 1024 * 1024) {
          bytes = await sharp(bytes).resize(2048, 2048, { fit: 'inside', withoutEnlargement: true }).png().toBuffer();
          content_type = 'image/png';
        }
      } catch { /* an unreadable image is uploaded as it is; the provider refuses what it cannot use */ }
    }
    const made = await request('POST', 'files/generate-upload-url', { content_type });
    if (!made.ok || !isHttps(made.data?.upload_url) || !isHttps(made.data?.public_url)) return refusal('upload_url_failed', { status: made.status });
    const headers = Object.fromEntries(Object.entries(made.data.upload_headers || {}).filter(([k, v]) => typeof v === 'string' && !/^authorization$/i.test(k)));
    const put = await fetchImpl(made.data.upload_url, { method: 'PUT', redirect: 'error', signal: AbortSignal.timeout(60000), headers: { 'Content-Type': content_type, ...headers }, body: bytes });
    await put.body?.cancel?.();
    if (!put.ok) return refusal('upload_failed', { status: put.status });
    const media_id = 'hfp_' + randomUUID().replace(/-/g, '');
    media.put(media_id, { public_url: made.data.public_url, content_type, size: bytes.length });
    log({ event: 'native_higgsfield_import', media_id, content_type, size: bytes.length });
    return json({ media_id, type: a?.type || 'image' });
  }

  // An input value: an imported hfp_ id, or a prior request id of this account (its first result image).
  async function inputUrl(value) {
    if (MEDIA.test(value)) return media.get(value)?.public_url ?? null;
    if (UUID.test(value)) { const s = await status(value); return s?.status === 'completed' && isHttps(s.images?.[0]?.url) ? s.images[0].url : null; }
    return null;
  }

  async function generateVideo(a) {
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
    const res = String(p.resolution || '').toLowerCase();
    const resolution = SEEDANCE_RESOLUTIONS.includes(res) ? res : '480p';
    const br = String(p.bitrate_mode || '').toLowerCase();
    const bitrate_mode = SEEDANCE_BITRATES.includes(br) ? br : 'standard';
    // A prompt over the model's limit is cut here, never silently: the cut is logged and returned on the receipt (jobs.js jobView dispatch_warnings).
    const promptLength = String(p.prompt ?? '').length;
    const warnings = promptLength > SEEDANCE_PROMPT_MAX ? [{ code: 'prompt_truncated', from: promptLength, to: SEEDANCE_PROMPT_MAX }] : [];
    if (warnings.length) log({ event: 'native_higgsfield_prompt_truncated', from: promptLength, to: SEEDANCE_PROMPT_MAX });
    const body = { prompt: seedancePrompt(p.prompt), duration, resolution, aspect_ratio, bitrate_mode, generate_audio: true,
      ...(image_urls.length ? { image_urls: image_urls.slice(0, 30) } : {}), ...(video_urls.length ? { video_urls: video_urls.slice(0, 10) } : {}), ...(audio_urls.length ? { audio_urls: audio_urls.slice(0, 10) } : {}) };
    log({ event: 'native_higgsfield_video_submit', endpoint: SEEDANCE_ENDPOINT, duration, aspect_ratio, image_urls: body.image_urls?.length ?? 0, video_urls: body.video_urls?.length ?? 0, audio_urls: body.audio_urls?.length ?? 0 });
    // THE PAID CALL. A thrown network error or a 5xx is an unknown outcome: the caller records it uncertain and never resubmits.
    const r = await request('POST', SEEDANCE_ENDPOINT, body, { 'Idempotency-Key': randomUUID() });
    if (r.status >= 500) throw Object.assign(Error('higgsfield_unavailable'), { status: r.status });
    if (r.status === 401 || r.status === 403) return refusal('native_provider_auth_failed', { engine: 'higgsfield', status: r.status });
    if (!r.ok) return refusal('higgsfield_' + r.status, { detail: typeof r.data?.detail === 'string' ? r.data.detail.slice(0, 200) : null });
    const id = r.data?.request_id;
    if (typeof id !== 'string' || !UUID.test(id)) throw Error('higgsfield_receipt_unrecognized');
    log({ event: 'native_higgsfield_video_submitted', request_id: id });
    return json({ job_id: id, status: r.data.status || 'queued', ...(warnings.length ? { warnings } : {}) });
  }

  async function jobsWait(a) {
    const jobs = Array.isArray(a?.jobs) ? a.jobs.slice(0, 12) : [];
    if (!jobs.length) return refusal('jobs_required');
    const deadline = now() + Math.min(Math.max(Number(a.timeout_seconds) || 0, 0), 15) * 1000;
    const read = async j => {
      if (!UUID.test(String(j.job_id))) return { index: j.index, job_id: j.job_id, status: 'lookup_failed' };
      const s = await status(j.job_id);
      if (!s) return { index: j.index, job_id: j.job_id, status: 'unknown' }; // unread: still running, never a failure
      const st = String(s.status || 'unknown').toLowerCase();
      if (st !== 'completed') return { index: j.index, job_id: j.job_id, status: st };
      return { index: j.index, job_id: j.job_id, status: 'completed', results: [...(s.images || []).map(i => i?.url), s.video?.url].filter(isHttps).map(url => ({ url })) };
    };
    let out = await Promise.all(jobs.map(read));
    while (!out.every(j => TERMINAL.has(j.status) || j.status === 'lookup_failed') && now() + 2000 < deadline) { await sleep(2000); out = await Promise.all(jobs.map(read)); }
    return json({ jobs: out, all_terminal: out.every(j => TERMINAL.has(j.status) || j.status === 'lookup_failed') });
  }

  const call = async (name, args) => {
    if (name === 'media_import_url') return importUrl(args);
    if (name === 'generate_video') return generateVideo(args);
    if (name === 'jobs_wait') return jobsWait(args);
    return refusal('unknown_tool');
  };
  // The shape execution reads (provider-session.js withProviderSession): tools() and call(name, args).
  return { tools: NATIVE_VIDEO_TOOLS, call, session: () => ({ tools: async () => NATIVE_VIDEO_TOOLS, call }) };
}
