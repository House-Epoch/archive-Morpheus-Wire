import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { toast } from 'sonner';
import { useMorpheusStore } from '../store';
import API, { preloadMediaWindow } from '../services/api';
import { FrameAtomDetails } from './FrameAtomDetails';
import { MediaImage } from './MediaImage';
import { MediaLightbox, type LightboxItem } from './MediaLightbox';
import { OutlineReview } from './OutlineReview';
import { LoadingScreen, type HeadlineItem } from './LoadingScreen';
import { OutputTab } from './OutputTab';
import { ShotListView } from './ShotListView';
// StagingBlockMap import removed with the deleted detail-editor-bar block.
import {
  Users,
  MapPin,
  Package,
  Play,
  BookOpen,
  Video,
  ArrowRight,
  Download,
  Check,
  Clock,
  AlertCircle,
  AlertTriangle,
  Upload,
  Image as ImageIcon,
  FileText,
  ChevronLeft,
  ChevronRight,
  MoreHorizontal,
} from 'lucide-react';
import { ApplyReferenceToStatesModal } from './ApplyReferenceToStatesModal';
import { CastContextMenu, type CastMenuAction, type CastMenuTarget } from './CastContextMenu';
import { CharacterEditorModal, type EditorSlot } from './CharacterEditorModal';
import {
  ageBaseCandidates,
  applyStateTag,
  branchApplyCandidates,
  type AgeBaseCandidate,
  type StateApplyCandidate,
} from './applyReferenceToStates';
import { prepareImageUpload } from '../lib/prepareImageUpload';
import { dialogueEntriesForComicPage } from '../lib/dialogueDisplay';
import { buildCastAgePages, CAST_BASE_AGE_PAGE_ID } from './castAgePages';
import type {
  CastMember,
  DialogueCoverageReport,
  Entity,
  Location,
  LocationCardinalDirection,
  LocationDirectionalCell,
  SelectedItem,
} from '../types';
import {
  projectTabsForScopes,
  isTabInteractive,
  isTabPopulated,
  isReferenceGenerationComplete,
  tabUnlockHint,
  isReferenceUploadCheckpoint,
  scopeFillsContainersWithScript,
  REFERENCE_UPLOAD_TAB_IDS,
} from '../lib/projectTabs';

const TAB_WAIT_TIPS: HeadlineItem[] = [
  { kind: 'snippet', kicker: 'Shift focus', text: 'Click a story card, then ask Morpheus for that exact change.' },
  { kind: 'tip', kicker: 'Reference', text: 'Drop your own face, prop, place, or mood image to steer the next pass.' },
  { kind: 'tip', kicker: 'Tools', text: 'Icons are commands. Hover them when the button looks too mysterious.' },
  { kind: 'snippet', kicker: 'Script', text: 'Frames appear after the full structure lands.' },
  { kind: 'tip', kicker: 'Dialogue', text: 'Lines are tracked per frame, not dumped in one dramatic soup bowl.' },
];

function TabWaitSurface({ message }: { message: string }) {
  return (
    <div className="tab-wait-surface">
      <LoadingScreen
        compact
        message={message}
        headlineItems={TAB_WAIT_TIPS}
        totalDurationSeconds={52}
        bottomNote="Writing the first useful version"
      />
    </div>
  );
}

/**
 * Story Atom's line count, where the lines are.
 *
 * A dropped line is the one authoring fault with no visible symptom — a silent
 * panel and a panel that lost its balloon are the same picture — so the count
 * is the only evidence it happened. It was written to `reports/` and logged on
 * a worker, which is to say told to nobody: a comic shipped having lost both of
 * its authored lines to the project brief, green the whole way (2026-08-05).
 *
 * Renders nothing when the count is clean, so the tab is unchanged for a run
 * that placed everything it wrote.
 */
function DialogueCoverageNotice({ report }: { report?: DialogueCoverageReport | null }) {
  const losses = report?.losses ?? [];
  if (!losses.length) return null;
  return (
    <div className="dialogue-coverage-notice" data-testid="dialogue-coverage-notice" role="status">
      <div className="dialogue-coverage-notice-head">
        <AlertTriangle size={14} aria-hidden="true" />
        <strong>
          {report?.lost === 1 ? '1 dialogue check failed' : `${report?.lost} dialogue checks failed`}
        </strong>
        <span className="dialogue-coverage-notice-phase">
          {[report?.stage, report?.phase].filter(Boolean).join(' · ')}
        </span>
      </div>
      <ul className="dialogue-coverage-notice-list">
        {losses.map((loss) => (
          <li key={loss}>{loss}</li>
        ))}
      </ul>
      {report?.url ? (
        <a className="dialogue-coverage-notice-link" href={report.url} target="_blank" rel="noreferrer">
          Full coverage report
        </a>
      ) : null}
    </div>
  );
}

interface DragState {
  isDragging: boolean;
  entityId: string | null;
}

const CARD_PRELOAD_LIMIT = 25;
const CARD_MEDIA_ROOT_MARGIN = '900px 0px';

// Canonical spatial layout of the dissected cardinal cells. The backend
// emits cells in {north, east, west, south} order; the 2x2 grid surfaces
// them as north=top-left, east=top-right, west=bottom-left, south=bottom-right
// (matching the pipeline's _DIRECTION_PANEL_ORDER {north:(0,0), east:(1,0),
// west:(0,1), south:(1,1)} → (col,row)).
const DIRECTIONAL_CELL_SLOT_ORDER: readonly LocationCardinalDirection[] = [
  'north',
  'east',
  'west',
  'south',
] as const;

const DIRECTIONAL_CELL_FALLBACK_LABELS: Record<LocationCardinalDirection, string> = {
  north: 'North',
  east: 'East',
  west: 'West',
  south: 'South',
};

// Order the (possibly partial / unordered) directionalCells array into the
// canonical 2x2 spatial slots. Missing directions degrade to a synthetic
// unavailable cell so the grid always renders four labeled slots.
function orderDirectionalCells(
  cells: LocationDirectionalCell[] | undefined,
): LocationDirectionalCell[] {
  const byDirection = new Map<LocationCardinalDirection, LocationDirectionalCell>();
  (cells || []).forEach((cell) => {
    if (cell && cell.direction && !byDirection.has(cell.direction)) {
      byDirection.set(cell.direction, cell);
    }
  });
  return DIRECTIONAL_CELL_SLOT_ORDER.map(
    (direction) =>
      byDirection.get(direction) ?? {
        direction,
        label: DIRECTIONAL_CELL_FALLBACK_LABELS[direction],
        relPath: '',
        imageUrl: null,
        available: false,
      },
  );
}

function directionalCellIsAvailable(cell: LocationDirectionalCell): boolean {
  // Readiness is authoritative. A proxy URL can be syntactically valid before
  // its immutable object exists, so URL presence alone must never make a
  // pending cell interactive.
  return Boolean(cell.available && cell.imageUrl);
}

function isSublocationEntity(entity: Entity): boolean {
  return (
    Boolean(entity.parentId) ||
    Boolean(
      entity.metadata &&
        typeof entity.metadata === 'object' &&
        (entity.metadata as Record<string, unknown>).is_sublocation === true,
    )
  );
}

function locationGridStatusLabel(status: string | null | undefined): string {
  const normalized = String(status || '').trim().toLowerCase();
  if (normalized === 'degraded' || normalized === 'partial') return 'partial';
  return normalized || '';
}

