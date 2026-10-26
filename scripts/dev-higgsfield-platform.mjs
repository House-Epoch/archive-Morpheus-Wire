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
//                                 (THE PAID CALL). Every image route goes to this one endpoint (GPT Image 2.5 Flare): the route's
//                                 model is not available on this path and is logged as substituted. resolution 4k/2k -> 2k,
//                                 1k -> 1k; quality from params, else DEV_HF_FLARE_QUALITY (default medium). Returns
//                                 { job_id: <request_id> }, the receipt Morpheus records.
//   jobs_wait {jobs, timeout_seconds}  GET {base}/requests/{request_id}/status (free), mapped to Higgsfield's jobs_wait shape.
// No video or audio tool is offered: those routes are refused at prepare (provider_tool_not_found), before any spend.
// Never retries a submission. A definite refusal (HTTP 4xx) is an isError result (nothing was made); a network error or
// 5xx on submit is thrown, so Morpheus records an unknown outcome and never resubmits. The key is never logged or returned.
import { randomUUID, createHash, timingSafeEqual } from 'node:crypto';
import { existsSync } from 'node:fs';
import { readFile, rename, writeFile } from 'node:fs/promises';
import { Server } from '@modelcontextprotocol/sdk/server/index.js';
import { StreamableHTTPServerTransport } from '@modelcontextprotocol/sdk/server/streamableHttp.js';
import { CallToolRequestSchema, ListToolsRequestSchema } from '@modelcontextprotocol/sdk/types.js';

export const PLATFORM_AS = 'dev-local:higgsfield_platform';
export const PLATFORM_PATH = '/dev/higgsfield-platform/mcp';
export const FLARE_ENDPOINT = 'marketing-studio/image/flare';
export const FLARE_ASPECTS = Object.freeze(['auto', '1:1', '3:2', '2:3', '4:3', '3:4', '16:9', '9:16', '21:9']);
export const UPLOAD_TYPES = Object.freeze(['image/jpeg', 'image/png', 'image/webp', 'image/gif']);
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const MEDIA = /^hfp_[0-9a-f]{32}$/;
const TERMINAL = new Set(['completed', 'failed', 'nsfw', 'canceled', 'cancelled']);

// The live Higgsfield tool shapes Morpheus checks (params is "an object or a string"; medias[].{role,value}).
const params = { anyOf: [{ type: 'object', additionalProperties: {}, required: ['model'], properties: { model: { type: 'string' }, prompt: { type: 'string' },
  aspect_ratio: { type: 'string' }, resolution: { type: 'string' }, quality: { type: 'string' },
  medias: { type: 'array', items: { type: 'object', properties: { role: { type: 'string' }, value: { type: 'string' } }, required: ['value', 'role'] } } } }, { type: 'string' }] };
export const PLATFORM_TOOLS = Object.freeze([
  { name: 'generate_image', description: 'Image generation on the Higgsfield platform API (dev-local adapter: GPT Image 2.5 Flare).', inputSchema: { type: 'object', required: ['params'], properties: { params } } },
  { name: 'media_import_url', description: 'Import an HTTPS URL', inputSchema: { type: 'object', required: ['url'], properties: { url: { type: 'string' }, type: { type: 'string', enum: ['auto', 'image', 'video', 'audio'] } } } },
  { name: 'jobs_wait', description: 'Long-poll jobs', inputSchema: { type: 'object', required: ['jobs'], properties: { timeout_seconds: { type: 'integer', minimum: 0, maximum: 15 },
    jobs: { type: 'array', minItems: 1, maxItems: 12, items: { type: 'object', required: ['index', 'job_id'], properties: { index: { type: 'integer' }, job_id: { type: 'string' } } } } } } },
]);

const json = v => ({ content: [{ type: 'text', text: JSON.stringify(v) }] });
const refusal = (code, extra = {}) => ({ isError: true, content: [{ type: 'text', text: JSON.stringify({ error: code, ...extra }) }] });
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
export function higgsfieldPlatform({ key, fetchImpl = fetch, base = 'https://api.higgsfield.ai', readInput, media = memoryMediaStore(), log = () => {},
  quality = 'medium', outputHostAllowed = () => true, sleep = ms => new Promise(r => setTimeout(r, ms)), now = Date.now } = {}) {
  if (!key) throw Error('higgsfieldPlatform: key required');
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

  async function importUrl(a) {
    let file;
    try { file = await readInput(String(a?.url || '')); } catch (error) { return refusal('import_source_invalid', { reason: error.message }); }
    const content_type = String(file.mime || '').toLowerCase();
    if (!UPLOAD_TYPES.includes(content_type)) return refusal('import_type_unsupported', { content_type });
    const made = await request('POST', 'files/generate-upload-url', { content_type });
    if (!made.ok || !isHttps(made.data?.upload_url) || !isHttps(made.data?.public_url)) return refusal('upload_url_failed', { status: made.status });
    // The presigned storage URL gets only the headers it asks for, never the Higgsfield key.
    const headers = Object.fromEntries(Object.entries(made.data.upload_headers || {}).filter(([k, v]) => typeof v === 'string' && !/^authorization$/i.test(k)));
    const put = await fetchImpl(made.data.upload_url, { method: 'PUT', redirect: 'error', signal: AbortSignal.timeout(60000),
      headers: { 'Content-Type': content_type, ...headers }, body: file.bytes });
    await put.body?.cancel?.();
    if (!put.ok) return refusal('upload_failed', { status: put.status });
    const media_id = 'hfp_' + randomUUID().replace(/-/g, '');
    await media.put(media_id, { public_url: made.data.public_url, content_type, size: file.bytes.length, at: new Date(now()).toISOString() });
    log({ event: 'dev_hf_platform_import', media_id, content_type, size: file.bytes.length });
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
      const results = (s.images || []).map(i => i?.url).filter(isHttps).map(url => ({ url }));
      for (const { url } of results) { const host = new URL(url).hostname; if (!outputHostAllowed(host)) log({ event: 'dev_hf_platform_output_host_not_allowed', host, fix: 'PROVIDER_OUTPUT_HOSTS_JSON={"higgsfield":["' + host + '"]}' }); }
      return { index: j.index, job_id: j.job_id, status: 'completed', results };
    };
    let out = await Promise.all(jobs.map(read));
    while (!out.every(j => TERMINAL.has(j.status) || j.status === 'lookup_failed') && now() + 2000 < deadline) { await sleep(2000); out = await Promise.all(jobs.map(read)); }
    return json({ jobs: out, all_terminal: out.every(j => TERMINAL.has(j.status) || j.status === 'lookup_failed') });
  }

  return {
    tools: PLATFORM_TOOLS,
    async call(name, args) {
      if (name === 'media_import_url') return importUrl(args);
      if (name === 'generate_image') return generateImage(args);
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
