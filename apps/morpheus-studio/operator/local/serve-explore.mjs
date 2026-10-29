// Local Studio example pictures ("explore") without OpenAI or Replicate keys: the cloud route makes them with the person's Morpheus bearer.
//   POST {origin}/studio-api/serve/explore-images, Authorization: Bearer <token>, JSON { project, prompts: [...] } (at most six prompts, four references each).
//   createServeExplore({ origin, token, store, saveToProject, log, fetchImpl, timeoutMs }) -> async ({ person, project, prompts }) => [{ id, url, prompt, label, subject?, iteration_of? }]
//     token()                  -> string | null (the person's bearer; a rejected connection throws status 401)
//     store                    -> the explore store (createFileExploreStore, explore-images.mjs); each PNG is saved under the SAME id the cloud gave,
//                                so GET /studio-api/explore/:id, exploreBytes and exploreMedia keep working.
//     saveToProject({ project, kind, name, png, id }) -> optional; the project folder copy (best effort: a failure is logged, never fatal).
//   Same return shape as makeExploreImages, so the chat tools do not change. A prompt may carry a local-only `kind`
//   ('cover' | 'cast' | 'locations' | 'props' | 'storyboard'); it is never sent to the cloud.
//   Errors carry .code: explore_not_connected | explore_unreachable | explore_unavailable | explore_failed. Tokens never appear in errors or logs.
//   The cloud route is stateless: it returns each picture's bytes inline and keeps nothing. The explore id is served only by the
//   LOCAL GET /studio-api/explore/:id (never a cloud GET by id). Usage and cost stay LOCAL: the per-image `usd` the cloud reports is
//   passed to store.save and written to the local cost.log (plus the best-effort local FILE_DIR mirror); output_tokens is not reported (null).
const MAX_PROMPTS = 6;
const MAX_REFS = 4;
const KINDS = ['cover', 'cast', 'locations', 'props', 'storyboard'];
const ID = /^ex_[0-9a-f]{12}$/;
const ENDPOINT = '/studio-api/serve/explore-images';
const NOT_CONNECTED = 'Connect Morpheus to make pictures.';
const REJECTED = 'Morpheus did not accept this connection. Reconnect Morpheus to make pictures.';
const UNREACHABLE = "The Morpheus picture service can't be reached right now.";
const UNAVAILABLE = 'Image examples are not available right now.';
const FAILED = 'The image could not be made.';
const DEFAULT_TIMEOUT_MS = 120000;
const defaultLog = line => console.log(JSON.stringify(line));

const explore = (code, message) => Object.assign(new Error(message), { code });

// The cloud's error names first (contract), then the HTTP status.
const CODE_BY_ERROR = {
  invalid_token: 'explore_not_connected', insufficient_scope: 'explore_not_connected', invalid_audience: 'explore_not_connected',
  invalid_request: 'explore_failed', explore_failed: 'explore_failed', explore_unavailable: 'explore_unavailable',
  auth_unavailable: 'explore_unreachable', local_serve_unavailable: 'explore_unreachable',
};
function failureOf(status, error) {
  const code = CODE_BY_ERROR[error] ?? (status === 401 || status === 403 ? 'explore_not_connected'
    : status >= 500 ? 'explore_unreachable' : 'explore_failed');
  const message = code === 'explore_not_connected' ? REJECTED : code === 'explore_unreachable' ? UNREACHABLE
    : code === 'explore_unavailable' ? UNAVAILABLE : FAILED;
  return explore(code, message);
}

// A reference picture: { bytes, mime_type? } (or { bytes, type } as the chat tools send it) -> the cloud's { mime_type, data_base64 }.
const toRefs = list => (Array.isArray(list) ? list : [])
  .filter(r => r?.bytes?.length)
  .slice(0, MAX_REFS)
  .map(r => ({ mime_type: r.mime_type || r.type || 'image/png', data_base64: Buffer.from(r.bytes).toString('base64') }));

// Only the fields the cloud contract names; kind (local-only) and anything else never leave this machine.
const wireOf = p => {
  const references = toRefs(p.references);
  return {
    label: String(p.label ?? ''),
    prompt: String(p.prompt ?? ''),
    ...(p.size ? { size: p.size } : {}),
    ...(p.first_base !== undefined ? { first_base: Boolean(p.first_base) } : {}),
    ...(typeof p.subject === 'string' && p.subject ? { subject: p.subject } : {}),
    ...(typeof p.iteration_of === 'string' && p.iteration_of ? { iteration_of: p.iteration_of } : {}),
    ...(references.length ? { references } : {}),
  };
};

