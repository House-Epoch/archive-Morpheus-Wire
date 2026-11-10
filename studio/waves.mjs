// Server-side spend approval for a Morpheus wave. The press ticket stays here, keyed by person + wave, and is never returned.
//   call(person, name, args) -> raw MCP tool result { structuredContent, content, isError, _meta } from the person's SDK service.
//   payerCheck(person) -> payer id, or throws a coded error. Runs before any preview is minted and before any press (fail closed).
//   The payer is sent to Morpheus Wire on story_atom_approve (the ticket is minted for that payer). A press after the payer
//   changed is refused with payer_changed, so the person re-previews. preview / approve views carry `payer`.
// Flow: get_approval_state -> story_atom_approve (mints ticket) -> story_atom_press once. run() does it at once for the chat (no price stop); preview/approve stay for the Studio page.
const PROJECT = /^project_[a-z0-9_]{1,160}$/;
const WAVE = /^wave_[0-9a-f]{32}$/;
const PENDING = ['pending_approval', 'prepared'];
const APPROVED = ['approved', 'claimed', 'dispatching', 'submitted', 'response_received', 'ingested'];
const TTL_FALLBACK_MS = 3600000;

const fail = (status, code) => Object.assign(new Error(code), { status, code });
const pending = s => PENDING.includes(s?.state);
const approvedState = s => APPROVED.includes(s?.state);
const priced = s => typeof s?.estimate_credits === 'number' && Number.isFinite(s.estimate_credits) && s.estimate_credits >= 0;

/** Data of a raw tool result; an error result throws Error(code) with .code set. */
export function dataOf(result) {
  if (result?.isError) {
    const sc = result.structuredContent;
    const text = (result.content || []).map(c => c?.text).filter(Boolean).join(' ');
    const code = typeof sc?.code === 'string' && sc.code ? sc.code : (text || 'tool_error');
    throw Object.assign(new Error(code), { code });
  }
  if (result?.structuredContent !== undefined && result.structuredContent !== null) return result.structuredContent;
  const first = (result?.content || []).find(c => c?.type === 'text' && typeof c.text === 'string');
  if (!first) throw fail(502, 'empty_result');
  try { return JSON.parse(first.text); } catch { throw fail(502, 'invalid_result'); }
}

function validate(b) {
  const ok = b && typeof b === 'object' && typeof b.project_id === 'string' && PROJECT.test(b.project_id)
    && typeof b.workspace_id === 'string' && b.workspace_id.length >= 1 && b.workspace_id.length <= 100
    && typeof b.wave_id === 'string' && WAVE.test(b.wave_id);
  if (!ok) throw fail(400, 'invalid_request');
  return { project_id: b.project_id, workspace_id: b.workspace_id, wave_id: b.wave_id };
}

// Story Atom sends the prompt as a string; a direct Morpheus item carries { text }. Either way only the text goes on.
const vp = i => i?.video_prompt?.text ?? i?.video_prompt;

