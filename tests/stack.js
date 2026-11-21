import { createApp } from '../src/core/app.js';
import { hash, nonce, repository } from '../src/core/db.js';
import { fixture, users } from './helpers.js';

// Both roles are defined here so these shared tests run unchanged in either repository.
export const mcpService = { role: 'mcp', name: 'morpheus-cloud-mcp', version: 'test', defaultOrigin: 'https://plugin.test', redirectPolicy: 'open', ui: null };

// Real SQL in PGlite; only Supabase Auth identity and Storage signing are fixtures.
// scripts/dev-local.mjs passes its own auth and storage (on-disk bytes, local signed URLs); tests use the fixtures.
export function makeRepo(db, { auth, storage } = {}) {
  const specs = {
    mwcp_media_gateway: a => ['select public.mwcp_media_gateway($1,$2,$3::jsonb) result', [a.p_owner, a.p_action, JSON.stringify(a.p)]],
    mwcp_execution: a => ['select public.mwcp_execution($1,$2,$3::jsonb) result', [a.p_owner, a.p_action, JSON.stringify(a.p)]],
    mwcp_execution_manual_retry: a => ['select public.mwcp_execution_manual_retry($1,$2::jsonb) result', [a.p_owner, JSON.stringify(a.p)]],
    mwcp_waves_gateway: a => ['select public.mwcp_waves_gateway($1,$2,$3::jsonb) result', [a.p_owner, a.p_action, JSON.stringify(a.p)]],
    mwcp_assembly_gateway: a => ['select public.mwcp_assembly_gateway($1,$2,$3::jsonb) result', [a.p_owner, a.p_action, JSON.stringify(a.p)]],
    mwcp_queue_scan: a => ['select public.mwcp_queue_scan($1) result', [a.p_limit]],
    mwcp_outbox_gateway: a => ['select public.mwcp_outbox_gateway($1,$2::jsonb) result', [a.p_action, JSON.stringify(a.p)]],
    mwcp_press_gateway: a => ['select public.mwcp_press_gateway($1,$2,$3::jsonb) result', [a.p_owner, a.p_action, JSON.stringify(a.p)]],
    mwcp_execution_review: a => ['select public.mwcp_execution_review($1,$2) result', [a.p_owner, a.p_job]],
    mwcp_wave_review: a => ['select public.mwcp_wave_review($1,$2) result', [a.p_owner, a.p_wave]],
    mwcp_wave_approve: a => ['select public.mwcp_wave_approve($1,$2,$3,$4) result', [a.p_owner, a.p_wave, a.p_manifest_hash, a.p_expected_version]],
    mwcp_execution_approve: a => ['select public.mwcp_execution_approve($1,$2,$3,$4) result', [a.p_owner, a.p_job, a.p_manifest_hash, a.p_expected_version]],
    mwcp_oauth: a => ['select public.mwcp_oauth($1,$2::jsonb) result', [a.action, JSON.stringify(a.p)]],
    mwcp_token_context: a => ['select public.mwcp_token_context($1,$2) result', [a.p_hash, a.p_resource]],
    mwcp_portal_snapshot: a => ['select public.mwcp_portal_snapshot($1,$2) result', [a.p_owner, a.p_project]],
    mwcp_provider: a => ['select public.mwcp_provider($1,$2::jsonb) result', [a.action, JSON.stringify(a.p)]],
  };
  const signed = path => 'https://storage.test/' + path;
  // Stored bytes, so service-side reads (tagging, dialogue checks) see what was written.
  const bytes = new Map();
  return repository({
    rpc: async (name, args) => {
      try {
        if (!specs[name]) throw Error('Unexpected test RPC ' + name);
        const [sql, params] = specs[name](args);
        const data = await db.transaction(async tx => { await tx.exec('set local role service_role'); return (await tx.query(sql, params)).rows[0].result; });
        return { data, error: null };
      } catch (error) { return { data: null, error }; }
    },
    auth: auth || {
      getUser: async jwt => (jwt === 'session-0'
        ? { data: { user: { id: '00000000-0000-4000-8000-000000000000', email_confirmed_at: '2026-01-01T00:00:00Z', app_metadata: { user_id: users[0] } } }, error: null }
        : { data: { user: null }, error: Error('fixture identity denied') }),
    },
    from: table => {
      // The account's provider selection (sa_users, studio_prefs) lives in tables this media-only database does not have: answered as
      // PostgREST answers a missing relation, so a job with no provider named runs on the Wallet (tests/account-provider.test.js covers the read).
      if (['sa_users', 'studio_prefs'].includes(table)) { const absent = { select: () => absent, eq: () => absent, limit: async () => ({ data: null, error: { code: 'PGRST205', message: 'relation not found' } }) }; return absent; }
      if (!['mwcp_media', 'beta_terms_acceptances'].includes(table)) throw Error('Unexpected test relation');
      const filters = [];
      const builder = {
        select: () => builder,
        eq: (key, value) => { filters.push([key, value]); return builder; },
        limit: async limit => {
          const where = filters.length ? ' where ' + filters.map(([key], i) => key + '=$' + (i + 1)).join(' and ') : '';
          return { data: (await db.query('select ' + (table === 'mwcp_media' ? 'media_id' : 'id') + ' from public.' + table + where + ' limit ' + Number(limit), filters.map(([, v]) => v))).rows, error: null };
        },
      };
      return builder;
    },
    storage: storage || {
      from: () => ({
        createSignedUploadUrl: async path => ({ data: { token: 'upload-token', signedUrl: signed('upload/' + path) }, error: null }),
        createSignedUrl: async path => ({ data: { signedUrl: signed(path) }, error: null }),
        // Like Supabase: a path with no stored object answers with a per-row error and no URL.
        createSignedUrls: async paths => {
          const stored = new Set((await db.query("select name from storage.objects where bucket_id='mwcp-media' and name=any($1)", [paths])).rows.map(r => r.name));
          return { data: paths.map(path => stored.has(path) ? { path, signedUrl: signed(path), error: null } : { path, signedUrl: null, error: 'Object not found' }), error: null };
        },
        // Supabase records size and mimetype in the object metadata, which finalize checks.
        upload: async (path, body, { contentType, upsert }) => {
          if (upsert) await db.query("delete from storage.objects where bucket_id='mwcp-media' and name=$1", [path]);
          await db.query("insert into storage.objects(bucket_id,name,metadata) values('mwcp-media',$1,$2::jsonb)", [path, JSON.stringify({ size: body.length, mimetype: contentType })]);
          bytes.set(path, Buffer.from(body));
          return { data: { path }, error: null };
        },
        remove: async paths => {
          for (const path of paths) { bytes.delete(path); await db.query("delete from storage.objects where bucket_id='mwcp-media' and name=$1", [path]); }
          return { data: paths, error: null };
        },
        download: async path => (bytes.has(path) ? { data: new Blob([bytes.get(path)]), error: null } : { data: null, error: Error('fixture object missing') }),
      }),
    },
  });
}

