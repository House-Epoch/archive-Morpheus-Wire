// "Generate the rest" (Nik 2026-10-30: "there should be a button to just auto generate the rest of cast and locations and then
// generate references"). One press makes a first picture card for every parent cast member and place still missing its identity
// picture (allIdentitiesNeeds: aliases folded into their character, rooms inside another place left out), then asks for the
// references wave. The press approves the free pictures it makes (Nik 2026-10-30: "It should just be auto-approved. Auto-approve
// and go populate the graph"): each first picture (fill_fields explore, no paid press) is linked on its node at once, the way an
// Approve press links it. Pictures go to the graph, not the chat (Nik: "the media should write directly to the graph and not in
// chat"): the chat gets one closing list of what was saved. Paid work still waits: the references wave's card shows its
// price for the person to approve.
// Every remaining item in one press (Nik 2026-10-30: "for the auto gen it should do all remaining items").
//   fillRest({ ctx, store, user, project, runTool }) -> { made: [{ name, ok }], remaining, wave: { ok } | null }
// The references request is recorded in the conversation the way a card press is (card-decision.mjs), so its card shows.
import { randomUUID } from 'node:crypto';
import { wrapOutput } from './chat.mjs';
import { allIdentitiesNeeds } from './chat-tools/create-cover.mjs';

async function record(store, user, project, name, args, out, content) {
  const data = out?.data && typeof out.data === 'object' ? out.data : { value: out?.data ?? null };
  const text = JSON.stringify(data);
  const id = 'board_' + randomUUID().replace(/-/g, '').slice(0, 12);
  const at = new Date().toISOString();
  await store.appendChat(user, project, [
    { role: 'assistant', id: id.slice(6), content, tool_calls: [{ id, type: 'function', function: { name, arguments: JSON.stringify(args) } }], at },
    { role: 'tool', tool_call_id: id, name, ok: Boolean(out?.ok), content: wrapOutput(text.slice(0, 12000)), structured: text.length < 4000 ? data : null, at },
  ]);
}

export async function fillRest({ ctx, store, user, project, runTool }) {
  const check = await allIdentitiesNeeds(ctx, project);
  const todo = [...check.cast, ...check.locations].filter(n => !n.pictured);
  // Every picture at once (Nik 2026-11-02: "everything can be parallel"). Only the style lock is shared: the first picture to find
  // the style unlocked starts it, and the others wait for that same lock.
  let lockingStyle = null;
  const lockStyle = async () => {
    const locked = await runTool({ ...ctx, personApproved: true }, 'cover', JSON.stringify({ action: 'style_ref', project_id: project }));
    if (!locked?.ok || (!locked?.data?.linked && !locked?.data?.held)) {
      const styleExp = await runTool(ctx, 'fill_fields', JSON.stringify({ action: 'explore', node: 'the story look', use_sample_input: true }));
      const stylePick = Array.isArray(styleExp?.data?.explore) ? styleExp.data.explore[0]?.id : null;
      if (stylePick) await runTool({ ...ctx, personApproved: true }, 'cover', JSON.stringify({ action: 'style_ref', explore_id: stylePick, explore_ids: [stylePick], project_id: project }));
    }
  };
  const made = await Promise.all(todo.map(async n => {
    // fill_fields takes the project from the context and refuses a project_id (live 2026-10-30 21:59 UTC: invalid_arguments).
    // fresh: always a new free first picture. Without it a node that already has an unsaved preview card is read as an edit of
    // that card, which is paid and refused without the person's press (live 2026-10-30 23:05 UTC: "Not edited: ... 1.5 credits").
    const args = { action: 'explore', node: n.id, fresh: true };
    let out = await runTool(ctx, 'fill_fields', JSON.stringify(args));
    if (out?.data?.ready === false) {
      lockingStyle ??= lockStyle();
      await lockingStyle;
      out = await runTool(ctx, 'fill_fields', JSON.stringify(args));
    }
    const pick = Boolean(out?.ok) && Array.isArray(out.data?.explore) ? out.data.explore[0]?.id : null;
    let saved = false;
    if (pick) {
      // The same write an Approve press makes (card-decision.mjs), approved by this press.
      const link = { action: 'link', name: n.name, explore_id: pick, role: 'icon', project_id: project };
      const linked = await runTool({ ...ctx, personApproved: true }, 'media', JSON.stringify(link));
      saved = Boolean(linked?.ok);
    }
    return { name: n.name, ok: saved };
  }));
  const remaining = Math.max(0, todo.length - made.length);
  if (made.length) {
    const done = made.filter(m => m.ok).map(m => m.name), missed = made.filter(m => !m.ok).map(m => m.name);
    await store.appendChat(user, project, [{ role: 'assistant', id: randomUUID().replace(/-/g, '').slice(0, 12), at: new Date().toISOString(),
      content: `Saved ${done.length} picture${done.length === 1 ? '' : 's'} to the story: ${done.join(', ') || 'none'}.` + (missed.length ? ` Not made: ${missed.join(', ')}.` : '') }]);
  }
  // The references wave follows once every missing picture has a card; its own card shows the price and waits for the person.
  let wave = null;
  if (!remaining) {
    const args = { action: 'request_approval', wave: 'references', project_id: project };
    const out = await runTool(ctx, 'wave', JSON.stringify(args));
    const ready = Boolean(out?.ok) && out.data?.ready !== false;
    await record(store, user, project, 'wave', args, out, ready
      ? 'The reference pictures are ready to make: their card shows the price and waits for your approval.'
      : `The reference pictures are not ready yet: ${String(out?.data?.tell ?? out?.data?.error ?? 'they could not be requested').slice(0, 300)}`);
    wave = { ok: ready };
  }
  return { made, remaining, wave };
}
