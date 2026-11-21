import {chatPreviewRows, chatDerivative, portalPreviews, previewWarmer, MEDIA_LINK_TTL_SECONDS} from './chat-preview.js';
import { logLine } from './log.js';
import { createClient } from '@supabase/supabase-js';
import { createHash, randomBytes } from 'node:crypto';
import { isUserId } from './ids.js';
import { purgeMediaProject } from './delete-project.js';

export const hash = s => createHash('sha256').update(s).digest('hex');
export const nonce = () => randomBytes(32).toString('base64url');
export const challenge = s => createHash('sha256').update(s).digest('base64url');

const BUCKET = 'mwcp-media';
const fail = (message, status, extra = {}) => Object.assign(Error(message), { status, ...extra });

// Contract error codes. The SQL raises them with a JSON detail.
export const DOMAIN_CODES = { REVISION_CONFLICT: 409, APPROVAL_REQUIRED: 403, PLAN_REFUSED: 409,
  WAVE_NOT_APPROVED: 403, WAVE_ITEM_UNKNOWN: 400, WAVE_ITEM_MISMATCH: 400, WAVE_ITEM_USED: 409, EXTENSION_USED: 409, REBUILD_WAITING: 409, CAST_SHEET_MISSING: 409, manual_retry_unavailable: 409 };
const detailOf = error => {
  const raw = error.details ?? error.detail;
  if (!raw) return undefined;
  try { const value = JSON.parse(raw); return value && typeof value === 'object' ? value : undefined; } catch { return undefined; }
};

export function database(env) {
  if (!env.SUPABASE_URL || !env.SUPABASE_SECRET_KEY) return null;
  return createClient(env.SUPABASE_URL, env.SUPABASE_SECRET_KEY, {
    auth: { persistSession: false, autoRefreshToken: false, detectSessionInUrl: false },
    global: { fetch: (url, options = {}) => fetch(url, { ...options, signal: AbortSignal.timeout(10000) }) },
  });
}

// Every media, link, wave and job read or write goes through a SQL gateway that scopes rows to the owner the service
// resolved (a local OAuth token or the shared Story Atom token). Storage calls only mint short-lived signed capabilities.
// Actions after which a clean image is ready: its chat preview is made then, off the request path, so the graph never has to.
const READY_ACTIONS = { mwcp_media_gateway: new Set(['finalize_media_upload', 'derive_finalize']), mwcp_execution: new Set(['ingest_finalize']) };

