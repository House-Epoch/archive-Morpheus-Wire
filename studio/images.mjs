// Studio image generation. Billed by the person's saved payer: the dev wallet, on the Studio's business key (held, then settled;
// GPT Image 2.5 Flare, the only image endpoint the business key's platform API documents), or the person's own Higgsfield account
// through Morpheus Wire's provider JOB path (no wallet debit, no business key; Nano Banana 2.1 at high thinking, HF_IMAGE_PARAMS).
// See payerRoute in higgsfield.mjs.
// Higgsfield job path (lead ruling): request freezes the job with prepare_provider_job (no spend); the person's Approve press
// runs execute_provider_job; then the job is polled with collect/read_provider_job until ingested; the stored media is
// downloaded from get_media_delivery and kept as the image. Decline cancels the frozen job (cancel_provider_job).
//   request(user, opts) -> view          creates an 'awaiting_approval' record with the payer shown on its card; holds and submits nothing
//   get(user, id) -> view, decline(user, id) -> view, approve(user, id, { person }) -> view (job runs in the background)
//   jobOf(id) -> Promise | null, filePath(user, id) -> { path, contentType } | { bytes, contentType }
//   sendImageFile(res, file) -> Promise  streams a filePath() result (path or bytes); dotfiles allowed because file storage lives under <repo>/.data
// Records and bytes go through a store: createFileImageStore(dir) here, the Supabase one in db/money.mjs.
// Views never include hold ids, provider request ids or file paths.
import { randomUUID } from 'node:crypto';
import { mkdir, readFile, rename, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { FLARE_ENDPOINT, payerRoute } from './higgsfield.mjs';
import { imageGate } from './image-gate.mjs';

export function sendImageFile(res, file) {
  res.set({ 'Cache-Control': 'private, no-store', 'Content-Type': file.contentType || 'application/octet-stream', 'X-Content-Type-Options': 'nosniff' });
  if (file.bytes) { res.send(file.bytes); return Promise.resolve(); }
  return new Promise((resolve, reject) => {
    res.sendFile(file.path, { dotfiles: 'allow' }, err => {
      if (!err) return resolve();
      if (res.headersSent) return resolve();
      reject(Object.assign(new Error('not_found'), { status: 404 }));
    });
  });
}

const USER = /^[A-Za-z0-9_-]{1,80}$/;
const IMAGE_ID = /^img_[0-9a-f]{32}$/;
const MEDIA_ID = /^media_[0-9a-f]{32}$/;
const NODE = /^[A-Za-z0-9_.:-]{1,160}$/;
const ASPECTS = ['auto', '1:1', '3:2', '2:3', '4:3', '3:4', '16:9', '9:16', '21:9'];
const EXT = { 'image/png': '.png', 'image/jpeg': '.jpg', 'image/webp': '.webp' };
const MAX_BYTES = 25 * 1024 * 1024;
const TERMINAL = ['completed', 'failed', 'nsfw', 'canceled'];

const fail = (status, message) => Object.assign(new Error(message), { status });
const bad = message => fail(400, message);
const okUser = user => { if (typeof user !== 'string' || !USER.test(user)) throw bad('invalid_user'); return user; };

/**
 * Credits per image, copied from Morpheus Wire's PRICE_TABLE
 * (morpheus-cloud-mcp/src/core/execution/routes.js, checked 2026-10-19).
 */
export function imagePrice({ quality, resolution } = {}) {
  if (resolution !== '1k' && resolution !== '2k') throw bad('unsupported_option');
  if (quality === 'medium') return 0.5; // any resolution
  if (quality === 'high') return 2.75; // '2k' is a table row; 'high' + '1k' has no row and is billed at the next tier up (2.75)
  throw bad('unsupported_option');
}

/** imagePrice where the table has no row: null (information only), never a refusal. */
const priceOrNull = r => { try { return imagePrice(r); } catch { return null; } };

const MSG = {
  unconfirmed: 'The result could not be confirmed. Nothing more will be charged without you.',
  refs: 'A reference image could not be read.',
  refused: 'The image service refused the request.',
  failed: 'The image could not be made. Your credits were returned.',
  nsfw: 'The image was blocked by the content filter. Your credits were returned.',
  canceled: 'The image was canceled. Your credits were returned.',
  unsaved: 'The image was made but could not be saved.',
  notConnected: 'Your Higgsfield account is not connected. Nothing was charged.',
  notApproved: 'The image was not approved on the card. Nothing was submitted or charged.',
  jobRefused: 'The image could not be made on your Higgsfield account. Nothing was submitted.',
  jobFailed: 'The image could not be made on your Higgsfield account.',
  jobUnsaved: 'The image was made but could not be saved.',
};

/** File backend: <dir>/images/<user>/<id>.json holds the record and <id><ext> the bytes. */
export function createFileImageStore(dir) {
  const userDir = user => path.join(dir, 'images', okUser(user));
  const recFile = (user, id) => path.join(userDir(user), id + '.json');
  return {
    async saveRecord(rec) {
      const file = recFile(rec.user, rec.id);
      await mkdir(path.dirname(file), { recursive: true });
      const tmp = file + '.tmp';
      await writeFile(tmp, JSON.stringify(rec));
      await rename(tmp, file);
    },
    async loadRecord(user, id) {
      try { return JSON.parse(await readFile(recFile(user, id), 'utf8')); }
      catch (error) { if (error.code === 'ENOENT' || error instanceof SyntaxError) return null; throw error; }
    },
    async saveFile(user, id, ext, bytes) {
      const file = path.join(userDir(user), id + ext);
      await mkdir(path.dirname(file), { recursive: true });
      await writeFile(file + '.tmp', bytes);
      await rename(file + '.tmp', file);
    },
    async fileOf(user, rec) {
      return { path: path.join(userDir(user), rec.file), contentType: rec.content_type };
    },
  };
}

/** The coded message of a failed Morpheus Wire call (dataOfResult), for a card that did not run. */
const jobCode = error => error?.code || error?.message || 'tool_error';
const jobFailure = error => {
  const code = jobCode(error);
  if (code === 'provider_not_connected' || code === 'payer_not_connected') return MSG.notConnected;
  if (code === 'APPROVAL_REQUIRED') return MSG.notApproved;
  return MSG.jobRefused;
};
/** A press that did not approve the card: nothing was submitted, so the card fails with nothing charged. */
const pressFailure = error => (jobCode(error) === 'payer_not_connected' ? MSG.notConnected : MSG.notApproved);

/** Data of a Morpheus Wire tool result; an error result throws with .code (the coded reason Morpheus gave). */
export function dataOfResult(result) {
  if (result?.isError) {
    const sc = result.structuredContent;
    const text = (result.content || []).map(c => c?.text).filter(Boolean).join(' ');
    throw Object.assign(new Error(typeof sc?.code === 'string' && sc.code ? sc.code : (text.slice(0, 120) || 'tool_error')), { code: typeof sc?.code === 'string' ? sc.code : null });
  }
  let sc = result?.structuredContent;
  if (sc === undefined || sc === null) { try { sc = JSON.parse((result?.content || []).find(c => c?.type === 'text')?.text ?? 'null'); } catch { sc = null; } }
  return sc?.data ?? sc ?? {};
}

/** A delivery URL from get_media_delivery's raw result (the same places the Studio reads it elsewhere). */
const deliveryUrl = result => {
  const direct = result?._meta?.delivery_url || result?.structuredContent?.delivery_url || result?.structuredContent?.url;
  return typeof direct === 'string' && direct.startsWith('https://') ? direct : null;
};

/**
 * The Higgsfield payer's model (Nik 2026-10-29 22:45 MST: every image except exploration on Nano Banana 2.1, high thinking;
 * 2026-10-30: "1k high thinking"). Higgsfield's nano_banana_2_1 takes thinking_level and resolution; it has no quality field
 * (models_explore, checked 2026-10-29), so the card's quality is not sent on this path and its resolution is always 1k.
 */
export const HF_IMAGE_PARAMS = Object.freeze({ model: 'nano_banana_2_1', thinking_level: 'high', resolution: '1k' });

/**
 * The paid image route the Higgsfield payer's card is frozen on (STUDIO_HF_IMAGE_ROUTE; default studio_image, Morpheus Wire's
 * Studio card route: Nano Banana 2.1 at 1k, high thinking, no fallback, approved only by the card's press). Nik 2026-10-30:
 * "the image isnt free" and "we dont peg it as free we just arent charging right now". The old default image_free was never a
 * Morpheus Wire route, so no card could be prepared. The Studio charges the person nothing for it today (credits 0, no wallet
 * hold); the route's real price is recorded beside it as cost_credits, so charging can be switched on without a new route.
 */
/**
 * A cast picture edit (Nik 2026-10-30, option A: "1.a."): Morpheus Wire's cast_edit route, Nano Banana 2.1 at 1:1, 1k, high thinking.
 * chat-13 (Nik, D2): it runs as a Morpheus Wire job on the provider selected in the person's account - provider 'higgsfield' for
 * their Higgsfield account, no provider (Morpheus Wire's own hosted route) for the Morpheus Wallet - never moved to another route.
 */
export const CAST_EDIT = Object.freeze({ route: 'cast_edit', tool: 'generate_image', aspect_ratio: '1:1' });

export function jobRouteFrom(env = {}) {
  return { route: env.STUDIO_HF_IMAGE_ROUTE || 'studio_image', tool: env.STUDIO_HF_IMAGE_TOOL || 'generate_image' };
}

/** A coded refusal from Morpheus Wire's press route, only when it is a plain code (never a token or a message body). */
const pressCode = body => {
  const code = body?.error?.code ?? body?.error ?? body?.code;
  return typeof code === 'string' && /^[A-Za-z_]{1,40}$/.test(code) ? code : null;
};

/**
 * The person's one-job Approve press on Morpheus Wire: POST {origin}/internal/job_approve with the Studio's service token
 * (server env, never logged or returned) and the person's own session token as X-Person-Authorization (tokenOf: the cloud token
 * the Studio uses for their Morpheus Wire calls), from which Morpheus Wire reads the owner (live 2026-10-30: X-User-Id alone
 * carried the Studio's uuid, which Morpheus Wire does not know, and every press was refused). Resolves { version }, the version
 * execute uses. Morpheus Wire approves only the card's frozen job at the hash shown; a repeat of the same press answers the same.
 */
export function makeJobPress({ origin, serviceToken, tokenOf = null, fetchImpl = fetch }) {
  return async ({ owner, person, project_id, job_id, manifest_hash, expected_version }) => {
    const personToken = typeof tokenOf === 'function' && person ? await tokenOf(person) : null;
    const r = await fetchImpl(String(origin).replace(/\/+$/, '') + '/internal/job_approve', {
      method: 'POST', signal: AbortSignal.timeout(30000),
      headers: { Authorization: 'Bearer ' + serviceToken, 'X-User-Id': owner, 'Content-Type': 'application/json',
        ...(personToken ? { 'X-Person-Authorization': 'Bearer ' + personToken } : {}) },
      body: JSON.stringify({ project_id, job_id, manifest_hash, expected_version }),
    });
    const body = await r.json().catch(() => null);
    if (!r.ok) throw Object.assign(new Error('press_refused'), { code: pressCode(body) });
    const data = body?.data;
    if (data?.state !== 'approved' || !Number.isInteger(data?.version)) throw Object.assign(new Error('press_unconfirmed'), { code: null });
    return { version: data.version };
  };
}

export function createImages({
  dir, wallet, higgsfield, mw = null, jobRoute = null, press = null, resolveRefs = async () => [], record = async () => {}, upload = null,
  payerOf = async () => ({ payer: 'wallet', usable: true }), // -> { payer, usable } for this user (and person, when given)
  reserve = 5, pollMs = 3000, timeoutMs = 600000, fetchImpl = fetch,
  sleep = ms => new Promise(r => setTimeout(r, ms)), store = createFileImageStore(dir),
}) {
  // higgsfield: the business key, for the wallet payer only. mw(person, name, args) -> raw Morpheus Wire tool result, for the
  // Higgsfield payer only: the person's own grant, used through the provider job tools. jobRoute: { route, tool } the job is
  // frozen on (the paid card route; null refuses the Higgsfield payer before any card). The two never stand in for each other.
  const mwCall = async (person, name, args) => {
    if (typeof mw !== 'function') throw Object.assign(new Error('higgsfield_unavailable'), { status: 503 });
    return dataOfResult(await mw(person, name, args));
  };
  const cache = new Map(); // `${user}/${id}` -> record
  const jobs = new Map(); // id -> promise
  const people = new Map(); // id -> the approving person (memory only: it carries their session, never written to disk)
  const chains = new Map();
  const serial = (key, task) => {
    const run = (chains.get(key) || Promise.resolve()).catch(() => undefined).then(task);
    chains.set(key, run);
    run.finally(() => { if (chains.get(key) === run) chains.delete(key); }).catch(() => undefined);
    return run;
  };
  const note = async entry => { try { await record(entry); } catch { /* telemetry never breaks a job */ } };

  const persist = rec => serial('rec/' + rec.user + '/' + rec.id, () => store.saveRecord(rec));

  const view = r => ({
    image_id: r.id, project_id: r.project_id, status: r.status, prompt: r.prompt,
    aspect_ratio: r.aspect_ratio, resolution: r.resolution, quality: r.quality, route: r.route || null,
    // The Higgsfield card shows Morpheus Wire's estimate for its frozen job, and the manifest hash the person's press must carry.
    estimate_credits: r.payer === 'higgsfield' ? (typeof r.job_estimate === 'number' ? r.job_estimate : null) : priceOrNull(r),
    manifest_hash: r.payer === 'higgsfield' ? (r.manifest_hash || null) : null,
    credits_spent: typeof r.credits_spent === 'number' ? r.credits_spent : null, payer: r.payer || 'wallet',
    // The Higgsfield card's real price (Morpheus Wire's estimate for the job that ran), recorded although the Studio charged nothing.
    cost_credits: typeof r.cost_credits === 'number' ? r.cost_credits : null,
    error: r.error || null, has_file: Boolean(r.file), created: r.created, finished: r.finished || null,
    media_id: r.media_id || null, media_error: r.media_error || null,
  });

  async function load(user, id) {
    okUser(user);
    if (typeof id !== 'string' || !IMAGE_ID.test(id)) throw fail(404, 'not_found');
    const key = user + '/' + id;
    if (cache.has(key)) return cache.get(key);
    const rec = await store.loadRecord(user, id);
    if (!rec || rec.id !== id || rec.user !== user) throw fail(404, 'not_found');
    if (cache.has(key)) return cache.get(key); // another caller loaded it while we were reading
    if (rec.status === 'running' && !jobs.has(id)) {
      rec.status = 'unconfirmed';
      rec.error = MSG.unconfirmed;
      await persist(rec);
    }
    cache.set(key, rec);
    return rec;
  }

  const finish = async (rec, status, error, extra = {}) => {
    Object.assign(rec, extra, { status, error: error || null, finished: new Date().toISOString() });
    await persist(rec);
  };
  const releaseHold = async rec => { if (!rec.hold_id) return; try { await wallet.release(rec.user, rec.hold_id); } catch { /* the hold stays visible in the wallet */ } };

  async function download(url) {
    if (typeof url !== 'string' || !url.startsWith('https://')) throw new Error('bad_url');
    let last;
    for (let attempt = 0; attempt < 3; attempt++) {
      try {
        const res = await fetchImpl(url, { signal: AbortSignal.timeout(60000) });
        if (!res.ok) throw new Error('download_' + res.status);
        const type = String(res.headers.get('content-type') || '').split(';')[0].trim().toLowerCase();
        if (!type.startsWith('image/') || !EXT[type]) throw new Error('bad_content_type');
        const declared = Number(res.headers.get('content-length'));
        if (declared > MAX_BYTES) throw new Error('too_large');
        const bytes = Buffer.from(await res.arrayBuffer());
        if (!bytes.length || bytes.length > MAX_BYTES) throw new Error('bad_size');
        return { bytes, type, ext: EXT[type] };
      } catch (error) { last = error; if (attempt < 2) await sleep(pollMs); }
    }
    throw last;
  }

  async function submit(rec, client) {
    const body = {
      prompt: rec.prompt, aspect_ratio: rec.aspect_ratio, resolution: rec.resolution, quality: rec.quality,
      ...(rec.image_urls.length ? { image_urls: rec.image_urls } : {}),
    };
    for (let attempt = 0; ; attempt++) {
      try { return await client.submitFlare(body, rec.id); }
      catch (error) {
        if (!error?.retryable) throw Object.assign(error || new Error('submit'), { retryable: false });
        if (attempt >= 2) throw error;
        await sleep(pollMs);
      }
    }
  }

  // Higgsfield payer: the frozen job (prepared at request time) is approved by the person's Approve press on Morpheus Wire, then
  // executed at the approved version, then polled to ingest. Nothing here runs before approve(); execute never runs without a
  // press, and a claimed job is never resubmitted (execute refuses it, and an unknown outcome stays unconfirmed). The business
  // key is never used on this path.
  async function runJob(rec) {
    const person = people.get(rec.id);
    let pressed;
    try { pressed = await press({ owner: rec.user, person, project_id: rec.project_id, job_id: rec.job_id, manifest_hash: rec.manifest_hash, expected_version: rec.job_version }); }
    catch (error) { await releaseHold(rec); return finish(rec, 'failed', pressFailure(error)); } // not approved: nothing was submitted
    const ref = { project_id: rec.project_id, job_id: rec.job_id };
    let job;
    try { job = await mwCall(person, 'execute_provider_job', { ...ref, expected_version: pressed.version }); }
    catch (error) { await releaseHold(rec); return finish(rec, 'failed', jobFailure(error)); } // refused before the claim: nothing was submitted
    await note({ kind: 'provider', user: rec.user, provider: 'higgsfield', endpoint: 'morpheus:execute_provider_job', image_id: rec.id, job_id: rec.job_id, quality: rec.quality, resolution: rec.resolution });
    const deadline = Date.now() + timeoutMs;
    while (job.state !== 'ingested') {
      if (job.state === 'provider_failed') { await releaseHold(rec); return finish(rec, 'failed', MSG.jobFailed); }
      if (job.state === 'cancelled' || job.state === 'needs_reconciliation' || Date.now() > deadline) return finish(rec, 'unconfirmed', MSG.unconfirmed);
      try {
        job = job.state === 'response_received'
          ? await mwCall(person, 'collect_provider_job', { ...ref, wait_seconds: 5 })
          : await mwCall(person, 'read_provider_job', ref);
      } catch { /* tolerated until the deadline: the job is still on Morpheus Wire's side */ }
      if (job.state !== 'ingested') await sleep(pollMs);
    }
    // The stored result is the image: its delivery link is read from Morpheus Wire and the bytes kept under the image id.
    const media_id = job.media?.[0]?.media_id || null;
    let saved = null;
    try {
      const url = deliveryUrl(await mw(person, 'get_media_delivery', { project_id: rec.project_id, media_id }));
      const got = await download(url);
      await store.saveFile(rec.user, rec.id, got.ext, got.bytes, got.type);
      saved = got;
    } catch { saved = null; }
    // credits: what the Studio charged (nothing, for now); cost_credits: the job's real price, kept for when charging is switched on.
    const cost_credits = typeof rec.job_estimate === 'number' ? rec.job_estimate : null;
    const spent = rec.hold_id ? (cost_credits ?? priceOrNull(rec) ?? 0) : null;
    if (rec.hold_id) await wallet.settle(rec.user, rec.hold_id, spent);
    await note({ kind: 'provider_result', user: rec.user, provider: 'higgsfield', image_id: rec.id, status: 'completed', credits: 0, cost_credits, payer: 'higgsfield' });
    return finish(rec, 'done', saved ? null : (media_id ? MSG.jobUnsaved : MSG.unconfirmed), {
      credits_spent: spent, cost_credits, media_id, media_error: saved || !media_id ? null : 'delivery_unavailable',
      file: saved ? rec.id + saved.ext : null, content_type: saved ? saved.type : null,
    });
  }

  async function run(rec) {
    if (rec.payer === 'higgsfield' || rec.job_id) return runJob(rec);
    const client = higgsfield;
    // b) references
    rec.image_urls = [];
    if (rec.reference_media_ids.length) {
      try { rec.image_urls = await resolveRefs(people.get(rec.id), rec.project_id, rec.reference_media_ids); }
      catch { await releaseHold(rec); return finish(rec, 'failed', MSG.refs); }
    }
    // c) submit
    const t0 = Date.now();
    let sub;
    try { sub = await submit(rec, client); }
    catch (error) {
      if (error?.code === 'payer_not_connected') { await releaseHold(rec); return finish(rec, 'failed', MSG.notConnected); }
      if (error?.retryable === false) { await releaseHold(rec); return finish(rec, 'failed', MSG.refused); }
      return finish(rec, 'unconfirmed', MSG.unconfirmed);
    }
    rec.request_id = sub?.request_id;
    delete rec.image_urls;
    await persist(rec);
    if (typeof rec.request_id !== 'string') return finish(rec, 'unconfirmed', MSG.unconfirmed);
    await note({ kind: 'provider', user: rec.user, provider: 'higgsfield', endpoint: rec.payer === 'higgsfield' ? 'providers/higgsfield/images' : FLARE_ENDPOINT, image_id: rec.id, request_id: rec.request_id, quality: rec.quality, resolution: rec.resolution, ms: Date.now() - t0 });
    // d) poll
    let result = null;
    const step = Math.max(pollMs, 1);
    for (let attempts = 0; attempts * step <= timeoutMs; attempts++) {
      try {
        const s = await client.status(rec.request_id);
        if (s && TERMINAL.includes(s.status)) { result = s; break; }
      } catch { /* tolerated until the timeout */ }
      await sleep(pollMs);
    }
    if (!result) return finish(rec, 'unconfirmed', MSG.unconfirmed);
    // e) provider-side failure
    if (result.status !== 'completed') {
      await releaseHold(rec);
      return finish(rec, 'failed', MSG[result.status] || MSG.failed);
    }
    // f) completed
    // An unknown price is not charged (the hold is released at 0); it never fails the completed job.
    const price = priceOrNull(rec) ?? 0;
    let saved = null;
    try {
      const got = await download(result.images?.[0]?.url);
      await store.saveFile(rec.user, rec.id, got.ext, got.bytes, got.type);
      saved = got;
    } catch { saved = null; }
    if (rec.hold_id) await wallet.settle(rec.user, rec.hold_id, price);
    await note({ kind: 'provider_result', user: rec.user, provider: 'higgsfield', image_id: rec.id, status: 'completed', credits: price, payer: rec.payer || 'wallet' });
    const extra = { credits_spent: price, file: saved ? rec.id + saved.ext : null, content_type: saved ? saved.type : null };
    // Storing in Morpheus Wire runs after the charge and never changes the job's status: a failure is recorded as media_error.
    if (saved && upload) {
      try {
        const stored = await upload(people.get(rec.id), rec.project_id, { bytes: saved.bytes, mime_type: saved.type, filename: rec.id + saved.ext, idempotency_key: 'image-upload-' + rec.id });
        extra.media_id = stored.media_id;
      } catch (error) { extra.media_error = error?.message || 'upload_failed'; }
    }
    return finish(rec, 'done', saved ? null : MSG.unsaved, extra);
  }

  return {
    async request(user, opts = {}, { person } = {}) {
      okUser(user);
      const { project_id, prompt, aspect_ratio = '1:1', resolution = '1k', quality = 'high', reference_media_ids = [], route: cardRoute = null } = opts;
      if (cardRoute !== null && cardRoute !== CAST_EDIT.route) throw bad('invalid_route');
      // A cast edit is a Morpheus Wire job on the account's selected provider (CAST_EDIT); the wallet's job needs no business key.
      const castEdit = cardRoute === CAST_EDIT.route;
      if (castEdit && aspect_ratio !== CAST_EDIT.aspect_ratio) throw bad('invalid_aspect_ratio');
      const { payer, usable } = await payerOf(user, person);
      if (!(castEdit && payer === 'wallet')) payerRoute(payer, { usable });
      if (typeof project_id !== 'string' || !project_id || project_id.length > 200) throw bad('invalid_project');
      if (typeof prompt !== 'string' || prompt.length < 1 || prompt.length > 5000) throw bad('invalid_prompt');
      if (!ASPECTS.includes(aspect_ratio)) throw bad('invalid_aspect_ratio');
      if (resolution !== '1k' && resolution !== '2k') throw bad('invalid_resolution');
      if (quality !== 'medium' && quality !== 'high') throw bad('invalid_quality');
      // A reference is a media id, or { media_id, node }: a picture already linked to a story node in a tag role (a character's
      // picture, the style reference sheet) must name that node, or Morpheus Wire refuses the job (input_node_required) and tags the
      // copy it sends (the name, or the STYLE REFERENCE ONLY band).
      const refs = Array.isArray(reference_media_ids) ? reference_media_ids.map(m => (typeof m === 'string' ? { media_id: m } : m)) : null;
      if (!refs || refs.length > 4 || !refs.every(r => r && MEDIA_ID.test(String(r.media_id)) && (r.node === undefined || NODE.test(String(r.node))))) throw bad('invalid_references');
      const id = 'img_' + randomUUID().replace(/-/g, '');
      const rec = {
        id, user, project_id, status: 'awaiting_approval', prompt, aspect_ratio, resolution, quality, payer,
        reference_media_ids: refs.map(r => r.media_id), credits_spent: null, error: null, file: null, ...(castEdit ? { route: CAST_EDIT.route } : {}),
        created: new Date().toISOString(), finished: null,
      };
      if (castEdit || payer === 'higgsfield' || (!higgsfield && typeof mw === 'function')) {
        // The card is frozen as a Morpheus Wire job now: prepare_provider_job is not a spend, and the person's Approve press
        // is what executes it. Refused here (no card) when the job route is not set or Morpheus cannot prepare it.
        // Nano Banana 2.1 at 1k is 1.5 credits on Morpheus Wire's PRICE_TABLE; the card shows Morpheus's estimate.
        const frozenOn = castEdit ? CAST_EDIT : jobRoute;
        if (!frozenOn?.route) throw fail(503, 'higgsfield_job_route_unset');
        if (typeof press !== 'function') throw fail(503, 'higgsfield_press_unset');
        if (!person) throw fail(409, 'payer_not_connected');
        rec.resolution = HF_IMAGE_PARAMS.resolution;
        let job;
        try {
          job = await mwCall(person, 'prepare_provider_job', {
            project_id, ...(payer === 'higgsfield' ? { provider: 'higgsfield' } : {}), route: frozenOn.route, tool: frozenOn.tool || 'generate_image', prompt,
            // 'auto' is no ratio on Morpheus Wire: the route leaves it to the model.
            arguments: { params: { ...HF_IMAGE_PARAMS, ...(aspect_ratio === 'auto' ? {} : { aspect_ratio }) } },
            inputs: refs.map(r => ({ role: 'image_references', media_id: r.media_id, ...(r.node ? { node: r.node } : {}) })),
            idempotency_key: 'studio-' + id,
          });
        } catch (error) {
          if (jobCode(error) === 'provider_not_connected') throw Object.assign(fail(409, 'payer_not_connected'), { code: 'payer_not_connected' });
          throw Object.assign(fail(502, 'higgsfield_job_unavailable'), { code: jobCode(error) });
        }
        if (typeof job?.job_id !== 'string' || !Number.isInteger(job?.version) || typeof job?.manifest_hash !== 'string') throw fail(502, 'higgsfield_job_unavailable');
        Object.assign(rec, {
          job_id: job.job_id, job_version: job.version, job_state: job.state, manifest_hash: job.manifest_hash,
          job_estimate: typeof job.estimate_credits === 'number' ? job.estimate_credits : null,
        });
      }
      cache.set(user + '/' + id, rec);
      await persist(rec);
      return view(rec);
    },
    async get(user, id) { return view(await load(user, id)); },
    async decline(user, id, { person } = {}) {
      const rec = await load(user, id);
      if (rec.status !== 'awaiting_approval') throw fail(409, 'not_awaiting_approval');
      // A frozen Higgsfield job that was never approved is cancelled on Morpheus Wire. Nothing was submitted, so a failed
      // cancel changes nothing that was paid; the declined card stands either way.
      if (rec.payer === 'higgsfield' && rec.job_id && typeof mw === 'function') {
        try { await mwCall(person, 'cancel_provider_job', { project_id: rec.project_id, job_id: rec.job_id, expected_version: rec.job_version }); }
        catch { /* the job stays frozen and unsubmitted on Morpheus Wire */ }
      }
      rec.status = 'declined';
      rec.finished = new Date().toISOString();
      await persist(rec);
      return view(rec);
    },
    async approve(user, id, { person, manifest_hash } = {}) {
      const rec = await load(user, id);
      // Only the card's owner presses it: the session person must be the person the card belongs to.
      if (person && typeof person === 'object' && person.id !== rec.user) throw fail(404, 'not_found');
      // The card runs on the provider it was made for: a changed selection never refuses the press (chat-13, D3). A frozen
      // Morpheus Wire job carries its provider and holds nothing; only a direct (Flare) wallet card keeps its passive hold.
      const route = { payer: rec.payer || 'wallet', wallet: !rec.job_id && (rec.payer || 'wallet') === 'wallet' };
      if (rec.status !== 'awaiting_approval') throw fail(409, 'not_awaiting_approval');
      // The press approves the manifest the person was shown; a different or missing hash is a different card.
      if (rec.payer === 'higgsfield' && manifest_hash !== rec.manifest_hash) throw fail(409, 'card_changed');
      rec.status = 'running'; // synchronous with the check above: a second approve cannot slip in
      people.set(id, person);
      try {
        if (route.wallet) {
          const hold = await wallet.hold(user, reserve, id);
          rec.hold_id = hold.hold_id;
        }
      } catch (error) {
        rec.status = 'awaiting_approval';
        people.delete(id);
        throw error;
      }
      await persist(rec);
      const job = imageGate.run(() => run(rec)).catch(async () => {
        try { await finish(rec, 'unconfirmed', MSG.unconfirmed); } catch { /* nothing more to do */ }
      }).finally(() => { people.delete(id); });
      jobs.set(id, job);
      return view(rec);
    },
    jobOf(id) { return jobs.get(id) || null; },
    async filePath(user, id) {
      const rec = await load(user, id);
      if (rec.status !== 'done' || !rec.file) throw fail(404, 'not_found');
      const file = await store.fileOf(user, rec);
      if (!file) throw fail(404, 'not_found');
      return file;
    },
  };
}