export function createWaveApprovals({ call, now = Date.now, payerCheck = async () => 'wallet' }) {
  const held = new Map(); // person.id + ':' + wave_id -> { ticket, manifest_hash, expected_version, expires_at, submitted }
  const keyOf = (person, wave_id) => person.id + ':' + wave_id;
  const expired = h => !(h.expires_at > now());

  function sweep() {
    for (const [k, h] of held) if (!h.submitted && expired(h)) held.delete(k);
  }
  const timer = setInterval(sweep, 60000);
  timer.unref?.();

  async function read(person, b) {
    const saved = dataOf(await call(person, 'get_approval_state', { project_id: b.project_id, workspace_id: b.workspace_id, wave_id: b.wave_id }));
    if (!saved || saved.project_id !== b.project_id || saved.workspace_id !== b.workspace_id || saved.wave_id !== b.wave_id) throw fail(502, 'approval_context_mismatch');
    return saved;
  }

  function view(saved, h) {
    const items = (Array.isArray(saved.items) ? saved.items : []).slice(0, 50)
      .map(i => ({ label: String(i?.label ?? ''), credits: Number.isFinite(i?.credits) ? i.credits : null,
        // The clip's video prompt, frozen on the item by the media service (Nik 2026-10-31): shown before approval, capped.
        ...(typeof vp(i) === 'string' ? { video_prompt: vp(i).slice(0, 2400) } : {}) }));
    const can = pending(saved) && !!h && !!h.ticket && !expired(h) && !h.submitted
      && h.manifest_hash === saved.manifest_hash && h.expected_version === saved.version;
    return {
      project_id: saved.project_id, workspace_id: saved.workspace_id, wave_id: saved.wave_id, state: saved.state,
      title: saved.title ?? null, project_name: saved.project_name ?? null, workspace_name: saved.workspace_name ?? null,
      estimate_credits: priced(saved) ? saved.estimate_credits : null, items,
      can_approve: can, expires_at: h && !expired(h) ? new Date(h.expires_at).toISOString() : null,
    };
  }

  async function previewWave(person, body, payer) {
    const b = validate(body);
    sweep();
    const key = keyOf(person, b.wave_id);
    const saved = await read(person, b);
    const prior = held.get(key);
    if (prior?.submitted) return view(saved, prior);
    if (!pending(saved)) return view(saved, null);
    const out = await call(person, 'story_atom_approve', {
      ...b, manifest_hash: saved.manifest_hash, expected_version: saved.version, estimate_credits: priced(saved) ? saved.estimate_credits : null, payer,
    });
    if (out?.isError) dataOf(out);
    const meta = out?._meta ?? out?.structuredContent?._meta;
    const ticket = meta?.['story_atom/press_ticket'];
    const binding = meta?.['story_atom/approval'];
    if (typeof ticket !== 'string' || !ticket || !binding) throw fail(502, 'preview_unavailable');
    // A concurrent approve may have submitted while we were minting; never replace a submitted entry.
    const again = held.get(key);
    if (again?.submitted) return view(saved, again);
    const h = {
      ticket, manifest_hash: binding.manifest_hash, expected_version: binding.expected_version, payer,
      expires_at: Date.parse(binding.ticket_expires_at) || now() + TTL_FALLBACK_MS, submitted: false,
    };
    held.set(key, h);
    return view(saved, h);
  }

  async function reread(person, b, last, h, key) {
    let saved = last;
    try { saved = await read(person, b); } catch { return { ...view(last, h), outcome: 'unconfirmed' }; }
    if (approvedState(saved)) { held.delete(key); return { ...view(saved, null), outcome: 'approved' }; }
    return { ...view(saved, h), outcome: 'unconfirmed' };
  }

  async function approveWave(person, body, payer) {
    const b = validate(body);
    const key = keyOf(person, b.wave_id);
    const h = held.get(key);
    if (!h || (!h.submitted && expired(h))) { if (h) held.delete(key); throw fail(409, 'preview_expired'); }
    if (h.submitted) {
      const saved = await read(person, b);
      return approvedState(saved) ? { ...view(saved, null), outcome: 'approved' } : { ...view(saved, h), outcome: 'unconfirmed' };
    }
    const saved = await read(person, b);
    // The read was async: another click may have submitted, or the entry may have gone.
    if (held.get(key) !== h) throw fail(409, 'preview_expired');
    if (h.submitted) return { ...view(saved, h), outcome: approvedState(saved) ? 'approved' : 'unconfirmed' };
    if (h.payer !== payer) throw fail(409, 'payer_changed');
    if (!pending(saved)) {
      held.delete(key);
      return { ...view(saved, null), outcome: approvedState(saved) ? 'approved' : 'not_pending' };
    }
    if (saved.manifest_hash !== h.manifest_hash || saved.version !== h.expected_version) {
      held.delete(key);
      return { ...view(saved, null), outcome: 'stale' };
    }
    h.submitted = true; // before awaiting the press: a second click can never press again
    try {
      const out = await call(person, 'story_atom_press', {
        ticket: h.ticket, payload: { wave_id: b.wave_id, manifest_hash: h.manifest_hash, expected_version: h.expected_version },
      });
      if (out?.isError) dataOf(out);
    } catch (error) {
      if (error?.code === 'PRESS_NOT_FROM_WIDGET' || error?.message === 'PRESS_NOT_FROM_WIDGET') {
        held.delete(key);
        throw fail(409, 'preview_expired');
      }
      return reread(person, b, saved, h, key); // never retry the press
    }
    return reread(person, b, saved, h, key);
  }

  async function preview(person, body) {
    const b = validate(body);
    const payer = await payerCheck(person);
    return { ...await previewWave(person, b, payer), payer };
  }
  async function approve(person, body) {
    const b = validate(body);
    const payer = await payerCheck(person);
    return { ...await approveWave(person, b, payer), payer };
  }

  // The wave runs at once: preview (mints the ticket), then press when the view says it can be approved. No price is required.
  async function run(person, body) {
    const b = validate(body);
    const shown = await preview(person, b);
    if (!shown.can_approve) return { ...shown, outcome: 'not_pending' };
    return approve(person, b);
  }

  return { preview, approve, run, heldCount: () => held.size, close: () => clearInterval(timer) };
}