function OverflowMediaImage({
  src,
  alt,
  className,
  eager = false,
}: {
  src?: string | null;
  alt: string;
  className?: string;
  eager?: boolean;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const canObserve = typeof window !== 'undefined' && 'IntersectionObserver' in window;
  const [isVisible, setIsVisible] = useState(() => eager || !canObserve);
  const shouldMount = eager || !canObserve || isVisible;

  useEffect(() => {
    if (eager || !canObserve) {
      return;
    }
    const node = ref.current;
    if (!node) {
      return;
    }
    const observer = new IntersectionObserver(
      ([entry]) => setIsVisible(entry.isIntersecting),
      { root: null, rootMargin: CARD_MEDIA_ROOT_MARGIN, threshold: 0 },
    );
    observer.observe(node);
    return () => observer.disconnect();
  }, [canObserve, eager]);

  return (
    <div ref={ref} className="overflow-media-slot">
      {src && shouldMount ? (
        <MediaImage
          src={src}
          alt={alt}
          className={className}
          eager={eager}
          loading={eager ? 'eager' : 'lazy'}
        />
      ) : (
        <div className="overflow-media-placeholder">
          <span>{src ? 'Ready on scroll' : 'Image pending'}</span>
        </div>
      )}
    </div>
  );
}

interface VideoPlayerSlot {
  src: string | null;
  poster: string | null;
}

// Distinguishes two uploads aimed at the same card. Module-scoped so it keeps
// counting across a panel remount, which an in-flight upload can outlive.
let referenceUploadSeq = 0;

const EMPTY_VIDEO_PLAYER_SLOT: VideoPlayerSlot = {
  src: null,
  poster: null,
};

export function DetailPanel() {
  const { 
    activeTab, 
    setActiveTab, 
    entities, 
    storyboardFrames,
    timelineFrames,
    comicPages,
    selectedComicPageId,
    beatFrameSets,
    selectedFrameId,
    setSelectedFrameId,
    setIsExportWizardOpen,
    skeletonPlan,
    scriptText,
    dialogueBlocks,
    currentProject,
    toggleItemSelection,
    isItemSelected,
    selectedItems,
    uploadEntityImage,
    updateEntity,
    beginReferenceUpload,
    endReferenceUpload,
    injectFocusToChat,
    reports,
    isObserver,
    mediaView,
    setMediaView,
  } = useMorpheusStore();

  const [dragState, setDragState] = useState<DragState>({ isDragging: false, entityId: null });
  const fileInputRef = useRef<HTMLInputElement>(null);
  const videoPreviewRefs = useRef<Array<HTMLVideoElement | null>>([null, null]);
  const [uploadTargetEntity, setUploadTargetEntity] = useState<string | null>(null);
  /** In-flight reference drop awaiting the operator's apply-to-states answer. */
  const [pendingStateApply, setPendingStateApply] = useState<{
    entityId: string;
    entityName: string;
    stateTag: string | null;
    primaryLabel: string;
    branchLabel: string;
    candidates: StateApplyCandidate[];
    ageBases: AgeBaseCandidate[];
    file: File;
    previewUrl: string;
  } | null>(null);
  // Both answers close the modal, so clearing pendingStateApply is what frees
  // the preview blob — here, rather than in the handlers, so an unmount with
  // the modal still open releases it too instead of holding it for the life of
  // the document.
  useEffect(() => {
    const url = pendingStateApply?.previewUrl;
    if (!url) return;
    return () => URL.revokeObjectURL(url);
  }, [pendingStateApply?.previewUrl]);
  const [isVideoPreviewPlaying, setIsVideoPreviewPlaying] = useState(false);
  const [videoPlaybackMode, setVideoPlaybackMode] = useState<'isolate' | 'playthrough'>('isolate');
  /** Which Frames-tab export is in flight, if any (one at a time). */
  const [storyboardExportKind, setStoryboardExportKind] = useState<'zip' | 'pdf' | null>(null);
  const [shouldAutoplayQueuedVideo, setShouldAutoplayQueuedVideo] = useState(false);
  const [activeVideoSlot, setActiveVideoSlot] = useState<0 | 1>(0);
  const [videoPlayerSlots, setVideoPlayerSlots] = useState<[VideoPlayerSlot, VideoPlayerSlot]>([
    { ...EMPTY_VIDEO_PLAYER_SLOT },
    { ...EMPTY_VIDEO_PLAYER_SLOT },
  ]);
  /** Locations tab: photo generations vs spatial-previs-only (when spatial is enabled). */
  const [locationViewMode, setLocationViewMode] = useState<'photo' | 'spatial'>('photo');
  // The large cast portrait is the in-tab main viewer for state references.
  // Keep this local to the panel so selecting a state does not open a modal
  // or disturb the selected/chat focus state.
  const [activeCastStateByMember, setActiveCastStateByMember] = useState<Record<string, string>>({});
  const [activeCastAgeByMember, setActiveCastAgeByMember] = useState<Record<string, string>>({});
  const [castMenu, setCastMenu] = useState<{
    position: { x: number; y: number };
    target: CastMenuTarget;
  } | null>(null);
  const [characterEditor, setCharacterEditor] = useState<{
    memberId: string;
    ageId: string;
    stateTag: string | null;
  } | null>(null);
  const cast = entities.filter((e): e is Entity & { type: 'cast' } => e.type === 'cast');
  const castAges = entities.filter((e) => e.type === 'cast_age');
  const locations = entities.filter((e): e is Entity & { type: 'location' } => e.type === 'location');
  const props = entities.filter((e): e is Entity & { type: 'prop' } => e.type === 'prop');
  // Outline items reference cast, locations and props by graph id. The
  // Script tab used to print those ids as-is ("cast_lyra", "loc_high_forest"),
  // so hand it the names the user actually sees everywhere else.
  const entityNames = useMemo(
    () => Object.fromEntries(entities.filter((e) => e.id && e.name).map((e) => [e.id, e.name])),
    [entities],
  );
  // The script/entity-review checkpoint is the window where uploading your
  // own cast / location / prop references is the active, optional move
  // (before the pipeline generates the missing ones). Drives the pulsing
  // green tab highlight and the thin nudge bar below it.
  const referenceUploadWindow = !isObserver && isReferenceUploadCheckpoint(currentProject?.status);
  // Only say it while there is something to attach references to — with no
  // cast, locations or props on the board there is nothing to drop onto.
  const showReferenceUploadNudge =
    referenceUploadWindow && cast.length + locations.length + props.length > 0;

  // A tab has to be both unlocked AND part of this project's strip. The scope
  // arrives after the tab does -- a summary served off the durable row opens
  // the workspace film-shaped and a later snapshot corrects it to comic -- so
  // Frames or Video can be the active tab at the moment the strip stops
  // offering it, leaving the panel parked on a surface a comic never fills and
  // the strip with nothing lit.
  useEffect(() => {
    const available = projectTabsForScopes(currentProject?.projectScopes);
    const populated = isTabPopulated(activeTab, {
      projectStatus: currentProject?.status,
      scopes: currentProject?.projectScopes,
      skeletonPlan,
      scriptText,
      cast: entities.filter((e) => e.type === 'cast' || e.type === 'cast_variant'),
      locations: entities.filter((e) => e.type === 'location'),
      props: entities.filter((e) => e.type === 'prop'),
      storyboardFrames,
      timelineFrames,
      comicPages,
      finalExport: reports?.finalExport ?? null,
    });
    if (
      !isTabInteractive(activeTab, currentProject?.status, populated)
      || !available.some((tab) => tab.id === activeTab)
    ) {
      setActiveTab('outline');
    }
  }, [
    activeTab,
    comicPages,
    currentProject?.projectScopes,
    currentProject?.status,
    entities,
    reports?.finalExport,
    scriptText,
    setActiveTab,
    skeletonPlan,
    storyboardFrames,
    timelineFrames,
  ]);
  const selectedTimelineFrame = selectedFrameId
    ? timelineFrames.find((frame) => frame.id === selectedFrameId) ?? null
    : null;
  const previewVideoFrame =
    (selectedTimelineFrame?.videoUrl ? selectedTimelineFrame : null) ??
    timelineFrames.find((frame) => frame.videoUrl) ??
    null;
  const playableTimelineFrames = timelineFrames.filter((frame) => Boolean(frame.videoUrl));
  const useFinalExportForPreview = (
    videoPlaybackMode !== 'playthrough' &&
    !previewVideoFrame?.videoUrl &&
    Boolean(reports.finalExport)
  );
  const previewVideoUrl = useFinalExportForPreview
    ? reports.finalExport || null
    : previewVideoFrame?.videoUrl || reports.finalExport || null;
  const previewPosterUrl = previewVideoFrame?.thumbnailUrl || previewVideoFrame?.imageUrl;
  const previewVideoLabel = useFinalExportForPreview
    ? 'Final Export'
    : previewVideoFrame
      ? 'Timeline Clip'
      : reports.finalExport
        ? 'Final Export'
        : 'Video Preview';
  const previewVideoTitle = useFinalExportForPreview
    ? currentProject?.name || 'Final export'
    : previewVideoFrame
      ? `Frame ${previewVideoFrame.sequence}`
      : reports.finalExport
        ? currentProject?.name || 'Final export'
        : 'Render output pending';
  // framePositionBlockTokens retired alongside the deleted detail-editor-bar.
  const selectedFrameIds = new Set(
    selectedItems
      .filter((item) => item.type === 'frame' || item.type === 'storyboard')
      .map((item) => item.id),
  );
  const isolatedPlayableFrames = playableTimelineFrames.filter((frame) => selectedFrameIds.has(frame.id));
  const playbackQueue = videoPlaybackMode === 'playthrough'
    ? playableTimelineFrames
    : isolatedPlayableFrames.length > 0
      ? isolatedPlayableFrames
      : previewVideoFrame?.videoUrl
        ? [previewVideoFrame]
        : [];
  const currentPlaybackQueueIndex = previewVideoFrame
    ? playbackQueue.findIndex((frame) => frame.id === previewVideoFrame.id)
    : -1;
  const inactiveVideoSlot = activeVideoSlot === 0 ? 1 : 0;
  const queuedPlaybackFrame =
    !useFinalExportForPreview &&
    currentPlaybackQueueIndex >= 0 &&
    currentPlaybackQueueIndex < playbackQueue.length - 1
      ? playbackQueue[currentPlaybackQueueIndex + 1]
      : null;

  const getVideoPlayer = (slot: 0 | 1) => videoPreviewRefs.current[slot];

  useEffect(() => {
    // First-paint warm-up: cover the visible tile in each tab so the user can
    // switch from cast -> locations -> props without a thumbnail flash.
    preloadMediaWindow([
      ...cast.slice(0, CARD_PRELOAD_LIMIT).map((entity) => ({
        imageUrl: entity.thumbnailUrl || entity.imageUrl,
      })),
      ...locations.slice(0, CARD_PRELOAD_LIMIT).map((entity) => ({
        imageUrl: entity.thumbnailUrl || entity.imageUrl,
      })),
      ...props.slice(0, CARD_PRELOAD_LIMIT).map((entity) => ({
        imageUrl: entity.thumbnailUrl || entity.imageUrl,
      })),
      ...storyboardFrames.slice(0, CARD_PRELOAD_LIMIT).map((frame) => ({
        imageUrl: frame.thumbnailUrl || frame.imageUrl,
      })),
    ]);
  }, [cast, locations, props, storyboardFrames]);

  // Cross-tab background warm-up: once the active tab has rendered, schedule
  // an idle pass that covers the OTHER tabs' content (deeper pages, frames,
  // first video poster). The signed-URL cache + the in-flight dedup in api.ts
  // means subsequent tab switches reuse the warmed entries instead of paying
  // for a fresh signed-URL round trip.
  useEffect(() => {
    if (typeof window === 'undefined') {
      return;
    }
    const win = window as Window & {
      requestIdleCallback?: (callback: IdleRequestCallback) => number;
      cancelIdleCallback?: (handle: number) => void;
    };
    let idleHandle: number | null = null;
    let timeoutHandle: number | null = null;
    const run = () => {
      const fullWindow = [
        ...cast.slice(0, CARD_PRELOAD_LIMIT).map((entity) => ({
          imageUrl: entity.thumbnailUrl || entity.imageUrl,
        })),
        ...locations.slice(0, CARD_PRELOAD_LIMIT).map((entity) => ({
          imageUrl: entity.thumbnailUrl || entity.imageUrl,
        })),
        ...props.slice(0, CARD_PRELOAD_LIMIT).map((entity) => ({
          imageUrl: entity.thumbnailUrl || entity.imageUrl,
        })),
        ...storyboardFrames.slice(0, CARD_PRELOAD_LIMIT).map((frame) => ({
          imageUrl: frame.thumbnailUrl || frame.imageUrl,
        })),
        ...timelineFrames.slice(0, 12).map((frame) => ({
          imageUrl: frame.thumbnailUrl || frame.imageUrl,
          posterUrl: frame.thumbnailUrl || frame.imageUrl,
          videoUrl: frame.videoUrl,
        })),
      ];
      preloadMediaWindow(fullWindow);
    };
    if (typeof win.requestIdleCallback === 'function') {
      idleHandle = win.requestIdleCallback(() => run(), { timeout: 2500 });
    } else {
      timeoutHandle = window.setTimeout(run, 1200);
    }
    return () => {
      if (idleHandle !== null && typeof win.cancelIdleCallback === 'function') {
        win.cancelIdleCallback(idleHandle);
      }
      if (timeoutHandle !== null) {
        window.clearTimeout(timeoutHandle);
      }
    };
  }, [activeTab, cast, locations, props, storyboardFrames, timelineFrames]);

  useEffect(() => {
    setIsVideoPreviewPlaying(false);
  }, [previewVideoUrl]);

  useEffect(() => {
    const currentSlot: VideoPlayerSlot = previewVideoUrl
      ? {
          src: previewVideoUrl,
          poster: previewPosterUrl || null,
        }
      : { ...EMPTY_VIDEO_PLAYER_SLOT };
    const queuedSlot: VideoPlayerSlot = queuedPlaybackFrame?.videoUrl
      ? {
          src: queuedPlaybackFrame.videoUrl,
          poster: queuedPlaybackFrame.thumbnailUrl || queuedPlaybackFrame.imageUrl || null,
        }
      : { ...EMPTY_VIDEO_PLAYER_SLOT };

    setVideoPlayerSlots((previous) => {
      const nextSlots: [VideoPlayerSlot, VideoPlayerSlot] = [...previous] as [VideoPlayerSlot, VideoPlayerSlot];
      const activeChanged =
        previous[activeVideoSlot].src !== currentSlot.src ||
        previous[activeVideoSlot].poster !== currentSlot.poster;
      const inactiveChanged =
        previous[inactiveVideoSlot].src !== queuedSlot.src ||
        previous[inactiveVideoSlot].poster !== queuedSlot.poster;

      if (!activeChanged && !inactiveChanged) {
        return previous;
      }

      nextSlots[activeVideoSlot] = currentSlot;
      nextSlots[inactiveVideoSlot] = queuedSlot;
      return nextSlots;
    });
  }, [
    activeVideoSlot,
    inactiveVideoSlot,
    previewPosterUrl,
    previewVideoUrl,
    queuedPlaybackFrame?.id,
    queuedPlaybackFrame?.imageUrl,
    queuedPlaybackFrame?.thumbnailUrl,
    queuedPlaybackFrame?.videoUrl,
  ]);

  useEffect(() => {
    const queuedPlayer = getVideoPlayer(inactiveVideoSlot);
    const queuedSource = videoPlayerSlots[inactiveVideoSlot];
    if (!queuedPlayer || !queuedSource.src) {
      return;
    }
    queuedPlayer.pause();
    queuedPlayer.currentTime = 0;
    queuedPlayer.load();
  }, [inactiveVideoSlot, videoPlayerSlots]);

  useEffect(() => {
    if (videoPlaybackMode !== 'isolate' || isolatedPlayableFrames.length === 0) {
      return;
    }
    if (!previewVideoFrame || !isolatedPlayableFrames.some((frame) => frame.id === previewVideoFrame.id)) {
      setSelectedFrameId(isolatedPlayableFrames[0].id);
    }
  }, [isolatedPlayableFrames, previewVideoFrame, setSelectedFrameId, videoPlaybackMode]);

  useEffect(() => {
    if (videoPlaybackMode !== 'playthrough' || playableTimelineFrames.length === 0) {
      return;
    }
    if (!previewVideoFrame || !playableTimelineFrames.some((frame) => frame.id === previewVideoFrame.id)) {
      setSelectedFrameId(playableTimelineFrames[0].id);
    }
  }, [playableTimelineFrames, previewVideoFrame, setSelectedFrameId, videoPlaybackMode]);

  useEffect(() => {
    if (!shouldAutoplayQueuedVideo || !videoPlayerSlots[activeVideoSlot].src) {
      return;
    }
    const timeoutId = window.setTimeout(() => {
      const player = getVideoPlayer(activeVideoSlot);
      if (!player) {
        return;
      }
      if (player.readyState === 0) {
        player.load();
      }
      if (Number.isFinite(player.duration) && player.duration > 0 && player.currentTime >= player.duration - 0.05) {
        player.currentTime = 0;
      }
      void player.play().catch((error) => {
        console.error('Failed to autoplay queued video preview:', error);
      });
      setShouldAutoplayQueuedVideo(false);
    }, 80);
    return () => window.clearTimeout(timeoutId);
  }, [activeVideoSlot, shouldAutoplayQueuedVideo, videoPlayerSlots]);

  useEffect(() => {
    if (activeTab === 'cast') {
      preloadMediaWindow(
        cast.slice(0, CARD_PRELOAD_LIMIT).map((entity) => ({
          imageUrl: entity.thumbnailUrl || entity.imageUrl,
        })),
      );
      return;
    }
    if (activeTab === 'locations') {
      preloadMediaWindow(
        locations
          .slice(0, CARD_PRELOAD_LIMIT)
          .map((entity) => ({
            imageUrl: entity.thumbnailUrl || entity.imageUrl,
          })),
      );
      return;
    }
    if (activeTab === 'props') {
      preloadMediaWindow(
        props.slice(0, CARD_PRELOAD_LIMIT).map((entity) => ({
          imageUrl: entity.thumbnailUrl || entity.imageUrl,
        })),
      );
      return;
    }
    if (activeTab === 'storyboard') {
      preloadMediaWindow(
        storyboardFrames
          .slice(0, CARD_PRELOAD_LIMIT)
          .map((frame) => ({
            imageUrl: frame.thumbnailUrl || frame.imageUrl,
          })),
      );
      return;
    }
    if (activeTab === 'video') {
      const anchorIndex = previewVideoFrame
        ? timelineFrames.findIndex((frame) => frame.id === previewVideoFrame.id)
        : timelineFrames.findIndex((frame) => frame.videoUrl);
      const windowStart = Math.max(0, anchorIndex >= 0 ? anchorIndex - 2 : 0);
      const mediaWindow = timelineFrames
        .slice(windowStart, windowStart + 8)
        .map((frame) => ({
          imageUrl: frame.thumbnailUrl || frame.imageUrl,
          posterUrl: frame.thumbnailUrl || frame.imageUrl,
          videoUrl: frame.videoUrl,
        }));
      if (reports.finalExport) {
        mediaWindow.unshift({
          imageUrl: previewPosterUrl,
          posterUrl: previewPosterUrl,
          videoUrl: reports.finalExport,
        });
      }
      preloadMediaWindow(mediaWindow);
    }
  }, [
    activeTab,
    cast,
    locations,
    props,
    previewPosterUrl,
    previewVideoFrame,
    reports.finalExport,
    storyboardFrames,
    timelineFrames,
  ]);

  const getStatusIcon = (status: string) => {
    switch (status) {
      case 'complete':
      case 'approved':
        return <Check size={12} style={{ color: 'var(--success)' }} />;
      case 'generating':
        return <Clock size={12} style={{ color: 'var(--accent)' }} />;
      case 'error':
        return <AlertCircle size={12} style={{ color: 'var(--error)' }} />;
      default:
        return null;
    }
  };

  // Lightbox state - opened by regular click on a media card (cast,
  // location, prop, frame). Hosts a list of items + the active
  // index so chevron / arrow / swipe nav can step through siblings
  // in the same tab.
  const [lightboxItems, setLightboxItems] = useState<LightboxItem[]>([]);
  const [lightboxIndex, setLightboxIndex] = useState(0);
  const [lightboxOpen, setLightboxOpen] = useState(false);

  const openLightbox = useCallback((items: LightboxItem[], index: number) => {
    if (!items.length) return;
    setLightboxItems(items);
    setLightboxIndex(Math.max(0, Math.min(index, items.length - 1)));
    setLightboxOpen(true);
  }, []);

  // The strip points at a page; the grid is where the page is readable. Without
  // this, selecting page 14 moved a border the operator could not see — a
  // 23-page issue runs far past the fold in a 360px panel. Aligned to the top
  // of the card rather than the nearest edge because a page is taller than the
  // panel, and the top is where it starts.
  useEffect(() => {
    if (activeTab !== 'pages' || !selectedComicPageId) return;
    // Matched on the dataset rather than interpolated into a selector: page
    // ids come from the graph, and a selector needs CSS.escape to take one
    // safely — which is not defined everywhere this renders.
    const card = Array.from(
      document.querySelectorAll<HTMLElement>(
        '[data-testid="comic-pages-grid"] [data-page-id]',
      ),
    ).find((node) => node.dataset.pageId === selectedComicPageId);
    card?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }, [activeTab, selectedComicPageId, comicPages]);

  // Shift+left-click → toggle highlight + prime the chat agent.
  // Multi-select via successive Shift+left-clicks. Bare left-click
  // remains the lightbox-open gesture (handled inline at each card's
  // onClick site).
  const handleHighlightClick = useCallback(
    (item: SelectedItem, e: React.MouseEvent) => {
      if (!e.shiftKey) return;
      e.preventDefault();
      e.stopPropagation();
      toggleItemSelection(item, true);
      injectFocusToChat(item);
    },
    [toggleItemSelection, injectFocusToChat],
  );

  const handleDragOver = (e: React.DragEvent, entityId: string) => {
    // preventDefault is REQUIRED so the browser allows a drop here, and
    // it must run on every dragover. Skipping it kills drop entirely.
    e.preventDefault();
    e.stopPropagation();
    // setState ONLY when the highlighted entity actually changes. The
    // browser fires dragover at ~60Hz while the cursor sits over a card;
    // unconditionally calling setDragState was forcing a full DetailPanel
    // re-render on every tick, which surfaced as the heavy drag lag the
    // user reported. Functional updater form avoids the stale-closure
    // trap that a direct dragState.entityId compare would have.
    setDragState((prev) =>
      prev.isDragging && prev.entityId === entityId
        ? prev
        : { isDragging: true, entityId },
    );
  };

  const handleDragLeave = (e: React.DragEvent, entityId: string) => {
    e.preventDefault();
    const nextTarget = e.relatedTarget;
    if (nextTarget instanceof Node && e.currentTarget.contains(nextTarget)) {
      return;
    }
    setDragState((prev) =>
      prev.isDragging && prev.entityId === entityId
        ? { isDragging: false, entityId: null }
        : prev,
    );
  };

  const handleDrop = (e: React.DragEvent, entityId: string) => {
    e.preventDefault();
    e.stopPropagation();
    setDragState({ isDragging: false, entityId: null });

    if (isObserver) return; // read-only shared view — no reference uploads

    const files = e.dataTransfer.files;
    if (files.length > 0 && files[0].type.startsWith('image/')) {
      void handleImageUpload(entityId, files[0]);
    }
  };

  // Upload refs are either a bare entity id (base reference) or
  // "{entityId}::{stateTag}" for a drop on one specific state card.
  const splitUploadRef = (ref: string): { entityId: string; stateTag: string | null } => {
    const separator = ref.indexOf('::');
    if (separator === -1) return { entityId: ref, stateTag: null };
    return { entityId: ref.slice(0, separator), stateTag: ref.slice(separator + 2) || null };
  };

  const handleImageUpload = async (uploadRef: string, file: File) => {
    const { entityId, stateTag } = splitUploadRef(uploadRef);
    if (!currentProject) {
      uploadEntityImage(entityId, URL.createObjectURL(file));
      return;
    }

    // First step of every reference upload: keep a 2K still. Done before the
    // apply modal so the preview the operator sees is the file we send.
    let uploadFile = file;
    try {
      uploadFile = await prepareImageUpload(file);
    } catch (error) {
      toast.error(error instanceof Error ? error.message : 'Could not read that image.');
      return;
    }

    // Offer to occupy the rest of this age branch with the same image before
    // uploading. Cast and prop only; a location's cells are six views of one
    // place, not interchangeable plates of one subject.
    const entity = entities.find((item) => item.id === entityId);
    const parentCastId =
      entity?.type === 'cast_age'
        ? String(entity.parentId || entity.metadata?.parent_cast_id || '')
        : '';
    const member =
      entity?.type === 'cast'
        ? entity
        : entity?.type === 'cast_age'
          ? entities.find((item) => item.id === parentCastId)
          : entity;
    if (member && (member.type === 'cast' || member.type === 'prop')) {
      const pageId =
        entity?.type === 'cast_age'
          ? entity.id
          : stateTag
            ? String(
                (member.stateVariants || []).find((item) => item.tag === stateTag)?.ageTag || '',
              )
            : 'base';
      const candidates = branchApplyCandidates(member.stateVariants, stateTag, pageId);
      const ageBases =
        member.type === 'cast' ? ageBaseCandidates(member, castAges, entityId) : [];
      if (candidates.length > 0 || ageBases.length > 0) {
        const primary = stateTag
          ? (member.stateVariants || []).find((item) => item.tag === stateTag)
          : undefined;
        const agePrimary =
          entity?.type === 'cast_age'
            ? String(entity.metadata?.label || entity.metadata?.band || entity.name.split('·').pop() || 'age').replace(/_/g, ' ').trim()
            : '';
        setPendingStateApply({
          entityId,
          entityName: member.name,
          stateTag,
          primaryLabel: stateTag
            ? String(primary?.stateTag || stateTag).replace(/^.*:/, '').replace(/_/g, ' ')
            : entity?.type === 'cast_age'
              ? `${agePrimary} base`
              : 'identity base',
          branchLabel:
            entity?.type === 'cast_age'
              ? agePrimary
              : candidates.length > 0 && candidates.every((item) => item.ageTag === candidates[0]?.ageTag)
                ? candidates[0]?.ageTag || ''
                : '',
          candidates,
          ageBases,
          file: uploadFile,
          previewUrl: URL.createObjectURL(uploadFile),
        });
        return;
      }
    }

    await runImageUpload(entityId, stateTag, uploadFile);
  };

  /**
   * Perform the upload itself, optionally fanning out to `applyStateTags`.
   *
   * Runs detached: callers fire it and return, so the panel stays live and the
   * apply modal is already gone by the time the first byte leaves. The only
   * thing that must not slip past an in-flight upload is the pipeline itself,
   * which is what the store's referenceUploads entry holds shut (the approve
   * button reads it — see lib/referenceUploads.ts). Every exit path releases
   * that entry in a finally, failures included.
   */
  const runImageUpload = async (
    entityId: string,
    stateTag: string | null,
    file: File,
    applyStateTags?: string[],
    applyAgeBaseIds?: string[],
  ) => {
    if (!currentProject) return;
    let uploadFile = file;
    try {
      uploadFile = await prepareImageUpload(file);
    } catch (error) {
      toast.error(error instanceof Error ? error.message : 'Could not read that image.');
      return;
    }
    // Pin the project this upload belongs to. The operator can leave for
    // another project mid-flight now, and a late response must not write its
    // entity into whatever workspace is on screen when it lands.
    const projectId = currentProject.id;
    const dropEntity = entities.find((item) => item.id === entityId);
    const stateOwnerId =
      dropEntity?.type === 'cast_age'
        ? String(dropEntity.parentId || dropEntity.metadata?.parent_cast_id || '')
        : entityId;
    const ownerVariants =
      entities.find((item) => item.id === (stateOwnerId || entityId))?.stateVariants || [];
    const apiStateTag = stateTag
      ? applyStateTag(
          stateTag,
          ownerVariants.find(
            (item) => item.tag === stateTag || applyStateTag(item.tag, item.ageTag) === stateTag,
          )?.ageTag,
        )
      : null;
    const fanOut = applyStateTags && applyStateTags.length > 0 ? applyStateTags : undefined;
    const ageBases = (applyAgeBaseIds || []).filter((id) => id && id !== entityId);
    const entityName = entities.find((item) => item.id === entityId)?.name || 'reference';
    const stateLabel = stateTag ? stateTag.replace(/_/g, ' ').replace(':', ' / ') : '';
    // Unique per upload, not per card: re-dropping on a card that is still
    // uploading starts a second request, and if the two shared an id the
    // faster one would release the gate while the slower was still writing.
    referenceUploadSeq += 1;
    const uploadId = `reference-upload:${projectId}:${entityId}:${stateTag || 'base'}:${referenceUploadSeq}`;
    const uploadLabel = `${entityName}${stateLabel ? ` — ${stateLabel}` : ''}`;
    // State cards this upload writes. A drop on a state card counts itself; a
    // drop on the base portrait does not, because the portrait is not one of
    // the states — it only ever reaches them through the fan-out.
    const stateWrites = (stateTag ? 1 : 0) + (fanOut?.length ?? 0) + ageBases.length;
    /** Store writes are skipped once the workspace has moved on. */
    const stillOnProject = () => useMorpheusStore.getState().currentProject?.id === projectId;

    beginReferenceUpload({
      id: uploadId,
      projectId,
      entityId,
      label: uploadLabel,
      stateCount: stateWrites,
    });

    /**
     * Pull the entity back after a committed write.
     *
     * Never throws. The upload has already succeeded by the time this runs, so
     * letting a failed read reach the upload's catch would replace a reported
     * success with "upload failed — the card remains uncommitted", which is
     * the one thing that is not true: the backend has the image. The cards
     * catch up on the next workspace poll either way.
     */
    const refreshEntity = async (updates: (fresh: Entity) => Partial<Entity>) => {
      try {
        const fresh = await API.entities.get(projectId, entityId);
        if (stillOnProject()) {
          updateEntity(entityId, updates(fresh));
        }
      } catch (error) {
        console.warn('Reference upload committed but the entity refresh failed:', error);
      }
    };

    try {
      if (apiStateTag) {
        const result = await API.entities.uploadImage(
          projectId, entityId, uploadFile, undefined, apiStateTag, fanOut,
        );
        await refreshEntity((fresh) => ({
          stateVariants: fresh.stateVariants,
          status: fresh.status,
        }));
        if (result.failedStates?.length) {
          toast.error('Some states did not take the image', {
            description: result.failedStates
              .map((item) => item.stateTag || item.error || 'unknown')
              .join(', '),
          });
        }
      } else {
        if (stillOnProject()) {
          updateEntity(entityId, { status: 'generating' });
        }
        // Age plates are their own entity. apply_state_tags only lives on the
        // parent cast, so a drop on Child/Adult must not send the fan-out
        // with the age-base write — that 400'd and dropped the whole upload.
        const fanOutOnPrimary = stateOwnerId === entityId ? fanOut : undefined;
        const result = await API.entities.uploadImage(
          projectId, entityId, uploadFile, undefined, undefined, fanOutOnPrimary,
        );
        if (stillOnProject()) {
          uploadEntityImage(entityId, result.imageUrl);
        }
        if (result.failedStates?.length) {
          toast.error('Some states did not take the image', {
            description: result.failedStates
              .map((item) => item.stateTag || item.error || 'unknown')
              .join(', '),
          });
        }
        if (fanOut && stateOwnerId === entityId) {
          await refreshEntity((fresh) => ({ stateVariants: fresh.stateVariants }));
        }
      }
      if (fanOut && stateOwnerId && stateOwnerId !== entityId) {
        const [first, ...rest] = fanOut;
        await API.entities.uploadImage(
          projectId, stateOwnerId, uploadFile, undefined, first, rest,
        );
        const fresh = await API.entities.get(projectId, stateOwnerId);
        if (stillOnProject()) {
          updateEntity(stateOwnerId, { stateVariants: fresh.stateVariants });
        }
      }
      for (const ageId of ageBases) {
        const result = await API.entities.uploadImage(projectId, ageId, uploadFile);
        if (stillOnProject()) {
          uploadEntityImage(ageId, result.imageUrl);
        }
      }
    } catch (error) {
      console.error('Failed to upload entity reference:', error);
      toast.error(`${uploadLabel} upload failed`, {
        description:
          error instanceof Error
            ? `${error.message} — the card remains uncommitted until you retry.`
            : 'The card remains uncommitted until you retry.',
      });
      if (!stateTag && stillOnProject()) {
        updateEntity(entityId, { status: 'error' });
      }
    } finally {
      endReferenceUpload(uploadId);
    }
  };

  const handleFileSelect = (entityId: string) => {
    setUploadTargetEntity(entityId);
    fileInputRef.current?.click();
  };

  const castSlotUploadRef = (memberId: string, ageId: string, stateTag: string | null) => {
    if (stateTag) return `${memberId}::${stateTag}`;
    return ageId === CAST_BASE_AGE_PAGE_ID ? memberId : ageId;
  };

  const refreshCastMember = async (memberId: string) => {
    if (!currentProject) return;
    try {
      const fresh = await API.entities.get(currentProject.id, memberId);
      updateEntity(memberId, {
        imageUrl: fresh.imageUrl,
        thumbnailUrl: fresh.thumbnailUrl,
        stateVariants: fresh.stateVariants,
        status: fresh.status,
      });
    } catch (error) {
      console.warn('Could not refresh cast after plate change:', error);
    }
  };

  const clearCastPlate = async (memberId: string, ageId: string, stateTag: string | null) => {
    if (!currentProject) return;
    const member = entities.find((item) => item.id === memberId);
    const variant = (member?.stateVariants || []).find((item) => item.tag === stateTag);
    const apiState = stateTag ? applyStateTag(stateTag, variant?.ageTag || (ageId !== CAST_BASE_AGE_PAGE_ID ? ageId : '')) : undefined;
    const entityId = !stateTag && ageId !== CAST_BASE_AGE_PAGE_ID ? ageId : memberId;
    try {
      await API.entities.clearImage(currentProject.id, entityId, apiState);
      if (entityId !== memberId) {
        updateEntity(entityId, { imageUrl: undefined, thumbnailUrl: undefined, status: 'pending' });
      }
      await refreshCastMember(memberId);
      toast.success('Image cleared. The next generate will use the parent still.');
    } catch (error) {
      toast.error(error instanceof Error ? error.message : 'Could not clear that image.');
    }
  };

  const placeCastPlate = async (memberId: string, source: EditorSlot, dest: EditorSlot) => {
    if (!source.imageUrl || (source.ageId === dest.ageId && source.stateTag === dest.stateTag)) {
      return;
    }
    try {
      const response = await fetch(source.imageUrl);
      const blob = await response.blob();
      const file = new File([blob], `${dest.label || 'plate'}.png`, { type: blob.type || 'image/png' });
      await handleImageUpload(castSlotUploadRef(memberId, dest.ageId, dest.stateTag), file);
    } catch (error) {
      toast.error(error instanceof Error ? error.message : 'Could not copy that plate.');
    }
  };

  const openCastMenu = (
    event: React.MouseEvent,
    target: CastMenuTarget,
  ) => {
    event.preventDefault();
    event.stopPropagation();
    setCastMenu({ position: { x: event.clientX, y: event.clientY }, target });
  };

  const handleCastMenuAction = (action: CastMenuAction, target: CastMenuTarget) => {
    setCastMenu(null);
    if (action === 'editor') {
      setCharacterEditor({
        memberId: target.memberId,
        ageId: target.ageId,
        stateTag: target.stateTag,
      });
      return;
    }
    if (action === 'replace') {
      handleFileSelect(castSlotUploadRef(target.memberId, target.ageId, target.stateTag));
      return;
    }
    if (action === 'clear') {
      void clearCastPlate(target.memberId, target.ageId, target.stateTag);
    }
  };

  const handlePlayVideoPreview = () => {
    const player = getVideoPlayer(activeVideoSlot);
    if (!player) {
      return;
    }
    if (player.readyState === 0) {
      player.load();
    }
    if (Number.isFinite(player.duration) && player.duration > 0 && player.currentTime >= player.duration - 0.05) {
      player.currentTime = 0;
    }
    void player.play().catch((error) => {
      console.error('Failed to start video preview:', error);
    });
  };

  const handleVideoPlaybackModeToggle = () => {
    const nextMode = videoPlaybackMode === 'playthrough' ? 'isolate' : 'playthrough';
    setVideoPlaybackMode(nextMode);
    setShouldAutoplayQueuedVideo(false);
    setIsVideoPreviewPlaying(false);
    if (nextMode === 'playthrough' && playableTimelineFrames[0]) {
      setSelectedFrameId(playableTimelineFrames[0].id);
      setActiveVideoSlot(0);
    }
  };

  const handleVideoPreviewEnded = () => {
    setIsVideoPreviewPlaying(false);
    if (useFinalExportForPreview || currentPlaybackQueueIndex < 0 || currentPlaybackQueueIndex >= playbackQueue.length - 1) {
      return;
    }
    const nextFrame = playbackQueue[currentPlaybackQueueIndex + 1];
    const nextSlot = activeVideoSlot === 0 ? 1 : 0;
    setSelectedFrameId(nextFrame.id);
    setActiveVideoSlot(nextSlot);
    setShouldAutoplayQueuedVideo(true);
  };

  const entityMetadataText = (entity: Entity, ...keys: string[]) => {
    const metadata = entity.metadata && typeof entity.metadata === 'object' ? entity.metadata : {};
    for (const key of keys) {
      const value = metadata[key];
      if (typeof value === 'string' && value.trim()) {
        return value.trim();
      }
    }
    return '';
  };

  /**
   * Main-location card copy only. Older graphs folded Interior/Exterior /
   * sublocation tour text into description — strip those blocks for display
   * so the card never lists sublocation details.
   *
   * Also strip Story Atom / pipeline meta lines that sometimes land in the
   * free-text description (phase labels, northstar banners).
   */
  const mainLocationCardDescription = (entity: Entity) => {
    const raw = (
      (typeof entity.description === 'string' ? entity.description.trim() : '') ||
      entityMetadataText(entity, 'description') ||
      ''
    ).trim();
    if (!raw) {
      return 'A description of this place will appear here.';
    }
    const cut = raw.search(/\n(?:Exterior:|Interior:|space_kind:|\[exterior\]|\[interior\])/i);
    let mainOnly = (cut >= 0 ? raw.slice(0, cut) : raw).trim();
    mainOnly = mainOnly
      .split('\n')
      .filter((line) => {
        const t = line.trim();
        if (!t) return false;
        if (/^phase\s*\d+/i.test(t)) return false;
        if (/per[-_ ]?sub[_ ]?location/i.test(t)) return false;
        if (/northstar/i.test(t) && t.length < 80) return false;
        if (/^main\s+location$/i.test(t)) return false;
        return true;
      })
      .join('\n')
      .trim();
    return mainOnly || raw.split('\n')[0]?.trim() || raw;
  };

  /** True only for real tour composites — never the base plate. */
  const isTourGridRel = (rel?: string | null) => {
    const path = String(rel || '').replace(/\\/g, '/').toLowerCase();
    const name = path.split('/').pop() || '';
    if (!name || name.includes('rough_location_')) return false;
    if (path.includes('/primary/')) return false;
    return /_grid\.(png|jpe?g|webp)$/i.test(name);
  };

  const locationTourComposite = (entity: Location) => {
    const grid = entity.locationGrid;
    const slots = [
      grid?.grids?.interior,
      grid?.grids?.exterior,
      grid?.primary,
    ];
    for (const slot of slots) {
      if (!slot?.available || !slot.imageUrl) continue;
      // Prefer slots that look like tour grids; skip bare base plates.
      if (slot.relPath && !isTourGridRel(slot.relPath) && slot === grid?.primary) {
        continue;
      }
      if (slot.relPath && isTourGridRel(slot.relPath)) {
        return { url: slot.imageUrl as string, relPath: String(slot.relPath) };
      }
      if (slot !== grid?.primary && slot.imageUrl) {
        return { url: slot.imageUrl as string, relPath: String(slot.relPath || '') };
      }
    }
    // Last resort: primary only when it is itself a grid path.
    if (grid?.primary?.available && grid.primary.imageUrl && isTourGridRel(grid.primary.relPath)) {
      return { url: grid.primary.imageUrl as string, relPath: String(grid.primary.relPath || '') };
    }
    return null;
  };

  const entityCardDescription = (entity: Entity) => {
    if (entity.type === 'cast' || entity.type === 'cast_variant') {
      // Shell summary is Story Atom station (who they are in the story).
      return (
        entityMetadataText(entity, 'station') ||
        entityMetadataText(entity, 'story_summary', 'storySummary') ||
        entity.storySummary?.trim() ||
        entity.description?.trim() ||
        'A short summary of this character will appear here.'
      );
    }
    if (entity.type === 'location') {
      return mainLocationCardDescription(entity);
    }
    if (entity.type === 'prop') {
      return (
        entityMetadataText(entity, 'description') ||
        entity.description?.trim() ||
        'A description of this prop will appear here.'
      );
    }
    return entity.description?.trim() || entity.storySummary?.trim() || '';
  };

  const renderEntityCard = (
    entity: Entity,
    typeLabel: string,
    index = 0,
    variantOverride: { tag: string; status: 'ready' | 'pending' | 'skipped'; imageUrl?: string | null; description?: string | null } | null = null,
    cardClickItems: LightboxItem[] | null = null,
    cardClickIndex = 0,
  ) => {
    const isSelected = isItemSelected(entity.id);
    // Per-state cards upload against "{entityId}::{tag}" so the drop lands on
    // that state's canonical variant slot instead of the base reference.
    const uploadRef = variantOverride ? `${entity.id}::${variantOverride.tag}` : entity.id;
    const isDragOver = dragState.isDragging && dragState.entityId === uploadRef;
    const isCastEntity = entity.type === 'cast';
    const isWideEntity = entity.type === 'location';
    const isPropEntity = entity.type === 'prop';
    const variantLabel = variantOverride
      ? variantOverride.tag.replace(/_/g, ' ')
      : null;
    // Per-state cast cards (variantOverride !== null) use the variant's
    // own imageUrl so each tag stands on its own. The base card keeps the
    // cast composite. The cast tab renders one card per (cast, state) pair
    // — see castStateCards below — so the inline state-variants strip on
    // the base card is suppressed (variants now have their own cards).
    const entityImageUrl = variantOverride
      ? variantOverride.imageUrl || null
      : entity.thumbnailUrl || entity.imageUrl;
    const summaryText = entityCardDescription(entity);
    const cardKey = variantOverride ? `${entity.id}:${variantOverride.tag}` : entity.id;
    const cardTestId = variantOverride
      ? `entity-card-${entity.id}-${variantOverride.tag}`
      : `entity-card-${entity.id}`;
    const displayName = variantOverride
      ? `${entity.name} — ${variantLabel}`
      : entity.name;
    const variantStatusLabel = variantOverride
      ? variantOverride.status === 'ready'
        ? 'Ready'
        : variantOverride.status === 'skipped'
          ? 'Skipped'
          : 'Pending'
      : null;

    return (
      <div
        key={cardKey}
        className={`entity-card ${isCastEntity ? 'entity-card-cast' : ''} ${isWideEntity ? 'entity-card-wide' : ''} ${isPropEntity ? 'entity-card-prop' : ''} ${entityImageUrl ? 'has-image' : ''} ${isSelected ? 'is-selected' : ''} ${isDragOver ? 'is-drag-over' : ''} ${variantOverride ? 'entity-card-variant' : ''}`}
        data-testid={cardTestId}
        data-variant-tag={variantOverride?.tag ?? undefined}
        data-variant-status={variantOverride?.status ?? undefined}
        onClick={(e) => {
          const item: SelectedItem = {
            type:
              entity.type === 'location'
                ? 'location'
                : entity.type === 'prop'
                  ? 'prop'
                  : 'cast',
            id: entity.id,
            name: entity.name,
          };
          // Shift+left-click → toggle highlight + prime chat agent.
          // No modal — just the green border on the card.
          if (e.shiftKey) {
            handleHighlightClick(item, e);
            return;
          }
          // Bare left-click → open the media lightbox at this card's
          // position in the current tab.
          if (cardClickItems && cardClickItems.length > 0) {
            openLightbox(cardClickItems, cardClickIndex);
          }
        }}
        style={{
          border: isSelected ? '2px solid var(--success)' : isDragOver ? '2px dashed var(--accent)' : '1px solid var(--border-subtle)',
          boxShadow: isSelected ? '0 0 12px rgba(16, 185, 129, 0.4)' : undefined,
          cursor: 'pointer',
          position: 'relative',
        }}
        onDragOver={(e) => handleDragOver(e, uploadRef)}
        onDragLeave={(e) => handleDragLeave(e, uploadRef)}
        onDrop={(e) => handleDrop(e, uploadRef)}
      >
        <div className={`entity-card-image ${isCastEntity ? 'cast' : ''} ${isWideEntity ? 'wide' : ''} ${isPropEntity ? 'prop' : ''}`}>
          {!isObserver && (
            <button
              type="button"
              className="entity-card-upload-btn"
              data-testid={`entity-dropzone-${cardKey}`}
              aria-label={`Upload reference image for ${displayName}`}
              onClick={(e) => {
                e.stopPropagation();
                handleFileSelect(uploadRef);
              }}
            >
              <Upload size={15} />
            </button>
          )}
          {entityImageUrl ? (
            <OverflowMediaImage
              src={entityImageUrl}
              alt={entity.name}
              className={isCastEntity ? 'entity-card-img-cast' : undefined}
              eager={index < CARD_PRELOAD_LIMIT}
            />
          ) : (
            <div
              className={`entity-card-empty-state ${isDragOver ? 'is-active' : ''}`}
              style={{
                display: 'flex',
                flexDirection: 'column',
                alignItems: 'center',
                justifyContent: 'center',
                height: '100%',
                background: isDragOver ? 'var(--accent-dim)' : 'var(--bg-tertiary)',
                gap: '8px',
              }}
              onClick={(e) => {
                e.stopPropagation();
                if (isObserver) return;
                handleFileSelect(uploadRef);
              }}
            >
              {entity.type === 'cast' && <Users size={30} style={{ color: 'var(--text-muted)' }} />}
              {entity.type === 'location' && <MapPin size={30} style={{ color: 'var(--text-muted)' }} />}
              {entity.type === 'prop' && <Package size={30} style={{ color: 'var(--text-muted)' }} />}
              <p className="entity-card-empty-copy">
                Drag and drop reference image or let the system decide in the next step
              </p>
            </div>
          )}

          {isDragOver ? (
            <div
              data-testid={`entity-drop-overlay-${entity.id}`}
              style={{
                position: 'absolute',
                inset: 0,
                background: 'linear-gradient(180deg, rgba(59, 212, 160, 0.14), rgba(59, 212, 160, 0.28))',
                border: '2px dashed var(--accent)',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                padding: '14px',
                textAlign: 'center',
                fontSize: '12px',
                fontWeight: 600,
                color: 'var(--text-primary)',
                pointerEvents: 'none',
              }}
            >
              Drop reference image
            </div>
          ) : null}
          
          {/* Selection indicator */}
          {isSelected && (
            <div
              style={{
                position: 'absolute',
                top: '8px',
                right: '8px',
                width: '20px',
                height: '20px',
                borderRadius: '50%',
                background: 'var(--success)',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
              }}
            >
              <Check size={12} style={{ color: 'var(--bg-primary)' }} />
            </div>
          )}

          {entityImageUrl ? (
            <>
              {/* Top-center name pill — always visible on cast + prop
                  cards (matches the Lin reference screenshot). Locations
                  keep using the bottom hover-reveal overlay because the
                  16:9 frame has more bottom canvas to work with. */}
              {(isCastEntity || entity.type === 'prop') ? (
                <div className="entity-card-name-pill">
                  <span>{displayName}</span>
                </div>
              ) : null}
              <div className="entity-card-overlay">
                <div className="entity-card-overlay-header">
                  <span className="entity-card-name entity-card-name-overlay">{displayName}</span>
                  {getStatusIcon(entity.status)}
                </div>
                <span className="entity-card-type entity-card-type-overlay">
                  {variantOverride ? `${typeLabel} • ${variantStatusLabel}` : typeLabel}
                </span>
                <p className="entity-card-story-summary entity-card-story-summary-overlay">{summaryText}</p>
              </div>
            </>
          ) : null}
        </div>
        {!entityImageUrl ? (
          <div className="entity-card-info">
            <div style={{ display: 'flex', alignItems: 'center', gap: '6px', marginBottom: '2px' }}>
              <span className="entity-card-name">{displayName}</span>
              {getStatusIcon(entity.status)}
            </div>
            <span className="entity-card-type">
              {variantOverride ? `${typeLabel} • ${variantStatusLabel}` : typeLabel}
            </span>
            <p className="entity-card-story-summary">{summaryText}</p>
          </div>
        ) : null}
      </div>
    );
  };

  // Render the four dissected cardinal cells for a single location or
  // sub-location as a labeled 2x2 grid. Spatial slots are fixed
  // (north=TL, east=TR, west=BL, south=BR). Each available cell is
  // click-to-lightbox via the shared openLightbox; unavailable cells show a
  // pending placeholder. Degrades to nothing when there are no cells at all.
  const renderDirectionalGrid = (entity: Entity) => {
    const cells = orderDirectionalCells(entity.directionalCells);
    const hasAnyCells = (entity.directionalCells || []).length > 0;
    if (!hasAnyCells) {
      return null;
    }
    // Lightbox list = only the cells that actually resolved an image, in
    // canonical order. Click-card opens the lightbox at that cell's index
    // within the available set (so stepping never lands on an empty slot).
    const availableCells = cells.filter(directionalCellIsAvailable);
    const cellLightboxItems: LightboxItem[] = availableCells.map((cell) => ({
      id: `${entity.id}:${cell.direction}`,
      name: `${entity.name} — ${cell.label}`,
      imageUrl: cell.imageUrl,
      subtitle: `Cardinal view · ${cell.label}`,
    }));
    return (
      <div className="location-cardinal-grid" data-testid={`location-cardinal-grid-${entity.id}`}>
        {cells.map((cell) => {
          const available = directionalCellIsAvailable(cell);
          const lightboxIndex = available
            ? availableCells.findIndex((c) => c.direction === cell.direction)
            : -1;
          return (
            <div
              key={cell.direction}
              className={`location-cardinal-cell ${available ? 'is-available' : 'is-pending'}`}
              data-direction={cell.direction}
              data-testid={`location-cardinal-cell-${entity.id}-${cell.direction}`}
              onClick={available ? () => openLightbox(cellLightboxItems, lightboxIndex) : undefined}
              style={{ cursor: available ? 'pointer' : 'default' }}
            >
              <span className="location-cardinal-cell-label">{cell.label}</span>
              {available ? (
                <OverflowMediaImage
                  src={cell.imageUrl}
                  alt={`${entity.name} — ${cell.label} view`}
                />
              ) : (
                <div className="location-cardinal-cell-pending">
                  <MapPin size={18} />
                  <span>Pending</span>
                </div>
              )}
            </div>
          );
        })}
      </div>
    );
  };

  const locationHasSpatialPrevis = (entity: Entity) =>
    // Only the runtime spatial preference opens the sub-tab. Leftover rough
    // files from older runs must not surface the toggle when spatial is off.
    Boolean(entity.locationGrid?.spatialPrevisEnabled);

  const renderLocationSpatialCard = (entity: Entity, index = 0) => {
    const buildUp = entity.locationGrid?.buildUp;
    const available = Boolean(buildUp?.available && buildUp.imageUrl);
    const items: LightboxItem[] = available
      ? [{
          id: `${entity.id}:media3d-build-up`,
          name: `${entity.name} — spatial previs`,
          imageUrl: buildUp!.imageUrl,
          subtitle: 'Spatial build-up · solid-lit Media3D',
        }]
      : [];
    return (
      <button
        type="button"
        key={entity.id}
        className={`location-spatial-card ${available ? 'is-available' : 'is-pending'}`}
        data-testid={`location-spatial-card-${entity.id}`}
        disabled={!available}
        onClick={available ? () => openLightbox(items, 0) : undefined}
      >
        <span className="location-grid-stage-label">Spatial previs</span>
        {available ? (
          <OverflowMediaImage
            src={buildUp!.imageUrl}
            alt={`${entity.name} — spatial previs`}
            eager={index < CARD_PRELOAD_LIMIT}
          />
        ) : (
          <div className="location-cardinal-cell-pending">
            <MapPin size={18} />
            <span>Previs pending</span>
          </div>
        )}
        <span className="location-spatial-card-name">{entity.name}</span>
      </button>
    );
  };

  const renderLocationPhotoRow = (entity: Entity, index = 0) => {
    const artifact = entity.locationGrid;
    // Some generated locations persist their best photographic composite only
    // in the versioned artifact. Use it as a fallback so a valid location
    // image is not hidden just because the legacy entity image field is empty.
    const artifactPrimaryUrl = artifact?.primary?.available && artifact.primary.imageUrl
      ? artifact.primary.imageUrl
      : null;
    const baseUrl = entity.thumbnailUrl || entity.imageUrl || artifactPrimaryUrl;
    const exterior = artifact?.grids?.exterior;
    const interior = artifact?.grids?.interior;
    // Legacy projects may only expose a single photo composite on primary.
    const legacyGrid =
      !exterior?.available && !interior?.available && artifact?.primary?.available
        ? artifact.primary
        : null;

    const exteriorAvailable = Boolean(exterior?.available && exterior.imageUrl);
    const interiorAvailable = Boolean(
      (interior?.available && interior.imageUrl) ||
        (legacyGrid?.available && legacyGrid.imageUrl),
    );
    const exteriorUrl = exteriorAvailable ? exterior!.imageUrl : null;
    const interiorUrl = interior?.available && interior.imageUrl
      ? interior.imageUrl
      : legacyGrid?.imageUrl || null;
    const gridCells = artifact?.cells || [];
    const availableGridCells = gridCells.filter((cell) => Boolean(cell.available && cell.imageUrl));

    const stageItems: LightboxItem[] = [
      ...(baseUrl
        ? [{
            id: `${entity.id}:base`,
            name: `${entity.name} — base`,
            imageUrl: baseUrl,
            subtitle: 'Location base reference',
          }]
        : []),
      ...(exteriorAvailable
        ? [{
            id: `${entity.id}:grid-exterior`,
            name: `${entity.name} — exterior grid`,
            imageUrl: exteriorUrl,
            subtitle: 'Photographic tour · exterior',
          }]
        : []),
      ...(interiorAvailable
        ? [{
            id: `${entity.id}:grid-interior`,
            name: `${entity.name} — interior grid`,
            imageUrl: interiorUrl,
            subtitle: 'Photographic tour · interior',
          }]
        : []),
      ...availableGridCells.map((cell) => ({
        id: `${entity.id}:grid-cell:${cell.key}`,
        name: `${entity.name} — ${cell.label}`,
        imageUrl: cell.imageUrl,
        subtitle: `Location view · ${cell.label}`,
      })),
    ];

    const openStageItem = (id: string) => {
      const itemIndex = stageItems.findIndex((item) => item.id === id);
      if (itemIndex >= 0) openLightbox(stageItems, itemIndex);
    };

    const isSelected = isItemSelected(entity.id);
    const isDragOver = dragState.isDragging && dragState.entityId === entity.id;
    const summaryText = entityCardDescription(entity);

    return (
      <div
        key={entity.id}
        className={`location-photo-row ${isSelected ? 'is-selected' : ''} ${isDragOver ? 'is-drag-over' : ''}`}
        data-testid={`location-photo-row-${entity.id}`}
        data-grid-mode={artifact?.mode}
        data-contract-version={artifact?.contractVersion}
        onDragOver={(e) => handleDragOver(e, entity.id)}
        onDragLeave={(e) => handleDragLeave(e, entity.id)}
        onDrop={(e) => handleDrop(e, entity.id)}
      >
        <div className="location-photo-row-header">
          <MapPin size={14} />
          <span className="location-sublocation-name">{entity.name}</span>
          <span className="location-sublocation-tag">
            {isSublocationEntity(entity) ? 'Sub-location' : 'Location'}
          </span>
          {getStatusIcon(entity.status)}
          {artifact?.status ? (
            <span className={`location-grid-status is-${locationGridStatusLabel(artifact.status)}`}>
              {locationGridStatusLabel(artifact.status)}
            </span>
          ) : null}
        </div>

          <div className="location-photo-trio" data-testid={`location-photo-trio-${entity.id}`}>
          {/* Base plate card */}
          <div
            className={`location-photo-slot location-photo-base ${baseUrl ? 'is-available' : 'is-pending'}`}
            role="button"
            tabIndex={0}
            data-testid={`location-base-${entity.id}`}
            aria-label={`Preview ${entity.name} base`}
            onClick={(e) => {
              const item: SelectedItem = {
                type: 'location',
                id: entity.id,
                name: entity.name,
              };
              if (e.shiftKey) {
                handleHighlightClick(item, e);
                return;
              }
              if (baseUrl) openStageItem(`${entity.id}:base`);
            }}
            onKeyDown={(e) => {
              if ((e.key === 'Enter' || e.key === ' ') && baseUrl) {
                e.preventDefault();
                openStageItem(`${entity.id}:base`);
              }
            }}
          >
            {!isObserver && (
              <button
                type="button"
                className="entity-card-upload-btn"
                data-testid={`entity-dropzone-${entity.id}`}
                aria-label={`Upload reference image for ${entity.name}`}
                onClick={(e) => {
                  e.stopPropagation();
                  handleFileSelect(entity.id);
                }}
              >
                <Upload size={15} />
              </button>
            )}
            <span className="location-grid-stage-label">Base</span>
            {baseUrl ? (
              <OverflowMediaImage
                src={baseUrl}
                alt={`${entity.name} — base`}
                eager={index < CARD_PRELOAD_LIMIT}
              />
            ) : (
              <div
                className={`entity-card-empty-state ${isDragOver ? 'is-active' : ''}`}
                onClick={(e) => {
                  e.stopPropagation();
                  if (isObserver) return;
                  handleFileSelect(entity.id);
                }}
              >
                <MapPin size={28} style={{ color: 'var(--text-muted)' }} />
                <p className="entity-card-empty-copy">
                  Drag and drop reference image or let the system decide
                </p>
              </div>
            )}
            {isSelected && (
              <div className="cast-card-selected-mark">
                <Check size={12} style={{ color: 'var(--bg-primary)' }} />
              </div>
            )}
            <div className="location-photo-slot-footer">
              <span className="location-photo-slot-title">{entity.name}</span>
              {summaryText ? (
                <p className="location-photo-slot-summary">{summaryText}</p>
              ) : null}
            </div>
          </div>

          {/* Exterior + interior tour grids stacked in the 2fr column */}
          <div
            className="location-photo-grids"
            data-testid={`location-photo-grids-${entity.id}`}
          >
            <button
              type="button"
              className={`location-photo-slot location-photo-grid ${exteriorAvailable ? 'is-available' : 'is-pending'}`}
              data-testid={`location-grid-exterior-${entity.id}`}
              disabled={!exteriorAvailable}
              onClick={exteriorAvailable ? () => openStageItem(`${entity.id}:grid-exterior`) : undefined}
            >
              <span className="location-grid-stage-label">Exterior grid</span>
              {exteriorAvailable ? (
                <OverflowMediaImage
                  src={exteriorUrl}
                  alt={`${entity.name} — exterior grid`}
                  eager={index < 2}
                />
              ) : (
                <div className="location-cardinal-cell-pending">
                  <MapPin size={18} />
                  <span>Exterior pending</span>
                </div>
              )}
            </button>

            <button
              type="button"
              className={`location-photo-slot location-photo-grid ${interiorAvailable ? 'is-available' : 'is-pending'}`}
              data-testid={`location-grid-interior-${entity.id}`}
              disabled={!interiorAvailable}
              onClick={interiorAvailable ? () => openStageItem(`${entity.id}:grid-interior`) : undefined}
            >
              <span className="location-grid-stage-label">Interior grid</span>
              {interiorAvailable ? (
                <OverflowMediaImage
                  src={interiorUrl}
                  alt={`${entity.name} — interior grid`}
                  eager={index < 2}
                />
              ) : (
                <div className="location-cardinal-cell-pending">
                  <MapPin size={18} />
                  <span>Interior pending</span>
                </div>
              )}
            </button>
            </div>
          </div>

        {gridCells.length > 0 ? (
          <div
            className={`location-view-grid location-photo-cell-grid ${artifact?.mode === 'cardinal_2x2' ? 'is-cardinal' : ''}`.trim()}
            data-testid={`location-view-grid-${entity.id}`}
          >
            {gridCells.map((cell) => {
              const available = Boolean(cell.available && cell.imageUrl);
              return (
                <button
                  key={cell.key}
                  type="button"
                  className={`location-view-cell ${available ? 'is-available' : 'is-pending'}`}
                  data-testid={`location-view-cell-${entity.id}-${cell.key}`}
                  disabled={!available}
                  onClick={available ? () => openStageItem(`${entity.id}:grid-cell:${cell.key}`) : undefined}
                >
                  <span className="location-cardinal-cell-label">{cell.label}</span>
                  {available ? (
                    <OverflowMediaImage
                      src={cell.imageUrl}
                      alt={`${entity.name} — ${cell.label}`}
                      eager={index < 2}
                    />
                  ) : (
                    <div className="location-cardinal-cell-pending">
                      <MapPin size={18} />
                      <span>Pending</span>
                    </div>
                  )}
                </button>
              );
            })}
          </div>
        ) : null}
        </div>
      );
  };

  const renderLocationGrid = (entity: Entity, index = 0) => {
    // Prefer the base + dual-grid presentation whenever we have a versioned
    // artifact (or even just a base image). Fall back to legacy 2×2 cardinal
    // only when no locationGrid contract is present at all.
    if (!entity.locationGrid && (entity.directionalCells || []).length > 0) {
      return renderDirectionalGrid(entity);
    }
    return renderLocationPhotoRow(entity, index);
  };

  // Kept as a compatibility renderer for older callers while the Northstar
  // location tab uses the grouped composition below.
  void renderLocationGrid;

  const renderLocationMainCard = (entity: Location, index = 0) => {
    // A main location card leads with its BASE image -- the single
    // locations/primary/{id}.png plate that is also the input used to render
    // this location's sublocation tour grids. The tour composite used to win
    // here, so the main card rendered a 2x3 grid that looked exactly like the
    // sublocation grids stacked beneath it: every card in the tab was a grid
    // and the base plate never appeared. The tour stays as the fallback for
    // locations that have no primary plate yet.
    const tour = locationTourComposite(entity);
    const primaryUrl =
      entity.locationGrid?.primary?.available && !isTourGridRel(entity.locationGrid.primary.relPath)
        ? entity.locationGrid.primary.imageUrl
        : null;
    const gridCompositeUrl = tour?.url || null;
    const baseUrl =
      primaryUrl ||
      entity.thumbnailUrl ||
      entity.imageUrl ||
      gridCompositeUrl ||
      null;
    const showingTourFallback = !primaryUrl && !entity.thumbnailUrl && !entity.imageUrl
      && Boolean(gridCompositeUrl);
    const selected = isItemSelected(entity.id);
    const dragOver = dragState.isDragging && dragState.entityId === entity.id;
    const description = entityCardDescription(entity);
    const item: LightboxItem = {
      id: `${entity.id}:main`,
      name: entity.name,
      imageUrl: baseUrl,
      subtitle: showingTourFallback ? 'Main location tour grid' : 'Main location reference',
    };
    return (
      <div
        className={`location-main-card ${selected ? 'is-selected' : ''} ${dragOver ? 'is-drag-over' : ''}`.trim()}
        data-testid={`location-main-card-${entity.id}`}
        onDragOver={(event) => handleDragOver(event, entity.id)}
        onDragLeave={(event) => handleDragLeave(event, entity.id)}
        onDrop={(event) => handleDrop(event, entity.id)}
      >
        <div
          className={`location-main-media ${baseUrl ? 'is-available' : 'is-pending'}`.trim()}
          role="button"
          tabIndex={0}
          onClick={() => (baseUrl ? openLightbox([item], 0) : (!isObserver ? handleFileSelect(entity.id) : undefined))}
          onKeyDown={(event) => {
            if ((event.key === 'Enter' || event.key === ' ') && baseUrl) {
              event.preventDefault();
              openLightbox([item], 0);
            }
          }}
          aria-label={`Preview ${entity.name}`}
        >
          {baseUrl ? (
            <OverflowMediaImage src={baseUrl} alt={entity.name} eager={index < CARD_PRELOAD_LIMIT} />
          ) : (
            <div className="entity-card-empty-state">
              <MapPin size={28} style={{ color: 'var(--text-muted)' }} />
              <p className="entity-card-empty-copy">Location reference pending</p>
            </div>
          )}
          {!isObserver ? (
            <button
              type="button"
              className="entity-card-upload-btn"
              aria-label={`Upload reference image for ${entity.name}`}
              onClick={(event) => {
                event.stopPropagation();
                handleFileSelect(entity.id);
              }}
            >
              <Upload size={15} />
            </button>
          ) : null}
        </div>
        <div className="location-main-copy">
          <h3>{entity.name}</h3>
          <div
            className="location-main-description"
            data-testid={`location-main-description-${entity.id}`}
          >
            <p>{description || 'Location description pending from the Story Atom graph.'}</p>
          </div>
          <span>main location</span>
        </div>
      </div>
    );
  };

  const renderSublocationGrid = (entity: Location, index = 0) => {
    const artifact = entity.locationGrid;
    const cells = artifact?.cells || [];
    // Northstar: one generative tour grid is the identity plate for the
    // sublocation; cells are mechanical crops for frame.camera_facing_direction.
    // Only use real tour composites — never fall back to base plate / broken
    // thumbnail URLs (that produced huge empty 16:9 voids + broken lightbox).
    const tour = locationTourComposite(entity);
    const gridCompositeUrl = tour?.url || null;
    const availableCells = cells.filter((cell) => Boolean(cell.available && cell.imageUrl));
    const showCellStrip = cells.length > 0;
    const lightboxItems: LightboxItem[] = [
      ...(gridCompositeUrl
        ? [{
            id: `${entity.id}:grid-composite`,
            name: `${entity.name} — location grid`,
            imageUrl: gridCompositeUrl,
            subtitle: 'Sublocation tour grid (source plate)',
          }]
        : []),
      ...availableCells.map((cell) => ({
        id: `${entity.id}:${cell.key}`,
        name: `${entity.name} · ${cell.label}`,
        imageUrl: cell.imageUrl,
        subtitle: `View cell · ${cell.label}`,
      })),
    ];
    // The raw mode is a layout code (`spatial_tour_2x3`). What the reader
    // cares about is how many angles of the place they are looking at.
    const modeLabel =
      artifact?.mode === 'spatial_tour_2x3'
        ? '6 views'
        : artifact?.mode === 'cardinal_2x2'
          ? '4 views'
          : artifact?.mode
            ? String(artifact.mode).replace(/_/g, ' ')
            : 'Part of this place';
    return (
      <section className="location-sublocation-card" key={entity.id} data-testid={`location-sublocation-card-${entity.id}`}>
        <div className="location-sublocation-header">
          <h3>{entity.name}</h3>
          {artifact?.status ? (
            <span className={`location-grid-status is-${locationGridStatusLabel(artifact.status)}`}>
              {locationGridStatusLabel(artifact.status)}
            </span>
          ) : null}
          <span className="location-sublocation-tag">{modeLabel}</span>
        </div>

        {/* The dissected cells below ARE the grid. Rendering the source
            composite here as well showed every sublocation twice: the same
            2x3 plate, then its six crops. The cells carry the six-dir
            labels that matter for frame.camera_facing_direction, so they
            are the useful form; the composite stays reachable in the
            lightbox behind any cell. */}

        {/* Six-dir cells only when we have something to show or a live composite */}
        {showCellStrip ? (
          <div
            className={`location-sublocation-grid location-view-grid ${
              artifact?.mode === 'cardinal_2x2'
                ? 'is-cardinal'
                : artifact?.mode === 'spatial_tour_2x3' || !artifact?.mode
                  ? 'is-tour-2x3'
                  : ''
            }`.trim()}
            data-testid={`location-sublocation-cells-${entity.id}`}
          >
            {cells.map((cell, cellIndex) => {
              const available = Boolean(cell.available && cell.imageUrl);
              const lightboxIndex = lightboxItems.findIndex((item) => item.id === `${entity.id}:${cell.key}`);
              return (
                <button
                  type="button"
                  key={cell.key}
                  className={`location-sublocation-cell ${available ? 'is-available' : 'is-pending'}`.trim()}
                  data-testid={`location-sublocation-cell-${entity.id}-${cell.key}`}
                  disabled={!available}
                  onClick={() => (lightboxIndex >= 0 ? openLightbox(lightboxItems, lightboxIndex) : undefined)}
                  aria-label={available ? `${entity.name} · ${cell.label}` : `${cell.label} pending`}
                >
                  <span className="location-cardinal-cell-label">{cell.label}</span>
                  {available ? (
                    <OverflowMediaImage
                      src={cell.imageUrl}
                      alt={`${entity.name} · ${cell.label}`}
                      eager={index * 9 + cellIndex < CARD_PRELOAD_LIMIT}
                    />
                  ) : (
                    <MapPin size={18} />
                  )}
                </button>
              );
            })}
          </div>
        ) : (
          // No cells authored yet. The hero used to carry this pending
          // state; keep an affordance so the card is not an empty shell.
          <div className="location-cardinal-cell-pending" data-testid={`location-sublocation-pending-${entity.id}`}>
            <MapPin size={18} />
            <span>Grid pending</span>
          </div>
        )}
      </section>
    );
  };

  const renderContent = () => {
    switch (activeTab) {
      case 'outline':
        return <OutlineReview />;

      // A trailer's cut phase writes the same scene and beat containers the
      // beat phase does — a movement becomes a scene, a montage run becomes a
      // beat — so both tabs review the same shot list.
      case 'script':
      case 'cut': {
        const hasShotListFrames = Boolean(skeletonPlan?.outlineSections?.some((section) =>
          section.kind === 'beats' && Array.isArray(section.items) && section.items.length > 0,
        ));
        // A trailer has no beat layer -- its cut containers *are* its script --
        // so gating on beats alone left it waiting forever on a pass it never
        // runs. ShotListView already draws scene cards when beats are absent;
        // this only stops the gate from being stricter than the view.
        //
        // The same predicate decides whether this tab reads as populated
        // (isTabPopulated), so the two cannot disagree and offer a clickable
        // tab that then says "Preparing the script...".
        const hasContainersAsScript =
          !scopeFillsContainersWithScript(currentProject?.projectScopes) &&
          Boolean(skeletonPlan?.scenes?.length);
        return (
          scriptText || hasShotListFrames || hasContainersAsScript ? (
            <>
              <DialogueCoverageNotice report={reports?.dialogueCoverage} />
              <ShotListView
                skeletonPlan={skeletonPlan}
                scriptText={scriptText}
                dialogueBlocks={dialogueBlocks}
                storyboardFrames={storyboardFrames}
                timelineFrames={timelineFrames}
                entityNames={entityNames}
              />
            </>
          ) : (
            <TabWaitSurface message="Preparing the script..." />
          )
        );
      }

      case 'cast': {
        // One card per cast member. The big portrait is the current age
        // *base* (identity first, then each age via chevrons). The side
        // scroller only lists that page's states.
        const renderCastMemberCard = (member: Entity, index: number) => {
          const agePages = buildCastAgePages(member, castAges);
          const activeAgeId = activeCastAgeByMember[member.id] || CAST_BASE_AGE_PAGE_ID;
          const agePage = agePages.find((page) => page.id === activeAgeId) || agePages[0];
          const agePageIndex = Math.max(0, agePages.findIndex((page) => page.id === agePage.id));
          const canPageAges = agePages.length > 1;
          const baseUrl = agePage.imageUrl;
          // The state rail stays visible during the reference-upload window:
          // each state thumb is a drop target, so the user can supply their
          // own image per state (base, wardrobe, age...) before the pipeline
          // auto-generates the ones they skipped.
          const states = agePage.states;
          const ageLabel = agePage.id === CAST_BASE_AGE_PAGE_ID ? 'Base' : agePage.label;
          const portraitUploadRef =
            agePage.id === CAST_BASE_AGE_PAGE_ID ? member.id : agePage.id;
          const lightboxItems: LightboxItem[] = [
            {
              id: `${member.id}:${agePage.id}`,
              name: agePage.id === CAST_BASE_AGE_PAGE_ID ? member.name : `${member.name} — ${ageLabel}`,
              imageUrl: baseUrl,
              subtitle: agePage.id === CAST_BASE_AGE_PAGE_ID ? 'Cast' : `Cast age · ${ageLabel}`,
            },
            ...states.map((variant) => {
              const label = variant.tag.replace(/_/g, ' ');
              return {
                id: `${member.id}:${variant.tag}`,
                name: `${member.name} — ${label}`,
                imageUrl: variant.imageUrl,
                subtitle: `Cast state · ${label}`,
              };
            }),
          ];
          const isSelected = isItemSelected(member.id);
          const isDragOver =
            dragState.isDragging &&
            (dragState.entityId === member.id || dragState.entityId === portraitUploadRef);
          const summaryText = entityCardDescription(member);
          const castRole =
            (member as CastMember).role?.trim() ||
            entityMetadataText(member, 'role') ||
            '';
          const castTier =
            entityMetadataText(member, 'tier') ||
            (member.metadata && typeof member.metadata.tier === 'string'
              ? member.metadata.tier
              : '') ||
            'key';
          const castGender =
            (member as CastMember).gender?.trim() ||
            entityMetadataText(member, 'gender') ||
            '';
          const typeLabel = [
            castRole
              ? castRole
              : castTier === 'crowd'
                ? 'Crowd'
                : castTier === 'extra'
                  ? 'Extra'
                  : 'Cast',
            castGender,
          ].filter(Boolean).join(' · ');
          const hasStatesRail =
            castTier !== 'crowd' && agePages.some((page) => page.states.length > 0);
          const activeStateTag = activeCastStateByMember[member.id] || 'base';
          const activeState = states.find((variant) => variant.tag === activeStateTag) || null;
          const activeImageUrl = activeState?.imageUrl || baseUrl;
          const activeStateLabel = activeState
            ? activeState.tag.replace(/_/g, ' ')
            : ageLabel.toLowerCase();
          const activeDisplayName = activeState
            ? `${member.name} — ${activeStateLabel}`
            : agePage.id === CAST_BASE_AGE_PAGE_ID
              ? member.name
              : `${member.name} — ${ageLabel}`;
          const goToAgePage = (delta: number) => {
            const next = agePages[(agePageIndex + delta + agePages.length) % agePages.length];
            setActiveCastAgeByMember((previous) => ({ ...previous, [member.id]: next.id }));
            setActiveCastStateByMember((previous) => ({ ...previous, [member.id]: 'base' }));
          };

          const openAt = (lightboxIndex: number) => {
            if (lightboxItems.length === 0) return;
            openLightbox(lightboxItems, lightboxIndex);
          };

          return (
            <div
              key={member.id}
              className={`entity-card entity-card-cast entity-card-cast-with-states ${baseUrl ? 'has-image' : ''} ${isSelected ? 'is-selected' : ''} ${isDragOver ? 'is-drag-over' : ''}`}
              data-testid={`entity-card-${member.id}`}
              style={{
                border: isSelected
                  ? '2px solid var(--success)'
                  : isDragOver
                    ? '2px dashed var(--accent)'
                    : '1px solid var(--border-subtle)',
                boxShadow: isSelected ? '0 0 12px rgba(16, 185, 129, 0.4)' : undefined,
              }}
              onDragOver={(e) => handleDragOver(e, portraitUploadRef)}
              onDragLeave={(e) => handleDragLeave(e, portraitUploadRef)}
              onDrop={(e) => handleDrop(e, portraitUploadRef)}
            >
              <div className="cast-card-layout">
                <div
                  className="cast-card-base"
                  role="button"
                  tabIndex={0}
                  data-testid={`cast-card-base-${member.id}`}
                  aria-label={`Preview ${member.name}`}
                  onContextMenu={(e) => {
                    if (isObserver) return;
                    openCastMenu(e, {
                      memberId: member.id,
                      ageId: agePage.id,
                      stateTag: activeStateTag === 'base' ? null : activeStateTag,
                      hasImage: Boolean(activeImageUrl),
                    });
                  }}
                  onClick={(e) => {
                    const item: SelectedItem = {
                      type: 'cast',
                      id: member.id,
                      name: member.name,
                    };
                    if (e.shiftKey) {
                      handleHighlightClick(item, e);
                      return;
                    }
                    openAt(0);
                  }}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' || e.key === ' ') {
                      e.preventDefault();
                      openAt(0);
                    }
                  }}
                >
                  {!isObserver && (
                    <>
                      <button
                        type="button"
                        className="entity-card-upload-btn"
                        data-testid={`entity-dropzone-${member.id}`}
                        aria-label={`Upload reference image for ${activeDisplayName}`}
                        onClick={(e) => {
                          e.stopPropagation();
                          handleFileSelect(portraitUploadRef);
                        }}
                      >
                        <Upload size={15} />
                      </button>
                      <button
                        type="button"
                        className="entity-card-menu-btn"
                        data-testid={`cast-card-menu-${member.id}`}
                        aria-label={`Options for ${activeDisplayName}`}
                        onClick={(e) => {
                          openCastMenu(e, {
                            memberId: member.id,
                            ageId: agePage.id,
                            stateTag: activeStateTag === 'base' ? null : activeStateTag,
                            hasImage: Boolean(activeImageUrl),
                          });
                        }}
                      >
                        <MoreHorizontal size={15} />
                      </button>
                    </>
                  )}
                  {canPageAges ? (
                    <>
                      <button
                        type="button"
                        className="cast-card-age-chevron is-prev"
                        data-testid={`cast-card-age-prev-${member.id}`}
                        aria-label={`Previous age of ${member.name}`}
                        onClick={(e) => {
                          e.stopPropagation();
                          goToAgePage(-1);
                        }}
                      >
                        <ChevronLeft size={16} />
                      </button>
                      <button
                        type="button"
                        className="cast-card-age-chevron is-next"
                        data-testid={`cast-card-age-next-${member.id}`}
                        aria-label={`Next age of ${member.name}`}
                        onClick={(e) => {
                          e.stopPropagation();
                          goToAgePage(1);
                        }}
                      >
                        <ChevronRight size={16} />
                      </button>
                      <span
                        className="cast-card-age-label"
                        data-testid={`cast-card-age-label-${member.id}`}
                      >
                        {ageLabel}
                        <span className="cast-card-age-count">
                          {agePageIndex + 1}/{agePages.length}
                        </span>
                      </span>
                    </>
                  ) : null}
                  {activeImageUrl ? (
                    <OverflowMediaImage
                      src={activeImageUrl}
                      alt={activeDisplayName}
                      className="entity-card-img-cast"
                      eager={index < CARD_PRELOAD_LIMIT}
                    />
                  ) : (
                    <div
                      className={`entity-card-empty-state ${isDragOver ? 'is-active' : ''}`}
                      onClick={(e) => {
                        e.stopPropagation();
                        if (isObserver) return;
                        handleFileSelect(portraitUploadRef);
                      }}
                    >
                      <Users size={30} style={{ color: 'var(--text-muted)' }} />
                      <p className="entity-card-empty-copy">
                        Drag and drop reference image or let the system decide in the next step
                      </p>
                    </div>
                  )}
                  {isDragOver ? (
                    <div
                      data-testid={`entity-drop-overlay-${member.id}`}
                      className="cast-card-drop-overlay"
                    >
                      Drop reference image
                    </div>
                  ) : null}
                  {isSelected && (
                    <div className="cast-card-selected-mark">
                      <Check size={12} style={{ color: 'var(--bg-primary)' }} />
                    </div>
                  )}
                  {activeImageUrl ? (
                    <>
                      <div className="entity-card-name-pill">
                        <span>{activeDisplayName}</span>
                      </div>
                      <div className="entity-card-overlay">
                        <div className="entity-card-overlay-header">
                          <span className="entity-card-name entity-card-name-overlay">
                            {activeDisplayName}
                          </span>
                          {getStatusIcon(activeState?.status || member.status)}
                        </div>
                        <span className="entity-card-type entity-card-type-overlay">
                          {activeState
                            ? `Cast state · ${activeStateLabel}`
                            : agePage.id === CAST_BASE_AGE_PAGE_ID
                              ? typeLabel
                              : `Cast age · ${ageLabel}`}
                        </span>
                        <p className="entity-card-story-summary entity-card-story-summary-overlay">
                          {summaryText}
                        </p>
                      </div>
                    </>
                  ) : (
                    <div className="entity-card-info">
                      <div style={{ display: 'flex', alignItems: 'center', gap: '6px', marginBottom: '2px' }}>
                        <span className="entity-card-name">{member.name}</span>
                        {getStatusIcon(member.status)}
                      </div>
                      <span className="entity-card-type">{typeLabel}</span>
                      <p className="entity-card-story-summary">{summaryText}</p>
                    </div>
                  )}
                </div>

                {hasStatesRail ? (
                  <div
                    className="cast-card-states"
                    role="list"
                    aria-label={`${member.name} state references`}
                    data-testid={`cast-card-states-${member.id}`}
                  >
                    {states.map((variant, stateIndex) => {
                      const shortLabel = (variant.stateTag || variant.tag)
                        .replace(/_/g, ' ')
                        .replace(/\bage\s+\w+\s+\w+\s+state\s+/i, '')
                        .trim();
                      const statusLabel =
                        variant.status === 'ready'
                          ? 'Ready'
                          : variant.status === 'skipped'
                            ? 'Skipped'
                            : 'Pending';
                      // Drops on a state thumb upload against that state's
                      // canonical variant slot ("{castId}::{tag}") instead of
                      // the member's base reference.
                      const stateUploadRef = `${member.id}::${variant.tag}`;
                      const isStateDragOver =
                        dragState.isDragging && dragState.entityId === stateUploadRef;
                      return (
                        <button
                          key={variant.tag}
                          type="button"
                          role="listitem"
                          className={`cast-card-state-thumb ${variant.imageUrl ? 'has-image' : ''} is-${variant.status} ${isStateDragOver ? 'is-drag-over' : ''}`}
                          data-testid={`entity-card-${member.id}-${variant.tag}`}
                          data-variant-tag={variant.tag}
                          data-variant-status={variant.status}
                          title={
                            isObserver
                              ? `${member.name} — ${variant.tag.replace(/_/g, ' ')} (${statusLabel})`
                              : `${member.name} — ${variant.tag.replace(/_/g, ' ')} (${statusLabel}). Drop an image here to use your own reference for this state.`
                          }
                          aria-label={`Preview ${member.name} state ${shortLabel || variant.tag}`}
                          aria-pressed={activeStateTag === variant.tag}
                          style={
                            isStateDragOver
                              ? { outline: '2px dashed var(--accent)', outlineOffset: '-2px', background: 'var(--accent-dim)' }
                              : undefined
                          }
                          onDragOver={(e) => handleDragOver(e, stateUploadRef)}
                          onDragLeave={(e) => handleDragLeave(e, stateUploadRef)}
                          onDrop={(e) => handleDrop(e, stateUploadRef)}
                          onContextMenu={(e) => {
                            if (isObserver) return;
                            openCastMenu(e, {
                              memberId: member.id,
                              ageId: agePage.id,
                              stateTag: variant.tag,
                              hasImage: Boolean(variant.imageUrl),
                            });
                          }}
                          onClick={(e) => {
                            e.stopPropagation();
                            // During the reference-upload window an empty
                            // state thumb doubles as a file-picker target.
                            if (referenceUploadWindow && !variant.imageUrl && !isObserver) {
                              handleFileSelect(stateUploadRef);
                              return;
                            }
                            setActiveCastStateByMember((previous) => ({
                              ...previous,
                              [member.id]: variant.tag,
                            }));
                          }}
                        >
                          {variant.imageUrl ? (
                            <OverflowMediaImage
                              src={variant.imageUrl}
                              alt={`${member.name} ${shortLabel}`}
                              className="cast-card-state-thumb-img"
                              eager={index < 2 && stateIndex < 4}
                            />
                          ) : (
                            <span className="cast-card-state-thumb-empty" aria-hidden>
                              {referenceUploadWindow && !isObserver ? <Upload size={14} /> : <Users size={14} />}
                            </span>
                          )}
                          <span className="cast-card-state-thumb-label">
                            {shortLabel || variant.tag}
                          </span>
                        </button>
                      );
                    })}
                  </div>
                ) : null}
              </div>
            </div>
          );
        };

        return (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
            <div className="entity-grid entity-grid-cast">
              {cast.map((member, index) => renderCastMemberCard(member, index))}
            </div>
          </div>
        );
      }

      case 'locations': {
        // Entity-review upload checkpoint: base location cards only so the
        // operator can drop their own reference. Once reference generation is
        // running (or done), show base + dual photo grids (and optional
        // spatial-previs sub-view when spatial is enabled for the project).
        const showLocationGrid =
          !referenceUploadWindow || isReferenceGenerationComplete(currentProject?.status);
        if (!showLocationGrid) {
          const locationLightboxItems: LightboxItem[] = locations.map((location) => ({
            id: location.id,
            name: location.name,
            imageUrl: location.thumbnailUrl || location.imageUrl,
            subtitle: 'Location base reference',
          }));
          return (
            <div className="entity-grid entity-grid-wide entity-grid-locations-base">
              {locations.map((location, index) =>
                renderEntityCard(location, 'Location', index, null, locationLightboxItems, index),
              )}
            </div>
          );
        }

        const spatialEnabled = locations.some((loc) => locationHasSpatialPrevis(loc));
        const effectiveLocationView =
          spatialEnabled && locationViewMode === 'spatial' ? 'spatial' : 'photo';

        // Split roots from sub-locations. Sub-locations are emitted as
        // type:'location' rows carrying parentId / metadata.is_sublocation.
        const rootLocations = locations.filter((loc) => !isSublocationEntity(loc));
        const sublocationsByParent = new Map<string, Location[]>();
        const orphanSublocations: Location[] = [];
        locations.forEach((loc) => {
          if (!isSublocationEntity(loc)) return;
          const parentId = loc.parentId;
          if (parentId && rootLocations.some((root) => root.id === parentId)) {
            const bucket = sublocationsByParent.get(parentId) ?? [];
            bucket.push(loc);
            sublocationsByParent.set(parentId, bucket);
          } else {
            orphanSublocations.push(loc);
          }
        });

        return (
          <div
            className="location-tab-panel"
            style={{ display: 'flex', flexDirection: 'column', gap: '20px' }}
            data-testid="location-tab-panel"
            data-location-view={effectiveLocationView}
          >
            {spatialEnabled ? (
              <div
                className="location-view-toggle"
                role="tablist"
                aria-label="Location presentation"
                data-testid="location-view-toggle"
              >
                <button
                  type="button"
                  role="tab"
                  aria-selected={effectiveLocationView === 'photo'}
                  className={`location-view-toggle-btn ${effectiveLocationView === 'photo' ? 'is-active' : ''}`}
                  data-testid="location-view-photo"
                  onClick={() => setLocationViewMode('photo')}
                >
                  Photo
                </button>
                <button
                  type="button"
                  role="tab"
                  aria-selected={effectiveLocationView === 'spatial'}
                  className={`location-view-toggle-btn ${effectiveLocationView === 'spatial' ? 'is-active' : ''}`}
                  data-testid="location-view-spatial"
                  onClick={() => setLocationViewMode('spatial')}
                >
                  Spatial previs
                </button>
              </div>
            ) : null}

            {effectiveLocationView === 'spatial' ? (
              <div
                className="location-spatial-grid"
                data-testid="location-spatial-grid"
              >
                {[...rootLocations, ...orphanSublocations].map((location, index) => renderLocationSpatialCard(location, index))}
              </div>
            ) : (
              <div className="location-photo-list" data-testid="location-photo-list">
                {[...rootLocations, ...orphanSublocations].map((location, index) => {
                  const children = sublocationsByParent.get(location.id) ?? [];
                  const showOwnViews = children.length === 0 && Boolean(
                    location.locationGrid?.cells?.length
                    || location.locationGrid?.grids?.interior?.available
                    || location.locationGrid?.grids?.exterior?.available
                  );
                  return (
                  <section className="location-group" key={location.id} data-testid={`location-group-${location.id}`}>
                    {renderLocationMainCard(location, index)}
                    {children.length > 0 ? (
                      <div className="location-sublocation-list" data-testid={`location-sublocations-${location.id}`}>
                        {children.map((sublocation, subIndex) => renderSublocationGrid(sublocation, index + subIndex))}
                      </div>
                    ) : showOwnViews ? (
                      <div className="location-sublocation-list" data-testid={`location-views-${location.id}`}>
                        {renderSublocationGrid(location, index)}
                      </div>
                    ) : null}
                  </section>
                  );
                })}
              </div>
            )}
          </div>
        );
      }

      case 'props': {
        // ONE card per prop — never one per state. A prop is a single object
        // whose states are variations of it, so the renderer produces exactly
        // one artifact: the all-states grid covering the base state and every
        // authored variant in one image (media_runtime._render_prop_state_grid).
        // Every prop state stamps that SAME grid path, so the old per-state
        // cards showed the identical picture N+1 times and offered N dead
        // upload slots. Cast keeps per-state cards because cast states really
        // are separate renders; props do not.
        const propLightboxItems: LightboxItem[] = props.map((prop) => ({
          id: prop.id,
          name: prop.name,
          imageUrl: prop.thumbnailUrl || prop.imageUrl,
          subtitle: 'Prop',
        }));
        return (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
            <div className="entity-grid">
              {props.length > 0 ? (
                props.map((prop, index) =>
                  renderEntityCard(prop, 'Prop', index, null, propLightboxItems, index),
                )
              ) : (
                <div style={{ 
                  gridColumn: '1 / -1',
                  textAlign: 'center', 
                  padding: '40px 20px', 
                  color: 'var(--text-secondary)',
                  background: 'var(--bg-secondary)',
                  borderRadius: '12px',
                  border: '1px dashed var(--border-subtle)'
                }}>
                  <Package size={28} style={{ margin: '0 auto 12px', opacity: 0.5 }} />
                  <p>No props generated yet.</p>
                </div>
              )}
            </div>
          </div>
        );
      }

      case 'storyboard': {
        const heroStoryboardIds = new Set(
          beatFrameSets
            .map((beatSet) => timelineFrames.find((frame) => frame.id === beatSet.selectedFrameId))
            .filter((frame): frame is typeof timelineFrames[number] => Boolean(frame))
            .map((frame) => frame.storyboardId || frame.id),
        );
        const readyBeatCount = beatFrameSets.filter((beatSet) => beatSet.ready).length;
        const storyboardLightboxItems: LightboxItem[] = storyboardFrames.map((frame) => ({
          id: frame.id,
          name: `Frame ${frame.sequence}`,
          imageUrl: frame.thumbnailUrl || frame.imageUrl,
          subtitle: frame.shotType ? `Shot · ${frame.shotType.replace(/_/g, ' ')}` : 'Frame',
        }));
        // Both exports read `imageUrl` server-side and 404 when nothing has
        // rendered, so a board of prompt-only frames must not offer them.
        const hasExportableFrameImage = storyboardFrames.some((frame) => Boolean(frame.imageUrl));
        const storyboardDownloadDisabled = !currentProject || !hasExportableFrameImage || storyboardExportKind !== null;
        // The two Frames-tab export styles: assets you can re-prompt from
        // (image + its prompt .txt) and a board you can read (six per sheet).
        const STORYBOARD_EXPORTS = {
          zip: {
            label: 'Images + prompts',
            fetch: API.storyboard.downloadImagesZip,
            fallbackName: (name: string) => `${name}_frame_images.zip`,
            failure: 'Failed to download the frame images ZIP.',
          },
          pdf: {
            label: 'Storyboard PDF',
            fetch: API.storyboard.downloadStoryboardPdf,
            fallbackName: (name: string) => `${name}_storyboard.pdf`,
            failure: 'Failed to build the storyboard PDF.',
          },
        } as const;
        const downloadStoryboardExport = async (kind: keyof typeof STORYBOARD_EXPORTS) => {
          if (!currentProject || !hasExportableFrameImage || storyboardExportKind !== null) {
            return;
          }
          const exportStyle = STORYBOARD_EXPORTS[kind];
          setStoryboardExportKind(kind);
          try {
            const { blob, filename } = await exportStyle.fetch(currentProject.id);
            const objectUrl = URL.createObjectURL(blob);
            const anchor = document.createElement('a');
            anchor.href = objectUrl;
            anchor.download = filename || exportStyle.fallbackName(currentProject.name || currentProject.id);
            anchor.rel = 'noopener';
            document.body.appendChild(anchor);
            anchor.click();
            anchor.remove();
            window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
          } catch (error) {
            console.error(`Failed to download storyboard ${kind}:`, error);
            toast.error(error instanceof Error ? error.message : exportStyle.failure);
          } finally {
            setStoryboardExportKind(null);
          }
        };
        return (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
            <div className="storyboard-toolbar">
              <span className="storyboard-toolbar-count">
                {storyboardFrames.length} frame{storyboardFrames.length === 1 ? '' : 's'}
                {beatFrameSets.length > 0 ? ` · ${readyBeatCount}/${beatFrameSets.length} beats ready` : ''}
              </span>
              <div className="storyboard-review-toggle" role="tablist" aria-label="Frame review view">
                {(['prompt', 'image'] as const).map((view) => (
                  <button
                    key={view}
                    type="button"
                    role="tab"
                    aria-selected={mediaView === view}
                    className={mediaView === view ? 'is-active' : ''}
                    onClick={() => setMediaView(view)}
                  >
                    {view === 'prompt' ? <FileText size={13} /> : <ImageIcon size={13} />}
                    {view}
                  </button>
                ))}
              </div>
              <div className="storyboard-download-group" role="group" aria-label="Export frames">
                {(['zip', 'pdf'] as const).map((kind) => (
                  <button
                    key={kind}
                    type="button"
                    className={`storyboard-download-link${storyboardDownloadDisabled ? ' is-disabled' : ''}`.trim()}
                    disabled={storyboardDownloadDisabled}
                    onClick={() => {
                      void downloadStoryboardExport(kind);
                    }}
                  >
                    {kind === 'zip' ? <Download size={15} /> : <FileText size={15} />}
                    {storyboardExportKind === kind ? 'Preparing...' : STORYBOARD_EXPORTS[kind].label}
                  </button>
                ))}
              </div>
            </div>
            <div className="storyboard-grid">
              {storyboardFrames.map((frame, index) => {
                const isSelected = isItemSelected(frame.id);
                const isHero = heroStoryboardIds.has(frame.id);
                const frameImageUrl = frame.thumbnailUrl || frame.imageUrl;
                const shotLabel = frame.shotType.replace(/_/g, ' ');
                const promptText = frame.prompt || frame.shotDescription || frame.description || 'Frame prompt pending.';
                const promptView = mediaView === 'prompt';
                return (
                  <div
                    key={frame.id}
                    className={`storyboard-panel ${frameImageUrl ? 'has-image' : 'no-image'} ${isSelected ? 'is-selected' : ''} ${isHero ? 'is-hero' : ''}`.trim()}
                    onClick={(e) => {
                      const item: SelectedItem = {
                        type: 'storyboard',
                        id: frame.id,
                        name: `Frame ${frame.sequence}`,
                      };
                      if (e.shiftKey) {
                        handleHighlightClick(item, e);
                        return;
                      }
                      openLightbox(storyboardLightboxItems, index);
                    }}
                    style={{ cursor: 'pointer', position: 'relative' }}
                  >
                    {frameImageUrl && !promptView ? (
                      <OverflowMediaImage
                        src={frameImageUrl}
                        alt={frame.description}
                        eager={index < CARD_PRELOAD_LIMIT}
                      />
                    ) : (
                      <div className="storyboard-panel-text">
                        <div className="storyboard-panel-meta">
                          <span className="storyboard-panel-sequence">#{frame.sequence}</span>
                          <span className="storyboard-panel-shot">{shotLabel}</span>
                        </div>
                        {promptView ? (
                          // The whole authored node, not the one line that used
                          // to be here. When a frame comes back wrong, the
                          // reason is in these fields.
                          <FrameAtomDetails
                            atom={frame.storyAtom}
                            fallbackText={promptText}
                            label={`frame ${frame.sequence} details`}
                          />
                        ) : (
                          <p className="storyboard-panel-copy">{frame.description}</p>
                        )}
                      </div>
                    )}
                    {frameImageUrl && !promptView && (
                      <div className="storyboard-panel-overlay">
                        <div className="storyboard-panel-overlay-meta">
                          <span className="storyboard-panel-sequence">#{frame.sequence}</span>
                          <span className="storyboard-panel-shot">{shotLabel}</span>
                        </div>
                        <p className="storyboard-panel-overlay-copy">{frame.description}</p>
                      </div>
                    )}
                    {isSelected && (
                      <div className="storyboard-panel-selected-mark" aria-hidden="true">
                        <Check size={14} style={{ color: 'var(--bg-primary)' }} />
                      </div>
                    )}
                    {isHero ? <span className="storyboard-panel-hero-mark">On the timeline</span> : null}
                  </div>
                );
              })}
            </div>
          </div>
        );
      }

      case 'pages': {
        // Comic stage-6 deliverable. Lettering lives on the panels, not the
        // page node — list every dlg_ edged to this page's panel_s so the
        // drawn page can be checked against its balloons.
        if (!comicPages.length) {
          return (
            <div className="detail-empty">
              <BookOpen size={28} />
              <p>Comic pages appear here once the page layout is written.</p>
            </div>
          );
        }
        const lightboxItems = comicPages
          .filter((page) => page.imageUrl)
          .map((item) => ({
            id: item.id,
            name: `Page ${item.number}`,
            imageUrl: item.imageUrl,
            subtitle: `${item.frameIds.length} panels`,
          }));
        return (
          <div className="comic-pages-lettering" data-testid="comic-pages-grid">
            {comicPages.map((page) => {
              const lines = dialogueEntriesForComicPage(
                page,
                dialogueBlocks,
                storyboardFrames,
                timelineFrames,
              );
              const lightboxIndex = lightboxItems.findIndex((item) => item.id === page.id);
              return (
                <article
                  key={page.id}
                  className={`comic-page-lettering-row ${
                    page.id === selectedComicPageId ? 'is-selected' : ''
                  }`.trim()}
                  data-page-id={page.id}
                  data-testid={`comic-page-lettering-${page.id}`}
                >
                  <button
                    type="button"
                    className="comic-page-lettering-art"
                    onClick={() => {
                      if (lightboxIndex >= 0) {
                        openLightbox(lightboxItems, lightboxIndex);
                      }
                    }}
                    title={`Page ${page.number} — ${page.frameIds.length} panels`}
                  >
                    {page.imageUrl ? (
                      <img
                        src={page.thumbnailUrl || page.imageUrl}
                        alt={`Comic page ${page.number}`}
                        loading="lazy"
                      />
                    ) : (
                      <span className="comic-page-lettering-pending">Page {page.number}</span>
                    )}
                    <span className="storyboard-card-label">Page {page.number}</span>
                  </button>
                  <ol className="comic-page-dialogue" data-testid={`comic-page-dialogue-${page.id}`}>
                    {lines.length === 0 ? (
                      <li className="comic-page-dialogue-empty">No lettered lines on these panels.</li>
                    ) : (
                      lines.map((line) => (
                        <li key={`${line.panelId}-${line.dialogueId}`} className="comic-page-dialogue-line">
                          <span className="comic-page-dialogue-panel">P{line.panelIndex}</span>
                          {line.character ? (
                            <span className="comic-page-dialogue-speaker">{line.character}</span>
                          ) : null}
                          <p className="comic-page-dialogue-text">{line.text}</p>
                        </li>
                      ))
                    )}
                  </ol>
                </article>
              );
            })}
          </div>
        );
      }

      case 'video':
        return (
          <div className="video-panel-shell">
            <div className={`video-panel-stage ${previewVideoUrl ? 'has-video' : 'is-empty'}`.trim()}>
              {previewVideoUrl ? (
                <div className="video-panel-player-stack">
                  {videoPlayerSlots.map((slot, slotIndex) => {
                    const isActiveSlot = slotIndex === activeVideoSlot;
                    return (
                      <video
                        key={`video-slot-${slotIndex}`}
                        ref={(node) => {
                          videoPreviewRefs.current[slotIndex] = node;
                        }}
                        className={`video-panel-player ${isActiveSlot ? 'is-active' : 'is-preloaded'}`.trim()}
                        src={slot.src || undefined}
                        poster={slot.poster || undefined}
                        preload="auto"
                        controls={isActiveSlot}
                        playsInline
                        aria-hidden={!isActiveSlot}
                        tabIndex={isActiveSlot ? 0 : -1}
                        onPlay={() => {
                          if (isActiveSlot) {
                            setIsVideoPreviewPlaying(true);
                          }
                        }}
                        onPause={() => {
                          if (isActiveSlot) {
                            setIsVideoPreviewPlaying(false);
                          }
                        }}
                        onEnded={() => {
                          if (isActiveSlot) {
                            handleVideoPreviewEnded();
                          }
                        }}
                      />
                    );
                  })}
                </div>
              ) : (
                <div className="video-panel-empty-state">
                  <div className="video-panel-empty-icon">
                    <Play size={30} />
                  </div>
                  <div className="video-panel-empty-copy">
                    <h3>Waiting for generated clips</h3>
                    <p>The panel will auto-populate as soon as clips are generated.</p>
                  </div>
                </div>
              )}

              {previewVideoUrl ? (
                <>
                  <div className="video-panel-overlay">
                    <div className="video-panel-copy">
                      <span className="video-panel-kicker">{previewVideoLabel}</span>
                      <strong className="video-panel-title">{previewVideoTitle}</strong>
                    </div>
                  <div className="video-panel-actions">
                    <button
                      type="button"
                      className={`video-panel-mode-toggle ${videoPlaybackMode === 'playthrough' ? 'is-playthrough' : 'is-isolate'}`.trim()}
                      aria-label={
                        videoPlaybackMode === 'playthrough'
                          ? 'Switch video preview to isolate mode'
                          : 'Switch video preview to play-through mode'
                      }
                      title={
                        videoPlaybackMode === 'playthrough'
                          ? 'Play through the full clip queue'
                          : 'Isolate playback to the selected clips'
                      }
                      onClick={handleVideoPlaybackModeToggle}
                    >
                      <span className="video-panel-mode-track" aria-hidden="true">
                        <span className="video-panel-mode-slot video-panel-mode-slot-left">
                          <Video size={14} />
                        </span>
                        <span className="video-panel-mode-slot video-panel-mode-slot-center">
                          <span className="video-panel-mode-center-primary">
                            <Video size={14} />
                          </span>
                          <span className="video-panel-mode-center-secondary">
                            <ArrowRight size={14} />
                          </span>
                        </span>
                        <span className="video-panel-mode-slot video-panel-mode-slot-right">
                          <Video size={14} />
                        </span>
                      </span>
                    </button>
                    {!isObserver && (
                      <button
                        type="button"
                        className="video-panel-action is-secondary"
                        onClick={() => setIsExportWizardOpen(true)}
                      >
                        <Download size={15} />
                        Export
                      </button>
                    )}
                    </div>
                  </div>
                  {!isVideoPreviewPlaying ? (
                    <button
                      type="button"
                      className="video-panel-playhead"
                      aria-label="Play video preview"
                      title="Play video preview"
                      onClick={handlePlayVideoPreview}
                    >
                      <Play size={24} />
                    </button>
                  ) : null}
                </>
              ) : null}

            </div>
          </div>
        );

      case 'output':
        return <OutputTab />;

      default:
        return null;
    }
  };


  return (
    <div className="detail-panel" data-testid="detail-panel" data-tour="detail-panel">
      {/* Hidden file input for uploads */}
      <input
        ref={fileInputRef}
        type="file"
        accept="image/*"
        style={{ display: 'none' }}
        onChange={(e) => {
          const file = e.target.files?.[0];
          if (file && uploadTargetEntity) {
            void handleImageUpload(uploadTargetEntity, file);
          }
          setUploadTargetEntity(null);
        }}
      />

      {/* Just tabs - no header bar */}
      <div className="detail-tabs">
        {projectTabsForScopes(currentProject?.projectScopes).map((tab) => {
          const Icon = tab.icon;
          // Mirror LeftPanel's gating: empty tabs render muted AND
          // disabled. Active still wins so a tab the user has already
          // navigated into stays bright even if its data momentarily
          // de-populates (e.g. mid-resync).
          const populated = isTabPopulated(tab.id, {
            projectStatus: currentProject?.status,
            scopes: currentProject?.projectScopes,
            skeletonPlan,
            scriptText,
            cast: entities.filter(
              (e) => e.type === 'cast' || e.type === 'cast_variant',
            ),
            locations: entities.filter((e) => e.type === 'location'),
            props: entities.filter((e) => e.type === 'prop'),
            storyboardFrames,
            timelineFrames,
            comicPages,
            finalExport: reports?.finalExport ?? null,
          });
          const isActive = activeTab === tab.id;
          const interactive = isTabInteractive(tab.id, currentProject?.status, populated);
          // During the reference-upload checkpoint, green-highlight the
          // upload tabs (Cast / Locations / Props) so the "optional, do it
          // now" window is unmissable — but only when the tab is actually
          // populated/clickable, so a disabled empty tab never masquerades as
          // a green CTA.
          const isReferenceUploadTarget =
            referenceUploadWindow && REFERENCE_UPLOAD_TAB_IDS.has(tab.id) && populated;
          return (
            <button
              key={tab.id}
              type="button"
              className={`tab ${isActive ? 'active' : ''} ${interactive ? '' : 'is-muted'} ${isReferenceUploadTarget ? 'reference-upload-ready' : ''}`.replace(/\s+/g, ' ').trim()}
              onClick={() => {
                if (interactive) setActiveTab(tab.id);
              }}
              disabled={!interactive}
              aria-disabled={!interactive}
              data-populated={populated ? 'true' : 'false'}
              title={
                isReferenceUploadTarget
                  ? `${tab.label} — upload your own references now (optional)`
                  : interactive
                    ? tab.label
                    : tabUnlockHint(tab.id)
              }
            >
              <Icon size={12} style={{ marginRight: '4px', display: 'inline' }} />
              {tab.label}
            </button>
          );
        })}
      </div>

      {showReferenceUploadNudge ? (
        <div className="reference-upload-nudge" data-testid="reference-upload-nudge" role="status">
          {/* One thin line, no controls. The quick-links that used to sit here
              duplicated the tab strip directly above, which is already pulsing
              green on exactly the tabs they pointed at. */}
          <Upload size={12} aria-hidden="true" />
          <span>
            Got your own images? Drop them on any cast, location or prop card — anything you skip,
            we make for you.
          </span>
        </div>
      ) : null}

      <div className={`detail-content ${activeTab === 'video' ? 'detail-content-video' : ''}`.trim()}>
        {renderContent()}
      </div>

      {/* Full-screen media viewer — opens on regular click of any
          image card (cast / location / prop / storyboard). Chevrons,
          arrow keys, and swipe step through siblings in the same tab. */}
      <MediaLightbox
        items={lightboxItems}
        startIndex={lightboxIndex}
        isOpen={lightboxOpen}
        onClose={() => setLightboxOpen(false)}
      />

      {/* Reference drop landed; ask which of this age branch's other states
          the same image should occupy before sending it. */}
      {castMenu ? (
        <CastContextMenu
          position={castMenu.position}
          target={castMenu.target}
          onChoose={handleCastMenuAction}
          onDismiss={() => setCastMenu(null)}
        />
      ) : null}

      {characterEditor ? (() => {
        const editorMember = entities.find((item) => item.id === characterEditor.memberId);
        if (!editorMember) return null;
        const editorPages = buildCastAgePages(editorMember, castAges);
        return (
          <CharacterEditorModal
            member={editorMember}
            agePages={editorPages}
            initialAgeId={characterEditor.ageId}
            initialStateTag={characterEditor.stateTag}
            onClose={() => setCharacterEditor(null)}
            onReplace={(ageId, stateTag) => {
              handleFileSelect(castSlotUploadRef(editorMember.id, ageId, stateTag));
            }}
            onClear={(ageId, stateTag) => {
              void clearCastPlate(editorMember.id, ageId, stateTag);
            }}
            onPlace={(source, dest) => {
              void placeCastPlate(editorMember.id, source, dest);
            }}
          />
        );
      })() : null}

      {pendingStateApply ? (
        <ApplyReferenceToStatesModal
          entityName={pendingStateApply.entityName}
          primaryLabel={pendingStateApply.primaryLabel}
          branchLabel={pendingStateApply.branchLabel}
          candidates={pendingStateApply.candidates}
          ageBases={pendingStateApply.ageBases}
          previewUrl={pendingStateApply.previewUrl}
          onApply={(choice) => {
            const pending = pendingStateApply;
            // Close first, upload after. The question the modal existed to ask
            // has been answered; holding the operator here through eight file
            // writes made the bulk path slower to sit through than doing the
            // states one at a time. The upload keeps the approve gate shut by
            // itself (store.referenceUploads), so leaving early cannot outrun
            // it. Clearing pendingStateApply also revokes the preview blob via
            // the effect above — no manual revoke needed on either path.
            setPendingStateApply(null);
            void runImageUpload(
              pending.entityId,
              pending.stateTag,
              pending.file,
              choice.stateTags,
              choice.ageBaseIds,
            );
          }}
          onSkip={() => {
            const pending = pendingStateApply;
            // Dismissing is "just the card I dropped on", never "discard my
            // upload" — the operator already chose the file.
            setPendingStateApply(null);
            void runImageUpload(pending.entityId, pending.stateTag, pending.file);
          }}
        />
      ) : null}
    </div>
  );
}
