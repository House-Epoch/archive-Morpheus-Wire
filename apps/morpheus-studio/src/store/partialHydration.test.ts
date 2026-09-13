/** @vitest-environment jsdom */
import { beforeEach, describe, expect, it } from 'vitest';
import { useMorpheusStore } from './index';
import type { Project, TimelineFrame, ComicPage } from '../types';

const project = { id: 'partial-proof', name: 'Published story', progress: 50 } as Project;
describe('partial workspace publications', () => {
  beforeEach(() => useMorpheusStore.setState({
    currentProject: project, projects: [project], scriptText: 'Published story text',
    timelineFrames: [{ id: 'frame-1' } as TimelineFrame], selectedFrameId: 'frame-1',
    comicPages: [{ id: 'page-1' } as ComicPage], selectedComicPageId: 'page-1',
    reports: { comicPdf: '/published.pdf' }, workers: [],
  }));
  it('retains completed content and selection when a progress publication omits it', () => {
    useMorpheusStore.getState().hydrateWorkspace({ project: { ...project, progress: 75 } });
    const state = useMorpheusStore.getState();
    expect(state.currentProject?.progress).toBe(75);
    expect(state.scriptText).toBe('Published story text');
    expect(state.timelineFrames.map(frame => frame.id)).toEqual(['frame-1']);
    expect(state.selectedFrameId).toBe('frame-1');
    expect(state.selectedComicPageId).toBe('page-1');
    expect(state.reports.comicPdf).toBe('/published.pdf');
  });
  it('honors explicit removal rather than resurrecting removed content', () => {
    useMorpheusStore.getState().hydrateWorkspace({ project, scriptText: '', timelineFrames: [], comicPages: [], reports: {} });
    const state = useMorpheusStore.getState();
    expect(state.scriptText).toBe('');
    expect(state.timelineFrames).toEqual([]);
    expect(state.selectedFrameId).toBeNull();
    expect(state.selectedComicPageId).toBeNull();
    expect(state.reports).toEqual({});
  });
  it('rejects an incomplete fallback before altering the project card or workspace', () => {
    useMorpheusStore.getState().hydrateWorkspace({ project: { ...project, progress: 0 }, _incomplete: true, timelineFrames: [] });
    expect(useMorpheusStore.getState().currentProject?.progress).toBe(50);
    expect(useMorpheusStore.getState().projects[0].progress).toBe(50);
    expect(useMorpheusStore.getState().timelineFrames).toHaveLength(1);
  });
});
