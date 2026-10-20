import { createApp } from '../src/core/app.js';
import { hash, nonce, repository } from '../src/core/db.js';
import { fixture, users } from './helpers.js';

// Both roles are defined here so these shared tests run unchanged in either repository.
export const mcpService = { role: 'mcp', name: 'morpheus-cloud-mcp', version: 'test', defaultOrigin: 'https://plugin.test', redirectPolicy: 'open', ui: null };

// Real SQL in PGlite; only Supabase Auth identity and Storage signing are fixtures.
export function makeRepo(db) {
  const specs = {
    mwcp_execution: a => ['select public.mwcp_execution($1,$2,$3,$4::jsonb) result', [a.p_hash, a.p_resource, a.p_action, JSON.stringify(a.p)]],
    mwcp_execution_review: a => ['select public.mwcp_execution_review($1,$2) result', [a.p_owner, a.p_job]],
    mwcp_waves_gateway: a => ['select public.mwcp_waves_gateway($1,$2,$3,$4::jsonb) result', [a.p_hash, a.p_resource, a.p_action, JSON.stringify(a.p)]],
    mwcp_wave_review: a => ['select public.mwcp_wave_review($1,$2) result', [a.p_owner, a.p_wave]],
    mwcp_wave_approve: a => ['select public.mwcp_wave_approve($1,$2,$3,$4) result', [a.p_owner, a.p_wave, a.p_manifest_hash, a.p_expected_version]],
    mwcp_execution_approve: a => ['select public.mwcp_execution_approve($1,$2,$3,$4) result', [a.p_owner, a.p_job, a.p_manifest_hash, a.p_expected_version]],
    mwcp_owner: a => ['select public.mwcp_owner($1,$2,$3) result', [a.p_hash, a.p_scope, a.p_resource]],
    mwcp_gateway: a => ['select public.mwcp_gateway($1,$2,$3::jsonb,$4) result', [a.p_hash, a.p_action, JSON.stringify(a.p), a.p_resource]],
    mwcp_list_projects: a => ['select public.mwcp_list_projects($1,$2,$3,$4) result', [a.p_hash, a.p_limit, a.p_offset, a.p_resource]],
    mwcp_oauth: a => ['select public.mwcp_oauth($1,$2::jsonb) result', [a.action, JSON.stringify(a.p)]],
    mwcp_token_context: a => ['select public.mwcp_token_context($1,$2) result', [a.p_hash, a.p_resource]],
    mwcp_portal_snapshot: a => ['select public.mwcp_portal_snapshot($1,$2) result', [a.p_owner, a.p_project]],
    mwcp_provider: a => ['select public.mwcp_provider($1,$2::jsonb) result', [a.action, JSON.stringify(a.p)]],
  };
  const signed = path => 'https://storage.test/' + path;
  return repository({
    rpc: async (name, args) => {
      try {
        if (!specs[name]) throw Error('Unexpected test RPC ' + name);
        const [sql, params] = specs[name](args);
        const data = await db.transaction(async tx => { await tx.exec('set local role service_role'); return (await tx.query(sql, params)).rows[0].result; });
        return { data, error: null };
      } catch (error) { return { data: null, error }; }
    },
    auth: {
      getUser: async jwt => (jwt === 'session-0'
        ? { data: { user: { id: users[0], email_confirmed_at: '2026-01-01T00:00:00Z' } }, error: null }
        : { data: { user: null }, error: Error('fixture identity denied') }),
    },
    from: table => {
      if (!['mwcp_projects', 'sa_projects', 'beta_terms_acceptances'].includes(table)) throw Error('Unexpected test relation');
      const filters = [];
      const builder = {
        select: () => builder,
        eq: (key, value) => { filters.push([key, value]); return builder; },
        limit: async limit => {
          const where = filters.length ? ' where ' + filters.map(([key], i) => key + '=$' + (i + 1)).join(' and ') : '';
          return { data: (await db.query('select id from public.' + table + where + ' limit ' + Number(limit), filters.map(([, v]) => v))).rows, error: null };
        },
      };
      return builder;
    },
    storage: {
      from: () => ({
        createSignedUploadUrl: async path => ({ data: { token: 'upload-token', signedUrl: signed('upload/' + path) }, error: null }),
        createSignedUrl: async path => ({ data: { signedUrl: signed(path) }, error: null }),
        createSignedUrls: async paths => ({ data: paths.map(path => ({ path, signedUrl: signed(path) })), error: null }),
        // Supabase records size and mimetype in the object metadata, which finalize checks.
        upload: async (path, bytes, { contentType, upsert }) => {
          if (upsert) await db.query("delete from storage.objects where bucket_id='mwcp-media' and name=$1", [path]);
          await db.query("insert into storage.objects(bucket_id,name,metadata) values('mwcp-media',$1,$2::jsonb)", [path, JSON.stringify({ size: bytes.length, mimetype: contentType })]);
          return { data: { path }, error: null };
        },
      }),
    },
  });
}

export const sdkService = { role: 'sdk', name: 'morpheus-cloud-sdk', version: 'test', defaultOrigin: 'https://plugin.test', redirectPolicy: 'allowlist', ui: '<!doctype html><title>workspace</title>' };

export async function stack({ service = mcpService, env = {}, discover, fetchOutput } = {}) {
  const db = await fixture();
  const token = nonce();
  await db.query("update public.mwcp_tokens set hash=$1 where hash='token0'", [hash(token)]);
  const environment = { PUBLIC_ORIGIN: 'https://plugin.test', HOMEPAGE_ORIGIN: 'https://home.test', NODE_ENV: 'test', ...env };
  const server = createApp({ env: environment, service, repo: makeRepo(db), discover, fetchOutput }).listen(0, '127.0.0.1');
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
  return { db, token, url, rpc, call, close: async () => { await new Promise(r => server.close(r)); await db.close(); } };
}