// Folder kind: the caller's kind when it is one of the five, else a cover for a look/cover/style picture, else exports.
const kindOf = (sent, label, subject) => {
  if (KINDS.includes(sent?.kind)) return sent.kind;
  return /cover|look|style/i.test(`${label ?? ''} ${subject ?? ''}`) ? 'cover' : 'exports';
};
const slugOf = s => String(s ?? '').normalize('NFKD').replace(/[̀-ͯ]/g, '').toLowerCase()
  .replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 60).replace(/-+$/, '');
// Readable file name: subject (else label, else 'image'), then the explore id: julie-night-ex-0123456789ab.png
const nameOf = (rec, id) => `${slugOf(rec.subject) || slugOf(rec.label) || 'image'}-${id.replace(/_/g, '-')}.png`;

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

    // The bearer: none, or a connector refusal (401 connector_not_connected), is "not connected"; any other failure reads the same as unreachable.
    let bearer;
    try {
      bearer = await token();
    } catch (error) {
      if (error?.status === 401 || error?.message === 'connector_not_connected') bearer = null;
      else throw explore('explore_unreachable', UNREACHABLE);
    }
    if (!bearer) throw explore('explore_not_connected', NOT_CONNECTED);

    let res;
    try {
      res = await fetchImpl(base + ENDPOINT, {
        method: 'POST',
        headers: { Authorization: 'Bearer ' + bearer, 'Content-Type': 'application/json', Accept: 'application/json' },
        body: JSON.stringify({ project, prompts: asked.map(wireOf) }),
        signal: AbortSignal.timeout(timeoutMs),
      });
    } catch {
      throw explore('explore_unreachable', UNREACHABLE);
    }
    const data = await res.json().catch(() => null);
    if (!res.ok) throw failureOf(res.status, data?.error);

    const images = Array.isArray(data?.images) ? data.images : [];
    if (!images.length) throw explore('explore_failed', FAILED);
    // Every picture is checked before any is saved: an id the explore route cannot serve, or a picture that is not a PNG, fails the call.
    const decoded = images.map(img => {
      const png = typeof img?.data_base64 === 'string' && img.data_base64 ? Buffer.from(img.data_base64, 'base64') : null;
      if (!png?.length || img.mime_type !== 'image/png' || !ID.test(String(img.id ?? ''))) throw explore('explore_failed', FAILED);
      return { img, png };
    });

    const out = [];
    for (const [i, { img, png }] of decoded.entries()) {
      const sent = asked.find(p => String(p.label ?? '') === String(img.label ?? '')) ?? asked[i] ?? asked.at(-1);
      const subject = typeof img.subject === 'string' && img.subject ? img.subject : (typeof sent?.subject === 'string' ? sent.subject : '');
      const iteration_of = typeof img.iteration_of === 'string' && img.iteration_of ? img.iteration_of : (typeof sent?.iteration_of === 'string' ? sent.iteration_of : '');
      const rec = {
        label: String(img.label ?? sent?.label ?? ''),
        prompt: String(img.prompt ?? sent?.prompt ?? ''),
        subject,
      };
      // The cloud's per-image usd: a finite number is kept, anything else (missing, string, null, NaN) becomes null.
      const usd = typeof img.usd === 'number' && Number.isFinite(img.usd) ? img.usd : null;
      try {
        await store.save({ person, project, id: img.id, label: rec.label, prompt: rec.prompt, png, outputTokens: null, usd });
      } catch {
        throw explore('explore_failed', FAILED);
      }
      if (saveToProject) {
        try {
          await saveToProject({ project, kind: kindOf(sent, rec.label, subject), name: nameOf(rec, img.id), png, id: img.id });
        } catch (error) {
          log({ explore_save: 'fail', project, id: img.id, error: String(error?.message ?? error).slice(0, 200) });
        }
      }
      out.push({
        id: img.id,
        url: '/studio-api/explore/' + img.id,
        prompt: rec.prompt,
        label: rec.label,
        ...(subject ? { subject } : {}),
        ...(iteration_of ? { iteration_of } : {}),
      });
    }
    return out;
  };
}
