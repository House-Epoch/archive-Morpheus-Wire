import type { Project } from '../types';

// The gateway falls back to the raw project id when a project manifest has
// no projectName (web/gateway_project_summary.py builds
// `name: projectName || project_id`), so `project.name` can arrive as an
// opaque "proj_…" id. Never surface that in user-facing copy.
export function projectDisplayName(project: Pick<Project, 'id' | 'name'>): string {
  const name = (project.name || '').trim();
  if (!name || name === project.id) {
    return 'Untitled project';
  }
  return name;
}
