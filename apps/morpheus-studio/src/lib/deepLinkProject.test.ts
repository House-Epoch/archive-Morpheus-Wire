import { describe, expect, it, vi } from 'vitest';
import { openDeepLinkedProject } from './deepLinkProject';

const target = { id: 'project_1', name: 'Project one' };

describe('openDeepLinkedProject', () => {
  it('opens the project view when persisted selection already matches the deep link', async () => {
    const bindProject = vi.fn();
    const selectProject = vi.fn();
    const openProjectView = vi.fn();

    const opened = await openDeepLinkedProject({
      target,
      currentProjectId: target.id,
      backendProjectId: target.id,
      bindProject,
      selectProject,
      openProjectView,
      isCancelled: () => false,
    });

    expect(opened).toBe(true);
    expect(bindProject).not.toHaveBeenCalled();
    expect(selectProject).not.toHaveBeenCalled();
    expect(openProjectView).toHaveBeenCalledOnce();
  });

  it('binds and selects a different deep-linked project before opening it', async () => {
    const bindProject = vi.fn().mockResolvedValue({ projectId: target.id });
    const selectProject = vi.fn();
    const openProjectView = vi.fn();

    const opened = await openDeepLinkedProject({
      target,
      currentProjectId: 'project_2',
      backendProjectId: 'project_2',
      bindProject,
      selectProject,
      openProjectView,
      isCancelled: () => false,
    });

    expect(opened).toBe(true);
    expect(bindProject).toHaveBeenCalledWith(target.id);
    expect(selectProject).toHaveBeenCalledWith(target);
    expect(openProjectView).toHaveBeenCalledOnce();
  });

  it('keeps the directory visible when the backend cannot bind the target', async () => {
    const selectProject = vi.fn();
    const openProjectView = vi.fn();

    const opened = await openDeepLinkedProject({
      target,
      currentProjectId: null,
      backendProjectId: null,
      bindProject: vi.fn().mockResolvedValue(null),
      selectProject,
      openProjectView,
      isCancelled: () => false,
    });

    expect(opened).toBe(false);
    expect(selectProject).not.toHaveBeenCalled();
    expect(openProjectView).not.toHaveBeenCalled();
  });

  it('does not mutate view state after reconciliation is cancelled', async () => {
    const selectProject = vi.fn();
    const openProjectView = vi.fn();

    const opened = await openDeepLinkedProject({
      target,
      currentProjectId: target.id,
      backendProjectId: target.id,
      bindProject: vi.fn(),
      selectProject,
      openProjectView,
      isCancelled: () => true,
    });

    expect(opened).toBe(false);
    expect(selectProject).not.toHaveBeenCalled();
    expect(openProjectView).not.toHaveBeenCalled();
  });
});