export const sdkService = { role: 'sdk', name: 'morpheus-cloud-sdk', version: 'test', defaultOrigin: 'https://plugin.test', redirectPolicy: 'allowlist', ui: '<!doctype html><title>workspace</title>' };

export async function stack({ service = mcpService, env = {}, discover, fetchOutput, storyAtom, transcribe, trimTail, runFfmpeg, replicate, videoPrompter = null, higgsfield, waveFor } = {}) {
  const db = await fixture();
  const token = nonce();
  await db.query("update public.mwcp_tokens set hash=$1 where hash='token0'", [hash(token)]);
  const environment = { PUBLIC_ORIGIN: 'https://plugin.test', HOMEPAGE_ORIGIN: 'https://home.test', NODE_ENV: 'test', ROUTES_NOT_READY: '', ...env };
  const base = makeRepo(db);
  // waveFor(wave) wraps the wave gateway for one test (the app copies the repo, so the wrap must be made here).
  const repo = waveFor ? { ...base, wave: waveFor(base.wave) } : base;
  const app = createApp({ env: environment, service, repo, discover, fetchOutput, storyAtom: storyAtom?.(repo), transcribe, trimTail, runFfmpeg, replicate, videoPrompter, higgsfield });
  const server = app.listen(0, '127.0.0.1');
  await new Promise(r => server.on('listening', r));
  const url = 'http://127.0.0.1:' + server.address().port;
  const rpc = async (method, params = {}, { client, auth = token, ua } = {}) => {
    const r = await fetch(url + '/mcp' + (client ? '?client=' + client : ''), {
      method: 'POST',
      headers: { 'content-type': 'application/json', accept: 'application/json, text/event-stream', ...(auth ? { authorization: 'Bearer ' + auth } : {}), ...(ua ? { 'user-agent': ua } : {}) },
      body: JSON.stringify({ jsonrpc: '2.0', id: 1, method, params }),
    });
    return { status: r.status, headers: r.headers, body: await r.json().catch(() => null) };
  };
  const call = async (name, args = {}, options) => (await rpc('tools/call', { name, arguments: args }, options)).body.result;
  return { db, repo, app, token, url, rpc, call, close: async () => { await new Promise(r => server.close(r)); await db.close(); } };
}
