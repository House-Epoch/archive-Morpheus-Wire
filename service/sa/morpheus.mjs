// SA → MW handoffs (shared contract §3; Morpheus src/core/internal.js). Story Atom's widgets call Story Atom only;
// Story Atom hands the person's widget PRESSES to Morpheus Wire with the shared SERVICE_TOKEN and the person's user id,
// over *.railway.internal (MW_INTERNAL_URL). Every forward carries press_id (shared press contract, see presses.mjs);
// Morpheus verifies it with POST {SA}/internal/verify_press before anything is paid.
//   POST {MW}/internal/rebase_choices  {project_id, workspace_id, idempotency_key, rebase:[{node, choice}],
//                                        base_version_snapshot, stale_set_snapshot, press_id}                 REBASE FORM press
//   POST {MW}/internal/frame_flag      {project_id, workspace_id, decisions:[{time_point, value, job_id?}], press_id}   FRAME REVIEW press
//   POST {MW}/internal/approve_wave   {project_id, workspace_id, wave_id, manifest_hash, expected_version, estimate_credits, items_hash}   story_atom_approval approve (chat-delegated, no press) -> the approved canonical wave
//   POST {MW}/internal/approve_wave   {project_id, workspace_id, job_id}   story_atom_approval approve with job_id (chat-delegated single prepared job: cast_edit or studio_image)
//   POST {MW}/internal/approve         {project_id, workspace_id, wave_id | job_id, manifest_hash, expected_version, press_id}   APPROVE press
// Only widgets.mjs press() calls these; no model-callable tool reaches them.
import { PRESS_ID_RE } from './presses.mjs';

export const USER_HEADER = 'x-user-id';
export const REBASE_CHOICES = Object.freeze(['rebase', 'edit_only', 'keep_old']);
const fail = (code, status) => Object.assign(new Error(code), status ? { status } : {});

export function morpheusClient({ url = process.env.MW_INTERNAL_URL, serviceToken = process.env.SERVICE_TOKEN, fetchImpl = globalThis.fetch, timeoutMs = 60000 } = {}) {   // an approved production wave is real work on Morpheus' side
  const base = url ? String(url).replace(/\/+$/, '') : null;
  const enabled = Boolean(base && serviceToken);
  async function call(path, user, body, pressRequired=true) {
    if (!enabled) throw fail('MORPHEUS_NOT_CONFIGURED', 503);
    if (pressRequired && !PRESS_ID_RE.test(String(body?.press_id || ''))) throw fail('PRESS_REQUIRED', 400);   // nothing paid moves without a press
    let res;
    try {
      res = await fetchImpl(base + path, { method: 'POST', signal: AbortSignal.timeout(timeoutMs),
        headers: { 'content-type': 'application/json', authorization: 'Bearer ' + serviceToken, [USER_HEADER]: user }, body: JSON.stringify(body) });
    } catch (error) { throw fail(['TimeoutError', 'AbortError'].includes(error?.name) ? 'MORPHEUS_TIMEOUT' : 'MORPHEUS_UNAVAILABLE', 503); }
    if (res.status >= 500) throw fail('MORPHEUS_UNAVAILABLE', 503);
    const data = await res.json().catch(() => null);
    if (!res.ok) {
      // Media's structured refusal (code, message, details) is kept beside the status so a tool can show it unchanged.
      const clip = (v, n) => (typeof v === 'string' && v ? v.slice(0, n) : null);
      const details = data?.details && typeof data.details === 'object' && !Array.isArray(data.details) && JSON.stringify(data.details).length <= 4000 ? data.details : null;
      throw Object.assign(fail('MORPHEUS_REJECTED', res.status), { detail: clip(data?.error, 200),
        refusal: { code: clip(data?.code, 80), message: clip(data?.message, 400) || clip(data?.error, 400), details } });
    }
    return data ?? {};
  }
  return {
    enabled,
    reviewWave:(user,body)=>call('/internal/review_wave',user,body,false),
    confirmWave:(user,body)=>call('/internal/confirm_wave',user,body,false),
    // Agent-delegated approval (the person delegated in chat): one call approves the exact frozen binding. Nothing about the delegation is sent or stored.
    approveWave:(user,body)=>call('/internal/approve_wave',user,body,false),
    rebaseChoices(user, body) {
      if (!Array.isArray(body?.rebase) || !body.rebase.length || !body.rebase.every(r => r && typeof r.node === 'string' && REBASE_CHOICES.includes(r.choice))) throw fail('INVALID_REBASE_CHOICES', 400);
      if (typeof body.idempotency_key !== 'string' || !body.base_version_snapshot || !Array.isArray(body.stale_set_snapshot)) throw fail('INVALID_REBASE_CHOICES', 400);
      return call('/internal/rebase_choices', user, body);
    },
    frameReview: (user, body) => call('/internal/frame_flag', user, body),
    approve: (user, body) => call('/internal/approve', user, body),
  };
}
