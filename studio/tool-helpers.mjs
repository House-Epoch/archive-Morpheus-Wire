// Small helpers the chat tool registry (studio/tools.mjs) and the per-skill chat tool modules (studio/chat-tools/*.mjs) share.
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
export const PID_NOTE = { ...PID, description: 'Defaults to the open project.' };
export const ATTACHED = { type: 'boolean', description: 'Use the script the person attached in this chat, exactly as attached.' };
/** The person's attached script for the open project; the model never copies it. */
export async function attachedSource(ctx) {
  const source = ctx.project ? await ctx.store.getSource(ctx.person.id, ctx.project) : null;
  if (!source?.text) throw new Error('no_attached_script');
  return source;
}
