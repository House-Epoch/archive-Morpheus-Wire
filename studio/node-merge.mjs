// Characters marked as one person from the graph (Nik 2026-10-30: drag a character onto another to mark them as the same person, and
// unlink them from the details panel): the graph edit's alias and unalias (skills/graph-edit), run here as the person with no chat turn,
// pinned to the nodes the graph shows, then read back by the op itself (it reports done only when a read of the graph shows the change).
//   mergeNodes({ ctx, store, user, project, body, graphEdit })   -> { merged: true, node, into, tell }     body: { node, into }
//   unmergeNodes({ ctx, store, user, project, body, graphEdit }) -> { unmerged: true, node, tell }         body: { node }
// Both are recorded in the conversation, so the chat's next turn knows who is who. Like a rename (node-rename.mjs), each is the
// person's own act: only their confirm press in the graph calls it, so no plan is stored first.
const NODE_ID = /^[a-z][a-z0-9]*(_[a-z0-9]+)*$/;

const bad = (status, message, detail) => Object.assign(new Error(message), { status, ...(detail ? { detail } : {}) });
const nodeIn = (v, code = 'invalid_node') => {
  const id = String(v ?? '');
  if (!NODE_ID.test(id) || id.length > 160) throw bad(400, code);
  return id;
};

/** The two characters a drop names, or a 400: two node ids, never the same one. */
export function mergeOf(body) {
  const node = nodeIn(body?.node ?? body?.merge ?? body?.from ?? body?.source);
  const into = nodeIn(body?.into ?? body?.keep ?? body?.target ?? body?.to, 'invalid_into');
  if (node === into) throw bad(400, 'same_node');
  return { node, into };
}
/** The character an unlink names, or a 400. */
export const unmergeOf = body => ({ node: nodeIn(body?.node) });

// Story Atom's read of a node that is gone (retired, or folded into another) is an error, not an empty answer; the op says the same.
const notFound = error => { throw /not[ _]found/i.test(String(error?.message)) ? bad(404, 'node_not_found') : error; };
/** The op's answer as a route answer: 409 while a build holds the graph, 422 with the op's plain words when it did not change. */
function settled(out, refused) {
  if (out?.held) throw bad(409, 'story_building', String(out.tell ?? '').slice(0, 300));
  if (!Array.isArray(out?.done) || !out.done.length) throw bad(422, refused, String(out?.tell ?? out?.ask ?? '').slice(0, 300));
  return String(out.tell);
}

export async function mergeNodes({ ctx, store, user, project, body, graphEdit }) {
  const { node, into } = mergeOf(body);
  // pins: the exact nodes the graph shows, so a name other nodes share never makes it ask which one, and a node that is gone is never
  // swapped for another by name.
  const out = await graphEdit({ ctx, op: 'alias', node, target: into, pins: { node, target: into } }).catch(notFound);
  const tell = settled(out, 'merge_refused');
  const a = out.names?.node?.name ?? node, b = out.names?.target?.name ?? into;
  const at = new Date().toISOString();
  await store.appendChat(user, project, [
    { role: 'user', content: `${a} and ${b} are the same person.`, node_merge: { node, into, at }, at },
    { role: 'assistant', content: tell, at },
  ]);
  return { merged: true, node, into, tell };
}

export async function unmergeNodes({ ctx, store, user, project, body, graphEdit }) {
  const { node } = unmergeOf(body);
  const out = await graphEdit({ ctx, op: 'unalias', node, pins: { node } }).catch(notFound);
  const tell = settled(out, 'unmerge_refused');
  const a = out.names?.node?.name ?? node;
  const at = new Date().toISOString();
  await store.appendChat(user, project, [
    { role: 'user', content: `${a} is a different person.`, node_unmerge: { node, at }, at },
    { role: 'assistant', content: tell, at },
  ]);
  return { unmerged: true, node, tell };
}
