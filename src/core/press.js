import { createHash } from 'node:crypto';

// The shared press contract (job MW-3, both repos build exactly this). A paid action (APPROVE, a frame regenerate, a
// REBASE choice) is approved only by a person's widget press, never by a model tool call. Story Atom receives the press
// through its person-only widget action and mints a one-time press token: press_<32 hex>, bound to {user_id, project_id,
// workspace_id, action, payload_hash}, single use, expiring in 10 minutes (sa_presses). It hands the action over with
// press_id; before anything is queued Morpheus Wire asks Story Atom POST /internal/verify_press {press_id, user_id,
// project_id, workspace_id, action, payload_hash} (SERVICE_TOKEN + X-User-Id) and proceeds only on {valid:true}.
// No press_id, or not valid: 403 and a raised flag, nothing paid.
//
// payload_hash = sha256 hex of the canonical JSON of the handed-over body without press_id: object keys sorted at every
// depth, no whitespace, undefined members left out. Story Atom hashes the body it forwards the same way.
//
// A retry of the same press (same binding) answers from what Morpheus Wire recorded when Story Atom confirmed it
// (mwcp_presses) and spends nothing new; the same press with any other binding is refused like a reused one.
export const PRESS_ACTIONS = Object.freeze(['approve', 'frame_regenerate', 'rebase']);
const PRESS_ID = /^press_[0-9a-f]{32}$/;

export const canonicalJson = v => Array.isArray(v) ? '[' + v.map(x => canonicalJson(x === undefined ? null : x)).join(',') + ']'
  : v && typeof v === 'object' ? '{' + Object.keys(v).sort().filter(k => v[k] !== undefined).map(k => JSON.stringify(k) + ':' + canonicalJson(v[k])).join(',') + '}'
  : JSON.stringify(v);
export function payloadHash(body) {
  const { press_id, ...payload } = body ?? {};
  return createHash('sha256').update(canonicalJson(payload)).digest('hex');
}

const refused = (message, status = 403) => Object.assign(Error(message), { status });
const REASON = /^[a-z][a-z0-9_]{0,40}$/;

// Runs work() only for a verified press; returns its result (or, for a retry of the same press, the recorded one).
export async function withPress(ctx, { action, project_id, workspace_id, body }, work) {
  if (!PRESS_ACTIONS.includes(action)) throw refused('invalid_request', 400);
  const flag = async (reason) => {
    // Rule 3: every failure raises a flag (held while Story Atom is unreachable). The refusal stands either way.
    await ctx.storyAtom.raiseFlag(ctx.owner, { project_id, kind: 'press_refused', node: null,
      message: 'A paid ' + action.replace('_', ' ') + ' reached Morpheus Wire without a valid press from the person (' + reason + '); nothing was queued or paid. Press the widget again.' }).catch(() => {});
  };
  const press_id = body?.press_id;
  if (typeof press_id !== 'string' || !PRESS_ID.test(press_id)) { await flag(press_id === undefined ? 'missing' : 'malformed'); throw refused('press_required'); }
  const payload_hash = payloadHash(body);
  const known = await ctx.repo.press(ctx.owner, 'read', { press_id });
  if (known) {
    const same = known.owner_user_id === ctx.owner && known.project_id === project_id && known.workspace_id === workspace_id && known.action === action && known.payload_hash === payload_hash;
    if (!same) { await flag('reused'); throw refused('press_invalid'); }
    if (known.result) return known.result;
    // Confirmed before but not finished (a crash between): every step below is idempotent, so it runs again.
  } else {
    let answer;
    try { answer = await ctx.storyAtom.verifyPress(ctx.owner, { press_id, user_id: ctx.owner, project_id, workspace_id, action, payload_hash }); }
    catch (error) {
      if (error.message === 'story_atom_unavailable' || error.message === 'story_atom_not_configured') { await flag('story_atom_unreachable'); throw refused(error.message, 503); }
      answer = null;
    }
    if (answer?.valid !== true) {
      await flag(typeof answer?.reason === 'string' && REASON.test(answer.reason) ? answer.reason : 'invalid');
      throw refused('press_invalid');
    }
    await ctx.repo.press(ctx.owner, 'record', { press_id, project_id, workspace_id, action, payload_hash });
  }
  const result = await work();
  // The work is done and paid for: an answer that cannot be recorded must not turn into a failure Story Atom would retry
  // as a new action. Unrecorded, a retry of the same press runs the idempotent steps again.
  await ctx.repo.press(ctx.owner, 'result', { press_id, result }).catch(error => ctx.log?.({ event: 'press_result_not_recorded', press_id, error: error.message }));
  return result;
}
