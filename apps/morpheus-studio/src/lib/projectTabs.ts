// Shared project-tab definitions and population predicate. Both
// Desktop and mobile render the same Outline / Script / Cast /
// Locations / Props / Frames / Video / Output tab strip; centralizing the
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
  BookOpen,
  FileText,
  Scroll,
  Users,
  MapPin,
  Package,
  LayoutGrid,
  Play,
  Download,
  Scissors,
} from 'lucide-react';
import type {
  OutlinePackageSnapshot,
  ProjectScope,
  ProjectStatus,
  ScriptsPackageSnapshot,
  TabType,
} from '../types';
import { isOutlinePackageAvailable, isScriptsPackageAvailable } from './storyAtomPackets';

export interface ProjectTabDef {
  id: TabType;
  label: string;
  icon: React.ElementType;
}

// Scopes whose deliverable is rendered video. Mirrors
// pipeline/ensemble/media_plan.VIDEO_RENDER_SCOPES — a comic's deliverable is
// the printed page, so it never renders a clip.
const VIDEO_RENDER_SCOPES: ReadonlySet<string> = new Set([
  'film',
  'short_story',
  'trailer',
  'music_video',
]);

// Scopes that render individual frame images. Mirrors
// pipeline/ensemble/media_plan.FRAME_RENDER_SCOPES — a comic draws each page
// whole from its authored panel prose, so it renders no frames and the Frames
// tab would sit permanently empty.
const FRAME_RENDER_SCOPES: ReadonlySet<string> = new Set([
  'film',
  'short_story',
  'trailer',
  'music_video',
]);

// Shared across every scope: the source, the entities, and the drawn shots.
const BASE_TABS: ProjectTabDef[] = [
  { id: 'outline', label: 'Outline', icon: FileText },
  { id: 'cast', label: 'Cast', icon: Users },
  { id: 'props', label: 'Props', icon: Package },
  { id: 'locations', label: 'Locations', icon: MapPin },
];

// The authoring surface between entities and frames. Story Atom runs a
// different phase here per scope: film and short-film author `beats` (Script),
// a trailer authors a `cut` instead — it selects images from the whole graph
// and orders them for effect rather than decomposing a story in sequence.
// Both land in the same graph containers, so this is one slot with two names.
const SCRIPT_TAB: ProjectTabDef = { id: 'script', label: 'Script', icon: Scroll };
const CUT_TAB: ProjectTabDef = { id: 'cut', label: 'Cut', icon: Scissors };
const STORYBOARD_TAB: ProjectTabDef = { id: 'storyboard', label: 'Frames', icon: LayoutGrid };

const VIDEO_TAB: ProjectTabDef = { id: 'video', label: 'Video', icon: Play };
const PAGES_TAB: ProjectTabDef = { id: 'pages', label: 'Pages', icon: BookOpen };
const OUTPUT_TAB: ProjectTabDef = { id: 'output', label: 'Output', icon: Download };

/**
 * The tab strip for a project's active scope mix.
 *
 * A comic-only project has no clips to show: the stage-6 render produces
 * pages, and the Video panel reads `timelineFrames[].videoUrl`, which such a
 * project never populates. It used to render a Video tab with a play button
 * over a permanently empty stage. Comic gets a Pages tab instead; a mix that
 * renders both keeps both.
 *
 * The authoring slot follows the same rule: a trailer authors a cut, every
 * other scope authors a script, and a mix that runs both pipelines shows both
 * rather than hiding whichever lane it was not named for.
 */
export function projectTabsForScopes(scopes: readonly ProjectScope[] | null | undefined): ProjectTabDef[] {
  const active = new Set((scopes || []).map((scope) => String(scope || '').trim().toLowerCase()).filter(Boolean));
  const rendersVideo = [...active].some((scope) => VIDEO_RENDER_SCOPES.has(scope));
  const rendersPages = active.has('comic');
  const authorsCut = active.has('trailer');
  const authorsScript = active.size === 0 || [...active].some((scope) => scope !== 'trailer');
  const authoringTabs = [
    ...(authorsScript ? [SCRIPT_TAB] : []),
    ...(authorsCut ? [CUT_TAB] : []),
  ];
  // A comic-only project renders no frames — pages are drawn whole — so the
  // Frames tab would never populate. Unknown scopes keep it, same reasoning as
  // the stage tabs below.
  const rendersFrames = active.size === 0
    || [...active].some((scope) => FRAME_RENDER_SCOPES.has(scope));
  // No scope information (legacy rows, cold summaries) keeps the film-shaped
  // strip rather than hiding a tab the project may well need.
  const stageTabs = active.size === 0
    ? [VIDEO_TAB]
    : [...(rendersVideo ? [VIDEO_TAB] : []), ...(rendersPages ? [PAGES_TAB] : [])];
  return [
    ...BASE_TABS,
    ...authoringTabs,
    ...(rendersFrames ? [STORYBOARD_TAB] : []),
    ...(stageTabs.length ? stageTabs : [VIDEO_TAB]),
    OUTPUT_TAB,
  ];
}

