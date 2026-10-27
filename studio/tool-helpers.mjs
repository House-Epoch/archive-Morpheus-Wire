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
export const obj = (properties, required) => ({ type: 'object', properties, ...(required ? { required } : {}), additionalProperties: false });
export const PID = { type: 'string', pattern: '^project_[a-z0-9_]{1,160}$' };
// No id pattern for the model: Story Atom checks its own ids, and the schema stays within the chat cap.
export const PID_NOTE = { type: 'string', description: 'Default: open.' };
export const ATTACHED = { type: 'boolean', description: 'Use the script the person attached in this chat, exactly as attached.' };
export const ATTACHMENT = { type: 'string', pattern: '^att_[0-9a-f]{16}$', description: 'Chat file id (att_...) from its note: the full text.' };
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
