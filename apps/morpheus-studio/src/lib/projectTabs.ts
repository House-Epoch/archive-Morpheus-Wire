// Shared project-tab definitions and population predicate. Both
// LeftPanel and DetailPanel render the same Outline / Script / Cast /
// Locations / Props / Storyboard / Video tab strip; centralizing the
// list + the "is this tab populated yet" logic keeps the two surfaces
// in lockstep so a tab that's clickable in one is clickable in the
// other.
//
// "Populated" means the upstream phase has produced enough content
// for the user to do meaningful work in the tab. Unpopulated tabs
// render muted *and* disabled — the user can see the upcoming step
// in the bar without being able to click into an empty surface.

import {
  FileText,
  Scroll,
  Users,
  MapPin,
  Package,
  LayoutGrid,
  Play,
} from 'lucide-react';
import type { TabType } from '../types';

export interface ProjectTabDef {
  id: TabType;
  label: string;
  icon: React.ElementType;
}

export const PROJECT_TABS: ProjectTabDef[] = [
  { id: 'outline', label: 'Outline', icon: FileText },
  { id: 'script', label: 'Shot List', icon: Scroll },
  { id: 'cast', label: 'Cast', icon: Users },
  { id: 'locations', label: 'Locations', icon: MapPin },
  { id: 'props', label: 'Props', icon: Package },
  { id: 'storyboard', label: 'Storyboard', icon: LayoutGrid },
  { id: 'video', label: 'Video', icon: Play },
];

export interface TabPopulationContext {
  skeletonPlan: {
    scenes?: Array<unknown>;
    markdown?: string | null;
    outlineSections?: Array<{ kind?: string; items?: Array<Record<string, unknown>> }>;
  } | null | undefined;
  scriptText: string | null | undefined;
  cast: Array<unknown>;
  locations: Array<unknown>;
  props: Array<unknown>;
  storyboardFrames: Array<{ imageUrl?: string | null; thumbnailUrl?: string | null }>;
  timelineFrames: Array<{ imageUrl?: string | null; videoUrl?: string | null }>;
  finalExport: string | null | undefined;
}

export function isTabPopulated(tabId: TabType, ctx: TabPopulationContext): boolean {
  switch (tabId) {
    case 'outline': {
      const sections = ctx.skeletonPlan?.outlineSections ?? [];
      const sectionHasItems = (kind: string) =>
        sections.some((section) => section.kind === kind && Array.isArray(section.items) && section.items.length > 0);
      const hasStructuredOutline =
        sectionHasItems('summary') &&
        sectionHasItems('beats') &&
        sectionHasItems('cast') &&
        sectionHasItems('locations');
      return hasStructuredOutline;
    }
    case 'script':
      return Boolean((ctx.scriptText ?? '').trim()) ||
        Boolean(ctx.skeletonPlan?.outlineSections?.some((section) =>
          section.kind === 'beats' && Array.isArray(section.items) && section.items.length > 0,
        ));
    case 'cast':
      return ctx.cast.length > 0;
    case 'locations':
      return ctx.locations.length > 0;
    case 'props':
      return ctx.props.length > 0;
    case 'storyboard':
      return ctx.storyboardFrames.some((f) => f.imageUrl || f.thumbnailUrl);
    case 'video':
      return Boolean(ctx.finalExport) || ctx.timelineFrames.some((f) => f.videoUrl);
    default:
      return true;
  }
}

export function tabUnlockHint(tabId: TabType): string {
  switch (tabId) {
    case 'outline':
      return 'Outline unlocks once Phase 1 generates the scene plan.';
    case 'script':
      return 'Shot List unlocks once Phase 2 finishes the prose pass.';
    case 'cast':
      return 'Cast unlocks once Phase 1 names the characters.';
    case 'locations':
      return 'Locations unlocks once Phase 1 names the settings.';
    case 'props':
      return 'Props unlocks once Phase 1 names the props.';
    case 'storyboard':
      return 'Storyboard unlocks once Phase 4 produces reference images.';
    case 'video':
      return 'Video unlocks once Phase 6 generates the first clip.';
    default:
      return 'Not available yet.';
  }
}
