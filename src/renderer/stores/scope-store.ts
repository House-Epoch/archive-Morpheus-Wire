/**
 * Scope Store — tracks current position in the point hierarchy.
 * Used by Scripts, Chronograph, and Board views for breadcrumb + zoom.
 */
import { create } from 'zustand';

interface ScopeState {
  /** Current focused point ID (null = root/project level) */
  focusedPointId: string | null;
  /** Breadcrumb chain of ancestor point IDs */
  breadcrumb: Array<{ id: string; title: string; tier: string }>;
  /** Project scope (from project metadata) */
  projectScope: string | null;

  setFocusedPoint: (pointId: string | null, breadcrumb?: Array<{ id: string; title: string; tier: string }>) => void;
  drillDown: (point: { id: string; title: string; tier: string }) => void;
  drillUp: () => void;
  resetScope: () => void;
  setProjectScope: (scope: string | null) => void;
}

export const useScopeStore = create<ScopeState>((set) => ({
  focusedPointId: null,
  breadcrumb: [],
  projectScope: null,

  setFocusedPoint: (pointId, breadcrumb) => set({
    focusedPointId: pointId,
    breadcrumb: breadcrumb ?? [],
  }),

  drillDown: (point) => set((s) => ({
    focusedPointId: point.id,
    breadcrumb: [...s.breadcrumb, point],
  })),

  drillUp: () => set((s) => {
    if (s.breadcrumb.length <= 1) {
      return { focusedPointId: null, breadcrumb: [] };
    }
    const newBreadcrumb = s.breadcrumb.slice(0, -1);
    return {
      focusedPointId: newBreadcrumb[newBreadcrumb.length - 1].id,
      breadcrumb: newBreadcrumb,
    };
  }),

  resetScope: () => set({ focusedPointId: null, breadcrumb: [] }),
  setProjectScope: (scope) => set({ projectScope: scope }),
}));
