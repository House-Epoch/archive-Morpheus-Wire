// Local Studio example pictures ("explore") without OpenAI or Replicate keys (D14). The poured makeExploreImages (explore-images.mjs)
// makes the pictures unchanged; its OpenAI and Replicate calls go through the cloud provider proxy with the person's Morpheus bearer (provider-proxy.mjs).
//   createServeExplore({ origin, token, store, saveToProject, log, fetchImpl, timeoutMs }) -> async ({ person, project, prompts }) => [{ id, url, prompt, label, subject?, iteration_of? }]
//     origin              -> the cloud origin (STUDIO_SERVE_ORIGIN or the homepage); calls go to {origin}/studio-api/serve/<provider>/...
//     token({ refresh? }) -> string | null (the person's bearer; a refused connector throws status 401 or connector_not_connected)
//     store               -> the explore store (createFileExploreStore, explore-images.mjs). Each PNG is saved under the id made here.
//     saveToProject({ project, kind, name, png, id }) -> optional; the project folder copy (best effort: a failure is logged, never fatal).
//     fetchImpl           -> the transport to the cloud (default fetch); timeoutMs bounds each request.
//   A prompt may carry a local-only `kind` ('cover' | 'cast' | 'locations' | 'props' | 'storyboard'); it is never sent anywhere.
//   Errors carry .code: explore_not_connected | explore_unreachable | explore_unavailable | explore_failed. Tokens never appear in errors or logs.
//   Usage and cost stay LOCAL: the usd the poured code computes per image goes to store.save, the local cost.log (and the FILE_DIR mirror).
//   The explore id is served only by the LOCAL GET /studio-api/explore/:id.
// Re-exports the forwarder: server.mjs spreads this module into `local`, so the forwarder is reachable there without a second import.
import { makeExploreImages } from '../explore-images.mjs';
import { providerFetch } from './provider-proxy.mjs';
export { providerFetch, startProviderLoopback, ProviderProxyError } from './provider-proxy.mjs';

const MAX_PROMPTS = 6;
const KINDS = ['cover', 'cast', 'locations', 'props', 'storyboard'];
// makeExploreImages wants a non-empty key for each provider. The real credentials are the cloud's; this stand-in only lets the poured code take its normal path.
const VIA_PROXY = 'via-proxy';
const NOT_CONNECTED = 'Connect Morpheus to make pictures.';
const REJECTED = 'Morpheus did not accept this connection. Reconnect Morpheus to make pictures.';
const UNREACHABLE = "The Morpheus picture service can't be reached right now.";
const UNAVAILABLE = 'Image examples are not available right now.';
const FAILED = 'The image could not be made.';
const MESSAGE = {
  explore_not_connected: REJECTED,
  explore_unreachable: UNREACHABLE,
  explore_unavailable: UNAVAILABLE,
  explore_failed: FAILED,
};
const DEFAULT_TIMEOUT_MS = 120000;
const defaultLog = line => console.log(JSON.stringify(line));

const explore = (code, message) => Object.assign(new Error(message), { code });

// Folder kind: the caller's kind when it is one of the five, else a cover for a look/cover/style picture, else exports.
const kindOf = (sent, label, subject) => {
  if (KINDS.includes(sent?.kind)) return sent.kind;
  return /cover|look|style/i.test(`${label ?? ''} ${subject ?? ''}`) ? 'cover' : 'exports';
};
const slugOf = s => String(s ?? '').normalize('NFKD').replace(/[̀-ͯ]/g, '').toLowerCase()
  .replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 60).replace(/-+$/, '');
// Readable file name: subject (else label, else 'image'), then the explore id: julie-night-ex-0123456789ab.png
const nameOf = (rec, id) => `${slugOf(rec.subject) || slugOf(rec.label) || 'image'}-${id.replace(/_/g, '-')}.png`;

// The bearer: none, or a refused connector (401 / connector_not_connected), is null. Any other failure reads the same as unreachable.
async function readBearer(read) {
  try {
    return (await read()) || null;
  } catch (error) {
    if (error?.status === 401 || error?.message === 'connector_not_connected') return null;
    throw explore('explore_unreachable', UNREACHABLE);
  }
}

// The error name of a refused answer: { error: 'name' } from the cloud, or OpenAI's { error: { code } }. Read from a clone, so the poured
// code still gets the body. A successful answer is not read here.
async function refusedAs(res) {
  if (res.ok || typeof res.clone !== 'function') return null;
  const data = await res.clone().json().catch(() => null);
  const name = typeof data?.error === 'string' ? data.error : data?.error?.code;
  return typeof name === 'string' ? name : null;
}

// The code for a call that threw. The poured code reports a failed request as a bare explore_failed, so the first transport failure
// (the forwarder's error) decides it then. A status the cloud answered with decides it otherwise.
function codeFor(error, transport, unavailable) {
  if (error?.status === 401 || error?.status === 403) return 'explore_not_connected';
  if (unavailable || error?.code === 'explore_unavailable' || error?.reason === 'provider_unavailable') return 'explore_unavailable';
  if (transport && error?.status === undefined) {
    return transport.code === 'not_connected' || transport.code === 'explore_not_connected' ? 'explore_not_connected' : 'explore_unreachable';
  }
  if (error?.status >= 500) return 'explore_unreachable';
  return 'explore_failed';
}

