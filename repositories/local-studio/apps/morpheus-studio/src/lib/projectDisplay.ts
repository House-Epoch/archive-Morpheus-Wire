import type { Project } from '../types';

// Older project manifests may lack a display name, leaving an opaque project
// id in the local snapshot. Never surface that id in user-facing copy.
export function projectDisplayName(project: Pick<Project, 'id' | 'name'>): string {
  const name = (project.name || '').trim();
  if (!name || name === project.id) {
    return 'Untitled project';
  }
  return name;
}
