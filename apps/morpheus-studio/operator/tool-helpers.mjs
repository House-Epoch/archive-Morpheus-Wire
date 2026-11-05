// Small helpers the chat tool registry (studio/tools.mjs) and the per-skill chat tool modules (studio/chat-tools/*.mjs) share.
import { baseName } from './convert.mjs';
export function unwrap(result) {
  if (result?.isError) throw new Error((result.content || []).map(c => c.text).filter(Boolean).join(' ') || 'tool_error');
  if (result?.structuredContent !== undefined && result.structuredContent !== null) return result.structuredContent;
  const text = (result?.content || []).filter(c => c.type === 'text').map(c => c.text).join('\n');
  try { return JSON.parse(text); } catch { return text ? { text } : {}; }
}
export const clean = o => Object.fromEntries(Object.entries(o).filter(([, v]) => v !== undefined && v !== null));
export const needProject = (ctx, args) => {
  const id = args.project_id ?? ctx.project;
  if (!id) throw new Error('project_id_required: open a project or pass project_id');
  return id;
};
export const sa = async (ctx, name, args) => unwrap(await ctx.sa(name, args));
/**
 * Only the person approves a picture (Nik 2026-10-29): a turn the Studio started on its own (a build notice or a late tool result,
 * ctx.noticeTurn) never locks the style reference or a card's picture. The person's own message, or their Approve press on the card
 * (card-decision.mjs, ctx.personApproved), does.
 */
export function needPersonApproval(ctx) {
  if (ctx?.noticeTurn === true && ctx?.personApproved !== true) {
    throw new Error('needs_person_approval: only the person approves a picture. Ask them to press Yes on the card, or wait for their answer.');
  }
}

/**
 * Identity folding. A character merged into another keeps its own node and a resolved born_from edge to the canonical character, so
 * `parents` (story_atom_graph) maps alias id -> [canonical id]. Returns only the canonical characters, in list order, each with `aliases`
 * (the names folded into it). A parent outside the list is ignored; a cycle folds into its earliest-listed member.
 * Callers pass `parents` from the same story_atom_graph read; when that read is unavailable they skip this call and keep the plain list.
 */
export function foldCharacters(nodes, parents = {}) {
  const list = (Array.isArray(nodes) ? nodes : []).filter(n => n && (n.node ?? n.id) != null);
  const idOf = n => n.node ?? n.id;
  const order = new Map(list.map((n, i) => [idOf(n), i]));
  const parentOf = id => (Array.isArray(parents?.[id]) ? parents[id] : []).find(p => order.has(p));
  const rootOf = id => {
    const path = [], at = new Map();
    let cur = id;
    while (cur !== undefined && !at.has(cur)) { at.set(cur, path.length); path.push(cur); cur = parentOf(cur); }
    if (cur === undefined) return path[path.length - 1];
    return path.slice(at.get(cur)).reduce((a, b) => (order.get(b) < order.get(a) ? b : a));
  };
  const rootById = new Map(list.map(n => [idOf(n), rootOf(idOf(n))]));
  return list.filter(n => rootById.get(idOf(n)) === idOf(n)).map(n => ({
    ...n,
    aliases: [...new Set(list.filter(a => idOf(a) !== idOf(n) && rootById.get(idOf(a)) === idOf(n)).map(a => a.name).filter(Boolean))],
  }));
}
/**
 * The places the story graph shows on their own: a location inside another (its `fields.parent` names that place) is drawn under its
 * parent, so it is not asked for a picture of its own (Nik 2026-10-30: "not the nested only the parent"). `fullOf(node)` is the node
 * read with story_atom_node (or null when that read failed, which keeps the place). Returns the list in order, without nested places.
 */
export function parentPlaces(nodes, fullOf) {
  return (Array.isArray(nodes) ? nodes : []).filter(n => n && (!String(fullOf(n)?.fields?.parent ?? '').trim() || fullOf(n)?.fields?.room_matters === true));
}
export const obj = (properties, required) => ({ type: 'object', properties, ...(required ? { required } : {}), additionalProperties: false });
export const PID = { type: 'string', pattern: '^project_[a-z0-9_]{1,160}$' };
// No id pattern for the model: Story Atom checks its own ids, and the schema stays within the chat cap.
export const PID_NOTE = { type: 'string', description: 'Default: open.' };
export const ATTACHED = { type: 'boolean', description: 'The script the person attached. Alone: no text, no attachment_id.' };
export const ATTACHMENT = { type: 'string', pattern: '^att_[0-9a-f]{16}$', description: 'Only an id shown in a note (att_...). Never make one up.' };
/** The person's attached script for the open project (a pasted script, else the newest readable document file); the model never copies it. */
export async function attachedSource(ctx) {
  const source = ctx.project ? await ctx.store.getSource(ctx.person.id, ctx.project) : null;
  if (source?.text) return source;
  const doc = ctx.project && ctx.store.latestDocumentAttachment ? await ctx.store.latestDocumentAttachment(ctx.person.id, ctx.project) : null;
  if (!doc?.text) throw new Error('no_attached_script');
  return { name: baseName(doc.name), text: doc.text, words: doc.words, id: doc.id };
}
/** The full text of one chat file the person attached (by id), for build_graph and add_source. Refused when it is not readable. */
export async function attachmentById(ctx, id) {
  const doc = ctx.project ? await ctx.store.getAttachmentText(ctx.person.id, ctx.project, id) : null;
  if (!doc) throw new Error('attachment_not_found');
  if (doc.convert_error || typeof doc.text !== 'string') throw new Error('attachment_unreadable');
  return { name: baseName(doc.name), text: doc.text, words: doc.words, id };
}