// There is deliberately no exported film-shaped constant here.
//
// `PROJECT_TABS = projectTabsForScopes(null)` used to sit at this line as a
// convenience default, and it read as the obvious thing to iterate: LeftPanel
// and MobileDetailView both took it and so could never follow a project's
// scope. A comic showed a Frames tab its pipeline renders nothing into and a
// Video tab reading clips it never produces, while Pages -- the only thing it
// makes -- had no tab at all on either surface.
//
// A caller with genuinely unknown scopes calls `projectTabsForScopes(null)`
// and gets the same film-shaped fallback, but has to say so at the call site
// rather than reaching for a constant that hides the question.

/**
 * Whether a scope fills its containers with a separate script layer.
 *
 * Film, short story and comic all cut containers first and then fill them —
 * beats under scenes, panels under pages — so their Script tab has nothing
 * readable until that fill lands. A trailer has no fill pass at all: its shots
 * are written straight from the index and those shots *are* its script, so the
 * containers themselves are the only script surface it will ever have.
 *
 * This is the difference the Script tab has to respect. Scenes are cut in the
 * same stage-3 pass that writes the beats, so on a filled scope an empty-but-
 * existing scene list means the script is mid-flight, not ready. Counting the
 * container as content is what lit the tab up during the reference phase with
 * nothing behind it (live 2026-08-21).
 */
export function scopeFillsContainersWithScript(
  scopes: readonly ProjectScope[] | null | undefined,
): boolean {
  const active = (scopes || [])
    .map((scope) => String(scope || '').trim().toLowerCase())
    .filter(Boolean);
  if (active.length === 0) {
    return true; // unknown → film-shaped default
  }
  // A mix keeps the filled answer: the other lane does author a script layer.
  return active.some((scope) => scope !== 'trailer');
}

export interface TabPopulationContext {
  projectStatus?: ProjectStatus | null;
  /**
   * The project's scopes. Only the Script / Cut tab reads them: a trailer's
   * containers are its script, while every other scope fills its containers
   * with a beat or panel layer that has to land first (see
   * scopeFillsContainersWithScript).
   */
  scopes?: readonly ProjectScope[] | null;
  skeletonPlan: {
    scenes?: Array<unknown>;
    markdown?: string | null;
    outlineSections?: Array<{ kind?: string; items?: Array<Record<string, unknown>> }>;
  } | null | undefined;
  scriptText: string | null | undefined;
  outlinePackage?: OutlinePackageSnapshot | null;
  scriptsPackage?: ScriptsPackageSnapshot | null;
  cast: Array<unknown>;
  locations: Array<unknown>;
  props: Array<unknown>;
  storyboardFrames: Array<{ imageUrl?: string | null; thumbnailUrl?: string | null }>;
  timelineFrames: Array<{ imageUrl?: string | null; videoUrl?: string | null }>;
  comicPages?: Array<{ imageUrl?: string | null }>;
  finalExport: string | null | undefined;
}

// `video_review` and `generating_export` are the two tail statuses a project
// passes through AFTER media generation, on the way to `complete`. Both were
// missing from every set below, so a project that finished rendering locked
// every tab -- Cast through Output -- and dropped the user back to an
// Outline-only view with no way to approve the video it had just paid for.
// Live on 2026-07-28: pipeline_stability_e2e_0726_c and verify_comic_v2 both
// sat at `video_review` with 59 rendered frames and 50 clips, all unreachable.
// Any set that admits `generating_video` must admit these two as well.
const REFERENCE_UPLOAD_READY_STATUSES = new Set<ProjectStatus>([
  'entity_review',
  'generating_references',
  'reference_review',
  'generating_script',
  'script_review',
  'generating_frames',
  'timeline_review',
  'generating_video',
  'video_review',
  'generating_export',
  'complete',
]);

