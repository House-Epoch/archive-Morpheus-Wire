import { describe, expect, it, vi } from 'vitest';
import { deepLinkProjectView, openDeepLinkedProject } from './deepLinkProject';

const target = { id: 'project_1', name: 'Project one' };

describe('openDeepLinkedProject', () => {
  it('opens the project view when persisted selection already matches the deep link', async () => {
    const bindProject = vi.fn();
    const selectProject = vi.fn();
    const preserveProjectLink = vi.fn();
    const openTargetView = vi.fn();

    const opened = await openDeepLinkedProject({
      target,
      currentProjectId: target.id,
      backendProjectId: target.id,
      bindProject,
      selectProject,
      preserveProjectLink,
      openTargetView,
      isCancelled: () => false,
    });

    expect(opened).toBe(true);
    expect(bindProject).not.toHaveBeenCalled();
    expect(selectProject).not.toHaveBeenCalled();
    expect(preserveProjectLink).toHaveBeenCalledWith(target.id);
    expect(openTargetView).toHaveBeenCalledWith(target);
  });

  it('binds and selects a different deep-linked project before opening it', async () => {
    const bindProject = vi.fn().mockResolvedValue({ projectId: target.id });
    const selectProject = vi.fn();
    const preserveProjectLink = vi.fn();
    const openTargetView = vi.fn();

    const opened = await openDeepLinkedProject({
      target,
      currentProjectId: 'project_2',
      backendProjectId: 'project_2',
      bindProject,
      selectProject,
      preserveProjectLink,
      openTargetView,
      isCancelled: () => false,
    });

    expect(opened).toBe(true);
    expect(bindProject).toHaveBeenCalledWith(target.id);
    expect(selectProject).toHaveBeenCalledWith(target);
    expect(preserveProjectLink).toHaveBeenCalledWith(target.id);
    expect(openTargetView).toHaveBeenCalledWith(target);
  });

  it('updates Zustand without rebinding when only the local selection differs', async () => {
    const bindProject = vi.fn();
    const selectProject = vi.fn();
    const openTargetView = vi.fn();

    const opened = await openDeepLinkedProject({
      target,
      currentProjectId: 'project_2',
      backendProjectId: target.id,
      bindProject,
      selectProject,
      preserveProjectLink: vi.fn(),
      openTargetView,
      isCancelled: () => false,
    });

    expect(opened).toBe(true);
    expect(bindProject).not.toHaveBeenCalled();
    expect(selectProject).toHaveBeenCalledWith(target);
    expect(openTargetView).toHaveBeenCalledWith(target);
  });

  it('keeps the directory visible when the backend cannot bind the target', async () => {
    const selectProject = vi.fn();
    const preserveProjectLink = vi.fn();
    const openTargetView = vi.fn();

    const opened = await openDeepLinkedProject({
      target,
      currentProjectId: null,
      backendProjectId: null,
      bindProject: vi.fn().mockResolvedValue(null),
      selectProject,
      preserveProjectLink,
      openTargetView,
      isCancelled: () => false,
    });

    expect(opened).toBe(false);
    expect(selectProject).not.toHaveBeenCalled();
    expect(preserveProjectLink).not.toHaveBeenCalled();
    expect(openTargetView).not.toHaveBeenCalled();
  });

  it('does not mutate view state after reconciliation is cancelled', async () => {
    const selectProject = vi.fn();
    const preserveProjectLink = vi.fn();
    const openTargetView = vi.fn();

    const opened = await openDeepLinkedProject({
      target,
      currentProjectId: target.id,
      backendProjectId: target.id,
      bindProject: vi.fn(),
      selectProject,
      preserveProjectLink,
      openTargetView,
      isCancelled: () => true,
    });

    expect(opened).toBe(false);
    expect(selectProject).not.toHaveBeenCalled();
    expect(preserveProjectLink).not.toHaveBeenCalled();
    expect(openTargetView).not.toHaveBeenCalled();
  });

  it('routes unfinished project deep links through onboarding', () => {
    expect(deepLinkProjectView('draft')).toBe('onboarding');
    expect(deepLinkProjectView('onboarding')).toBe('onboarding');
    expect(deepLinkProjectView('script_review')).toBe('project');
  });
});