export function repository(db, { log = logLine } = {}) {
  const rpc = async (name, args) => {
    if (!db) throw fail('Database unavailable', 503);
    const { data, error } = await db.rpc(name, args);
    if (error) {
      const message = String(error.message || '');
      const domain = error.code === 'P0001' || ['23505', '23514', '23503', '23502', '22P02'].includes(error.code);
      const status = error.code === '28000' ? 401 : DOMAIN_CODES[message] ?? (message === 'not_found' ? 404 : /revision_conflict|idempotency_conflict/.test(message) ? 409 : domain ? 400 : 502);
      throw Object.assign(new Error(message, { cause: error }), { status, code: error.code, category: domain ? 'invalid_input' : status === 401 ? 'authorization' : 'dependency',
        ...(DOMAIN_CODES[message] ? { details: detailOf(error) } : {}) });
    }
    return data;
  };
  const chatThumbCache = new Map(), payerCache = new Map();
  const storage = () => {
    if (!db) throw fail('Storage unavailable', 503);
    return db.storage.from(BUCKET);
  };
  const warmer = previewWarmer(storage, chatThumbCache, { log });
  // Never fails the write that made the media ready: a failure is logged and the graph read makes the preview later.
  const looking = new Set();
  const warmAfter = (owner, p) => {
    if (!p?.project_id || !p?.media_id) return;
    const lookup = rpc('mwcp_media_gateway', { p_owner: owner, p_action: 'media_capability', p: { project_id: p.project_id, media_id: p.media_id } })
      .then(media => warmer.schedule([media]))
      .catch(error => log({ event: 'chat_preview_warm_failed', media_id: p.media_id, error }))
      .finally(() => looking.delete(lookup));
    looking.add(lookup);
  };
  const ready = (fn, owner, action, p) => rpc(fn, { p_owner: owner, p_action: action, p }).then(data => {
    if (READY_ACTIONS[fn].has(action)) warmAfter(owner, p);
    return data;
  });
  return {
    deleteProject: async (owner, project, options) => {
      await rpc('mwcp_media_gateway', {p_owner:owner,p_action:'list_media',p:{project_id:project,limit:1,offset:0}});
      return purgeMediaProject(db, owner, project, options);
    },
    media: (owner, action, p) => ready('mwcp_media_gateway', owner, action, p),
    execution: (owner, action, p) => ready('mwcp_execution', owner, action, p),
    executionManualRetry: (owner, p) => rpc('mwcp_execution_manual_retry', { p_owner: owner, p }),
    wave: (owner, action, p) => rpc('mwcp_waves_gateway', { p_owner: owner, p_action: action, p }),
    assembly: (owner, action, p) => rpc('mwcp_assembly_gateway', { p_owner: owner, p_action: action, p }),
    queueScan: limit => rpc('mwcp_queue_scan', { p_limit: limit }),
    outbox: (action, p) => rpc('mwcp_outbox_gateway', { p_action: action, p }),
    press: (owner, action, p) => rpc('mwcp_press_gateway', { p_owner: owner, p_action: action, p }),
    context: (token, resource) => rpc('mwcp_token_context', { p_hash: hash(token), p_resource: resource }),
    oauth: (action, p) => rpc('mwcp_oauth', { action, p }),
    provider: (action, p) => rpc('mwcp_provider', { action, p }),
    reviewExecution: (owner, job) => rpc('mwcp_execution_review', { p_owner: owner, p_job: job }),
    reviewWave: (owner, wave) => rpc('mwcp_wave_review', { p_owner: owner, p_wave: wave }),
    approveWave: (owner, wave, manifestHash, expectedVersion) => rpc('mwcp_wave_approve', { p_owner: owner, p_wave: wave, p_manifest_hash: manifestHash, p_expected_version: expectedVersion }),
    approveExecution: (owner, job, manifestHash, expectedVersion) => rpc('mwcp_execution_approve', {
      p_owner: owner, p_job: job, p_manifest_hash: manifestHash, p_expected_version: expectedVersion,
    }),
    // The provider selected in the person's account (owner decision 2026-11-11, D2): studio_prefs.payer (wallet | higgsfield | runway), kept by
    // the web Studio's provider picker under the person's auth uuid, which Story Atom's sa_users row maps from the user_<name> owner here.
    // null when the person never chose (the Wallet). A failed read is an error, never a silent switch of provider.
    accountProvider: async owner => {
      if (!db || !isUserId(owner)) return null;
      const hit = payerCache.get(owner);
      if (hit && hit.until > Date.now()) return hit.payer;
      // A database without these tables (a media-only deployment) has no account selection: the Wallet.
      const absent = e => ['PGRST205', '42P01', '42703'].includes(e?.code);
      const users = await db.from('sa_users').select('auth_user_id').eq('id', owner).limit(1);
      if (users.error && !absent(users.error)) throw fail('account_provider_unavailable', 503);
      const uuid = users.data?.[0]?.auth_user_id;
      let payer = null;
      if (uuid) {
        const prefs = await db.from('studio_prefs').select('payer').eq('user_id', uuid).limit(1);
        if (prefs.error && !absent(prefs.error)) throw fail('account_provider_unavailable', 503);
        payer = prefs.data?.[0]?.payer ?? null;
      }
      if (users.error) log({ event: 'account_provider_table_missing', code: users.error.code });
      if (payerCache.size >= 1000) payerCache.delete(payerCache.keys().next().value);
      payerCache.set(owner, { payer, until: Date.now() + 10000 });
      return payer;
    },
    ready: async () => {
      if (!db) return false;
      const { error } = await db.from('mwcp_media').select('media_id').limit(0);
      return !error;
    },
    // Without Story Atom (development): a homepage Supabase session whose account carries its Story Atom user id
    // (app_metadata.user_id, user_<name>); never the auth uuid. Consent needs a confirmed account and current terms.
    identity: async (jwt, terms) => {
      if (!db) throw fail('Unavailable', 503);
      const { data, error } = await db.auth.getUser(jwt);
      if (error || !data?.user?.email_confirmed_at) throw fail('Sign in with a confirmed account', 401);
      if (terms) {
        const { data: rows, error: e } = await db.from('beta_terms_acceptances').select('id').eq('user_id', data.user.id).eq('terms_version', terms).limit(1);
        if (e) throw fail('Terms unavailable', 503);
        if (!rows?.length) throw fail('Accept current beta terms on the homepage', 403);
      }
      const user = data.user.app_metadata?.user_id;
      if (!isUserId(user)) throw fail('Sign in through Story House first', 401);
      return user;
    },
    // previews_pending: ready media whose preview is still being made in the background; the reader asks again for those.
    portal: async (owner, project) => {
      const snap = await rpc('mwcp_portal_snapshot', { p_owner: owner, p_project: project });
      const items = snap.media.filter(a => a.status === 'ready');
      const { previews, pending } = items.length
        ? await portalPreviews(storage(), items, chatThumbCache, { warm: list => warmer.schedule(list), skip: path => warmer.failedRecently(path), log })
        : { previews: {}, pending: [] };
      return { ...snap, media: snap.media.map(({ object_path, ...a }) => a), previews, previews_pending: pending };
    },
    // Resolves when no background preview is being made (tests and the backfill script wait on it).
    previewsIdle: async () => { while (looking.size) await Promise.all(looking); await warmer.idle(); },
    // The owner's ready media in one project that has no preview yet (scripts/backfill-previews.mjs), and queuing them.
    missingPreviews: async (owner, project) => {
      const snap = await rpc('mwcp_portal_snapshot', { p_owner: owner, p_project: project });
      let missing = [];
      const { pending } = await portalPreviews(storage(), snap.media.filter(a => a.status === 'ready'), chatThumbCache, { inline: 0, warm: list => { missing = list; }, log });
      if (pending.length !== missing.length) throw fail('Previews unavailable', 502);
      return missing;
    },
    warmPreviews: items => warmer.schedule(items),
    upload: async path => {
      const { data, error } = await storage().createSignedUploadUrl(path, { upsert: false });
      if (error) throw fail('Upload capability unavailable', 502);
      return { path, token: data.token, signedUrl: data.signedUrl };
    },
    previews: async assets => {
      // Media readers pass owner-checked capabilities, never story text or arbitrary paths.
      // Historical callers with plain paths continue to receive their original URLs.
      if (assets.every(a => typeof a === 'string')) {
        const { data, error } = await storage().createSignedUrls(assets, MEDIA_LINK_TTL_SECONDS);
        if (error) throw fail('Previews unavailable', 502);
        return data;
      }
      return chatPreviewRows(storage(), assets, chatThumbCache, 4, log);
    },
    // Server-side reads of stored bytes (tagging, dialogue checks).
    download: async (path, maxBytes = 52428800) => {
      const { data, error } = await storage().download(path);
      if (error || !data) throw fail('Storage unavailable', 502);
      if (data.size > maxBytes) throw fail('Source media too large', 413);
      const bytes = Buffer.from(await data.arrayBuffer());
      if (!bytes.length || bytes.length > maxBytes) throw fail('Source media invalid', 422);
      return bytes;
    },
    // The cached private WebP derivative of one stored original (created once by render(bytes), then reused): its bytes.
    derivative: async (path, render) => {
      const { data, error } = await storage().download(await chatDerivative(storage(), path, render, chatThumbCache));
      if (error || !data) throw fail('Storage unavailable', 502);
      return Buffer.from(await data.arrayBuffer());
    },
    // Deletes one storage object (a short-lived generation copy). Never a media row.
    remove: async path => {
      const { error } = await storage().remove([path]);
      if (error) throw fail('Storage unavailable', 502);
    },
    store: async (path, bytes, contentType) => {
      const { error } = await storage().upload(path, bytes, { contentType, upsert: true });
      if (error) throw fail('Storage unavailable', 502);
    },
    // ttl: the owner's link by default; a link handed to a provider asks for its own short one.
    preview: async (path, ttl = MEDIA_LINK_TTL_SECONDS) => {
      const { data, error } = await storage().createSignedUrl(path, ttl);
      if (error) throw fail('Preview unavailable', 502);
      return data.signedUrl;
    },
  };
}
