// A node renamed from the graph's details panel (Nik 2026-10-30: "a little pencil icon next to the name so you can edit the name of
// the node directly"): the graph edit's rename (skills/graph-edit), run here as the person with no chat turn, pinned to the node the
// panel shows, then read back by the rename itself (it reports done only when a read of the node shows the new name).
//   renameNode({ ctx, store, user, project, body, graphEdit }) -> { renamed: true, node, name, tell }
//     body: { node, name }. The rename is recorded in the conversation, so the chat's next turn uses the new name.
// Like a card's Approve (card-decision.mjs), it is the person's own act: only their press in the panel calls it.
const NODE_ID = /^[a-z][a-z0-9]*(_[a-z0-9]+)*$/;
const NAME_MAX = 120;

const bad = (status, message, detail) => Object.assign(new Error(message), { status, ...(detail ? { detail } : {}) });

/** The node and new name a press names, or a 400. Inner whitespace collapses; control characters are refused. */
export function renameOf(body) {
  const node = String(body?.node ?? '');
  if (!NODE_ID.test(node) || node.length > 160) throw bad(400, 'invalid_node');
  const raw = typeof body?.name === 'string' ? body.name : '';
  if (/[\u0000-\u001f\u007f]/.test(raw)) throw bad(400, 'invalid_name');
  const name = raw.replace(/\s+/g, ' ').trim();
  if (!name || name.length > NAME_MAX) throw bad(400, 'invalid_name');
  return { node, name };
}

export async function renameNode({ ctx, store, user, project, body, graphEdit }) {
  const { node, name } = renameOf(body);
  // pins.node: the exact node the panel shows, so a name other nodes share never makes the rename ask which one. Its id is also the
  // name looked up when the pin no longer reads (the node is gone), so no other node is ever picked by name instead.
  const out = await graphEdit({ ctx, op: 'rename', node, pins: { node }, name }).catch(error => {
    // Story Atom's read of a node that is gone (retired, or folded into another) is an error, not an empty answer.
    throw /not found/i.test(String(error?.message)) ? bad(404, 'node_not_found') : error;
  });
  if (out?.held) throw bad(409, 'story_building', String(out.tell ?? '').slice(0, 300));
  if (!Array.isArray(out?.done) || !out.done.length) throw bad(422, 'rename_refused', String(out?.tell ?? '').slice(0, 300));
  const at = new Date().toISOString();
  await store.appendChat(user, project, [
    { role: 'user', content: `Rename it to ${name}.`, node_rename: { node, name, at }, at },
    { role: 'assistant', content: String(out.tell), at },
  ]);
  return { renamed: true, node, name, tell: String(out.tell) };
}
