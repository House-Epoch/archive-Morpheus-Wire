// Card decisions (Nik 2026-10-29): the person's Approve / Not this press on a reviewable card.
//   approveOnCard({ ctx, store, user, project, body, runTool }) -> { decision: 'approve', card, result?, already? }
//     Written straight to the story by this server, with no chat turn: the same write the chat would make (cover style_ref for the
//     style reference (one picture); media link, role icon, for a cast member, place or prop picture). The card is stamped approved and the
//     write is recorded in the conversation, so the chat's next turn reads it.
//   rejectStamp(entries, raw) -> the stamp a person's chat message carries when they answer Not this with what to change (chat.mjs
//     stores it on their message; the chat then makes the change). On a character's card, "Make this change" is paid: true, the
//     approval of one Higgsfield edit (fill-fields castEditApproval).
// The card is found in this conversation's own chat by its explore ids: a press can only decide a card this person was shown.
import { randomUUID } from 'node:crypto';
import { wrapOutput } from './chat.mjs';

const EXPLORE_ID = /^ex_[0-9a-f]{12}$/;
const STORY_LOOK = 'the story look';

const bad = (status, message) => Object.assign(new Error(message), { status });

/** The explore card in this chat that holds exactly these sketches: its tool row, kind and subject. Null when none. */
export function findCard(entries, ids) {
  const want = ids.join(',');
  for (const e of [...(entries || [])].reverse()) {
    const shown = e?.role === 'tool' && Array.isArray(e.structured?.explore) ? e.structured.explore : null;
    if (!shown?.length) continue;
    const kind = e.structured.type === 'style' ? 'style' : 'single';
    // The card shows one picture, for the look and for anything else (ExploreCard); the press names what was on screen, in its order.
    const onCard = shown.slice(0, 1).map(x => x?.id);
    if (onCard.join(',') !== want) continue;
    const name = kind === 'style' ? STORY_LOOK : String(e.structured.node_name ?? '').trim();
    return name ? { kind, name, ids: onCard, ...(e.structured.type === 'cast' ? { cast: true } : {}) } : null;
  }
  return null;
}

/** The decision already recorded for this card, if any (a second press answers the first one). */
export function decisionOf(entries, card) {
  const key = card.ids.join(',');
  const list = Array.isArray(entries) ? entries : [];
  for (let i = list.length - 1; i >= 0; i--) {
    const e = list[i];
    if (e?.role !== 'user' || e.card_decision?.card !== key) continue;
    // Ignore a past 'approve' stamp whose recorded tool result reported linked: false (Break 5).
    if (e.card_decision.decision === 'approve') {
      const toolRow = list.slice(i + 1, i + 4).find(r => r?.role === 'tool');
      if (toolRow?.structured?.linked === false) continue;
    }
    return e.card_decision;
  }
  return null;
}

const idsOf = raw => {
  const ids = Array.isArray(raw?.explore_ids) ? raw.explore_ids : [];
  if (!ids.length || ids.length > 6 || ids.some(id => !EXPLORE_ID.test(String(id))) || new Set(ids).size !== ids.length) throw bad(400, 'invalid_explore_ids');
  return ids;
};
const stampOf = (card, decision) => ({ card: card.ids.join(','), decision, kind: card.kind, name: card.name, at: new Date().toISOString() });

export async function approveOnCard({ ctx, store, user, project, body, runTool }) {
  const ids = idsOf(body);
  const entries = await store.readChat(user, project);
  const card = findCard(entries, ids);
  if (!card) throw bad(404, 'card_not_found');
  const earlier = decisionOf(entries, card);
  if (earlier) return { decision: earlier.decision, card: card.ids, already: true };

  // The same write the chat makes, run here with the person's own tools; personApproved lets it past needPersonApproval.
  const [name, args] = card.kind === 'style'
    // cover takes no project_id (its schema refuses one): the project is the context's own (chatCtx).
    ? ['cover', { action: 'style_ref', explore_id: card.ids[0], explore_ids: card.ids }]
    : ['media', { action: 'link', name: card.name, explore_id: card.ids[0], role: 'icon', project_id: project }];
  const out = await runTool({ ...ctx, personApproved: true }, name, JSON.stringify(args));
  if (!out.ok || out.data?.linked === false) {
    throw Object.assign(bad(502, 'approve_failed'), { detail: String(out.data?.tell ?? out.data?.error ?? '').slice(0, 200) });
  }
  const data = out.data && typeof out.data === 'object' ? out.data : { value: out.data };
  const text = JSON.stringify(data);
  const id = 'board_' + randomUUID().replace(/-/g, '').slice(0, 12);
  const at = new Date().toISOString();
  const saved = card.kind === 'style' ? 'The style reference is saved as the look of the story.' : `${card.name}'s picture is saved on their card.`;
  await store.appendChat(user, project, [
    { role: 'user', content: card.kind === 'style' ? 'Yes to the style reference.' : `Yes to ${card.name}'s picture.`, card_decision: stampOf(card, 'approve'), at },
    { role: 'assistant', id: id.slice(6), content: saved, tool_calls: [{ id, type: 'function', function: { name, arguments: JSON.stringify(args) } }], at },
    { role: 'tool', tool_call_id: id, name, ok: true, content: wrapOutput(text.slice(0, 12000)), structured: text.length < 4000 ? data : null, at },
  ]);
  return { decision: 'approve', card: card.ids, result: data };
}

/** The stamp for a Not this answer, or null when the message carries none. Refused when the card is not in this chat or is decided. */
export function rejectStamp(entries, raw) {
  if (raw === undefined || raw === null) return null;
  const card = findCard(entries, idsOf(raw));
  if (!card) throw bad(404, 'card_not_found');
  if (decisionOf(entries, card)) throw bad(409, 'card_decided');
  // paid: the person pressed "Make this change" on a character's card, the approval of one 1.5-credit edit on their own Higgsfield
  // account (fill-fields castEditApproval). Only a cast card can carry it.
  return { ...stampOf(card, 'reject'), ...(raw.paid === true && card.cast ? { paid: true } : {}) };
}
