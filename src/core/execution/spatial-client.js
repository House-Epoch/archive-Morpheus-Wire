// SpatialLang over its API: stateless jobs loaded from a bundle we store, tools, and the files a render makes.
// Null with no SPATIAL_URL, so nothing changes for anyone until it is set. The token is optional until the
// service has auth. Renders run on one server with no queue of its own, so they wait here for a free slot.

const QUICK_MS = 120000;
const RENDER_MS = 3600000;
const ATTEMPTS = 4;
const RENDER_TOOLS = new Set(['spatial_camera_shots', 'spatial_scene_snapshots', 'spatial_scene_video', 'spatial_preview', 'spatial_render']);

// The server's own browser falling over under load is not the writer's mistake, so it is retried like a network failure
const SERVER_STRAIN = /headless browser|net::ERR|Target closed|Protocol error/i;
const scrub = (text) => String(text).replace(/([?&]token=)[^&\s)]+/g, '$1[hidden]');
const unavailable = (detail) => Object.assign(new Error(`spatial_unavailable: ${detail}`), { code: 'spatial_unavailable' });
const encodePath = (rel) => rel.split('/').map(encodeURIComponent).join('/');

export function spatialClient(env, fetchImpl = globalThis.fetch, log = () => {}, { sleep = (ms) => new Promise((r) => setTimeout(r, ms)) } = {}) {
  const base = String(env.SPATIAL_URL || '').replace(/\/+$/, '');
  if (!base) return null;
  const headers = env.SPATIAL_TOKEN ? { authorization: `Bearer ${env.SPATIAL_TOKEN}` } : {};
  const cap = Math.max(1, Number(env.SPATIAL_RENDER_CAP) || 3);
  let rendering = 0;
  const waiting = [];

  const slot = async () => {
    if (rendering >= cap) await new Promise((r) => waiting.push(r));
    else rendering++;
    return () => {
      const next = waiting.shift();
      if (next) next();
      else rendering--;
    };
  };

  // Network failures and 5xx or 429 answers pass, so they are retried. Any other answer is the service speaking.
  const request = async (path, init, timeoutMs, what) => {
    let last = 'no attempt';
    for (let attempt = 1; attempt <= ATTEMPTS; attempt++) {
      try {
        const r = await fetchImpl(`${base}${path}`, { ...init, headers: { ...headers, ...init.headers }, signal: AbortSignal.timeout(timeoutMs) });
        if (r.status < 500 && r.status !== 429) return r;
        last = `status ${r.status}`;
      } catch (e) {
        last = e?.name === 'TimeoutError' ? 'timeout' : 'network';
      }
      log({ event: 'spatial_retry', what, attempt, reason: last });
      if (attempt < ATTEMPTS) await sleep(2000 * attempt);
    }
    throw unavailable(`${what}: ${last}`);
  };

  const post = async (body, timeoutMs, what) => {
    const r = await request('/api/jobs', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) }, timeoutMs, what);
    const data = await r.json().catch(() => null);
    if (!data) throw unavailable(`${what}: unreadable answer`);
    return data;
  };

  return {
    renderCap: cap,

    async create(bundle) {
      const data = await post({ action: 'create', ...(bundle ? { bundle } : {}) }, QUICK_MS, 'create');
      if (!data.ok) throw unavailable(`create: ${data.error ?? 'refused'}`);
      return data.jobId;
    },

    // What the service refuses comes back as { error } for the writer to read and fix.
    async tool(jobId, name, args = {}) {
      const render = RENDER_TOOLS.has(name);
      const done = render ? await slot() : null;
      try {
        let data;
        for (let attempt = 1; ; attempt++) {
          data = await post({ action: 'edit', jobId, operations: [{ tool: name, args }] }, render ? RENDER_MS : QUICK_MS, name);
          if (data.ok || !SERVER_STRAIN.test(String(data.error))) break;
          log({ event: 'spatial_retry', what: name, attempt, reason: 'server_strain' });
          if (attempt >= ATTEMPTS) throw unavailable(`${name}: ${scrub(data.error)}`);
          await sleep(5000 * attempt);
        }
        if (!data.ok) return { error: scrub(data.error ?? 'refused'), text: '', images: [] };
        const content = data.results?.[0]?.content ?? [];
        return {
          text: content.filter((c) => c.type === 'text').map((c) => c.text).join('\n'),
          images: content.filter((c) => c.type === 'image').map((c) => Buffer.from(c.data, 'base64')),
        };
      } finally {
        done?.();
      }
    },

    async files(jobId, prefix = '') {
      const query = prefix ? `?prefix=${encodeURIComponent(prefix)}` : '';
      const r = await request(`/api/jobs/${encodeURIComponent(jobId)}/files${query}`, { method: 'GET' }, QUICK_MS, 'files');
      const data = await r.json().catch(() => null);
      if (!r.ok || !data?.ok) throw unavailable(`files: ${data?.error ?? r.status}`);
      return data.files;
    },

    async file(jobId, rel) {
      const r = await request(`/api/jobs/${encodeURIComponent(jobId)}/files/${encodePath(rel)}`, { method: 'GET' }, RENDER_MS, 'file');
      if (!r.ok) throw unavailable(`file ${rel}: ${r.status}`);
      return { bytes: Buffer.from(await r.arrayBuffer()), mimeType: String(r.headers.get('content-type') || 'application/octet-stream').split(';')[0] };
    },

    async bundle(jobId) {
      const r = await request(`/api/jobs/${encodeURIComponent(jobId)}`, { method: 'GET' }, QUICK_MS, 'bundle');
      const data = await r.json().catch(() => null);
      if (!r.ok || !data?.bundle) throw unavailable(`bundle: ${data?.error ?? r.status}`);
      return data.bundle;
    },

    async remove(jobId) {
      await request(`/api/jobs/${encodeURIComponent(jobId)}`, { method: 'DELETE' }, QUICK_MS, 'remove');
    },
  };
}

// A project paints from worlds when the service has both ends and the project is on its list.
export const worldsOn = (ctx, project_id) => Boolean(ctx.spatial && ctx.worldWriter && (!ctx.worldProjects || ctx.worldProjects.has(project_id)));
