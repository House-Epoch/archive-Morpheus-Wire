const canonical = /^[a-z][a-z0-9]*(?:_[a-z0-9]+)+$/;
const fail = (code, status = 400) => Object.assign(new Error(code), {code, status});
export function canonicalId(value, prefix) {
 if (typeof value !== 'string' || !canonical.test(value) || (prefix && !value.startsWith(prefix + '_'))) throw fail('INVALID_CANONICAL_IDENTIFIER');
 return value;
}
function scope(value, workspace = false) {
 const result = {p_owner: canonicalId(value.owner_user_id, 'user'), p_project: canonicalId(value.project_id, 'project')};
 if (workspace) result.p_workspace = canonicalId(value.workspace_id, 'workspace');
 return result;
}
export function createMediaRpc({url, secret, fetch: request = globalThis.fetch}) {
 const origin = new URL(url);
 if (origin.protocol !== 'https:' && !(origin.protocol === 'http:' && ['localhost','127.0.0.1'].includes(origin.hostname))) throw fail('INVALID_DATABASE_ORIGIN');
 if (typeof secret !== 'string' || !secret) throw fail('DATABASE_SECRET_REQUIRED');
 return async (name, args) => {
  if (!/^mw_media_[a-z_]+$/.test(name)) throw fail('INVALID_MEDIA_RPC');
  const response = await request(new URL('/rest/v1/rpc/' + name, origin), {
   method: 'POST', headers: {apikey: secret, ...(secret.startsWith('sb_secret_') ? {} : {authorization: 'Bearer ' + secret}), 'content-type': 'application/json'},
   body: JSON.stringify(args), signal: AbortSignal.timeout(15000)
  });
  let body;
  try { body = await response.json(); } catch { throw fail('MEDIA_STORAGE_UNAVAILABLE',502); }
  if (!response.ok) throw fail(/^[A-Z][A-Z0-9_]+$/.test(body?.message || '') ? body.message : 'MEDIA_STORAGE_FAILURE', response.status);
  return body;
 };
}
export function createMediaStorage({rpc}) {
 if (typeof rpc !== 'function') throw fail('MEDIA_RPC_REQUIRED');
 return Object.freeze({
  prepare: value => rpc('mw_media_prepare', {...scope(value,true), p_manifest:value.manifest}),
  approve: value => rpc('mw_media_approve', {...scope(value,true), p_run:canonicalId(value.run_id,'run'), p_hash:value.manifest_hash, p_version:value.manifest_version, p_approval:canonicalId(value.approval_id,'approval')}),
  readRun: value => rpc('mw_media_read', {...scope(value,true), p_run:canonicalId(value.run_id,'run')}),
  pending: () => rpc('mw_media_pending', {}),
  claim: value => rpc('mw_media_claim', {...scope(value),p_job:canonicalId(value.job_id,'job')}),
  dispatched: value => rpc('mw_media_dispatched', {...scope(value),p_job:canonicalId(value.job_id,'job'),p_receipt:value.receipt}),
  result: value => rpc('mw_media_result', {...scope(value),p_job:canonicalId(value.job_id,'job'),p_output:value.output}),
  complete: value => rpc('mw_media_complete', {...scope(value),p_job:canonicalId(value.job_id,'job'),p_object:value.object}),
  flag: value => rpc('mw_media_flag',{...scope(value),p_run:canonicalId(value.run_id,'run'),p_job:value.job_id?canonicalId(value.job_id,'job'):null,p_kind:value.kind,p_node:canonicalId(value.node),p_message:value.message,p_failure_key:value.failure_key??null}),
  fail: value => rpc('mw_media_fail', {...scope(value),p_job:canonicalId(value.job_id,'job'),p_code:value.code,p_uncertain:value.uncertain===true}),
  availability: available => rpc('mw_media_availability',{p_available:available===true}),
  claimDeliveries: (limit=50) => rpc('mw_media_delivery_claim',{p_limit:limit}),
  finishDelivery: value => rpc('mw_media_delivery_finish',{...scope(value),p_delivery:canonicalId(value.delivery_id,'delivery'),p_lease:canonicalId(value.lease_token,'lease'),p_delivered:value.delivered===true})
 });
}
