import { useCallback, useEffect, useRef, useState } from 'react';
import { toast } from 'sonner';
import { useMorpheusStore } from '../store';
import API, { preloadMediaWindow } from '../services/api';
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
  Video,
  ArrowRight,
  Download,
  Check,
  Clock,
  AlertCircle,
  Upload,
} from 'lucide-react';
import type {
  Entity,
  Location,
  LocationCardinalDirection,
  LocationDirectionalCell,
  SelectedItem,
  TabType,
} from '../types';
import {
  PROJECT_TABS,
  isTabPopulated,
  isTabUnlocked,
  isReferenceGenerationComplete,
  tabUnlockHint,
  isReferenceUploadCheckpoint,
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
    injectFocusToChat,
    reports,
    isObserver,
  } = useMorpheusStore();

  const [dragState, setDragState] = useState<DragState>({ isDragging: false, entityId: null });
  const fileInputRef = useRef<HTMLInputElement>(null);
  const videoPreviewRefs = useRef<Array<HTMLVideoElement | null>>([null, null]);
  const [uploadTargetEntity, setUploadTargetEntity] = useState<string | null>(null);
  const [isVideoPreviewPlaying, setIsVideoPreviewPlaying] = useState(false);
  const [videoPlaybackMode, setVideoPlaybackMode] = useState<'isolate' | 'playthrough'>('isolate');
  const [isDownloadingStoryboardZip, setIsDownloadingStoryboardZip] = useState(false);
  const [shouldAutoplayQueuedVideo, setShouldAutoplayQueuedVideo] = useState(false);
  const [activeVideoSlot, setActiveVideoSlot] = useState<0 | 1>(0);
  const [videoPlayerSlots, setVideoPlayerSlots] = useState<[VideoPlayerSlot, VideoPlayerSlot]>([
    { ...EMPTY_VIDEO_PLAYER_SLOT },
    { ...EMPTY_VIDEO_PLAYER_SLOT },
  ]);
  const cast = entities.filter((e): e is Entity & { type: 'cast' } => e.type === 'cast');
  const locations = entities.filter((e): e is Entity & { type: 'location' } => e.type === 'location');
  const props = entities.filter((e): e is Entity & { type: 'prop' } => e.type === 'prop');
  // The script/entity-review checkpoint is the window where uploading your
  // own cast / location / prop references is the active, optional move
  // (before the pipeline generates the missing ones). Drives the green tab
  // highlight and the "Upload references (optional)" nudge below.
  const referenceUploadWindow = !isObserver && isReferenceUploadCheckpoint(currentProject?.status);
  const referenceUploadTargets: Array<{ tab: TabType; label: string; count: number; Icon: typeof Users }> = [
    { tab: 'cast', label: 'Cast', count: cast.length, Icon: Users },
    { tab: 'locations', label: 'Locations', count: locations.length, Icon: MapPin },
    { tab: 'props', label: 'Props', count: props.length, Icon: Package },
  ];
  // Only surface categories that actually have cards to attach references to —
  // an empty category has nothing to upload against, so it shouldn't be a CTA.
  const populatedReferenceUploadTargets = referenceUploadTargets.filter((target) => target.count > 0);
  const showReferenceUploadNudge =
    referenceUploadWindow && populatedReferenceUploadTargets.length > 0;

  useEffect(() => {
    if (!isTabUnlocked(activeTab, currentProject?.status)) {
      setActiveTab('outline');
    }
  }, [activeTab, currentProject?.status, setActiveTab]);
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

  const handleImageUpload = async (entityId: string, file: File) => {
    if (!currentProject) {
      uploadEntityImage(entityId, URL.createObjectURL(file));
      return;
    }
    updateEntity(entityId, { status: 'generating' });
    try {
      const result = await API.entities.uploadImage(currentProject.id, entityId, file);
      uploadEntityImage(entityId, result.imageUrl);
    } catch (error) {
      console.error('Failed to upload entity image:', error);
      toast.error('Entity image upload failed', {
        description:
          error instanceof Error
            ? `${error.message} — the card remains uncommitted until you retry.`
            : 'The card remains uncommitted until you retry.',
      });
      updateEntity(entityId, { status: 'error' });
    }
  };

  const handleFileSelect = (entityId: string) => {
    setUploadTargetEntity(entityId);
    fileInputRef.current?.click();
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

  const entityCardDescription = (entity: Entity) => {
    if (entity.type === 'cast' || entity.type === 'cast_variant') {
      return (
        entityMetadataText(entity, 'story_summary', 'storySummary') ||
        entity.storySummary?.trim() ||
        'Cast story summary will land here once the entity pack is enriched.'
      );
    }
    if (entity.type === 'location') {
      return (
        entityMetadataText(entity, 'description') ||
        entity.description?.trim() ||
        'Location description will land here once the entity pack is enriched.'
      );
    }
    if (entity.type === 'prop') {
      return (
        entityMetadataText(entity, 'description') ||
        entity.description?.trim() ||
        'Prop description will land here once the entity pack is enriched.'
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
    const isDragOver = dragState.isDragging && dragState.entityId === entity.id;
    const isCastEntity = entity.type === 'cast';
    const isWideEntity = entity.type === 'location';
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
        className={`entity-card ${isCastEntity ? 'entity-card-cast' : ''} ${isWideEntity ? 'entity-card-wide' : ''} ${entityImageUrl ? 'has-image' : ''} ${isSelected ? 'is-selected' : ''} ${isDragOver ? 'is-drag-over' : ''} ${variantOverride ? 'entity-card-variant' : ''}`}
        data-testid={cardTestId}
        data-variant-tag={variantOverride?.tag ?? undefined}
        data-variant-status={variantOverride?.status ?? undefined}
        onClick={(e) => {
          const item: SelectedItem = {
            type: entity.type === 'cast_variant' ? 'cast' : entity.type,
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
        onDragOver={(e) => handleDragOver(e, entity.id)}
        onDragLeave={(e) => handleDragLeave(e, entity.id)}
        onDrop={(e) => handleDrop(e, entity.id)}
      >
        <div className={`entity-card-image ${isCastEntity ? 'cast' : ''} ${isWideEntity ? 'wide' : ''}`}>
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
                handleFileSelect(entity.id);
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

  const renderLocationGrid = (entity: Entity) => {
    const artifact = entity.locationGrid;
    if (!artifact) {
      return renderDirectionalGrid(entity);
    }

    const cells = [...(artifact.cells || [])].sort(
      (left, right) => left.row - right.row || left.column - right.column,
    );
    const availableCells = cells.filter((cell) => Boolean(cell.available && cell.imageUrl));
    const stageItems: LightboxItem[] = [
      ...(artifact.buildUp?.available && artifact.buildUp.imageUrl
        ? [{
            id: `${entity.id}:media3d-build-up`,
            name: `${entity.name} — 3D build-up`,
            imageUrl: artifact.buildUp.imageUrl,
            subtitle: 'Spatial build-up · solid-lit Media3D',
          }]
        : []),
      ...(artifact.primary?.available && artifact.primary.imageUrl
        ? [{
            id: `${entity.id}:location-grid`,
            name: `${entity.name} — final location grid`,
            imageUrl: artifact.primary.imageUrl,
            subtitle: artifact.mode === 'shot_spectrum_3x3'
              ? 'Final location grid · 3×3 shot spectrum'
              : 'Final location grid · 2×2 cardinal',
          }]
        : []),
      ...availableCells.map((cell) => ({
        id: `${entity.id}:${cell.key}`,
        name: `${entity.name} — ${cell.label}`,
        imageUrl: cell.imageUrl,
        subtitle: artifact.mode === 'shot_spectrum_3x3'
          ? `Shot-spectrum view · ${cell.label}`
          : `Cardinal view · ${cell.label}`,
      })),
    ];

    const openStageItem = (id: string) => {
      const index = stageItems.findIndex((item) => item.id === id);
      if (index >= 0) openLightbox(stageItems, index);
    };
    const spectrum = artifact.mode === 'shot_spectrum_3x3';

    return (
      <div
        className={`location-grid-artifact ${spectrum ? 'is-spectrum' : 'is-cardinal'}`}
        data-testid={`location-grid-artifact-${entity.id}`}
        data-grid-mode={artifact.mode}
        data-contract-version={artifact.contractVersion}
      >
        <div className="location-grid-contract-bar">
          <span>{spectrum ? '3×3 shot spectrum' : '2×2 cardinal grid'}</span>
          <span>{artifact.cells.length} addressable views</span>
          <span className={`location-grid-status is-${artifact.status}`}>{artifact.status}</span>
        </div>

        <div className="location-grid-build-stages">
          <button
            type="button"
            className={`location-grid-stage ${artifact.buildUp?.available ? 'is-available' : 'is-pending'}`}
            onClick={artifact.buildUp?.available ? () => openStageItem(`${entity.id}:media3d-build-up`) : undefined}
            disabled={!artifact.buildUp?.available}
            data-testid={`location-grid-buildup-${entity.id}`}
          >
            <span className="location-grid-stage-label">1 · 3D spatial build-up</span>
            {artifact.buildUp?.available ? (
              <OverflowMediaImage
                src={artifact.buildUp.imageUrl}
                alt={`${entity.name} — 3D spatial build-up`}
              />
            ) : (
              <div className="location-cardinal-cell-pending">
                <MapPin size={18} />
                <span>Build-up pending</span>
              </div>
            )}
          </button>
          <button
            type="button"
            className={`location-grid-stage ${artifact.primary?.available ? 'is-available' : 'is-pending'}`}
            onClick={artifact.primary?.available ? () => openStageItem(`${entity.id}:location-grid`) : undefined}
            disabled={!artifact.primary?.available}
            data-testid={`location-grid-primary-${entity.id}`}
          >
            <span className="location-grid-stage-label">2 · Final photographic grid</span>
            {artifact.primary?.available ? (
              <OverflowMediaImage
                src={artifact.primary.imageUrl}
                alt={`${entity.name} — final location grid`}
              />
            ) : (
              <div className="location-cardinal-cell-pending">
                <MapPin size={18} />
                <span>Grid pending</span>
              </div>
            )}
          </button>
        </div>

        <div
          className="location-view-grid"
          data-testid={`location-view-grid-${entity.id}`}
        >
          {cells.map((cell) => {
            const available = Boolean(cell.available && cell.imageUrl);
            return (
              <button
                type="button"
                key={cell.key}
                className={`location-view-cell ${available ? 'is-available' : 'is-pending'}`}
                onClick={available ? () => openStageItem(`${entity.id}:${cell.key}`) : undefined}
                disabled={!available}
                data-view-key={cell.key}
                data-testid={`location-view-cell-${entity.id}-${cell.key}`}
              >
                <span className="location-cardinal-cell-label">{cell.label}</span>
                {available ? (
                  <OverflowMediaImage
                    src={cell.imageUrl}
                    alt={`${entity.name} — ${cell.label} view`}
                  />
                ) : (
                  <div className="location-cardinal-cell-pending">
                    <MapPin size={16} />
                    <span>Pending</span>
                  </div>
                )}
              </button>
            );
          })}
        </div>
      </div>
    );
  };

  const renderContent = () => {
    switch (activeTab) {
      case 'outline':
        return <OutlineReview />;

      case 'script': {
        const hasShotListFrames = Boolean(skeletonPlan?.outlineSections?.some((section) =>
          section.kind === 'beats' && Array.isArray(section.items) && section.items.length > 0,
        ));
        return (
          scriptText || hasShotListFrames ? (
            <ShotListView
              skeletonPlan={skeletonPlan}
              scriptText={scriptText}
              dialogueBlocks={dialogueBlocks}
              storyboardFrames={storyboardFrames}
              timelineFrames={timelineFrames}
            />
          ) : (
            <TabWaitSurface message="Preparing the script..." />
          )
        );
      }

      case 'cast': {
        // Expand each cast member into one card per (member, state) pair.
        // The base composite is always card #1 for the member; declared
        // state variants follow in their own cards. This replaces the
        // older nested-chip-strip layout so each variant gets full
        // thumbnail real estate and an independent regenerate / upload
        // affordance via the existing card chrome.
        const castStateCards: Array<{
          member: typeof cast[number];
          variant: { tag: string; status: 'ready' | 'pending' | 'skipped'; imageUrl?: string | null; description?: string | null } | null;
        }> = [];
        cast.forEach((member) => {
          castStateCards.push({ member, variant: null });
          if (referenceUploadWindow) return;
          (member.stateVariants || []).forEach((variant) => {
            if (!variant.tag || variant.tag === 'base') return;
            castStateCards.push({
              member,
              variant: {
                tag: variant.tag,
                status: variant.status,
                imageUrl: variant.imageUrl,
                description: variant.description,
              },
            });
          });
        });
        // Build the lightbox item list for the cast tab — one entry
        // per (member, variant). Click-card → openLightbox at this
        // index. Skipped/pending variants without an image still
        // appear in the list so the user can step over them and
        // see the "no image yet" placeholder rather than silently
        // re-indexing around them.
        const castLightboxItems: LightboxItem[] = castStateCards.map(({ member, variant }) => {
          const variantTag = variant ? variant.tag.replace(/_/g, ' ') : null;
          return {
            id: variant ? `${member.id}:${variant.tag}` : member.id,
            name: variant ? `${member.name} — ${variantTag}` : member.name,
            imageUrl: variant ? variant.imageUrl : member.thumbnailUrl || member.imageUrl,
            subtitle: variant ? `Cast variant · ${variantTag}` : 'Cast',
          };
        });
        return (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
            <div className="entity-grid entity-grid-cast">
              {castStateCards.map(({ member, variant }, index) =>
                renderEntityCard(member, 'Cast', index, variant, castLightboxItems, index),
              )}
            </div>
          </div>
        );
      }

      case 'locations': {
        if (!isReferenceGenerationComplete(currentProject?.status)) {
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
        // Split roots from sub-locations. Sub-locations are emitted as
        // type:'location' rows carrying parentId / metadata.is_sublocation,
        // so they're already in `locations`. Group each root with its subs
        // (matched by parentId) and surface both the root and every sub with
        // their own labeled 2x2 cardinal-cell grid.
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
            // Sub-location whose parent isn't present — render it standalone
            // rather than dropping it.
            orphanSublocations.push(loc);
          }
        });

        // Render the DISSECTED cardinal cells ALONE — no composite 2x2 grid card.
        // Each (sub)location surfaces only its four mechanically-dissected
        // direction cells (the artifacts the frame pipeline actually consumes);
        // the cells carry their own per-(sub)location click-to-lightbox list.
        const groupedRoots: Location[] = [...rootLocations];

        const renderSublocationBlock = (sub: Location) => (
          <div
            key={sub.id}
            className="location-sublocation-block"
            data-testid={`location-sublocation-${sub.id}`}
          >
            <div className="location-sublocation-header">
              <MapPin size={13} />
              <span className="location-sublocation-name">{sub.name}</span>
              <span className="location-sublocation-tag">Sub-location</span>
              {getStatusIcon(sub.status)}
            </div>
            {renderLocationGrid(sub)}
          </div>
        );

        return (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '24px' }}>
            {groupedRoots.map((location) => {
              const subs = sublocationsByParent.get(location.id) ?? [];
              return (
                <div
                  key={location.id}
                  className="location-group"
                  data-testid={`location-group-${location.id}`}
                >
                  <div className="location-sublocation-header location-root-header">
                    <MapPin size={14} />
                    <span className="location-sublocation-name">{location.name}</span>
                    <span className="location-sublocation-tag">Location</span>
                    {getStatusIcon(location.status)}
                  </div>
                  {renderLocationGrid(location)}
                  {subs.length > 0 ? (
                    <div className="location-sublocation-list">
                      {subs.map((sub) => renderSublocationBlock(sub))}
                    </div>
                  ) : null}
                </div>
              );
            })}
            {orphanSublocations.length > 0 ? (
              <div className="location-group" data-testid="location-group-orphan-sublocations">
                <div className="location-sublocation-list">
                  {orphanSublocations.map((sub) => renderSublocationBlock(sub))}
                </div>
              </div>
            ) : null}
          </div>
        );
      }

      case 'props': {
        const propStateCards: Array<{
          prop: typeof props[number];
          variant: { tag: string; status: 'ready' | 'pending' | 'skipped'; imageUrl?: string | null; description?: string | null } | null;
        }> = [];
        props.forEach((prop) => {
          propStateCards.push({ prop, variant: null });
          if (referenceUploadWindow) return;
          (prop.stateVariants || []).forEach((variant) => {
            if (!variant.tag || variant.tag === 'base') return;
            propStateCards.push({
              prop,
              variant: {
                tag: variant.tag,
                status: variant.status,
                imageUrl: variant.imageUrl,
                description: variant.description,
              },
            });
          });
        });
        const propLightboxItems: LightboxItem[] = propStateCards.map(({ prop, variant }) => ({
          id: variant ? `${prop.id}:${variant.tag}` : prop.id,
          name: variant ? `${prop.name} — ${variant.tag.replace(/_/g, ' ')}` : prop.name,
          imageUrl: variant ? variant.imageUrl : prop.thumbnailUrl || prop.imageUrl,
          subtitle: variant ? `Prop state · ${variant.tag.replace(/_/g, ' ')}` : 'Prop',
        }));
        return (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
            <div className="entity-grid">
              {propStateCards.length > 0 ? (
                propStateCards.map(({ prop, variant }, index) =>
                  renderEntityCard(prop, 'Prop', index, variant, propLightboxItems, index),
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
        const storyboardDownloadDisabled = !currentProject || storyboardFrames.length === 0 || isDownloadingStoryboardZip;
        const downloadStoryboardZip = async () => {
          if (!currentProject || storyboardFrames.length === 0 || isDownloadingStoryboardZip) {
            return;
          }
          setIsDownloadingStoryboardZip(true);
          try {
            const { blob, filename } = await API.storyboard.downloadImagesZip(currentProject.id);
            const objectUrl = URL.createObjectURL(blob);
            const anchor = document.createElement('a');
            anchor.href = objectUrl;
            anchor.download = filename || `${currentProject.name || currentProject.id}_frame_images.zip`;
            anchor.rel = 'noopener';
            document.body.appendChild(anchor);
            anchor.click();
            anchor.remove();
            window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
          } catch (error) {
            console.error('Failed to download storyboard ZIP:', error);
            toast.error(error instanceof Error ? error.message : 'Failed to download frame ZIP.');
          } finally {
            setIsDownloadingStoryboardZip(false);
          }
        };
        return (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
            <div className="storyboard-toolbar">
              <span className="storyboard-toolbar-count">
                {storyboardFrames.length} frame{storyboardFrames.length === 1 ? '' : 's'}
                {beatFrameSets.length > 0 ? ` · ${readyBeatCount}/${beatFrameSets.length} beats ready` : ''}
              </span>
              <button
                type="button"
                className={`storyboard-download-link${storyboardDownloadDisabled ? ' is-disabled' : ''}`.trim()}
                disabled={storyboardDownloadDisabled}
                onClick={() => {
                  void downloadStoryboardZip();
                }}
              >
                <Download size={15} />
                {isDownloadingStoryboardZip ? 'Preparing...' : 'Download ZIP'}
              </button>
            </div>
            <div className="storyboard-grid">
              {storyboardFrames.map((frame, index) => {
                const isSelected = isItemSelected(frame.id);
                const isHero = heroStoryboardIds.has(frame.id);
                const frameImageUrl = frame.thumbnailUrl || frame.imageUrl;
                const shotLabel = frame.shotType.replace(/_/g, ' ');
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
                    {frameImageUrl ? (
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
                        <p className="storyboard-panel-copy">{frame.description}</p>
                      </div>
                    )}
                    {frameImageUrl && (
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
                    {isHero ? <span className="storyboard-panel-hero-mark">Timeline hero</span> : null}
                  </div>
                );
              })}
            </div>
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
        {PROJECT_TABS.map((tab) => {
          const Icon = tab.icon;
          // Mirror LeftPanel's gating: empty tabs render muted AND
          // disabled. Active still wins so a tab the user has already
          // navigated into stays bright even if its data momentarily
          // de-populates (e.g. mid-resync).
          const populated = isTabPopulated(tab.id, {
            skeletonPlan,
            scriptText,
            cast: entities.filter(
              (e) => e.type === 'cast' || e.type === 'cast_variant',
            ),
            locations: entities.filter((e) => e.type === 'location'),
            props: entities.filter((e) => e.type === 'prop'),
            storyboardFrames,
            timelineFrames,
            finalExport: reports?.finalExport ?? null,
          });
          const isActive = activeTab === tab.id;
          const interactive = isTabUnlocked(tab.id, currentProject?.status);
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
          <div className="reference-upload-nudge-icon" aria-hidden="true">
            <Upload size={16} />
          </div>
          <div className="reference-upload-nudge-copy">
            <span className="reference-upload-nudge-title">Upload base references (optional)</span>
            <p>
              Blank cards are ready for your cast, location, and prop images. Each committed upload
              fills its card in place; anything you skip is generated after approval.
            </p>
            <div className="reference-upload-nudge-actions">
              {populatedReferenceUploadTargets.map(({ tab, label, count, Icon }) => (
                <button
                  key={tab}
                  type="button"
                  className="reference-upload-nudge-target"
                  onClick={() => setActiveTab(tab)}
                >
                  <Icon size={13} />
                  <span>{label}</span>
                  <strong>{count}</strong>
                </button>
              ))}
            </div>
          </div>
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
    </div>
  );
}