// Cast / Props / Locations open as soon as Story Atom has written the world —
// which is the outline stage, not the moment the outline gate is approved.
//
// The header of this file already says entity tabs are "driven by graph content,
// not by the persisted project status row", but the gate below contradicted it:
// at `skeleton_review` the cast, props and locations exist on the graph and the
// cards render, while the tabs that reach them were muted and disabled. The
// operator could see the outline being written and had no way to watch the world
// fill in beside it. Opening them here also makes the reference-upload window
// legible, because the green highlight requires a populated tab.
const ENTITY_TABS_UNLOCKED_STATUSES = new Set<ProjectStatus>([
  'skeleton_review',
  'generating_assets',
  'entity_review',
  'generating_references',
  'reference_review',
  'generating_script',
  'script_review',
  'generating_frames',
  'timeline_review',
  'generating_video',
  'video_review',
  'generating_export',
  'complete',
]);

const SCRIPT_UNLOCKED_STATUSES = new Set<ProjectStatus>([
  'generating_script',
  'script_review',
  'generating_frames',
  'timeline_review',
  'generating_video',
  'video_review',
  'generating_export',
  'complete',
]);

const STORYBOARD_UNLOCKED_STATUSES = new Set<ProjectStatus>([
  'generating_frames',
  'timeline_review',
  'generating_video',
  'video_review',
  'generating_export',
  'complete',
]);

const VIDEO_UNLOCKED_STATUSES = new Set<ProjectStatus>([
  'generating_video',
  'video_review',
  'generating_export',
  'complete',
]);

const REFERENCE_GENERATION_COMPLETE_STATUSES = new Set<ProjectStatus>([
  'reference_review',
  'generating_script',
  'script_review',
  'generating_frames',
  'timeline_review',
  'generating_video',
  'video_review',
  'generating_export',
  'complete',
]);

export function isTabUnlocked(tabId: TabType, status?: ProjectStatus | null): boolean {
  if (tabId === 'outline') return true;
  // Output is not a phase. It reads whatever the project has right now — the
  // script, the wiki, the bible's rendered media, frames, pages, clips — and
  // an item it cannot offer renders as pending rather than as a locked tab.
  // Gating it on the render window meant a project sitting on a finished
  // script, a wiki and a full bible reported an Output tab with nothing in it.
  if (tabId === 'output') return true;
  // Pages is the comic stage-6 render; it unlocks on the same gate as video.
  if (tabId === 'pages') return isTabUnlocked('video', status);
  if (!status) return false;
  if (tabId === 'cast' || tabId === 'props' || tabId === 'locations') {
    return ENTITY_TABS_UNLOCKED_STATUSES.has(status);
  }
  // Cut is the trailer's authoring phase and runs in the same stage-3 slot as
  // beats, so it opens on the same gate.
  if (tabId === 'script' || tabId === 'cut') return SCRIPT_UNLOCKED_STATUSES.has(status);
  if (tabId === 'storyboard') return STORYBOARD_UNLOCKED_STATUSES.has(status);
  if (tabId === 'video') return VIDEO_UNLOCKED_STATUSES.has(status);
  return false;
}

/** Durable content outranks a stale workflow label. */
export function isTabInteractive(
  tabId: TabType,
  status: ProjectStatus | null | undefined,
  populated: boolean,
): boolean {
  return populated || isTabUnlocked(tabId, status);
}

export function isReferenceGenerationComplete(status?: ProjectStatus | null): boolean {
  return Boolean(status && REFERENCE_GENERATION_COMPLETE_STATUSES.has(status));
}

export function isReferenceUploadReady(status?: ProjectStatus | null): boolean {
  return Boolean(status && REFERENCE_UPLOAD_READY_STATUSES.has(status));
}

// The single phase where uploading your own references is the *active,
// optional* thing to do: the entity-review checkpoint, before the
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

