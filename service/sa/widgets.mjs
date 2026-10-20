// WIDGET ACTIONS (SA-3, shared press contract). Model-callable tools PREVIEW or RECORD only (no spend); the paid step is
// the person's press in the widget, which reaches Story Atom through story_atom_press (app-only, see presses.mjs).
//   APPROVE        preview: story_atom_approve       press → Morpheus POST /internal/approve        action approve
//   FRAME REVIEW   preview: story_atom_frame_review  press → Morpheus POST /internal/frame_flag     action frame_regenerate
//   REBASE FORM    preview/record: story_atom_rebase press → Morpheus POST /internal/rebase_choices action rebase
// Every preview result carries the widget ticket in `_meta` only. Every forward carries press_id; Morpheus verifies it.
import { createHash } from 'node:crypto';
import { isTimePoint } from './ids.mjs';
import { ownedProject } from './projects.mjs';
import { getWorkspace } from './workspaces.mjs';
import { rebaseForm, FRAME_VALUES } from './media.mjs';
import { staleSet, currentLinks } from './stale.mjs';
import { raiseFlag } from './flags.mjs';
import { REBASE_CHOICES } from './morpheus.mjs';
import { mintPress, payloadHash, issueTicket, readTicket, canonical } from './presses.mjs';

const WAVE_RE = /^wave_[0-9a-f]{32}$/, JOB_RE = /^job_[0-9a-f]{32}$/, HASH_RE = /^[0-9a-f]{64}$/;
const fail = (code, problems) => { throw Object.assign(new Error(code), problems ? { problems } : {}); };
const widgetMeta = (ctx, user, project_id, workspace_id, action) => ({ 'story_atom/press_ticket': issueTicket(ctx.pressSecret, { user_id: user, project_id, workspace_id, action }) });

// --- payload checks (the same for the model's preview and the person's press) ----------------------------------------
function approvalOf(a) {
  const problems = [];
  if (Boolean(a.wave_id) === Boolean(a.job_id)) problems.push('give wave_id or job_id');
  if (a.wave_id && !WAVE_RE.test(a.wave_id)) problems.push('wave_id looks like wave_<32 hex>');
  if (a.job_id && !JOB_RE.test(a.job_id)) problems.push('job_id looks like job_<32 hex>');
  if (!HASH_RE.test(String(a.manifest_hash || ''))) problems.push('manifest_hash is the 64-hex hash from request_wave_approval');
  if (!Number.isInteger(a.expected_version) || a.expected_version < 1) problems.push('expected_version is the wave version from request_wave_approval');
  if (problems.length) fail('INVALID_APPROVAL', problems);
  return { ...(a.wave_id ? { wave_id: a.wave_id } : { job_id: a.job_id }), manifest_hash: a.manifest_hash, expected_version: a.expected_version };
}

function decisionsOf(ws, decisions) {
  if (!Array.isArray(decisions) || !decisions.length || decisions.length > 6) fail('INVALID_FRAME_DECISIONS', ['1 to 6 decisions, one per frame']);
  return decisions.map(d => {
    if (!d || !isTimePoint(d.time_point) || !FRAME_VALUES.includes(d.value) || (d.job_id !== undefined && !JOB_RE.test(String(d.job_id)))) fail('INVALID_FRAME_DECISIONS', ['each decision: {time_point, value: regenerate|edit|keep, job_id?}']);
    if (!ws.time_points.includes(d.time_point)) fail('TIME_POINT_NOT_IN_WORKSPACE');
    return { time_point: d.time_point, value: d.value, ...(d.job_id ? { job_id: d.job_id } : {}) };
  });
}

function choicesOf(rebase) {
  if (!Array.isArray(rebase) || !rebase.length || rebase.length > 100 || !rebase.every(r => r && typeof r.node === 'string' && REBASE_CHOICES.includes(r.choice)))
    fail('INVALID_REBASE_CHOICES');
  const byNode = new Map(rebase.map(r => [r.node, r.choice]));   // one answer per node; the last one counts
  return [...byNode].sort(([a], [b]) => (a < b ? -1 : 1)).map(([node, choice]) => ({ node, choice }));
}

/**
 * The REBASE forward body at press time (Astra warning 3): the choices plus what they were decided on.
 *   base_version_snapshot {node: version} of every node answered; stale_set_snapshot = the workspace stale_set [{node, media_id}].
 *   idempotency_key = rebase_ + sha256(canonical [project_id, workspace_id, choices, base_version_snapshot, stale_set_snapshot])
 * The same press retried gives the same key; a new edit (new version or new stale set) gives a new key.
 */
export async function rebaseBody(store, project_id, workspace_id, rebase) {
  const choices = choicesOf(rebase);
  const base_version_snapshot = {};
  for (const { node } of choices) {
    const n = await store.get('sa_nodes', { project_id, id: node });
    if (!n) fail('NO_SUCH_NODE');
    base_version_snapshot[node] = n.version;
  }
  const stale_set_snapshot = (await staleSet(store, project_id, workspace_id)).map(i => ({ node: i.node, media_id: i.media_id }))
    .sort((a, b) => canonical(a) < canonical(b) ? -1 : 1);
  const idempotency_key = 'rebase_' + createHash('sha256').update(canonical([project_id, workspace_id, choices, base_version_snapshot, stale_set_snapshot])).digest('hex').slice(0, 48);
  return { project_id, workspace_id, idempotency_key, rebase: choices, base_version_snapshot, stale_set_snapshot };
}

