/**
 * Tests for Zustand store - Arc and Generation functions
 */

import { useAppStore } from '@/lib/store';

describe('useAppStore - Arcs and Generation', () => {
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

  describe('selectedArcs', () => {
    it('should initialize with empty selectedArcs', () => {
      const state = useAppStore.getState();
      expect(state.selectedArcs).toEqual([]);
    });

    it('should toggle arc - add arc', () => {
      useAppStore.getState().toggleArc('arc-1');
      expect(useAppStore.getState().selectedArcs).toContain('arc-1');
    });

    it('should toggle arc - remove arc', () => {
      useAppStore.getState().toggleArc('arc-1');
      useAppStore.getState().toggleArc('arc-1');
      expect(useAppStore.getState().selectedArcs).not.toContain('arc-1');
    });

    it('should toggle multiple arcs', () => {
      useAppStore.getState().toggleArc('arc-1');
      useAppStore.getState().toggleArc('arc-2');
      useAppStore.getState().toggleArc('arc-3');
      expect(useAppStore.getState().selectedArcs).toEqual(['arc-1', 'arc-2', 'arc-3']);
    });

    it('should set selectedArcs directly', () => {
      useAppStore.getState().setSelectedArcs(['arc-a', 'arc-b']);
      expect(useAppStore.getState().selectedArcs).toEqual(['arc-a', 'arc-b']);
    });
  });

  describe('highlightedArc', () => {
    it('should initialize with null highlightedArc', () => {
      const state = useAppStore.getState();
      expect(state.highlightedArc).toBeNull();
    });

    it('should set highlightedArc', () => {
      useAppStore.getState().setHighlightedArc('arc-1');
      expect(useAppStore.getState().highlightedArc).toBe('arc-1');
    });

    it('should clear highlightedArc', () => {
      useAppStore.getState().setHighlightedArc('arc-1');
      useAppStore.getState().setHighlightedArc(null);
      expect(useAppStore.getState().highlightedArc).toBeNull();
    });
  });

  describe('generation state', () => {
    it('should initialize with isGenerating false', () => {
      const state = useAppStore.getState();
      expect(state.isGenerating).toBe(false);
      expect(state.generationProgress).toBe(0);
      expect(state.generationMessage).toBe('');
    });

    it('should set generating to true with message', () => {
      useAppStore.getState().setGenerating(true, 'Generating content...');
      const state = useAppStore.getState();
      expect(state.isGenerating).toBe(true);
      expect(state.generationMessage).toBe('Generating content...');
      expect(state.generationProgress).toBe(0);
    });

    it('should set generating to false and reset progress to 100', () => {
      useAppStore.getState().setGenerating(true, 'Generating...');
      useAppStore.getState().setGenerating(false);
      const state = useAppStore.getState();
      expect(state.isGenerating).toBe(false);
      expect(state.generationProgress).toBe(100);
    });

    it('should set generationProgress', () => {
      useAppStore.getState().setGenerationProgress(50);
      expect(useAppStore.getState().generationProgress).toBe(50);
    });

    it('should set generating without message', () => {
      useAppStore.getState().setGenerating(true);
      expect(useAppStore.getState().generationMessage).toBe('');
    });
  });

  describe('selectedElement', () => {
    it('should initialize with null selectedElement', () => {
      const state = useAppStore.getState();
      expect(state.selectedElement).toBeNull();
    });

    it('should set selectedElement', () => {
      useAppStore.getState().setSelectedElement({ type: 'character', id: 'char-1' });
      expect(useAppStore.getState().selectedElement).toEqual({ type: 'character', id: 'char-1' });
    });

    it('should clear selectedElement', () => {
      useAppStore.getState().setSelectedElement({ type: 'character', id: 'char-1' });
      useAppStore.getState().setSelectedElement(null);
      expect(useAppStore.getState().selectedElement).toBeNull();
    });

    it('should update selectedElement', () => {
      useAppStore.getState().setSelectedElement({ type: 'character', id: 'char-1' });
      useAppStore.getState().setSelectedElement({ type: 'location', id: 'loc-1' });
      expect(useAppStore.getState().selectedElement).toEqual({ type: 'location', id: 'loc-1' });
    });
  });
});

