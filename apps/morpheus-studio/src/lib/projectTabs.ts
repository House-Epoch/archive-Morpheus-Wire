// Shared project-tab definitions and population predicate. Both
// LeftPanel and DetailPanel render the same Outline / Script / Cast /
// Locations / Props / Frames / Video tab strip; centralizing the
// list + the "is this tab populated yet" logic keeps the two surfaces
// in lockstep so a tab that's clickable in one is clickable in the
// other.
//
// "Populated" means the upstream phase has produced enough content
// for the user to do meaningful work in the tab. Unpopulated tabs
// render muted *and* disabled — the user can see the upcoming step
// in the bar without being able to click into an empty surface.
//
// Entity tabs are driven by graph content, not by the persisted project
// status row. Production projects can briefly or permanently report
// backend phase labels such as "ready" while the graph already contains
// cast/location/prop nodes and generated assets. Gating those tabs on
// status makes valid projects look empty; the entity arrays are the
// authoritative signal that the reference-upload surface is usable.

import {
  FileText,
  Scroll,
  Users,
  MapPin,
  Package,
  LayoutGrid,
  Play,
} from 'lucide-react';
import type { ProjectStatus, TabType } from '../types';

export interface ProjectTabDef {
  id: TabType;
  label: string;
  icon: React.ElementType;
}

export const PROJECT_TABS: ProjectTabDef[] = [
  { id: 'outline', label: 'Outline', icon: FileText },
  { id: 'script', label: 'Script', icon: Scroll },
  { id: 'cast', label: 'Cast', icon: Users },
  { id: 'locations', label: 'Locations', icon: MapPin },
  { id: 'props', label: 'Props', icon: Package },
  { id: 'storyboard', label: 'Frames', icon: LayoutGrid },
  { id: 'video', label: 'Video', icon: Play },
];

export interface TabPopulationContext {
  projectStatus?: ProjectStatus | null;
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

const REFERENCE_UPLOAD_READY_STATUSES = new Set<ProjectStatus>([
  'entity_review',
  'generating_references',
  'reference_review',
  'generating_frames',
  'timeline_review',
  'generating_video',
  'complete',
]);

export function isReferenceUploadReady(status?: ProjectStatus | null): boolean {
  return Boolean(status && REFERENCE_UPLOAD_READY_STATUSES.has(status));
}

// The single phase where uploading your own references is the *active,
// optional* thing to do: the script/entity-review checkpoint, before the
// pipeline generates the missing cast / location / prop images. This is
// narrower than `isReferenceUploadReady` (which stays true through later
// phases so references can still be *referenced*). The workspace uses this
// to green-highlight the Cast / Locations / Props tabs and surface the
// "Upload references (optional)" nudge only while it actually helps.
export function isReferenceUploadCheckpoint(status?: ProjectStatus | null): boolean {
  return status === 'entity_review';
}

// Tabs that accept user-supplied reference uploads at the checkpoint above.
export const REFERENCE_UPLOAD_TAB_IDS: ReadonlySet<TabType> = new Set<TabType>([
  'cast',
  'locations',
  'props',
]);

export function isTabPopulated(tabId: TabType, ctx: TabPopulationContext): boolean {
  switch (tabId) {
    case 'outline': {
      return true;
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
      return 'Outline is available as soon as the project opens.';
    case 'script':
      return 'Script unlocks once Phase 1 writes story beats.';
    case 'cast':
      return 'Cast unlocks after the script setup, before reference assets are generated.';
    case 'locations':
      return 'Locations unlocks after the script setup, before reference assets are generated.';
    case 'props':
      return 'Props unlocks after the script setup, before reference assets are generated.';
    case 'storyboard':
      return 'Frames unlock once image generation produces the first composed frame.';
    case 'video':
      return 'Video unlocks once Phase 6 generates the first clip.';
    default:
      return 'Not available yet.';
  }
}
