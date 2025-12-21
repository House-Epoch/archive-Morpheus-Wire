/**
 * Tests for Zustand store (store.ts)
 */

import { useAppStore } from '@/lib/store';

describe('useAppStore', () => {
  // Reset store before each test
  beforeEach(() => {
    useAppStore.setState({
      currentProject: null,
      workspaceView: 'dashboard',
      leftSidebarOpen: true,
      rightPanelOpen: false,
      rightPanelView: 'context',
      narrativeScope: 'episode',
      selectedArcs: [],
      highlightedArc: null,
      isGenerating: false,
      generationProgress: 0,
      generationMessage: '',
      selectedElement: null,
    });
  });

  describe('currentProject', () => {
    it('should initialize with null currentProject', () => {
      const state = useAppStore.getState();
      expect(state.currentProject).toBeNull();
    });

    it('should set currentProject', () => {
      useAppStore.getState().setCurrentProject('project-123');
      expect(useAppStore.getState().currentProject).toBe('project-123');
    });

    it('should clear currentProject', () => {
      useAppStore.getState().setCurrentProject('project-123');
      useAppStore.getState().setCurrentProject(null);
      expect(useAppStore.getState().currentProject).toBeNull();
    });
  });

  describe('workspaceView', () => {
    it('should initialize with dashboard view', () => {
      const state = useAppStore.getState();
      expect(state.workspaceView).toBe('dashboard');
    });

    it('should set workspaceView to world-bible', () => {
      useAppStore.getState().setWorkspaceView('world-bible');
      expect(useAppStore.getState().workspaceView).toBe('world-bible');
    });

    it('should set workspaceView to narrative', () => {
      useAppStore.getState().setWorkspaceView('narrative');
      expect(useAppStore.getState().workspaceView).toBe('narrative');
    });

    it('should set workspaceView to script', () => {
      useAppStore.getState().setWorkspaceView('script');
      expect(useAppStore.getState().workspaceView).toBe('script');
    });

    it('should set workspaceView to visual-script', () => {
      useAppStore.getState().setWorkspaceView('visual-script');
      expect(useAppStore.getState().workspaceView).toBe('visual-script');
    });

    it('should set workspaceView to storyboard', () => {
      useAppStore.getState().setWorkspaceView('storyboard');
      expect(useAppStore.getState().workspaceView).toBe('storyboard');
    });

    it('should set workspaceView to context-graph', () => {
      useAppStore.getState().setWorkspaceView('context-graph');
      expect(useAppStore.getState().workspaceView).toBe('context-graph');
    });
  });

  describe('leftSidebar', () => {
    it('should initialize with leftSidebarOpen true', () => {
      const state = useAppStore.getState();
      expect(state.leftSidebarOpen).toBe(true);
    });

    it('should toggle leftSidebar', () => {
      useAppStore.getState().toggleLeftSidebar();
      expect(useAppStore.getState().leftSidebarOpen).toBe(false);
      useAppStore.getState().toggleLeftSidebar();
      expect(useAppStore.getState().leftSidebarOpen).toBe(true);
    });

    it('should set leftSidebarOpen directly', () => {
      useAppStore.getState().setLeftSidebarOpen(false);
      expect(useAppStore.getState().leftSidebarOpen).toBe(false);
      useAppStore.getState().setLeftSidebarOpen(true);
      expect(useAppStore.getState().leftSidebarOpen).toBe(true);
    });
  });

  describe('rightPanel', () => {
    it('should initialize with rightPanelOpen false', () => {
      const state = useAppStore.getState();
      expect(state.rightPanelOpen).toBe(false);
    });

    it('should toggle rightPanel', () => {
      useAppStore.getState().toggleRightPanel();
      expect(useAppStore.getState().rightPanelOpen).toBe(true);
      useAppStore.getState().toggleRightPanel();
      expect(useAppStore.getState().rightPanelOpen).toBe(false);
    });

    it('should set rightPanelOpen directly', () => {
      useAppStore.getState().setRightPanelOpen(true);
      expect(useAppStore.getState().rightPanelOpen).toBe(true);
    });

    it('should initialize with context rightPanelView', () => {
      const state = useAppStore.getState();
      expect(state.rightPanelView).toBe('context');
    });

    it('should set rightPanelView', () => {
      useAppStore.getState().setRightPanelView('chat');
      expect(useAppStore.getState().rightPanelView).toBe('chat');
      useAppStore.getState().setRightPanelView('properties');
      expect(useAppStore.getState().rightPanelView).toBe('properties');
      useAppStore.getState().setRightPanelView('history');
      expect(useAppStore.getState().rightPanelView).toBe('history');
    });
  });

  describe('narrativeScope', () => {
    it('should initialize with episode scope', () => {
      const state = useAppStore.getState();
      expect(state.narrativeScope).toBe('episode');
    });

    it('should set narrativeScope', () => {
      useAppStore.getState().setNarrativeScope('series');
      expect(useAppStore.getState().narrativeScope).toBe('series');
      useAppStore.getState().setNarrativeScope('season');
      expect(useAppStore.getState().narrativeScope).toBe('season');
    });
  });
});

