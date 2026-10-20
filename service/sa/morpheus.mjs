// SA → MW handoffs (shared contract §3; Morpheus src/core/internal.js). Story Atom's widgets call Story Atom only;
// Story Atom hands the person's widget actions to Morpheus Wire with the shared SERVICE_TOKEN and the person's user id,
// over *.railway.internal (MW_INTERNAL_URL):
//   POST {MW}/internal/rebase_choices  {project_id, workspace_id, idempotency_key, rebase:[{node, choice}]}   REBASE FORM
//   POST {MW}/internal/frame_flag      {project_id, workspace_id, decisions:[{time_point, value, job_id?}]}   FRAME REVIEW press
//   POST {MW}/internal/approve         {wave_id | job_id, manifest_hash, expected_version}                    APPROVE press
import { createHash } from 'node:crypto';

export const USER_HEADER = 'x-user-id';
export const REBASE_CHOICES = Object.freeze(['rebase', 'edit_only', 'keep_old']);
const fail = (code, status) => Object.assign(new Error(code), status ? { status } : {});

export function morpheusClient({ url = process.env.MW_INTERNAL_URL, serviceToken = process.env.SERVICE_TOKEN, fetchImpl = globalThis.fetch, timeoutMs = 5000 } = {}) {
  const base = url ? String(url).replace(/\/+$/, '') : null;
  const enabled = Boolean(base && serviceToken);
  async function call(path, user, body) {
    if (!enabled) throw fail('MORPHEUS_NOT_CONFIGURED', 503);
    let res;
    try {
      res = await fetchImpl(base + path, { method: 'POST', signal: AbortSignal.timeout(timeoutMs),
        headers: { 'content-type': 'application/json', authorization: 'Bearer ' + serviceToken, [USER_HEADER]: user }, body: JSON.stringify(body) });
    } catch { throw fail('MORPHEUS_UNAVAILABLE', 503); }
    if (res.status >= 500) throw fail('MORPHEUS_UNAVAILABLE', 503);
    const data = await res.json().catch(() => null);
    if (!res.ok) throw Object.assign(fail('MORPHEUS_REJECTED', res.status), { detail: typeof data?.error === 'string' ? data.error : null });
    return data ?? {};
  }
  return {
    enabled,
    // REBASE FORM answers; the idempotency key is derived from the answers so a repeated press is one decision
    rebaseChoices(user, { project_id, workspace_id, rebase, idempotency_key }) {
      if (!Array.isArray(rebase) || !rebase.length || !rebase.every(r => r && typeof r.node === 'string' && REBASE_CHOICES.includes(r.choice))) throw fail('INVALID_REBASE_CHOICES', 400);
      const key = idempotency_key || 'rebase_' + createHash('sha256').update(JSON.stringify([project_id, workspace_id, rebase])).digest('hex').slice(0, 40);
      return call('/internal/rebase_choices', user, { project_id, workspace_id, idempotency_key: key, rebase: rebase.map(r => ({ node: r.node, choice: r.choice })) });
    },
    frameReview: (user, { project_id, workspace_id, decisions }) => call('/internal/frame_flag', user, { project_id, workspace_id, decisions }),
    approve: (user, payload) => call('/internal/approve', user, payload),
  };
}