export function createServeExplore({
  origin, token, store, saveToProject = null, log = defaultLog, fetchImpl = fetch, timeoutMs = DEFAULT_TIMEOUT_MS,
} = {}) {
  const base = String(origin ?? '').replace(/\/+$/, '');
  if (!base) throw new Error('serve_origin_required');
  if (typeof token !== 'function') throw new Error('serve_token_required');
  if (!store || typeof store.save !== 'function') throw new Error('serve_store_required');

  return async function serveExplore({ person, project, prompts } = {}) {
    if (!Array.isArray(prompts) || prompts.length < 1) throw explore('explore_failed', 'No options were given.');
    const asked = prompts.slice(0, MAX_PROMPTS);

    const bearer = await readBearer(token);
    if (!bearer) throw explore('explore_not_connected', NOT_CONNECTED);
    // A 401 from the cloud asks for one fresh bearer; a refusal of that refresh is a rejected connection.
    const tokenFor = async ({ refresh = false } = {}) => {
      if (!refresh) return bearer;
      const again = await readBearer(() => token({ refresh: true }));
      if (!again) throw explore('explore_not_connected', REJECTED);
      return again;
    };

    // Each cloud request gets the per-request timeout. The first transport failure of the call is kept for its code, and a cloud
    // answer that names provider_unavailable is noted for the same reason.
    let transport = null;
    let unavailable = false;
    const proxied = providerFetch({
      serveOrigin: base,
      tokenFor,
      fetchImpl: (url, init = {}) => fetchImpl(url, { ...init, signal: init.signal ?? AbortSignal.timeout(timeoutMs) }),
    });
    const transportFetch = async (url, init) => {
      let res;
      try {
        res = await proxied(url, init);
      } catch (error) {
        transport ??= error;
        throw error;
      }
      const refused = await refusedAs(res);
      if (refused === 'provider_unavailable') unavailable = true;
      // If the cloud proxy has not yet added z-image-turbo / nano-banana-2.1 to LOCAL_SERVE_REPLICATE_MODELS
      // and rejects the model path with 403 not_allowed, fall back to the allow-listed prunaai/p-image route.
      if (res.status === 403 && refused === 'not_allowed' && typeof url === 'string' &&
          /\/v1\/models\/(?:prunaai\/z-image-turbo|google\/nano-banana-2\.1)\/predictions$/.test(url)) {
        const fallbackUrl = url.replace(/\/v1\/models\/(?:prunaai\/z-image-turbo|google\/nano-banana-2\.1)\/predictions$/, '/v1/models/prunaai/p-image/predictions');
        let fallbackInit = init;
        try {
          const parsed = JSON.parse(init?.body ?? '{}');
          if (parsed?.input && typeof parsed.input.prompt === 'string') {
            const w = Number(parsed.input.width) || 0;
            const h = Number(parsed.input.height) || 0;
            const rawRatio = String(parsed.input.aspect_ratio || '');
            const aspect_ratio = (rawRatio === '9:16' || rawRatio === '2:3' || (w > 0 && h > w)) ? '9:16'
              : (rawRatio === '16:9' || rawRatio === '3:2' || (w > h && h > 0)) ? '16:9'
              : '1:1';
            fallbackInit = { ...init, body: JSON.stringify({ input: { prompt: parsed.input.prompt, aspect_ratio } }) };
          }
        } catch { /* keep init as-is if body is not JSON */ }
        try {
          const retryRes = await proxied(fallbackUrl, fallbackInit);
          if (await refusedAs(retryRes) === 'provider_unavailable') unavailable = true;
          return retryRes;
        } catch (error) {
          transport ??= error;
          throw error;
        }
      }
      return res;
    };

    // Each picture is saved under the id made here, then copied to its project folder (best effort, as before).
    const saving = {
      save: async record => {
        await store.save(record);
        if (!saveToProject) return;
        const sent = asked.find(p => String(p.label ?? '') === String(record.label ?? '')) ?? null;
        const subject = typeof sent?.subject === 'string' ? sent.subject : '';
        try {
          await saveToProject({
            project: record.project,
            kind: kindOf(sent, record.label, subject),
            name: nameOf({ subject, label: record.label }, record.id),
            png: record.png,
            id: record.id,
          });
        } catch (error) {
          log({ explore_save: 'fail', project: record.project, id: record.id, error: String(error?.message ?? error).slice(0, 200) });
        }
      },
    };

    let made;
    try {
      made = await makeExploreImages({
        person, project, prompts: asked, key: VIA_PROXY, replicateToken: VIA_PROXY, fetchImpl: transportFetch, store: saving,
      });
    } catch (error) {
      const code = codeFor(error, transport, unavailable);
      throw explore(code, MESSAGE[code]);
    }
    return made.map(img => ({
      id: img.id,
      url: img.url,
      prompt: img.prompt,
      label: String(img.label ?? ''),
      ...(typeof img.subject === 'string' && img.subject ? { subject: img.subject } : {}),
      ...(typeof img.iteration_of === 'string' && img.iteration_of ? { iteration_of: img.iteration_of } : {}),
    }));
  };
}