const recordDraft = async (store, project_id, ws, key, value) =>
  store.update('sa_workspaces', { project_id, id: ws.id }, { press_drafts: { ...(ws.press_drafts || {}), [key]: { ...value, at: new Date().toISOString() } } });

// --- model-callable previews (no spend) ------------------------------------------------------------------------------
export async function previewApprove(ctx, user, a) {
  await ownedProject(ctx.store, user, a.project_id);
  await getWorkspace(ctx.store, a.project_id, a.workspace_id);
  const approval = approvalOf(a);
  return { widget: 'approve', project_id: a.project_id, workspace_id: a.workspace_id, ...approval,
    estimate_credits: Number.isFinite(a.estimate_credits) ? a.estimate_credits : null, buttons: ['not_yet', 'approve'],
    how: 'Shown to the person in the APPROVE widget. Nothing is approved or paid until the person presses APPROVE; a chat yes is not approval.',
    _meta: widgetMeta(ctx, user, a.project_id, a.workspace_id, 'approve') };
}

export async function previewFrameReview(ctx, user, a) {
  const { store } = ctx;
  await ownedProject(store, user, a.project_id);
  const ws = await getWorkspace(store, a.project_id, a.workspace_id);
  const ids = a.time_points?.length ? a.time_points : ws.time_points.slice(0, 6);
  if (ids.length > 6 || ids.some(t => !ws.time_points.includes(t))) fail('TIME_POINT_NOT_IN_WORKSPACE');
  const frames = [];
  for (const id of ids) {
    const tp = await store.get('sa_time_points', { project_id: a.project_id, id });
    const frame = currentLinks(tp?.media).filter(l => l.role === 'frame' && (!l.workspace_id || l.workspace_id === ws.id)).at(-1);
    frames.push({ time_point: id, media_id: frame?.media_id ?? null, decision: tp?.frame_review?.[ws.id]?.value ?? null });
  }
  const recorded = a.decisions ? decisionsOf(ws, a.decisions) : null;
  if (recorded) await recordDraft(store, a.project_id, ws, 'frame_regenerate', { decisions: recorded });
  return { widget: 'frame_review', project_id: a.project_id, workspace_id: ws.id, frames, ...(recorded ? { recorded } : {}), choices: FRAME_VALUES,
    how: 'Shown in the FRAME REVIEW widget. A regenerate is approved only by the person pressing it there (the press is the approval); decisions recorded here start nothing.',
    _meta: widgetMeta(ctx, user, a.project_id, ws.id, 'frame_regenerate') };
}

export async function previewRebase(ctx, user, a) {
  const { store } = ctx;
  await ownedProject(store, user, a.project_id);
  const ws = await getWorkspace(store, a.project_id, a.workspace_id);
  const form = await rebaseForm(store, a.project_id, ws.id);
  const recorded = a.rebase ? choicesOf(a.rebase) : null;
  if (recorded) await recordDraft(store, a.project_id, ws, 'rebase', { choices: recorded });
  return { ...form, project_id: a.project_id, ...(recorded ? { recorded } : {}),
    next: 'The person answers and presses REBASE in the REBASE FORM widget; nothing is rebuilt or paid until that press.',
    _meta: widgetMeta(ctx, user, a.project_id, ws.id, 'rebase') };
}

// --- the person's press (app-only tool story_atom_press) -------------------------------------------------------------
const FORWARD = { approve: 'approve', frame_regenerate: 'frameReview', rebase: 'rebaseChoices' };

export async function press(ctx, user, { ticket, payload = {} }) {
  const { store, morpheus } = ctx;
  const t = readTicket(ctx.pressSecret, ticket, user);
  await ownedProject(store, user, t.project_id);
  const ws = await getWorkspace(store, t.project_id, t.workspace_id);
  const base = { project_id: t.project_id, workspace_id: ws.id };
  const body = t.action === 'approve' ? { ...base, ...approvalOf(payload) }
    : t.action === 'frame_regenerate' ? { ...base, decisions: decisionsOf(ws, payload.decisions) }
    : await rebaseBody(store, t.project_id, ws.id, payload.rebase);
  const p = await mintPress(store, { user_id: user, project_id: t.project_id, workspace_id: ws.id, action: t.action, payload_hash: payloadHash(body) });
  try {
    const result = await morpheus[FORWARD[t.action]](user, { ...body, press_id: p.id });
    if (t.action !== 'approve') await recordDraft(store, t.project_id, ws, t.action, { pressed: true });
    return { pressed: t.action, project_id: t.project_id, workspace_id: ws.id, handed_to: 'morpheus_wire', result };
  } catch (e) {
    // rule 3: every failure raises a flag; nothing was paid, the person can press again
    await raiseFlag(store, { project_id: t.project_id, kind: 'press_failed', node: null,
      message: `The ${t.action.replace('_', ' ')} press could not be handed to Morpheus Wire (${e.message.toLowerCase()}${e.detail ? ': ' + e.detail : ''}); nothing was paid. Press again.` });
    throw e;
  }
}