export function scriptReviewHasContent(
  ctx: Pick<TabPopulationContext, 'scopes' | 'skeletonPlan' | 'scriptText' | 'scriptsPackage'>,
): boolean {
  // The wave-7 packet is the script/cut surface after frame prompts land.
  if (isScriptsPackageAvailable(ctx.scriptsPackage)) {
    return true;
  }
  // Legacy fallback: beats (film/short-story) or page-ordered panels stuffed
  // into the same beats section (comic). Authored script text always counts.
  const hasScriptLayer =
    Boolean((ctx.scriptText ?? '').trim()) ||
    Boolean(
      ctx.skeletonPlan?.outlineSections?.some((section) =>
        section.kind === 'beats' && Array.isArray(section.items) && section.items.length > 0,
      ),
    );
  if (scopeFillsContainersWithScript(ctx.scopes)) {
    return hasScriptLayer;
  }
  // A trailer has no fill pass, so its cut containers are the script.
  return hasScriptLayer || Boolean(ctx.skeletonPlan?.scenes?.length);
}

export function isTabPopulated(tabId: TabType, ctx: TabPopulationContext): boolean {
  switch (tabId) {
    case 'outline': {
      // The wave-3.5 packet is the outline surface once Story Atom wrote it.
      if (isOutlinePackageAvailable(ctx.outlinePackage)) {
        return true;
      }
      // Empty while atom outline is running; populated only once the stage-1
      // containers land (typically at skeleton_review).
      const status = String(ctx.projectStatus || '').trim().toLowerCase();
      if (
        status === 'generating_assets' ||
        status === 'onboarding' ||
        status === 'draft' ||
        status === ''
      ) {
        return false;
      }
      // No scope's outline cuts containers — the cut runs in stage 3, after the
      // reference images — so scenes would leave every Outline tab permanently
      // muted. What the outline owes is the world: cast and locations.
      return ctx.cast.length > 0 && ctx.locations.length > 0;
    }
    case 'script':
    case 'cut':
      return scriptReviewHasContent(ctx);
    case 'cast':
      return ctx.cast.length > 0;
    case 'locations':
      return ctx.locations.length > 0;
    case 'props':
      return ctx.props.length > 0;
    case 'storyboard':
      // Story Atom emits the frame records and image prompts before the
      // renderer finishes the image artifact. Keep Frames available during
      // that approval window so the UI can show pending prompt cards instead
      // of treating a graph-backed frame pass as empty.
      return ctx.storyboardFrames.length > 0;
    case 'video':
      return Boolean(ctx.finalExport) || ctx.timelineFrames.some((f) => f.videoUrl);
    case 'pages':
      // Lettering is visible as soon as the page/panel graph exists —
      // waiting for a drawn image hid every balloon until render finished.
      return (ctx.comicPages || []).length > 0;
    case 'output':
      // Anything the project can hand back right now. The render deliverables
      // are the last to arrive, not the first: a script and an entity pass
      // exist long before a clip does, and treating the final video as the
      // floor left the tab reading empty on a project with plenty to download.
      return (
        Boolean(ctx.finalExport) ||
        Boolean((ctx.scriptText ?? '').trim()) ||
        ctx.cast.length > 0 ||
        ctx.locations.length > 0 ||
        ctx.props.length > 0 ||
        ctx.timelineFrames.some((f) => f.videoUrl) ||
        (ctx.comicPages || []).some((page) => Boolean(page.imageUrl)) ||
        ctx.storyboardFrames.some((f) => f.imageUrl || f.thumbnailUrl)
      );
    default:
      return true;
  }
}

export function tabUnlockHint(tabId: TabType): string {
  switch (tabId) {
    case 'outline':
      return 'Outline stays empty for about five minutes while your outline is written, then scene cards appear.';
    case 'script':
      return 'Script unlocks after entity approval and reference generation.';
    case 'cut':
      return 'Cut unlocks after entity approval and reference generation.';
    case 'cast':
      return 'Cast fills in while your outline is written. Optional reference upload is available during Entity Review.';
    case 'locations':
      return 'Locations fill in while your outline is written. Optional reference upload is available during Entity Review.';
    case 'props':
      return 'Props fill in while your outline is written. Optional reference upload is available during Entity Review.';
    case 'storyboard':
      return 'Frames unlock once image generation produces the first composed frame.';
    case 'video':
      return 'Video unlocks once media generation produces the first clip.';
    case 'pages':
      return 'Pages unlock once the comic page render finishes after the timeline gate.';
    case 'output':
      return 'Output lists everything the project can hand back so far, and fills in as each deliverable renders.';
    default:
      return 'Not available yet.';
  }
}
