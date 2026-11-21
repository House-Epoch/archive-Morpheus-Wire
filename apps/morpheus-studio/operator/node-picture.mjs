// A picture dropped on a graph node (Nik 2026-10-30: "users should be able to drag and drop images into the nodes directly too to use
// them as identify for location and prop as well"): the dropped file becomes that character's, place's or prop's identity picture.
//   pictureOnNode({ ctx, store, files, user, project, body, runTool }) -> { saved: true, node, name, kind, media_id, result }
//     body: { node, attachment_id }. The file was uploaded first (POST /studio-api/attachments), which put it in Morpheus Wire.
//     Written straight to the story by this server, with no chat turn: the same write the chat's media link makes (role icon), so the
//     minor-safety check (minorPictureCheck) runs on it. The drop is recorded in the conversation, so the chat's next turn reads it.
// Like a card's Approve (card-decision.mjs), it is the person's own act: only their press in the navigator calls it.
import { randomUUID } from 'node:crypto';
import { ATTACHMENT_ID, attachmentRef } from './attachments.mjs';
import { wrapOutput } from './chat.mjs';
import { unwrap } from './tool-helpers.mjs';

const NODE_ID = /^[a-z][a-z0-9]*(_[a-z0-9]+)*$/;
// Story Atom's kinds for the records an identity picture belongs on.
const KIND = { characters: 'cast', character: 'cast', cast: 'cast', locations: 'location', location: 'location', props: 'prop', prop: 'prop' };

const bad = (status, message, detail) => Object.assign(new Error(message), { status, ...(detail ? { detail } : {}) });

/** The node and file a drop names, or a 400. */
export function dropOf(body) {
  const node = String(body?.node ?? ''), attachment = String(body?.attachment_id ?? '');
  if (!NODE_ID.test(node) || node.length > 160) throw bad(400, 'invalid_node');
  if (!ATTACHMENT_ID.test(attachment)) throw bad(400, 'invalid_attachment_id');
  return { node, attachment };
}

export async function pictureOnNode({ ctx, store, files, user, project, body, runTool }) {
  const drop = dropOf(body);
  const file = await files.getAttachment(user, project, drop.attachment);
  if (!file) throw bad(404, 'attachment_not_found');
  if (file.kind !== 'image') throw bad(415, 'not_a_picture');
  // The upload records why a picture did not reach Morpheus Wire (a GIF, the service down); without a media_id nothing can be linked.
  if (!file.media_id) throw bad(409, 'picture_not_stored', file.media_error);
  const read = await Promise.resolve(ctx.sa('story_atom_node', { project_id: project, node: drop.node })).then(unwrap).catch(() => null);
  const node = read?.node ?? read;
  if (!node || node.id !== undefined && node.id !== drop.node) throw bad(404, 'node_not_found');
  const kind = KIND[String(node.kind ?? '').toLowerCase()];
  if (!kind) throw bad(422, 'node_kind');
  const name = String(node.name ?? node.label ?? drop.node).trim() || drop.node;

  const args = { action: 'link', node: drop.node, media_id: file.media_id, role: 'icon', project_id: project };
  const out = await runTool({ ...ctx, personApproved: true }, 'media', JSON.stringify(args));
  if (!out.ok) throw bad(502, 'picture_link_failed', String(out.data?.error ?? '').slice(0, 200));
  const data = out.data && typeof out.data === 'object' ? out.data : { value: out.data };
  // The minor-safety check answers with a refusal the person reads (linked false, tell); nothing was saved, so nothing is recorded.
  if (data.linked === false) throw bad(422, 'picture_refused', String(data.tell ?? '').slice(0, 400));

  const text = JSON.stringify(data);
  const id = 'drop_' + randomUUID().replace(/-/g, '').slice(0, 12);
  const at = new Date().toISOString();
  const ref = attachmentRef({ id: drop.attachment, ...file });
  await store.appendChat(user, project, [
    { role: 'user', content: `Use this picture for ${name}.`, files: [ref], picture_drop: { node: drop.node, name, kind, attachment: drop.attachment, at }, at },
    { role: 'assistant', id: id.slice(5), content: `${name}'s picture is saved.`, tool_calls: [{ id, type: 'function', function: { name: 'media', arguments: JSON.stringify(args) } }], at },
    { role: 'tool', tool_call_id: id, name: 'media', ok: true, content: wrapOutput(text.slice(0, 12000)), structured: text.length < 4000 ? data : null, at },
  ]);
  return { saved: true, node: drop.node, name, kind, media_id: file.media_id, result: data };
}
