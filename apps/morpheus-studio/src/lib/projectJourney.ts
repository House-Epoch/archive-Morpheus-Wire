import type { ExecutionState, ProjectScope, ProjectStatus, TabType } from '../types';
import { executionStateLabel } from './pipelineDisplay';

/** Execution owns authoring activity even when a persisted project stage is stale. */
export function journeyAuthoringProgress(execution?: ExecutionState | null): { label: string; working: boolean } | null {
  if (!execution || (execution.jobKey !== 'atom_outline' && execution.reasonCode !== 'storyatom_authoring_incomplete')) return null;
  if (execution.requiresUserInput === false && (execution.recoveryMode === 'automatic' || execution.recoveryMode === 'system')) {
    return { label: execution.recoveryMode === 'automatic' ? 'Repairing story' : 'Story needs repair', working: execution.recoveryMode === 'automatic' };
  }
  if (execution.state === 'generating') return { label: 'Writing', working: true };
  if (execution.state === 'idle' || execution.state === 'complete' || execution.state === 'awaiting_user_gate') return null;
  return { label: execution.reasonCode === 'storyatom_authoring_incomplete' ? 'Story needs repair' : executionStateLabel(execution) || 'Needs attention', working: false };
}

export type JourneySectionId = 'project' | 'world' | 'frames' | 'video' | 'pages';
export type WorldSectionId = 'characters' | 'locations' | 'props';

export interface JourneySectionDef {
  id: JourneySectionId;
  label: string;
  tab: TabType;
}

const VIDEO_SCOPES = new Set<string>(['film', 'short_story', 'trailer', 'music_video']);
const FRAME_SCOPES = new Set<string>(['film', 'short_story', 'trailer', 'music_video']);

function normalizedScopes(scopes: readonly ProjectScope[] | null | undefined): Set<string> {
  return new Set((scopes || []).map((scope) => String(scope || '').trim().toLowerCase()).filter(Boolean));
}

/**
 * A comic-only project uses Pages as its visual-production destination. Mixed
 * projects keep film-style Frames/Video progress because those sections still
 * exist alongside Pages.
 */
function usesPageProduction(scopes: readonly ProjectScope[] | null | undefined): boolean {
  const active = normalizedScopes(scopes);
  return active.has('comic') && ![...active].some((scope) => FRAME_SCOPES.has(scope) || VIDEO_SCOPES.has(scope));
}

export function journeySectionForTab(tab: TabType): JourneySectionId {
  if (tab === 'cast' || tab === 'locations' || tab === 'props') return 'world';
  if (tab === 'storyboard') return 'frames';
  if (tab === 'video') return 'video';
  if (tab === 'pages') return 'pages';
  return 'project';
}

export function worldSectionForTab(tab: TabType): WorldSectionId {
  if (tab === 'locations') return 'locations';
  if (tab === 'props') return 'props';
  return 'characters';
}

export function tabForWorldSection(section: WorldSectionId): TabType {
  if (section === 'locations') return 'locations';
  if (section === 'props') return 'props';
  return 'cast';
}

export function journeySectionsForScopes(scopes: readonly ProjectScope[] | null | undefined): JourneySectionDef[] {
  const active = normalizedScopes(scopes);
  const unknown = active.size === 0;
  const rendersFrames = unknown || [...active].some((scope) => FRAME_SCOPES.has(scope));
  const rendersVideo = unknown || [...active].some((scope) => VIDEO_SCOPES.has(scope));
  const rendersPages = active.has('comic');

  return [
    { id: 'project', label: 'Project', tab: 'outline' },
    { id: 'world', label: 'World', tab: 'cast' },
    ...(rendersFrames ? [{ id: 'frames' as const, label: 'Frames', tab: 'storyboard' as const }] : []),
    ...(rendersPages ? [{ id: 'pages' as const, label: 'Pages', tab: 'pages' as const }] : []),
    ...(rendersVideo ? [{ id: 'video' as const, label: 'Video', tab: 'video' as const }] : []),
  ];
}

export function preferredWorldTab(
  current: TabType,
  counts: { characters: number; locations: number; props: number },
): TabType {
  if (journeySectionForTab(current) === 'world') return current;
  if (counts.characters > 0) return 'cast';
  if (counts.locations > 0) return 'locations';
  if (counts.props > 0) return 'props';
  return 'cast';
}

export function journeyWorkingSection(
  status?: ProjectStatus | null,
  scopes?: readonly ProjectScope[] | null,
): JourneySectionId | null {
  const pageProduction = usesPageProduction(scopes);
  switch (status) {
    case 'draft':
    case 'onboarding':
    case 'generating_assets':
    case 'skeleton_review':
    case 'generating_script':
    case 'script_review':
      return 'project';
    case 'entity_review':
    case 'generating_references':
    case 'reference_review':
      return 'world';
    case 'generating_frames':
    case 'timeline_review':
      return pageProduction ? 'pages' : 'frames';
    case 'generating_video':
    case 'video_review':
    case 'generating_export':
      return pageProduction ? 'pages' : 'video';
    default:
      return null;
  }
}

export function journeyProgressLabel(
  status?: ProjectStatus | null,
  scopes?: readonly ProjectScope[] | null,
): string {
  const pageProduction = usesPageProduction(scopes);
  switch (status) {
    case 'draft':
    case 'onboarding': return 'Starting';
    case 'generating_assets': return 'Writing';
    case 'skeleton_review': return 'Review';
    case 'entity_review': return 'Building';
    case 'generating_references': return 'Creating';
    case 'reference_review': return 'Review';
    case 'generating_script': return 'Refining';
    case 'script_review': return 'Review';
    case 'generating_frames': return pageProduction ? 'Drawing' : 'Framing';
    case 'timeline_review': return 'Review';
    case 'generating_video': return pageProduction ? 'Composing' : 'Rendering';
    case 'video_review': return 'Review';
    case 'generating_export': return 'Packaging';
    case 'complete': return 'Ready';
    default: return '';
  }
}

/**
 * Journey visibility is content-driven. Workflow gates authorize progression only.
 * A mechanical gate must never hide already-authored project data.
 */
export function journeySectionAvailable(
  section: JourneySectionId,
  context: {
    status?: ProjectStatus | null;
    scopes?: readonly ProjectScope[] | null;
    worldCount: number;
    frameCount: number;
    videoCount: number;
    pageCount: number;
  },
): boolean {
  const working = journeyWorkingSection(context.status, context.scopes);
  if (section === 'project') return true;
  if (section === 'world') return context.worldCount > 0 || working === 'world';
  if (section === 'frames') {
    return context.frameCount > 0 || working === 'frames' || working === 'video';
  }
  if (section === 'pages') {
    return context.pageCount > 0 || working === 'pages' || context.status === 'complete';
  }
  if (section === 'video') return context.videoCount > 0 || working === 'video' || context.status === 'complete';
  return false;
}
