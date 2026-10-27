import { STORY_ID } from './ids.js';
import { coded } from './execution/waves.js';

// Graceful chat intake (EJ Q1, 2026-10-26): the full treatment runs through chat, so a call that leaves out its workspace is
// answered from the project rather than refused. Story Atom owns workspaces; Morpheus Wire asks it which workspaces the
// project has (POST /internal/project_workspaces) and uses the workspace only when there is exactly one. With none or
// several it never picks: the call is refused with workspace_required and the choices, so the chat can ask the person.
const needsWorkspace = tool => {
  const field = tool.input?.shape?.workspace_id;
  return Boolean(field) && !field.isOptional();
};

export async function withWorkspace(ctx, tool, args) {
  if (!needsWorkspace(tool) || args?.workspace_id != null) return { args, resolved: null };
  const project_id = args?.project_id;
  if (typeof project_id !== 'string' || !STORY_ID.test(project_id)) return { args, resolved: null };
  let workspaces;
  try { workspaces = await ctx.storyAtom.projectWorkspaces(ctx.owner, project_id); }
  catch (error) {
    if (error.message === 'story_atom_unavailable') throw error;
    throw coded('workspace_required', 400, { project_id, reason: 'workspace_lookup_unavailable', workspaces: [] });
  }
  const choices = workspaces.map(w => ({ workspace_id: w.workspace_id, name: w.name ?? null })).filter(w => typeof w.workspace_id === 'string');
  if (choices.length !== 1) throw coded('workspace_required', 400, { project_id, reason: choices.length ? 'several_workspaces' : 'no_workspace', workspaces: choices.slice(0, 20) });
  return { args: { ...args, workspace_id: choices[0].workspace_id }, resolved: choices[0].workspace_id };
}
