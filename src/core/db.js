import { createClient } from '@supabase/supabase-js';
import { createHash, randomBytes } from 'node:crypto';

export const hash = s => createHash('sha256').update(s).digest('hex');
export const nonce = () => randomBytes(32).toString('base64url');
export const challenge = s => createHash('sha256').update(s).digest('base64url');

const BUCKET = 'mwcp-media';
const fail = (message, status, extra = {}) => Object.assign(Error(message), { status, ...extra });

// Contract error codes (docs/contracts/README.md). The SQL raises them with a JSON detail.
export const DOMAIN_CODES = { REVISION_CONFLICT: 409, NODE_NOT_FOUND: 404, AMBIGUOUS_SCOPE: 409, TYPE_IMMUTABLE: 409, FIELD_LOCKED: 409, STAGE_DEPENDENCY_MISSING: 409, APPROVAL_REQUIRED: 403,
  KIND_NOT_IN_VAULT: 400, VAULT_RULE: 400, DEPENDENCY_CYCLE: 400, LEVEL_PASS_MISSING: 409, PLAN_REFUSED: 409,
  WAVE_NOT_APPROVED: 403, WAVE_ITEM_UNKNOWN: 400, WAVE_ITEM_MISMATCH: 400, WAVE_BUDGET_EXCEEDED: 409 };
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

// Every project, graph and media read or write goes through the SQL gateway, which checks the token hash,
// scope and resource and scopes rows to the owner. Storage calls only mint short-lived signed capabilities.
export function repository(db) {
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
  const storage = () => {
    if (!db) throw fail('Storage unavailable', 503);
    return db.storage.from(BUCKET);
  };
  return {
    gateway: (token, action, p, resource) => {
      if (action === 'list_projects') return rpc('mwcp_list_projects', {
        p_hash: hash(token), p_limit: p?.limit ?? 30, p_offset: p?.offset ?? 0, p_resource: resource,
      });
      if (action === 'create_project') return rpc('mwcp_create_project', {
        p_hash: hash(token), p_payload: p, p_resource: resource,
      });
      if (action === 'workspace_snapshot') return rpc('mwcp_workspace_snapshot', {
        p_hash: hash(token), p_project: p?.project_id, p_resource: resource,
      });
      return rpc('mwcp_gateway', { p_hash: hash(token), p_action: action, p, p_resource: resource });
    },
    agentTask: (token, resource, action, p) => rpc('mwcp_agent_task_gateway', { p_hash: hash(token), p_resource: resource, p_action: action, p }),
    owner: (token, scope, resource) => rpc('mwcp_owner', { p_hash: hash(token), p_scope: scope, p_resource: resource }),
    context: (token, resource) => rpc('mwcp_token_context', { p_hash: hash(token), p_resource: resource }),
    oauth: (action, p) => rpc('mwcp_oauth', { action, p }),
    provider: (action, p) => rpc('mwcp_provider', { action, p }),
    execution: (token, resource, action, p) => rpc('mwcp_execution', { p_hash: hash(token), p_resource: resource, p_action: action, p }),
    reviewExecution: (owner, job) => rpc('mwcp_execution_review', { p_owner: owner, p_job: job }),
    wave: (token, resource, action, p) => rpc('mwcp_waves_gateway', { p_hash: hash(token), p_resource: resource, p_action: action, p }),
    reviewWave: (owner, wave) => rpc('mwcp_wave_review', { p_owner: owner, p_wave: wave }),
    approveWave: (owner, wave, manifestHash, expectedVersion) => rpc('mwcp_wave_approve', { p_owner: owner, p_wave: wave, p_manifest_hash: manifestHash, p_expected_version: expectedVersion }),
    approveExecution: (owner, job, manifestHash, expectedVersion) => rpc('mwcp_execution_approve', {
      p_owner: owner, p_job: job, p_manifest_hash: manifestHash, p_expected_version: expectedVersion,
    }),
    ready: async () => {
      if (!db) return false;
      const { error } = await db.from('sa_projects').select('id').limit(0);
      return !error;
    },
    // Homepage callers present their Supabase session; consent needs a confirmed account and current terms.
    identity: async (jwt, terms) => {
      if (!db) throw fail('Unavailable', 503);
      const { data, error } = await db.auth.getUser(jwt);
      if (error || !data?.user?.email_confirmed_at) throw fail('Sign in with a confirmed account', 401);
      if (terms) {
        const { data: rows, error: e } = await db.from('beta_terms_acceptances').select('id').eq('user_id', data.user.id).eq('terms_version', terms).limit(1);
        if (e) throw fail('Terms unavailable', 503);
        if (!rows?.length) throw fail('Accept current beta terms on the homepage', 403);
      }
      return data.user.id;
    },
    portal: async (owner, project) => {
      const snap = await rpc('mwcp_portal_snapshot', { p_owner: owner, p_project: project });
      const ready = snap.media.filter(a => a.status === 'ready');
      const previews = {};
      if (ready.length) {
        try {
          const { data } = await storage().createSignedUrls(ready.map(a => a.object_path), 300);
          for (const row of data || []) {
            const asset = ready.find(a => a.object_path === row.path);
            if (asset && row.signedUrl) previews[asset.asset_id] = row.signedUrl;
          }
        } catch {}
      }
      return { ...snap, media: snap.media.map(({ object_path, ...a }) => a), previews };
    },
    upload: async path => {
      const { data, error } = await storage().createSignedUploadUrl(path, { upsert: false });
      if (error) throw fail('Upload capability unavailable', 502);
      return { path, token: data.token, signedUrl: data.signedUrl };
    },
    previews: async paths => {
      const { data, error } = await storage().createSignedUrls(paths, 300);
      if (error) throw fail('Previews unavailable', 502);
      return data;
    },
    // Server-side ingestion of a verified provider output: the bytes go to the private bucket at the reserved path.
    download: async (path, maxBytes = 52428800) => {
      const { data, error } = await storage().download(path);
      if (error || !data) throw fail('Storage unavailable', 502);
      if (data.size > maxBytes) throw fail('Source asset too large', 413);
      const bytes = Buffer.from(await data.arrayBuffer());
      if (!bytes.length || bytes.length > maxBytes) throw fail('Source asset invalid', 422);
      return bytes;
    },
    store: async (path, bytes, contentType) => {
      const { error } = await storage().upload(path, bytes, { contentType, upsert: true });
      if (error) throw fail('Storage unavailable', 502);
    },
    preview: async path => {
      const { data, error } = await storage().createSignedUrl(path, 300);
      if (error) throw fail('Preview unavailable', 502);
      return data.signedUrl;
    },
  };
}
