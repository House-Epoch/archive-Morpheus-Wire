import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type CSSProperties } from 'react';
import { createPortal } from 'react-dom';
import { toast } from 'sonner';
import { useMorpheusStore } from '../store';
import API, { preloadMediaWindow } from '../services/api';
import { captureEditObservation, type EditObservation } from '../services/checkpointEdits';
import { bridgeService } from '../services';
import { useWindowSize } from '../hooks/useWindowSize';
import {
  Image,
  FileText,
  Play,
  Pause,
  SkipBack,
  SkipForward,
  MessageSquare,
  ChevronUp,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  HelpCircle,
  X,
} from 'lucide-react';
import type { TimelineFrame, DialogueBlock, BeatFrameSet, VideoPlaybackMode } from '../types';
import { MediaImage } from './MediaImage';
import { MediaLightbox, type LightboxItem } from './MediaLightbox';
import { TimelineToolbar } from './TimelineToolbar';
import { ClipContextMenu, type ClipMenuAction, type ClipMenuVariant, type ClipShotOption } from './ClipContextMenu';
import { EditMediaModal } from './EditMediaModal';
import { AddFrameModal } from './AddFrameModal';
import { ExtendClipModal } from './ExtendClipModal';
import { GapContextMenu } from './GapContextMenu';
import { RevertHistoryMenu } from './RevertHistoryMenu';
import { TransitionClipsModal } from './TransitionClipsModal';
import {
  addFrame,
  listFrameRevisions,
  revertFrame as mediaToolsRevertFrame,
  uploadFrameImage,
} from '../services/mediaTools';
import { dialogueCaptionForFrame, dialoguesForFrame } from '../lib/dialogueDisplay';
import {
  buildVideoClipSegments,
  playableVideoClipSegments,
  videoClipSegmentLabel,
  type VideoClipSegment,
} from '../lib/videoClipSegments';
import { decideAfterClipEnds, formatClock, playbackModeLabel, sequenceProgress } from '../lib/clipPlayback';
import { DualClipPlayer, type DualClipPlayerHandle } from './DualClipPlayer';
import { PlaybackModeToggle, RepeatToggle } from './PlaybackModeToggle';
import { GateNotifyBell } from './GateNotifyBell';
import { humanizeEntityTags } from '../lib/entityDisplayNames';

// React Compiler note: this timeline surface is large and highly stateful, so
// the compiler bails on optimizing it wholesale. That means its otherwise
// correct manual useMemo/useCallback cannot be "preserved," and
// react-hooks/preserve-manual-memoization fires across the file — even on
// trivial callbacks like `() => setClipMenu(null)`. The compiler is not run in
// our Vite build, so these diagnostics are advisory; disable the rule
// file-wide rather than churn a critical editing component to satisfy an
// optimizer that never runs here.
// TODO(react-compiler): split TimelineBar into smaller components so the
// compiler can optimize it, then remove this file-level disable.
/* eslint-disable react-hooks/preserve-manual-memoization */

const PX_PER_SECOND = 50;
const MIN_DURATION = 2;
const MAX_DURATION = 15;
const MIN_FRAME_WIDTH = PX_PER_SECOND;
const MAX_FRAME_WIDTH = PX_PER_SECOND * MAX_DURATION;
const COMPACT_FRAME_HEIGHT = 92;
const EXPANDED_FRAME_HEIGHT = 156;
const TRIM_HANDLE_WIDTH = 12;
const TIMELINE_DIALOGUE_FONT_VAR = '--timeline-dialogue-font-size' as const;
const TIMELINE_MEDIA_RADIUS = 25;
const EDGE_HOVER_ZONE_RATIO = 0.15;
const EDGE_HOVER_MAX_SCROLL_PX_PER_SECOND = 1250;
const EDGE_HOVER_MIN_SCROLL_PX_PER_SECOND = 80;
const MIN_VIDEO_SEGMENT_WIDTH = 180;
const MAX_VIDEO_SEGMENT_WIDTH = 900;

function TimelinePromptCopy({ value, large = false }: { value: string; large?: boolean }) {
  const viewportRef = useRef<HTMLDivElement>(null);
  const animationRef = useRef<number | null>(null);
  const lastTimestampRef = useRef<number | null>(null);

  const stopScroll = useCallback(() => {
    if (animationRef.current !== null) cancelAnimationFrame(animationRef.current);
    animationRef.current = null;
    lastTimestampRef.current = null;
  }, []);

  const startScroll = useCallback(() => {
    stopScroll();
    const step = (timestamp: number) => {
      const viewport = viewportRef.current;
      if (!viewport) return;
      const previous = lastTimestampRef.current ?? timestamp;
      lastTimestampRef.current = timestamp;
      const maxScroll = viewport.scrollHeight - viewport.clientHeight;
      if (maxScroll > 0 && viewport.scrollTop < maxScroll) {
        viewport.scrollTop = Math.min(maxScroll, viewport.scrollTop + ((timestamp - previous) * 0.018));
        animationRef.current = requestAnimationFrame(step);
      }
    };
    animationRef.current = requestAnimationFrame(step);
  }, [stopScroll]);

  useEffect(() => stopScroll, [stopScroll]);

  return (
    <div
      ref={viewportRef}
      className={`timeline-frame-prompt-copy ${large ? 'is-large' : ''}`}
      onPointerEnter={startScroll}
      onPointerLeave={() => {
        stopScroll();
        viewportRef.current?.scrollTo({ top: 0, behavior: 'smooth' });
      }}
    >
      <span>{value}</span>
    </div>
  );
}

type ResizeSide = 'left' | 'right';
type EdgeScrollDirection = 'left' | 'right' | null;
type TimelineHoverEvent =
  | React.PointerEvent<HTMLDivElement>
  | React.MouseEvent<HTMLDivElement>;

interface FrameTimingDraft {
  duration: number;
  trimStart: number;
  trimEnd: number;
}

interface ResizeState {
  observation: EditObservation;
  frameId: string;
  side: ResizeSide;
  lastX: number;
  segmentFrameIds?: string[];
}

interface ClipMenuState {
  frameId: string;
  x: number;
  y: number;
  variant: ClipMenuVariant;
}

interface VideoClipActionContext {
  anchorFrameId: string;
  afterFrameId: string | null;
  beforeFrameId: string | null;
  nextClipFrameId: string | null;
}

interface TimelineMinimapEntry {
  id: string;
  frameId: string;
  label: string;
  status: 'queued' | 'generating' | 'ready' | 'failed';
  hasMedia: boolean;
  weight: number;
  startIndex: number;
  endIndex: number;
  isSelected: boolean;
}

function roundTiming(value: number): number {
  return Math.round(value * 10) / 10;
}

function clampDuration(value: number): number {
  return roundTiming(Math.max(MIN_DURATION, Math.min(MAX_DURATION, value)));
}

function clampTrim(value: number): number {
  return roundTiming(Math.max(0, value));
}

function getDialogueFontSize(
  frameWidth: number,
  frameHeight: number,
  dialogueChars: number,
  dialogueLineCount: number,
): number {
  const usableWidth = Math.max(frameWidth - 20, 44);
  const usableHeight = Math.max(frameHeight - 24, 28);
  const estimatedLineCount = Math.max(1, dialogueLineCount);
  const maxFontSize = 34;
  // Bumped from 9 → 12: the old floor let the autofit collapse to
  // near-invisible text on frames with 2+ dialogues or long lines
  // (interknotted). 12px is still tight but every character stays
  // readable; the CSS wraps instead of clamping so all the text
  // renders even when the overlay has to scroll a bit.
  const minFontSize = 12;
  const averageCharWidthRatio = 0.56;
  const lineHeightRatio = 1.16;
  const stackGap = 6;

  for (let fontSize = maxFontSize; fontSize >= minFontSize; fontSize -= 1) {
    const charsPerLine = Math.max(4, Math.floor(usableWidth / (fontSize * averageCharWidthRatio)));
    const wrappedLines = Math.max(estimatedLineCount, Math.ceil(dialogueChars / charsPerLine));
    const estimatedHeight =
      wrappedLines * fontSize * lineHeightRatio + Math.max(0, estimatedLineCount - 1) * stackGap;

    if (estimatedHeight <= usableHeight) {
      return fontSize;
    }
  }

  return minFontSize;
}

function getBaseTiming(frame: TimelineFrame): FrameTimingDraft {
  return {
    duration: clampDuration(frame.duration ?? 5),
    trimStart: clampTrim(frame.trimStart ?? 0),
    trimEnd: clampTrim(frame.trimEnd ?? 0),
  };
}

function applyResizeDelta(current: FrameTimingDraft, side: ResizeSide, deltaPx: number): FrameTimingDraft {
  if (!deltaPx) {
    return current;
  }

  let { duration, trimStart, trimEnd } = current;
  const deltaSecs = deltaPx / PX_PER_SECOND;

  if (side === 'left') {
    if (deltaSecs > 0) {
      const trimmed = Math.min(deltaSecs, Math.max(0, duration - MIN_DURATION));
      duration -= trimmed;
      trimStart += trimmed;
    } else if (deltaSecs < 0) {
      let extend = -deltaSecs;
      if (trimStart > 0) {
        const restored = Math.min(trimStart, extend);
        trimStart -= restored;
        duration += restored;
        extend -= restored;
      }
      if (extend > 0) {
        duration += extend;
      }
    }
  } else {
    if (deltaSecs < 0) {
      const trimmed = Math.min(-deltaSecs, Math.max(0, duration - MIN_DURATION));
      duration -= trimmed;
      trimEnd += trimmed;
    } else if (deltaSecs > 0) {
      let extend = deltaSecs;
      if (trimEnd > 0) {
        const restored = Math.min(trimEnd, extend);
        trimEnd -= restored;
        duration += restored;
        extend -= restored;
      }
      if (extend > 0) {
        duration += extend;
      }
    }
  }

  return {
    duration: clampDuration(duration),
    trimStart: clampTrim(trimStart),
    trimEnd: clampTrim(trimEnd),
  };
}

function applyVideoSegmentResizeDelta(
  frames: TimelineFrame[],
  currentDrafts: Record<string, FrameTimingDraft>,
  side: ResizeSide,
  deltaPx: number,
): Record<string, FrameTimingDraft> {
  if (!deltaPx || frames.length === 0) {
    return currentDrafts;
  }

  const nextDrafts = { ...currentDrafts };
  const ordered = side === 'left' ? frames : [...frames].reverse();
  const deltaSecs = deltaPx / PX_PER_SECOND;
  const isTrimming = side === 'left' ? deltaSecs > 0 : deltaSecs < 0;
  let remaining = Math.abs(deltaSecs);

  if (isTrimming) {
    for (const frame of ordered) {
      if (remaining <= 0) break;
      const current = nextDrafts[frame.id] ?? getBaseTiming(frame);
      const trimmed = Math.min(remaining, Math.max(0, current.duration - MIN_DURATION));
      if (trimmed <= 0) continue;
      nextDrafts[frame.id] = {
        ...current,
        duration: clampDuration(current.duration - trimmed),
        trimStart: side === 'left' ? clampTrim(current.trimStart + trimmed) : current.trimStart,
        trimEnd: side === 'right' ? clampTrim(current.trimEnd + trimmed) : current.trimEnd,
      };
      remaining -= trimmed;
    }
    return nextDrafts;
  }

  for (const frame of ordered) {
    if (remaining <= 0) break;
    const current = nextDrafts[frame.id] ?? getBaseTiming(frame);
    const availableTrim = side === 'left' ? current.trimStart : current.trimEnd;
    const restored = Math.min(remaining, availableTrim);
    if (restored <= 0) continue;
    nextDrafts[frame.id] = {
      ...current,
      duration: clampDuration(current.duration + restored),
      trimStart: side === 'left' ? clampTrim(current.trimStart - restored) : current.trimStart,
      trimEnd: side === 'right' ? clampTrim(current.trimEnd - restored) : current.trimEnd,
    };
    remaining -= restored;
  }
  return nextDrafts;
}

export function TimelineBar() {
  const {
    timelineFrames,
    beatFrameSets,
    dialogueBlocks,
    entities,
    selectedFrameId,
    setSelectedFrameId,
    mediaView,
    setMediaView,
    updateFrameImage,
    currentProject,
    hydrateWorkspace,
    isTimelineExpanded,
    setIsTimelineExpanded,
    isTimelineCollapsed,
    setIsTimelineCollapsed,
    toggleItemSelection,
    isItemSelected,
    injectFocusToChat,
    timelineToolMode,
    isObserver,
    videoPlaybackMode,
    setVideoPlaybackMode,
    videoRepeat,
    setVideoRepeat,
  } = useMorpheusStore();
  const { height: windowHeight } = useWindowSize();
  const entityNames = useMemo(
    () => Object.fromEntries(entities.map((entity) => [entity.id, entity.name || entity.id])),
    [entities],
  );

  const [showDialogueOverlay, setShowDialogueOverlay] = useState(true);
  const [draftTimings, setDraftTimings] = useState<Record<string, FrameTimingDraft>>({});
  const [resizeState, setResizeState] = useState<ResizeState | null>(null);
  const [timelineWindowCenterIndex, setTimelineWindowCenterIndex] = useState(0);
  const [timelineLightboxOpen, setTimelineLightboxOpen] = useState(false);
  const [timelineLightboxIndex, setTimelineLightboxIndex] = useState(0);
  const [edgeScrollState, setEdgeScrollState] = useState<{ direction: EdgeScrollDirection; intensity: number }>({
    direction: null,
    intensity: 0,
  });
  const [activeClipFrameId, setActiveClipFrameId] = useState<string | null>(null);
  const clipPlaythroughEnabled = videoPlaybackMode === 'playthrough';
  const [clipAutoplayArmed, setClipAutoplayArmed] = useState(false);
  const [clipSequenceFinished, setClipSequenceFinished] = useState(false);
  const [clipPreviewClock, setClipPreviewClock] = useState<{ currentTime: number; duration: number }>({
    currentTime: 0,
    duration: 0,
  });
  const [clipPreviewPaused, setClipPreviewPaused] = useState(false);
  const [clipWaitingForNext, setClipWaitingForNext] = useState(false);
  const [notifyEnabled, setNotifyEnabled] = useState(true);
  // Readiness is derived from which project the notify preference was last
  // loaded for, so a project switch reads as not-ready without a synchronous
  // state reset inside the effect (react-hooks/set-state-in-effect).
  const [notifyLoadedProjectId, setNotifyLoadedProjectId] = useState<string | null>(null);
  const notifyReady =
    Boolean(currentProject?.id) &&
    bridgeService.isAvailable() &&
    notifyLoadedProjectId === (currentProject?.id ?? null);
  const [measuredTimelineHeight, setMeasuredTimelineHeight] = useState<number | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const timelineBarRef = useRef<HTMLDivElement>(null);
  const timelineScrollRef = useRef<HTMLDivElement>(null);
  const scrollRafRef = useRef<number | null>(null);
  const edgeScrollRafRef = useRef<number | null>(null);
  const edgeScrollStateRef = useRef<{ direction: EdgeScrollDirection; intensity: number }>({
    direction: null,
    intensity: 0,
  });
  const edgeScrollLastTimestampRef = useRef<number | null>(null);
  const lockedWindowScrollYRef = useRef<number | null>(null);
  const [uploadTargetFrame, setUploadTargetFrame] = useState<string | null>(null);
  const [uploadGapContext, setUploadGapContext] = useState<{ afterFrameId: string | null; beforeFrameId: string | null } | null>(null);
  const draftTimingsRef = useRef<Record<string, FrameTimingDraft>>({});
  const resizeStateRef = useRef<ResizeState | null>(null);
  const heroPersistTimersRef = useRef<Map<string, number>>(new Map());
  const clipPreviewPlayerRef = useRef<DualClipPlayerHandle>(null);

  useEffect(() => {
    draftTimingsRef.current = draftTimings;
  }, [draftTimings]);

  useEffect(() => {
    resizeStateRef.current = resizeState;
  }, [resizeState]);

  useEffect(() => {
    edgeScrollStateRef.current = edgeScrollState;
  }, [edgeScrollState]);

  useEffect(() => {
    const projectId = currentProject?.id;
    if (!projectId || !bridgeService.isAvailable()) {
      return;
    }
    let cancelled = false;
    void bridgeService
      .getProjectNotify(projectId)
      .then((result) => {
        if (cancelled) return;
        setNotifyEnabled(Boolean(result.enabled));
        setNotifyLoadedProjectId(projectId);
      })
      .catch(() => {
        if (cancelled) return;
        setNotifyEnabled(true);
        setNotifyLoadedProjectId(projectId);
      });
    return () => {
      cancelled = true;
    };
  }, [currentProject?.id]);

  const handleNotifyToggle = useCallback(async (next: boolean) => {
    const projectId = currentProject?.id;
    if (!projectId) return;
    const previous = notifyEnabled;
    setNotifyEnabled(next);
    try {
      const result = await bridgeService.setProjectNotify(projectId, next);
      setNotifyEnabled(Boolean(result.enabled));
    } catch (error) {
      setNotifyEnabled(previous);
      toast.error('Could not save email reminders', {
        description: error instanceof Error ? error.message : 'Try again in a moment.',
      });
    }
  }, [currentProject?.id, notifyEnabled]);

  const resolvedBeatFrameSets = useMemo<BeatFrameSet[]>(() => {
    if (beatFrameSets.length > 0) return beatFrameSets;
    const grouped = new Map<string, TimelineFrame[]>();
    const legacyCounts = new Map<string, number>();
    timelineFrames.forEach((frame) => {
      let beatId = frame.beatId;
      if (!beatId) {
        const sceneKey = frame.sceneId || 'unknown';
        const sceneIndex = legacyCounts.get(sceneKey) || 0;
        legacyCounts.set(sceneKey, sceneIndex + 1);
        beatId = `legacy_beat_${sceneKey}_${Math.floor(sceneIndex / 6) + 1}`;
      }
      const bucket = grouped.get(beatId) || [];
      bucket.push(frame);
      grouped.set(beatId, bucket);
    });
    return Array.from(grouped.entries()).map(([beatId, frames], index) => {
      const selected = frames.find((frame) => frame.isHero)
        || frames.find((frame) => frame.status === 'complete' && frame.imageUrl)
        || frames[0];
      const readyFrameCount = frames.filter((frame) => frame.status === 'complete' && Boolean(frame.imageUrl)).length;
      return {
        beatId,
        sequence: index + 1,
        sceneId: frames[0]?.sceneId,
        sceneOrdinal: frames[0]?.sceneOrdinal,
        beatOrdinal: frames[0]?.beatOrdinal,
        frameIds: frames.map((frame) => frame.id),
        frames,
        selectedFrameId: selected?.id || null,
        expectedFrameCount: frames.length,
        readyFrameCount,
        boardApproved: true,
        ready: frames.length > 0 && readyFrameCount === frames.length && Boolean(selected),
      };
    });
  }, [beatFrameSets, timelineFrames]);
  // When collapsed, the timeline shrinks to a header-only bar so the outline,
  // script, and agent panes can grow. The chevron button is the single toggle
  // (collapsed ↔ not-collapsed); expanded is a separate state applied only when
  // the user is not collapsed.
  // The compact bar is applied inline, which beats every stylesheet — so the
  // `@media (max-height: 820px)` block in App.css that trims this strip on a
  // laptop was doing nothing here at all, and the panel above kept showing a
  // fraction of its content.
  //
  // These constants are only the first-paint estimate. They cannot be the
  // real answer because the strip's natural height depends on which media
  // view is showing: a video clip card is a fixed 132px (210px expanded)
  // against a frame thumb's 74–92px, so any single number that fits the
  // frame strip clips every clip card in VIDEO view. `measuredTimelineHeight`
  // replaces this with what the strip actually needs (see the layout effect
  // that measures it) and `.timeline-bar-content` is `overflow-y: hidden`,
  // so being short does not scroll — it silently cuts the cards in half.
  const estimatedCompactHeight = windowHeight <= 820 ? 172 : 210;
  const compactTimelineHeight = measuredTimelineHeight ?? estimatedCompactHeight;
  const timelineHeight = isTimelineCollapsed
    ? '0px'
    : isTimelineExpanded
    ? 'min(50vh, 520px)'
    : `${compactTimelineHeight}px`;
  const timelineMinHeight = isTimelineCollapsed
    ? '0px'
    : isTimelineExpanded
      ? '300px'
      : `${compactTimelineHeight}px`;
  const timelineViewportHeight = isTimelineExpanded
    ? Math.max(300, Math.min(windowHeight * 0.5, 520))
    : compactTimelineHeight;
  const selectedTimelineIndex = selectedFrameId
    ? timelineFrames.findIndex((frame) => frame.id === selectedFrameId)
    : -1;
  const timelineWindowCenter = Math.max(0, Math.min(timelineFrames.length - 1, timelineWindowCenterIndex));
  const timelineMediaStart = Math.max(0, timelineWindowCenter - TIMELINE_MEDIA_RADIUS);
  const timelineMediaEnd = Math.min(timelineFrames.length - 1, timelineWindowCenter + TIMELINE_MEDIA_RADIUS);
  const getFrameTiming = (frame: TimelineFrame): FrameTimingDraft => draftTimings[frame.id] ?? getBaseTiming(frame);
  const videoClipSegments = useMemo(
    () => buildVideoClipSegments(timelineFrames, (frame) => draftTimings[frame.id] ?? getBaseTiming(frame)),
    [draftTimings, timelineFrames],
  );
  const playableClipSegments = useMemo(() => playableVideoClipSegments(videoClipSegments), [videoClipSegments]);
  const playableFrames = playableClipSegments.map((segment) => segment.anchor);
  const activeClipSegment = activeClipFrameId
    ? videoClipSegments.find((segment) => segment.frameIds.includes(activeClipFrameId)) ?? null
    : null;
  const activeClipFrame = activeClipSegment?.anchor
    ?? (activeClipFrameId ? timelineFrames.find((frame) => frame.id === activeClipFrameId) ?? null : null);
  const activePlayableIndex = activeClipSegment
    ? playableClipSegments.findIndex((segment) => segment.id === activeClipSegment.id)
    : -1;
  const activeTimelineClipIndex = activeClipSegment
    ? videoClipSegments.findIndex((segment) => segment.id === activeClipSegment.id)
    : -1;
  const nextTimelineClipSegment = activeTimelineClipIndex >= 0
    ? videoClipSegments[activeTimelineClipIndex + 1] ?? null
    : null;
  const nextClipSegment = clipPlaythroughEnabled
    ? (nextTimelineClipSegment?.videoUrl ? nextTimelineClipSegment : null)
    : (activePlayableIndex >= 0 ? playableClipSegments[activePlayableIndex + 1] ?? null : null);
  const timelineMinimapEntries = useMemo<TimelineMinimapEntry[]>(() => {
    if (mediaView === 'video') {
      return videoClipSegments.map((segment, index) => ({
        id: segment.id,
        frameId: segment.anchor.id,
        label: `Clip ${index + 1}`,
        status: segment.status,
        hasMedia: Boolean(segment.videoUrl),
        weight: Math.max(1, segment.duration),
        startIndex: segment.startIndex,
        endIndex: segment.endIndex,
        isSelected: Boolean(selectedFrameId && segment.frameIds.includes(selectedFrameId)),
      }));
    }
    return timelineFrames.map((frame, index) => {
      const hasMedia = Boolean(frame.thumbnailUrl || frame.imageUrl);
      const rawStatus = String(frame.status || '').toLowerCase();
      const status: TimelineMinimapEntry['status'] = hasMedia
        ? 'ready'
        : rawStatus === 'failed' || rawStatus === 'error'
          ? 'failed'
          : rawStatus === 'generating' || rawStatus === 'rendering' || rawStatus === 'running'
            ? 'generating'
            : 'queued';
      return {
        id: frame.id,
        frameId: frame.id,
        label: `Frame ${frame.sequence ?? index + 1}`,
        status,
        hasMedia,
        weight: Math.max(1, getFrameTiming(frame).duration),
        startIndex: index,
        endIndex: index,
        isSelected: selectedFrameId === frame.id,
      };
    });
  }, [draftTimings, mediaView, selectedFrameId, timelineFrames, videoClipSegments]);
  const selectedMinimapEntryIndex = timelineMinimapEntries.findIndex((entry) => entry.isSelected);
  const activeMinimapEntryIndex = mediaView === 'video'
    ? Math.max(0, timelineMinimapEntries.findIndex((entry) => (
        entry.startIndex <= timelineWindowCenter && entry.endIndex >= timelineWindowCenter
      )))
    : Math.max(0, Math.min(timelineMinimapEntries.length - 1, timelineWindowCenter));
  const isVerticalScrollLocked = edgeScrollState.direction !== null;

  const getDialoguesForFrame = (frame: TimelineFrame): DialogueBlock[] => {
    return dialoguesForFrame(frame, dialogueBlocks);
  };

  // Return the caption chunk that should render on a given frame for a
  // given dialogue line — or null if the dialogue shouldn't render any
  // text on this frame at all.
  //
  // Short lines (≤12 words) live on a single primary visual frame:
  // frameSegments is empty and the full text renders on that one
  // frame. Reaction frames the parser links for audibility should
  // STAY SILENT visually — they hear the line but don't caption it.
  // Previously we fell back to the full `text` on every linked frame,
  // which is why short dialogues showed up two or three times in a
  // row on reaction/listener frames (the "triple dialogue shots" bug).
  //
  // Long lines: the parser splits them into word-chunks via
  // frameSegments; each linked frame shows its own chunk. If a frame
  // is linked but doesn't have a segment, it's again a reaction/
  // listener frame and renders no caption.
  const captionTextForFrame = (frame: TimelineFrame, dialogue: DialogueBlock): string | null => {
    return dialogueCaptionForFrame(frame, dialogue);
  };

  const setTimelineSelection = useCallback((frameId: string) => {
    setSelectedFrameId(frameId);
    const frameIndex = timelineFrames.findIndex((item) => item.id === frameId);
    if (frameIndex >= 0) {
      setTimelineWindowCenterIndex(frameIndex);
    }
  }, [setSelectedFrameId, timelineFrames]);

  const scrollTimelineToIndex = useCallback((index: number, behavior: ScrollBehavior = 'auto') => {
    const rail = timelineScrollRef.current;
    const clampedIndex = Math.max(0, Math.min(timelineFrames.length - 1, index));
    setTimelineWindowCenterIndex(clampedIndex);
    if (!rail || timelineFrames.length === 0) {
      return;
    }
    const node = rail.querySelector<HTMLElement>(`[data-timeline-index="${clampedIndex}"]`)
      ?? Array.from(rail.querySelectorAll<HTMLElement>('[data-timeline-start][data-timeline-end]'))
        .find((candidate) => {
          const start = Number(candidate.dataset.timelineStart);
          const end = Number(candidate.dataset.timelineEnd);
          return Number.isFinite(start) && Number.isFinite(end) && start <= clampedIndex && clampedIndex <= end;
        });
    if (!node) {
      return;
    }
    const targetLeft = node.offsetLeft + node.offsetWidth / 2 - rail.clientWidth / 2;
    rail.scrollTo({
      left: Math.max(0, Math.min(rail.scrollWidth - rail.clientWidth, targetLeft)),
      behavior,
    });
  }, [timelineFrames.length]);

  const stopEdgeHoverScroll = useCallback(() => {
    edgeScrollStateRef.current = { direction: null, intensity: 0 };
    edgeScrollLastTimestampRef.current = null;
    setEdgeScrollState((current) => (
      current.direction === null && current.intensity === 0
        ? current
        : { direction: null, intensity: 0 }
    ));
    if (edgeScrollRafRef.current !== null) {
      window.cancelAnimationFrame(edgeScrollRafRef.current);
      edgeScrollRafRef.current = null;
    }
  }, []);

  // Self-rescheduling rAF loop. Referencing `runEdgeHoverScroll` by name
  // inside its own body trips the React Compiler immutability rule
  // (temporal-dead-zone access of the not-yet-declared const), so bounce the
  // re-schedule through a ref that always points at the latest loop body.
  const runEdgeHoverScrollRef = useRef<(timestamp: number) => void>(() => {});

  const runEdgeHoverScroll = useCallback((timestamp: number) => {
    const rail = timelineScrollRef.current;
    const { direction, intensity } = edgeScrollStateRef.current;
    if (!rail || !direction || intensity <= 0 || resizeStateRef.current) {
      edgeScrollRafRef.current = null;
      edgeScrollLastTimestampRef.current = null;
      return;
    }

    const previousTimestamp = edgeScrollLastTimestampRef.current;
    edgeScrollLastTimestampRef.current = timestamp;
    if (previousTimestamp === null) {
      edgeScrollRafRef.current = window.requestAnimationFrame(runEdgeHoverScrollRef.current);
      return;
    }
    const elapsedSeconds = Math.min(0.05, Math.max(0, (timestamp - previousTimestamp) / 1000));
    const shapedIntensity = Math.pow(intensity, 1.35);
    const speed =
      EDGE_HOVER_MIN_SCROLL_PX_PER_SECOND +
      (EDGE_HOVER_MAX_SCROLL_PX_PER_SECOND - EDGE_HOVER_MIN_SCROLL_PX_PER_SECOND) * shapedIntensity;
    const delta = speed * elapsedSeconds * (direction === 'left' ? -1 : 1);
    const maxScrollLeft = Math.max(0, rail.scrollWidth - rail.clientWidth);
    const nextScrollLeft = Math.max(0, Math.min(maxScrollLeft, rail.scrollLeft + delta));

    const blockedAtBoundary =
      (direction === 'left' && rail.scrollLeft <= 0 && nextScrollLeft <= 0) ||
      (direction === 'right' && rail.scrollLeft >= maxScrollLeft && nextScrollLeft >= maxScrollLeft);
    if (blockedAtBoundary) {
      edgeScrollRafRef.current = null;
      edgeScrollLastTimestampRef.current = null;
      return;
    }

    rail.scrollLeft = nextScrollLeft;
    edgeScrollRafRef.current = window.requestAnimationFrame(runEdgeHoverScrollRef.current);
  }, []);

  // Keep the ref pointed at the current loop body. `runEdgeHoverScroll` is
  // stable (empty deps), so this effectively runs once, but syncing via an
  // effect avoids a ref write during render.
  useEffect(() => {
    runEdgeHoverScrollRef.current = runEdgeHoverScroll;
  }, [runEdgeHoverScroll]);

  const startEdgeHoverScroll = useCallback((direction: EdgeScrollDirection, intensity: number) => {
    const nextState = { direction, intensity };
    edgeScrollStateRef.current = nextState;
    setEdgeScrollState((current) => (
      current.direction === direction && Math.abs(current.intensity - intensity) < 0.02
        ? current
        : nextState
    ));
    if (direction && intensity > 0 && edgeScrollRafRef.current === null) {
      edgeScrollLastTimestampRef.current = null;
      edgeScrollRafRef.current = window.requestAnimationFrame(runEdgeHoverScroll);
    }
  }, [runEdgeHoverScroll]);

  const handleTimelineHoverMove = useCallback((event: TimelineHoverEvent) => {
    if (isTimelineCollapsed || timelineFrames.length === 0 || resizeStateRef.current) {
      stopEdgeHoverScroll();
      return;
    }
    const rail = timelineScrollRef.current;
    if (!rail || rail.scrollWidth <= rail.clientWidth) {
      stopEdgeHoverScroll();
      return;
    }
    const rect = event.currentTarget.getBoundingClientRect();
    const featherWidth = rect.width * EDGE_HOVER_ZONE_RATIO;
    if (featherWidth <= 0) {
      stopEdgeHoverScroll();
      return;
    }
    const x = event.clientX - rect.left;
    if (x < featherWidth) {
      startEdgeHoverScroll('left', Math.max(0, Math.min(1, (featherWidth - x) / featherWidth)));
      return;
    }
    if (x > rect.width - featherWidth) {
      startEdgeHoverScroll('right', Math.max(0, Math.min(1, (x - (rect.width - featherWidth)) / featherWidth)));
      return;
    }
    stopEdgeHoverScroll();
  }, [isTimelineCollapsed, startEdgeHoverScroll, stopEdgeHoverScroll, timelineFrames.length]);

  const updateTimelineWindowFromScroll = useCallback(() => {
    const rail = timelineScrollRef.current;
    if (!rail || timelineFrames.length === 0) {
      return;
    }
    const viewportCenter = rail.scrollLeft + rail.clientWidth / 2;
    const frameNodes = Array.from(rail.querySelectorAll<HTMLElement>('[data-timeline-index]'));
    let nearestIndex = 0;
    let nearestDistance = Number.POSITIVE_INFINITY;
    for (const node of frameNodes) {
      const index = Number(node.dataset.timelineIndex);
      if (!Number.isFinite(index)) {
        continue;
      }
      const nodeCenter = node.offsetLeft + node.offsetWidth / 2;
      const distance = Math.abs(nodeCenter - viewportCenter);
      if (distance < nearestDistance) {
        nearestDistance = distance;
        nearestIndex = index;
      }
    }
    setTimelineWindowCenterIndex((current) => (current === nearestIndex ? current : nearestIndex));
  }, [timelineFrames.length]);

  const handleTimelineScroll = useCallback(() => {
    if (scrollRafRef.current !== null) {
      return;
    }
    scrollRafRef.current = window.requestAnimationFrame(() => {
      scrollRafRef.current = null;
      updateTimelineWindowFromScroll();
    });
  }, [updateTimelineWindowFromScroll]);

  useEffect(() => {
    return () => {
      if (scrollRafRef.current !== null) {
        window.cancelAnimationFrame(scrollRafRef.current);
        scrollRafRef.current = null;
      }
      if (edgeScrollRafRef.current !== null) {
        window.cancelAnimationFrame(edgeScrollRafRef.current);
        edgeScrollRafRef.current = null;
      }
    };
  }, []);

  // The timeline media-tools tour (Joyride, booted in App via this event)
  // anchors steps on the strip and minimap, which only exist while the
  // timeline is expanded. Expand it on launch so every step has a target,
  // whether the tour was started from the bar button or the Help menu.
  useEffect(() => {
    const onStartTimelineTour = () => setIsTimelineCollapsed(false);
    window.addEventListener('morpheus:start-timeline-tour', onStartTimelineTour);
    return () =>
      window.removeEventListener('morpheus:start-timeline-tour', onStartTimelineTour);
  }, [setIsTimelineCollapsed]);

  useEffect(() => {
    if (isTimelineCollapsed || resizeState) {
      // Collapsing/resizing must halt any in-flight edge-hover auto-scroll:
      // stopEdgeHoverScroll cancels the rAF and resets state. The reset is an
      // incidental setState, so react-hooks/set-state-in-effect misfires — the
      // effect is genuinely needed to cancel the animation frame.
      // eslint-disable-next-line react-hooks/set-state-in-effect
      stopEdgeHoverScroll();
    }
  }, [isTimelineCollapsed, resizeState, stopEdgeHoverScroll]);

  useEffect(() => {
    if (!isVerticalScrollLocked) {
      lockedWindowScrollYRef.current = null;
      return;
    }

    const previousBodyOverflowY = document.body.style.overflowY;
    const previousHtmlOverscrollBehaviorY = document.documentElement.style.getPropertyValue('overscroll-behavior-y');
    lockedWindowScrollYRef.current = window.scrollY;
    document.body.style.overflowY = 'hidden';
    document.documentElement.style.setProperty('overscroll-behavior-y', 'contain');

    return () => {
      document.body.style.overflowY = previousBodyOverflowY;
      if (previousHtmlOverscrollBehaviorY) {
        document.documentElement.style.setProperty('overscroll-behavior-y', previousHtmlOverscrollBehaviorY);
      } else {
        document.documentElement.style.removeProperty('overscroll-behavior-y');
      }
      lockedWindowScrollYRef.current = null;
    };
  }, [isVerticalScrollLocked]);

  useEffect(() => {
    const rail = timelineScrollRef.current;
    if (!rail) {
      return undefined;
    }

    const handleLockedWheel = (event: WheelEvent) => {
      if (!edgeScrollStateRef.current.direction) {
        return;
      }

      event.preventDefault();
      event.stopPropagation();

      if (event.deltaX !== 0) {
        const maxScrollLeft = Math.max(0, rail.scrollWidth - rail.clientWidth);
        rail.scrollLeft = Math.max(0, Math.min(maxScrollLeft, rail.scrollLeft + event.deltaX));
      }

      const lockedScrollY = lockedWindowScrollYRef.current;
      if (lockedScrollY !== null && Math.abs(window.scrollY - lockedScrollY) > 1) {
        window.scrollTo(window.scrollX, lockedScrollY);
      }
    };

    rail.addEventListener('wheel', handleLockedWheel, { passive: false, capture: true });
    return () => {
      rail.removeEventListener('wheel', handleLockedWheel, true);
    };
  }, [isTimelineCollapsed]);

  // Keep the window center index within bounds as frames are added/removed.
  // This is derived from timelineFrames.length, so adjust it during render
  // (the React-recommended alternative to a setState-in-effect) rather than in
  // an effect that re-runs after paint. The prev-count guard keeps the clamp
  // from re-running every render, and the functional updater is a no-op when
  // the index is already in range.
  const [clampedFrameCount, setClampedFrameCount] = useState(timelineFrames.length);
  if (clampedFrameCount !== timelineFrames.length) {
    setClampedFrameCount(timelineFrames.length);
    setTimelineWindowCenterIndex((current) => Math.max(0, Math.min(timelineFrames.length - 1, current)));
  }

  useEffect(() => {
    if (selectedTimelineIndex < 0) {
      return;
    }
    // scrollTimelineToIndex performs this effect's real work: an imperative DOM
    // rail.scrollTo that must run post-render. Its incidental
    // setTimelineWindowCenterIndex trips react-hooks/set-state-in-effect, but
    // the effect is genuinely required for the scroll (not a derived-state case).
    // eslint-disable-next-line react-hooks/set-state-in-effect
    scrollTimelineToIndex(selectedTimelineIndex, 'smooth');
  }, [scrollTimelineToIndex, selectedTimelineIndex]);

  const handleMinimapPointerDown = useCallback((event: React.PointerEvent<HTMLDivElement>) => {
    if (timelineMinimapEntries.length === 0 || isTimelineCollapsed || (event.pointerType === 'mouse' && event.button !== 0)) {
      return;
    }
    event.preventDefault();
    const track = event.currentTarget.querySelector<HTMLElement>('.timeline-minimap-track');
    const cells = Array.from(track?.querySelectorAll<HTMLElement>('.timeline-minimap-segment') ?? []);
    let nextIndex = cells.findIndex((cell) => {
      const rect = cell.getBoundingClientRect();
      return event.clientX >= rect.left && event.clientX <= rect.right;
    });
    if (nextIndex < 0) {
      const rect = (track ?? event.currentTarget).getBoundingClientRect();
      const ratio = Math.max(0, Math.min(1, (event.clientX - rect.left) / rect.width));
      nextIndex = Math.round(ratio * (timelineMinimapEntries.length - 1));
    }
    const entry = timelineMinimapEntries[nextIndex];
    if (entry) {
      setTimelineSelection(entry.frameId);
    }
  }, [isTimelineCollapsed, setTimelineSelection, timelineMinimapEntries]);

  const handleMinimapKeyDown = useCallback((event: React.KeyboardEvent<HTMLDivElement>) => {
    if (!['ArrowLeft', 'ArrowRight', 'Home', 'End', 'Enter', ' '].includes(event.key) || timelineMinimapEntries.length === 0) {
      return;
    }
    event.preventDefault();
    const currentIndex = selectedMinimapEntryIndex >= 0
      ? selectedMinimapEntryIndex
      : activeMinimapEntryIndex;
    const nextIndex = event.key === 'Home'
      ? 0
      : event.key === 'End'
        ? timelineMinimapEntries.length - 1
        : event.key === 'ArrowRight'
          ? Math.min(timelineMinimapEntries.length - 1, currentIndex + 1)
          : event.key === 'ArrowLeft'
            ? Math.max(0, currentIndex - 1)
            : currentIndex;
    const entry = timelineMinimapEntries[nextIndex];
    if (entry) {
      setTimelineSelection(entry.frameId);
    }
  }, [activeMinimapEntryIndex, selectedMinimapEntryIndex, setTimelineSelection, timelineMinimapEntries]);

  const openClipModal = useCallback((frameId: string) => {
    const segment = videoClipSegments.find((item) => item.frameIds.includes(frameId));
    if (!segment?.videoUrl) {
      return;
    }
    setTimelineSelection(segment.anchor.id);
    // A click on a clip card is a user gesture: arm autoplay so the clip
    // starts at once. The glass play affordance stays visible until the
    // player's onPlay confirms playback began; a blocked autoplay leaves it.
    setClipAutoplayArmed(true);
    setClipPreviewPaused(true);
    setClipWaitingForNext(false);
    setClipSequenceFinished(false);
    setClipPreviewClock({ currentTime: 0, duration: 0 });
    setActiveClipFrameId(segment.anchor.id);
  }, [setTimelineSelection, videoClipSegments]);

  const timelineLightboxItems = useMemo<LightboxItem[]>(() => (
    timelineFrames
      .map((frame) => ({
        id: frame.id,
        name: `Frame ${frame.sequence ?? frame.id}`,
        imageUrl: frame.imageUrl || frame.thumbnailUrl || null,
        subtitle: frame.prompt || frame.status || '',
      }))
      .filter((item) => Boolean(item.imageUrl))
  ), [timelineFrames]);

  const timelineLightboxIndexByFrameId = useMemo(() => {
    const indexes = new Map<string, number>();
    timelineLightboxItems.forEach((item, index) => {
      indexes.set(item.id, index);
    });
    return indexes;
  }, [timelineLightboxItems]);

  const openFrameLightbox = useCallback((frameId: string) => {
    const index = timelineLightboxIndexByFrameId.get(frameId);
    if (index === undefined) {
      return;
    }
    setTimelineLightboxIndex(index);
    setTimelineLightboxOpen(true);
  }, [timelineLightboxIndexByFrameId]);

  const closeClipModal = useCallback(() => {
    setActiveClipFrameId(null);
    setClipAutoplayArmed(false);
    setClipPreviewPaused(false);
    setClipWaitingForNext(false);
    setClipSequenceFinished(false);
  }, []);

  const startVideoPlaythrough = useCallback((frameId?: string) => {
    const requested = frameId
      ? videoClipSegments.find((segment) => segment.frameIds.includes(frameId))
      : null;
    const start = requested?.videoUrl
      ? requested
      : (activeClipSegment?.videoUrl ? activeClipSegment : playableClipSegments[0]);
    if (!start?.videoUrl) {
      return;
    }
    setTimelineSelection(start.anchor.id);
    setVideoPlaybackMode('playthrough');
    setClipAutoplayArmed(true);
    setClipPreviewPaused(true);
    setClipWaitingForNext(false);
    setClipSequenceFinished(false);
    setClipPreviewClock({ currentTime: 0, duration: 0 });
    setActiveClipFrameId(start.anchor.id);
  }, [activeClipSegment, playableClipSegments, setTimelineSelection, setVideoPlaybackMode, videoClipSegments]);

  const stepPlayableClip = useCallback((direction: -1 | 1) => {
    if (activePlayableIndex < 0) {
      return;
    }
    const nextSegment = playableClipSegments[activePlayableIndex + direction];
    if (!nextSegment) {
      return;
    }
    setClipSequenceFinished(false);
    setClipPreviewClock({ currentTime: 0, duration: 0 });
    setTimelineSelection(nextSegment.anchor.id);
    setActiveClipFrameId(nextSegment.anchor.id);
  }, [activePlayableIndex, playableClipSegments, setTimelineSelection]);

  const handleClipEnded = useCallback(() => {
    const decision = decideAfterClipEnds(videoClipSegments, activeTimelineClipIndex, {
      mode: videoPlaybackMode,
      repeat: videoRepeat,
    });
    if (decision.kind === 'repeat') {
      clipPreviewPlayerRef.current?.play();
      return;
    }
    if (decision.kind === 'wait') {
      setClipWaitingForNext(true);
      return;
    }
    if (decision.kind === 'advance') {
      const target = videoClipSegments[decision.index];
      setClipWaitingForNext(false);
      setClipPreviewClock({ currentTime: 0, duration: 0 });
      setTimelineSelection(target.anchor.id);
      setActiveClipFrameId(target.anchor.id);
      return;
    }
    setClipWaitingForNext(false);
    setClipPreviewPaused(true);
    if (videoPlaybackMode === 'playthrough') {
      setClipSequenceFinished(true);
    }
  }, [activeTimelineClipIndex, setTimelineSelection, videoClipSegments, videoPlaybackMode, videoRepeat]);

  const handleClipTimeUpdate = useCallback((currentTime: number, duration: number) => {
    // The whole timeline re-renders on state, so only commit visible movement.
    setClipPreviewClock((previous) => (
      previous.duration === duration && Math.abs(previous.currentTime - currentTime) < 0.25
        ? previous
        : { currentTime, duration }
    ));
  }, []);

  const toggleClipPlayback = useCallback(() => {
    const player = clipPreviewPlayerRef.current;
    if (!player) {
      return;
    }
    if (player.isPlaying()) {
      player.pause();
      return;
    }
    setClipSequenceFinished(false);
    setClipAutoplayArmed(true);
    player.play();
  }, []);

  const jumpToClip = useCallback((segmentId: string) => {
    const target = videoClipSegments.find((segment) => segment.id === segmentId);
    if (!target?.videoUrl) {
      return;
    }
    setClipSequenceFinished(false);
    setClipWaitingForNext(false);
    setClipAutoplayArmed(true);
    setClipPreviewPaused(true);
    setClipPreviewClock({ currentTime: 0, duration: 0 });
    setTimelineSelection(target.anchor.id);
    setActiveClipFrameId(target.anchor.id);
  }, [setTimelineSelection, videoClipSegments]);

  const replaySequence = useCallback(() => {
    const first = playableClipSegments[0];
    if (!first) {
      return;
    }
    setClipSequenceFinished(false);
    setClipAutoplayArmed(true);
    setClipPreviewPaused(true);
    setClipPreviewClock({ currentTime: 0, duration: 0 });
    if (activeClipSegment?.id === first.id) {
      clipPreviewPlayerRef.current?.play();
      return;
    }
    setTimelineSelection(first.anchor.id);
    setActiveClipFrameId(first.anchor.id);
  }, [activeClipSegment?.id, playableClipSegments, setTimelineSelection]);

  useEffect(() => {
    if (!activeClipFrameId) {
      return;
    }
    const onKeyDown = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      if (target && (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA' || target.isContentEditable)) {
        return;
      }
      const key = event.key.toLowerCase();
      if (key === ' ' || key === 'k') {
        event.preventDefault();
        toggleClipPlayback();
      } else if (event.key === 'ArrowRight') {
        event.preventDefault();
        stepPlayableClip(1);
      } else if (event.key === 'ArrowLeft') {
        event.preventDefault();
        stepPlayableClip(-1);
      } else if (key === 'r') {
        setVideoRepeat(!videoRepeat);
      } else if (event.key === 'Escape') {
        closeClipModal();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [activeClipFrameId, closeClipModal, setVideoRepeat, stepPlayableClip, toggleClipPlayback, videoRepeat]);

  useEffect(() => {
    if (!clipPlaythroughEnabled || !clipWaitingForNext || !nextTimelineClipSegment?.videoUrl) {
      return;
    }
    const resumeTimer = window.setTimeout(() => {
      setClipWaitingForNext(false);
      setTimelineSelection(nextTimelineClipSegment.anchor.id);
      setActiveClipFrameId(nextTimelineClipSegment.anchor.id);
    }, 0);
    return () => window.clearTimeout(resumeTimer);
  }, [clipPlaythroughEnabled, clipWaitingForNext, nextTimelineClipSegment, setTimelineSelection]);

  const getVideoClipActionContext = useCallback((frameId: string): VideoClipActionContext | null => {
    const segmentIndex = videoClipSegments.findIndex((item) => item.frameIds.includes(frameId));
    const segment = segmentIndex >= 0 ? videoClipSegments[segmentIndex] : null;
    if (!segment) {
      const frameIndex = timelineFrames.findIndex((item) => item.id === frameId);
      if (frameIndex < 0) {
        return null;
      }
      return {
        anchorFrameId: frameId,
        afterFrameId: frameId,
        beforeFrameId: timelineFrames[frameIndex + 1]?.id ?? null,
        nextClipFrameId: null,
      };
    }

    return {
      anchorFrameId: segment.anchor.id,
      afterFrameId: timelineFrames[segment.endIndex]?.id ?? segment.anchor.id,
      beforeFrameId: timelineFrames[segment.endIndex + 1]?.id ?? null,
      nextClipFrameId: videoClipSegments[segmentIndex + 1]?.anchor.id ?? null,
    };
  }, [timelineFrames, videoClipSegments]);

  const handleFrameClick = (frameId: string, event: React.MouseEvent) => {
    // In gap mode, the thumb's left-click is a no-op — the gap-tool
    // surface is right-click on the strip (handled below at the strip
    // level). The snap indicator + GapContextMenu only fire on a true
    // contextmenu event so accidental left-clicks don't shuffle slots.
    if (timelineToolMode === 'gap') {
      return;
    }
    const isShiftClick = event.shiftKey;
    if (isShiftClick) {
      const frame = timelineFrames.find((item) => item.id === frameId);
      if (frame) {
        const focused = { type: 'frame' as const, id: frameId, name: `Frame ${frame.sequence}` };
        toggleItemSelection(focused, true);
        injectFocusToChat(focused);
      }
    } else {
      setTimelineSelection(frameId);
      if (mediaView === 'video') {
        const segment = videoClipSegments.find((item) => item.frameIds.includes(frameId));
        if (segment?.videoUrl) {
          setActiveClipFrameId(segment.anchor.id);
        }
      }
    }
  };

  const handleFrameContextMenu = (
    frameId: string,
    event: React.MouseEvent,
    variantOverride?: ClipMenuVariant,
  ) => {
    if (isObserver) return; // read-only shared view — no edit menu
    if (timelineToolMode === 'gap') return; // gap-tool uses plain click; right-click is select-tool only
    event.preventDefault();
    const variant = variantOverride ?? (mediaView === 'video' ? 'clip' : 'frame');
    const clipContext = variant === 'clip' ? getVideoClipActionContext(frameId) : null;
    const targetFrameId = clipContext?.anchorFrameId ?? frameId;
    setTimelineSelection(targetFrameId);
    setClipMenu({
      frameId: targetFrameId,
      x: event.clientX,
      y: event.clientY,
      variant,
    });
  };

  const [clipMenu, setClipMenu] = useState<ClipMenuState | null>(null);
  const [gapMenu, setGapMenu] = useState<
    { x: number; y: number; leftFrameId: string | null; rightFrameId: string | null } | null
  >(null);
  const [gapSnap, setGapSnap] = useState<
    { x: number; leftFrameId: string | null; rightFrameId: string | null } | null
  >(null);
  const linearStripRef = useRef<HTMLDivElement | null>(null);
  const [editModalFrameId, setEditModalFrameId] = useState<string | null>(null);
  const [regenerateModalFrameId, setRegenerateModalFrameId] = useState<string | null>(null);
  const [extendModalFrameId, setExtendModalFrameId] = useState<string | null>(null);
  const [transitionModal, setTransitionModal] = useState<{ leftFrameId: string; rightFrameId: string } | null>(null);
  const [historyFrameId, setHistoryFrameId] = useState<string | null>(null);
  const [addFrameModal, setAddFrameModal] = useState<{ afterFrameId: string | null; beforeFrameId: string | null } | null>(null);
  const [actionStatus, setActionStatus] = useState<string | null>(null);
  const actionStatusTimerRef = useRef<number | null>(null);
  const [revisionAvailability, setRevisionAvailability] = useState<Record<string, boolean>>({});

  // Size the compact bar to the strip instead of guessing at it. The strip's
  // own `min-height: 100%` makes it stretch to whatever the bar already is,
  // so that is neutralised for the width of one synchronous measurement —
  // otherwise we would read back the height we just set and never learn what
  // the content actually wants. With it off, the strip reports the same
  // natural height at every bar size, which is what makes this converge on
  // the first pass rather than oscillating.
  useLayoutEffect(() => {
    if (isTimelineCollapsed || isTimelineExpanded) return;
    const bar = timelineBarRef.current;
    const content = timelineScrollRef.current;
    const strip = linearStripRef.current;
    if (!bar || !content || !strip) return;

    // An empty strip is not a short strip. The workspace hydrates before the
    // frames land, and measuring that gap collapsed the bar to 83px until the
    // frames arrived — a visible shrink-and-spring on every load. With nothing
    // to measure, keep whatever height we already had.
    if (strip.querySelector('.timeline-frame, .timeline-video-segment') === null) return;

    const restoreStripMinHeight = strip.style.minHeight;
    strip.style.minHeight = '0px';
    const naturalStripHeight = strip.offsetHeight;
    strip.style.minHeight = restoreStripMinHeight;

    const contentStyle = getComputedStyle(content);
    const barStyle = getComputedStyle(bar);
    const header = bar.querySelector<HTMLElement>('.timeline-bar-header');
    const required = Math.ceil(
      naturalStripHeight
      + parseFloat(contentStyle.paddingTop)
      + parseFloat(contentStyle.paddingBottom)
      // The horizontal scrollbar sits inside the content box and steals from
      // the same budget the cards are measured against.
      + (content.offsetHeight - content.clientHeight)
      + (header?.offsetHeight ?? 0)
      + parseFloat(barStyle.borderTopWidth)
      + parseFloat(barStyle.borderBottomWidth),
    );
    // Floor at the estimate and cap at half the window: the measurement should
    // only ever give the strip more room than the old constant did, never less,
    // and never enough to eat the workspace above it.
    const capped = Math.min(
      Math.max(required, estimatedCompactHeight),
      Math.max(300, Math.round(windowHeight * 0.5)),
    );
    setMeasuredTimelineHeight((current) => (current === capped ? current : capped));

  }, [
    isTimelineCollapsed,
    isTimelineExpanded,
    mediaView,
    timelineFrames,
    videoClipSegments,
    showDialogueOverlay,
    windowHeight,
    estimatedCompactHeight,
  ]);

  const projectId = currentProject?.id ?? null;

  const dismissClipMenu = useCallback(() => setClipMenu(null), []);
  const dismissGapMenu = useCallback(() => setGapMenu(null), []);
  const clearActionStatusTimer = useCallback(() => {
    if (actionStatusTimerRef.current !== null) {
      window.clearTimeout(actionStatusTimerRef.current);
      actionStatusTimerRef.current = null;
    }
  }, []);
  const showActionStatus = useCallback((message: string | null, timeoutMs = 4000) => {
    clearActionStatusTimer();
    setActionStatus(message);
    if (message && timeoutMs > 0) {
      actionStatusTimerRef.current = window.setTimeout(() => {
        actionStatusTimerRef.current = null;
        setActionStatus((current) => (current === message ? null : current));
      }, timeoutMs);
    }
  }, [clearActionStatusTimer]);

  useEffect(() => clearActionStatusTimer, [clearActionStatusTimer]);

  // Gap-tool snap calculation. Walks the rendered frame thumbs and picks
  // the nearest gap edge to the cursor — between thumbs (canonical gap),
  // before the first thumb, or after the last. Each gap is anchored to
  // the visible boundary in the DOM so variable-width thumbs work too.
  const handleStripMouseMove = useCallback(
    (event: React.MouseEvent<HTMLDivElement>) => {
      if (timelineToolMode !== 'gap') {
        if (gapSnap) setGapSnap(null);
        return;
      }
      const strip = linearStripRef.current;
      if (!strip) return;
      const stripRect = strip.getBoundingClientRect();
      const thumbs = Array.from(
        strip.querySelectorAll<HTMLElement>('[data-frame-id]'),
      );
      if (thumbs.length === 0) {
        if (gapSnap) setGapSnap(null);
        return;
      }
      type Snap = { x: number; leftFrameId: string | null; rightFrameId: string | null };
      const snaps: Snap[] = [];
      const firstRect = thumbs[0].getBoundingClientRect();
      snaps.push({
        x: firstRect.left,
        leftFrameId: null,
        rightFrameId: thumbs[0].getAttribute('data-frame-id'),
      });
      for (let i = 0; i < thumbs.length - 1; i++) {
        const a = thumbs[i].getBoundingClientRect();
        const b = thumbs[i + 1].getBoundingClientRect();
        snaps.push({
          x: (a.right + b.left) / 2,
          leftFrameId: thumbs[i].getAttribute('data-frame-id'),
          rightFrameId: thumbs[i + 1].getAttribute('data-frame-id'),
        });
      }
      const lastRect = thumbs[thumbs.length - 1].getBoundingClientRect();
      snaps.push({
        x: lastRect.right,
        leftFrameId: thumbs[thumbs.length - 1].getAttribute('data-frame-id'),
        rightFrameId: null,
      });
      let nearest = snaps[0];
      let minDist = Math.abs(event.clientX - nearest.x);
      for (let i = 1; i < snaps.length; i++) {
        const dist = Math.abs(event.clientX - snaps[i].x);
        if (dist < minDist) { minDist = dist; nearest = snaps[i]; }
      }
      const nextX = nearest.x - stripRect.left + strip.scrollLeft;
      if (
        !gapSnap
        || gapSnap.leftFrameId !== nearest.leftFrameId
        || gapSnap.rightFrameId !== nearest.rightFrameId
        || Math.abs(gapSnap.x - nextX) > 0.5
      ) {
        setGapSnap({
          x: nextX,
          leftFrameId: nearest.leftFrameId,
          rightFrameId: nearest.rightFrameId,
        });
      }
    },
    [timelineToolMode, gapSnap],
  );

  const handleStripMouseLeave = useCallback(() => {
    if (gapSnap) setGapSnap(null);
  }, [gapSnap]);

  const handleStripContextMenu = useCallback(
    (event: React.MouseEvent<HTMLDivElement>) => {
      if (timelineToolMode !== 'gap') return;
      event.preventDefault();
      // Snap state may not be set yet if the user right-clicked without
      // moving the mouse first; resolve a snap from the click position.
      let snap = gapSnap;
      if (!snap && linearStripRef.current) {
        // Synthesize from the current cursor — same logic as mousemove
        // but inlined to avoid re-running it via React state.
        const strip = linearStripRef.current;
        const thumbs = Array.from(strip.querySelectorAll<HTMLElement>('[data-frame-id]'));
        if (thumbs.length > 0) {
          const stripRect = strip.getBoundingClientRect();
          const candidates: Array<{ x: number; leftFrameId: string | null; rightFrameId: string | null }> = [];
          const firstRect = thumbs[0].getBoundingClientRect();
          candidates.push({ x: firstRect.left, leftFrameId: null, rightFrameId: thumbs[0].getAttribute('data-frame-id') });
          for (let i = 0; i < thumbs.length - 1; i++) {
            const a = thumbs[i].getBoundingClientRect();
            const b = thumbs[i + 1].getBoundingClientRect();
            candidates.push({
              x: (a.right + b.left) / 2,
              leftFrameId: thumbs[i].getAttribute('data-frame-id'),
              rightFrameId: thumbs[i + 1].getAttribute('data-frame-id'),
            });
          }
          const lastRect = thumbs[thumbs.length - 1].getBoundingClientRect();
          candidates.push({ x: lastRect.right, leftFrameId: thumbs[thumbs.length - 1].getAttribute('data-frame-id'), rightFrameId: null });
          let nearest = candidates[0];
          let minDist = Math.abs(event.clientX - nearest.x);
          for (let i = 1; i < candidates.length; i++) {
            const dist = Math.abs(event.clientX - candidates[i].x);
            if (dist < minDist) { minDist = dist; nearest = candidates[i]; }
          }
          snap = {
            x: nearest.x - stripRect.left + strip.scrollLeft,
            leftFrameId: nearest.leftFrameId,
            rightFrameId: nearest.rightFrameId,
          };
        }
      }
      if (!snap) return;
      setGapMenu({
        x: event.clientX,
        y: event.clientY,
        leftFrameId: snap.leftFrameId,
        rightFrameId: snap.rightFrameId,
      });
    },
    [timelineToolMode, gapSnap],
  );

  const handleGapMenuChoose = useCallback(
    (action: 'extend' | 'add_frame' | 'upload_frame' | 'transition') => {
      const gap = gapMenu;
      setGapMenu(null);
      if (action === 'extend') {
        const target = gap?.leftFrameId ?? gap?.rightFrameId ?? null;
        if (!target) {
          showActionStatus('extend: no clip to the left of this gap');
          return;
        }
        setExtendModalFrameId(target);
        return;
      }
      if (action === 'transition') {
        if (!gap?.leftFrameId || !gap?.rightFrameId) {
          showActionStatus('transition: requires a clip on both sides of the gap');
          return;
        }
        setTransitionModal({ leftFrameId: gap.leftFrameId, rightFrameId: gap.rightFrameId });
        return;
      }
      if (action === 'add_frame') {
        setAddFrameModal({
          afterFrameId: gap?.leftFrameId ?? null,
          beforeFrameId: gap?.rightFrameId ?? null,
        });
        return;
      }
      if (action === 'upload_frame') {
        setUploadGapContext({
          afterFrameId: gap?.leftFrameId ?? null,
          beforeFrameId: gap?.rightFrameId ?? null,
        });
        fileInputRef.current?.click();
        return;
      }
      showActionStatus(`${action} — not yet wired`);
    },
    [gapMenu, showActionStatus],
  );

  const refreshAfterMutation = useCallback(async () => {
    if (!projectId) return;
    try {
      const snapshot = await API.workspace.get(projectId);
      hydrateWorkspace(snapshot);
    } catch {
      // Non-fatal — workspace will reconcile on next natural refresh.
    }
  }, [projectId, hydrateWorkspace]);

  const hasClipMenuRevisions =
    clipMenu?.variant === 'frame'
      ? revisionAvailability[clipMenu.frameId] === true
      : false;
  const clipMenuVideoContext =
    clipMenu?.variant === 'clip'
      ? getVideoClipActionContext(clipMenu.frameId)
      : null;

  const handleClipMenuChoose = useCallback(
    async (action: ClipMenuAction) => {
      if (!clipMenu || !projectId) return;
      const { frameId } = clipMenu;
      setClipMenu(null);
      if (action === 'extend_clip') {
        setExtendModalFrameId(frameId);
        return;
      }
      if (action === 'add_frame_after') {
        const context = getVideoClipActionContext(frameId);
        setAddFrameModal({
          afterFrameId: context?.afterFrameId ?? frameId,
          beforeFrameId: context?.beforeFrameId ?? null,
        });
        return;
      }
      if (action === 'transition_after') {
        const context = getVideoClipActionContext(frameId);
        if (!context?.nextClipFrameId) {
          showActionStatus('transition: requires another video clip after this one');
          return;
        }
        setTransitionModal({
          leftFrameId: context.anchorFrameId,
          rightFrameId: context.nextClipFrameId,
        });
        return;
      }
      if (action === 'edit') {
        setEditModalFrameId(frameId);
        return;
      }
      if (action === 'regenerate') {
        setRegenerateModalFrameId(frameId);
        return;
      }
      if (action === 'upload_frame') {
        setUploadTargetFrame(frameId);
        fileInputRef.current?.click();
        return;
      }
      if (action === 'history') {
        setHistoryFrameId(frameId);
        return;
      }
      if (action === 'revert' && revisionAvailability[frameId] !== true) {
        showActionStatus('revert unavailable: no prior revisions');
        return;
      }
      showActionStatus(`${action}…`, 0);
      try {
        await mediaToolsRevertFrame(projectId, frameId);
        await refreshAfterMutation();
        showActionStatus(`${action} ✓`);
      } catch (err) {
        showActionStatus(`${action} failed: ${err instanceof Error ? err.message : String(err)}`);
      }
    },
    [clipMenu, getVideoClipActionContext, projectId, refreshAfterMutation, revisionAvailability, showActionStatus],
  );

  useEffect(() => {
    if (!clipMenu || !projectId || clipMenu.variant !== 'frame') return;
    let cancelled = false;
    void (async () => {
      try {
        const result = await listFrameRevisions(projectId, clipMenu.frameId);
        if (!cancelled) {
          setRevisionAvailability((current) => ({
            ...current,
            [clipMenu.frameId]: result.revisions.some((rev) => !rev.error),
          }));
        }
      } catch {
        if (!cancelled) {
          setRevisionAvailability((current) => ({
            ...current,
            [clipMenu.frameId]: false,
          }));
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [clipMenu, projectId]);

  const editModalFrame = editModalFrameId
    ? timelineFrames.find((f) => f.id === editModalFrameId)
    : null;
  const editModalThumb = editModalFrame
    ? (editModalFrame.imageUrl as string | null) ?? null
    : null;
  const regenerateModalFrame = regenerateModalFrameId
    ? timelineFrames.find((f) => f.id === regenerateModalFrameId)
    : null;
  const regenerateModalThumb = regenerateModalFrame
    ? (regenerateModalFrame.imageUrl as string | null) ?? null
    : null;

  useEffect(() => {
    const preloadFrames = timelineFrames.slice(timelineMediaStart, timelineMediaEnd + 1);
    preloadMediaWindow(
      preloadFrames.map((frame) => ({
        imageUrl: frame.thumbnailUrl || frame.imageUrl,
        videoUrl: frame.videoUrl,
        posterUrl: frame.thumbnailUrl || frame.imageUrl,
      })),
    );
  }, [timelineFrames, timelineMediaStart, timelineMediaEnd]);

  useEffect(() => {
    if (!activeClipFrame) {
      return;
    }
    const nearby = videoClipSegments.slice(
      Math.max(0, activePlayableIndex - 1),
      Math.min(playableFrames.length, activePlayableIndex + 2),
    );
    preloadMediaWindow(
      nearby.map((segment) => ({
        imageUrl: segment.posterUrl,
        videoUrl: segment.videoUrl,
        posterUrl: segment.posterUrl,
      })),
    );
  }, [activeClipFrame, activePlayableIndex, playableFrames.length, videoClipSegments]);

  useEffect(() => {
    if (mediaView !== 'video') {
      const timeoutId = window.setTimeout(closeClipModal, 0);
      return () => window.clearTimeout(timeoutId);
    }
    return undefined;
  }, [closeClipModal, mediaView]);

  useEffect(() => {
    if (!activeClipFrameId) {
      return;
    }
    if (!videoClipSegments.some((segment) => segment.frameIds.includes(activeClipFrameId))) {
      const timeoutId = window.setTimeout(closeClipModal, 0);
      return () => window.clearTimeout(timeoutId);
    }
    return undefined;
  }, [activeClipFrameId, closeClipModal, videoClipSegments]);

  useEffect(() => {
    if (!activeClipFrameId) {
      return;
    }

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setActiveClipFrameId(null);
        return;
      }
      if (event.key === 'ArrowLeft') {
        event.preventDefault();
        stepPlayableClip(-1);
        return;
      }
      if (event.key === 'ArrowRight') {
        event.preventDefault();
        stepPlayableClip(1);
      }
    };

    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [activeClipFrameId, stepPlayableClip]);

  const persistFrameTimings = useCallback(async (updates: Array<{ frameId: string; timing: FrameTimingDraft }>, observation: EditObservation) => {
    const uniqueUpdates = Array.from(
      new Map(updates.map((update) => [update.frameId, update])).values(),
    );
    if (!currentProject) {
      return;
    }
    try {
      await API.timeline.updateFrames(currentProject.id,
        uniqueUpdates.map(({ frameId, timing }) => ({ frameId,
            duration: timing.duration,
            trimStart: timing.trimStart,
            trimEnd: timing.trimEnd,
          })), observation);
      const snapshot = await API.workspace.get(currentProject.id);
      hydrateWorkspace(snapshot);
    } catch (error) {
      console.error('Failed to persist frame timing:', error);
      toast.error('Could not save video trim', {
        description: error instanceof Error ? error.message : undefined,
      });
      try { hydrateWorkspace(await API.workspace.get(currentProject.id)); } catch { /* retain the failure message */ }
    }
  }, [currentProject, hydrateWorkspace]);

  useEffect(() => {
    if (!resizeState) {
      return;
    }

    const handlePointerMove = (event: PointerEvent) => {
      const active = resizeStateRef.current;
      if (!active) {
        return;
      }
      const deltaPx = event.clientX - active.lastX;
      if (!deltaPx) {
        return;
      }
      const frame = timelineFrames.find((item) => item.id === active.frameId);
      const segmentFrames = active.segmentFrameIds?.length
        ? active.segmentFrameIds
            .map((frameId) => timelineFrames.find((item) => item.id === frameId))
            .filter((item): item is TimelineFrame => Boolean(item))
        : [];
      if (!frame && segmentFrames.length === 0) {
        return;
      }
      const nextDrafts = segmentFrames.length
        ? applyVideoSegmentResizeDelta(segmentFrames, draftTimingsRef.current, active.side, deltaPx)
        : {
            ...draftTimingsRef.current,
            [active.frameId]: applyResizeDelta(
              draftTimingsRef.current[active.frameId] ?? getBaseTiming(frame as TimelineFrame),
              active.side,
              deltaPx,
            ),
          };
      draftTimingsRef.current = nextDrafts;
      setDraftTimings(nextDrafts);
      setResizeState((current) => (current ? { ...current, lastX: event.clientX } : current));
    };

    const handlePointerUp = () => {
      const active = resizeStateRef.current;
      if (!active) {
        return;
      }
      const segmentFrameIds = active.segmentFrameIds?.length ? active.segmentFrameIds : [active.frameId];
      const timingUpdates = segmentFrameIds
        .map((frameId) => {
          const frame = timelineFrames.find((item) => item.id === frameId);
          if (!frame) return null;
          return {
            frameId,
            timing: draftTimingsRef.current[frameId] ?? getBaseTiming(frame),
          };
        })
        .filter((item): item is { frameId: string; timing: FrameTimingDraft } => Boolean(item));
      if (timingUpdates.length) {
        void persistFrameTimings(timingUpdates, active.observation);
      }
      const nextDrafts = { ...draftTimingsRef.current };
      for (const frameId of segmentFrameIds) {
        delete nextDrafts[frameId];
      }
      draftTimingsRef.current = nextDrafts;
      setDraftTimings(nextDrafts);
      setResizeState(null);
    };

    window.addEventListener('pointermove', handlePointerMove);
    window.addEventListener('pointerup', handlePointerUp);

    return () => {
      window.removeEventListener('pointermove', handlePointerMove);
      window.removeEventListener('pointerup', handlePointerUp);
    };
  }, [resizeState, timelineFrames, persistFrameTimings]);

  const handleResizeStart = (
    event: React.PointerEvent,
    frameId: string,
    side: ResizeSide,
    segmentFrameIds?: string[],
  ) => {
    event.preventDefault();
    event.stopPropagation();
    dismissClipMenu();
    if (!currentProject || isObserver) return;
    let observation: EditObservation;
    try { observation = captureEditObservation(currentProject.id); }
    catch (error) {
      toast.error('Could not edit video trim', { description: error instanceof Error ? error.message : undefined });
      return;
    }
    setResizeState({
      observation,
      frameId,
      side,
      lastX: event.clientX,
      segmentFrameIds,
    });
  };

  const handleFileUpload = async (frameId: string, file: File) => {
    if (!currentProject) {
      return;
    }
    try {
      const result = await uploadFrameImage(currentProject.id, frameId, file);
      if (result.image_url) {
        updateFrameImage(result.frame_id, result.image_url, result.thumbnail_url);
      }
      showActionStatus('upload ✓');
      void refreshAfterMutation();
    } catch (error) {
      console.error('Failed to upload frame image:', error);
      toast.error('Frame upload failed', {
        description: error instanceof Error ? error.message : undefined,
      });
    }
  };

  const renderMediaContent = (frame: TimelineFrame, size: 'small' | 'large' = 'small', shouldMountMedia = true) => {
    const isLarge = size === 'large';
    const posterUrl = frame.thumbnailUrl || frame.imageUrl;

    switch (mediaView) {
      case 'prompt':
        return (
          <div className="timeline-frame-prompt">
            <TimelinePromptCopy value={humanizeEntityTags(frame.prompt, entityNames)} large={isLarge} />
          </div>
        );
      case 'video':
        if (!shouldMountMedia) {
          return (
            <div className="timeline-media-window-placeholder">
              <Play size={isLarge ? 18 : 14} />
              <span>Ready on scroll</span>
            </div>
          );
        }
        return frame.videoUrl ? (
          <div className="timeline-video-card">
            {/*
              preload="none" — Chromium's media stack allocates decoder
              state and fetches first-frame data on preload="metadata",
              which crashed the renderer on long timelines (71+ clips
              all mounted in the lazy-mount window saturated memory and
              tripped Page.click → Target crashed in Playwright; same
              symptom in production). The poster image already gives
              the user a still preview, and the actual playback surface
              is the modal opened by clipopen — that one stays
              preload="auto" further down so it loads instantly when
              the user clicks play.
            */}
            <video
              key={`${frame.id}-${frame.videoUrl}`}
              className="timeline-video-preview"
              src={frame.videoUrl}
              poster={posterUrl}
              preload="none"
              muted
              playsInline
            />
            <div className="timeline-video-sheen" />
            <button
              type="button"
              className="timeline-video-launch"
              onClick={(event) => {
                event.stopPropagation();
                openClipModal(frame.id);
              }}
              aria-label={`Play clip for frame ${frame.sequence}`}
            >
              <span className="timeline-video-launch-icon">
                <Play size={isLarge ? 13 : 10} fill="currentColor" />
              </span>
            </button>
          </div>
        ) : (
          <div className="timeline-video-missing">
            <span className="timeline-video-missing-icon">
              <Play size={isLarge ? 18 : 14} />
            </span>
            <span className="timeline-video-missing-label">Clip Pending</span>
          </div>
        );
      case 'image':
      default:
        if (!shouldMountMedia) {
          return (
            <div className="timeline-media-window-placeholder">
              <Image size={isLarge ? 22 : 16} />
              <span>Ready on scroll</span>
            </div>
          );
        }
        return (frame.thumbnailUrl || frame.imageUrl) ? (
          <MediaImage
            src={frame.thumbnailUrl || frame.imageUrl}
            alt={`Frame ${frame.sequence}`}
            loading="lazy"
            wrapperClassName="timeline-frame-media-wrapper"
            style={{ width: '100%', height: '100%' }}
          />
        ) : (
          <div
            style={{
              display: 'flex',
              flexDirection: 'column',
              alignItems: 'center',
              justifyContent: 'center',
              height: '100%',
              background: 'var(--bg-tertiary)',
              gap: '4px',
              cursor: 'pointer',
            }}
            onClick={(event) => {
              event.stopPropagation();
              setUploadTargetFrame(frame.id);
              fileInputRef.current?.click();
            }}
          >
            <Image size={isLarge ? 24 : 16} style={{ color: 'var(--text-muted)' }} />
            <span style={{ fontSize: isLarge ? '10px' : '8px', color: 'var(--text-muted)' }}>Click to upload</span>
          </div>
        );
    }
  };

  const renderFrame = (frame: TimelineFrame, index: number) => {
    const shouldMountMedia = index >= timelineMediaStart && index <= timelineMediaEnd;
    const isSelected = selectedFrameId === frame.id;
    const isMultiSelected = isItemSelected(frame.id);
    // Only render dialogues that have a caption chunk for THIS frame.
    // A dialogue linked to a reaction/listener frame returns `null`
    // from captionTextForFrame — we skip it here so the overlay
    // doesn't echo the same line on neighbouring frames.
    const rawFrameDialogues = getDialoguesForFrame(frame);
    const frameDialogues = rawFrameDialogues
      .map((dialogue) => ({ dialogue, caption: captionTextForFrame(frame, dialogue) }))
      .filter((pair): pair is { dialogue: DialogueBlock; caption: string } => Boolean(pair.caption));
    const hasDialogue = frameDialogues.length > 0;
    const timing = getFrameTiming(frame);
    const isResizing = resizeState?.frameId === frame.id && !resizeState.segmentFrameIds?.length;
    const frameWidth = Math.max(
      MIN_FRAME_WIDTH,
      Math.min(MAX_FRAME_WIDTH, Math.round(timing.duration * PX_PER_SECOND)),
    );
    const frameHeight = isTimelineExpanded ? EXPANDED_FRAME_HEIGHT : COMPACT_FRAME_HEIGHT;
    // Use the frame-specific caption chunk for font-sizing too — if the
    // line was split, only the on-screen chunk affects layout.
    const dialogueChars = frameDialogues.reduce(
      (total, { dialogue, caption }) =>
        total + `${dialogue.character}: ${caption}`.length,
      0,
    );
    const dialogueOverlayStyle: CSSProperties & Record<typeof TIMELINE_DIALOGUE_FONT_VAR, string> = {
      [TIMELINE_DIALOGUE_FONT_VAR]: `${getDialogueFontSize(frameWidth, frameHeight, dialogueChars, frameDialogues.length)}px`,
    };
    const shellStyle: CSSProperties = {
      width: `${frameWidth}px`,
      gridTemplateColumns: `minmax(0, ${frameWidth}px)`,
    };

    return (
      <div
        key={frame.id}
        className={`timeline-frame ${isTimelineExpanded ? 'expanded' : 'compact'}`}
        data-timeline-index={index}
        data-frame-id={frame.id}
      >
        <div className="timeline-frame-shell" style={shellStyle}>
          <div
            className={`timeline-frame-thumb ${isSelected ? 'selected' : ''} ${isTimelineExpanded ? 'expanded' : 'compact'} ${
              isResizing ? 'is-resizing' : ''
            }`}
            onClick={(event) => handleFrameClick(frame.id, event)}
            onContextMenu={(event) => handleFrameContextMenu(frame.id, event)}
            onDoubleClick={(event) => {
              event.preventDefault();
              event.stopPropagation();
              dismissClipMenu();
              setTimelineSelection(frame.id);
              if (mediaView === 'video') {
                openClipModal(frame.id);
              } else {
                openFrameLightbox(frame.id);
              }
            }}
            style={{
              position: 'relative',
              width: '100%',
              border: isMultiSelected
                ? '2px solid var(--success)'
                : hasDialogue
                  ? '2px solid rgba(101, 211, 255, 0.88)'
                  : undefined,
              boxShadow: isMultiSelected
                ? '0 0 8px var(--success)'
                : hasDialogue
                  ? '0 0 16px rgba(101, 211, 255, 0.18)'
                  : undefined,
            }}
          >
            {renderMediaContent(frame, isTimelineExpanded ? 'large' : 'small', shouldMountMedia)}

            <span className="timeline-frame-number">{frame.sequence}</span>

            {frame.qcStatus === 'running' ? (
              <div
                className="timeline-frame-qc-badge"
                data-testid={`timeline-frame-qc-${frame.id}`}
                title="Quality check in progress"
              >
                <span className="timeline-frame-qc-spinner" aria-hidden="true" />
                <span className="timeline-frame-qc-label">QC</span>
              </div>
            ) : null}

            {showDialogueOverlay && hasDialogue ? (
              <div
                className="timeline-dialogue-overlay"
                data-testid={`timeline-dialogue-overlay-${frame.id}`}
                style={dialogueOverlayStyle}
              >
                <div className="timeline-dialogue-stack">
                  {frameDialogues.map(({ dialogue, caption }) => (
                    <div key={`${frame.id}-${dialogue.id}`} className="timeline-dialogue-line">
                      <span className="timeline-dialogue-speaker">{dialogue.character}:</span>{' '}
                      <span className="timeline-dialogue-copy">{caption}</span>
                    </div>
                  ))}
                </div>
              </div>
            ) : null}

          </div>
        </div>

      </div>
    );
  };

  const persistHeroFrame = useCallback((beatSet: BeatFrameSet, frame: TimelineFrame) => {
    setTimelineSelection(frame.id);
    if (isObserver || !currentProject || beatSet.selectedFrameId === frame.id) return;
    let observation: EditObservation;
    try { observation = captureEditObservation(currentProject.id); }
    catch (error) {
      toast.error('Could not select timeline frame', { description: error instanceof Error ? error.message : undefined });
      return;
    }
    const existing = heroPersistTimersRef.current.get(beatSet.beatId);
    if (existing !== undefined) window.clearTimeout(existing);
    const timer = window.setTimeout(() => {
      heroPersistTimersRef.current.delete(beatSet.beatId);
      void (async () => {
        try {
          await API.timeline.selectHeroFrame(currentProject.id, beatSet.beatId, frame.id, observation);
          const snapshot = await API.workspace.get(currentProject.id);
          hydrateWorkspace(snapshot);
          showActionStatus(`Beat ${beatSet.sequence} frame selected`, 2200);
        } catch (error) {
          toast.error('Could not select timeline frame', {
            description: error instanceof Error ? error.message : undefined,
          });
        }
      })();
    }, 240);
    heroPersistTimersRef.current.set(beatSet.beatId, timer);
  }, [currentProject, hydrateWorkspace, isObserver, setTimelineSelection, showActionStatus]);

  const centerBeatFrame = useCallback((beatSet: BeatFrameSet, frame: TimelineFrame) => {
    if (frame.status === 'complete' && frame.imageUrl) persistHeroFrame(beatSet, frame);
  }, [persistHeroFrame]);

  const handleShotOptionChoose = useCallback((frameId: string) => {
    const beatSet = resolvedBeatFrameSets.find((candidate) => candidate.frames.some((frame) => frame.id === frameId));
    const frame = beatSet?.frames.find((candidate) => candidate.id === frameId);
    if (!beatSet || !frame) return;
    setClipMenu(null);
    centerBeatFrame(beatSet, frame);
  }, [centerBeatFrame, resolvedBeatFrameSets]);

  const clipMenuShotOptions = useMemo<ClipShotOption[]>(() => {
    if (!clipMenu || clipMenu.variant !== 'frame') return [];
    const beatSet = resolvedBeatFrameSets.find((candidate) => candidate.frames.some((frame) => frame.id === clipMenu.frameId));
    return (beatSet?.frames || []).map((frame) => ({
      id: frame.id,
      label: `Frame ${frame.sequence}`,
      imageUrl: frame.imageUrl,
      thumbnailUrl: frame.thumbnailUrl,
      status: frame.status,
      selected: frame.id === beatSet?.selectedFrameId,
    }));
  }, [clipMenu, resolvedBeatFrameSets]);

  useEffect(() => () => {
    heroPersistTimersRef.current.forEach((timer) => window.clearTimeout(timer));
    heroPersistTimersRef.current.clear();
  }, []);

  /* Legacy hover picker removed; shot options now live in the frame context menu.
  const renderBeatPicker = (beatSet: BeatFrameSet) => {
    const hero = beatSet.frames.find((frame) => frame.id === beatSet.selectedFrameId) || beatSet.frames[0];
    if (!hero) return null;
    const heroIndex = beatSet.frames.findIndex((frame) => frame.id === hero.id);
  const beatLabel = beatSet.sceneOrdinal && beatSet.beatOrdinal
      ? `Scene ${beatSet.sceneOrdinal} · Beat ${beatSet.beatOrdinal}`
      : `Beat ${beatSet.sequence}`;
    return (
      <section
        key={beatSet.beatId}
        className={`timeline-beat-slot ${beatSet.ready ? 'is-ready' : 'is-pending'}`}
        data-testid={`timeline-beat-${beatSet.beatId}`}
        data-beat-id={beatSet.beatId}
        onMouseEnter={(event) => openBeatRolodex(beatSet, event.currentTarget)}
        onMouseLeave={scheduleBeatRolodexClose}
        onFocusCapture={(event) => openBeatRolodex(beatSet, event.currentTarget)}
      >
        <header className="timeline-beat-slot-header">
          <span>{beatLabel}</span>
          <strong>{beatSet.readyFrameCount}/6</strong>
        </header>
        <div
          className="timeline-beat-stage"
          role="listbox"
          aria-label={`${beatLabel} timeline shot`}
          tabIndex={0}
          onKeyDown={(event) => {
            if (event.key !== 'ArrowUp' && event.key !== 'ArrowDown') return;
            event.preventDefault();
            const activeIndex = beatSet.frames.findIndex((frame) => frame.id === selectedFrameId);
            const anchor = activeIndex >= 0 ? activeIndex : heroIndex;
            const nextIndex = Math.max(0, Math.min(beatSet.frames.length - 1, anchor + (event.key === 'ArrowDown' ? 1 : -1)));
            const next = beatSet.frames[nextIndex];
            if (next) centerBeatFrame(beatSet, next);
          }}
        >
          <button
            type="button"
            role="option"
            aria-selected
            className={`timeline-beat-frame timeline-beat-main is-hero ${selectedFrameId === hero.id ? 'is-primary' : ''} ${hero.status === 'complete' && hero.imageUrl ? 'is-ready' : 'is-pending'}`.trim()}
            data-beat-frame-id={hero.id}
            data-frame-id={hero.id}
            data-timeline-index={timelineFrames.findIndex((item) => item.id === hero.id)}
            onClick={() => centerBeatFrame(beatSet, hero)}
            onDoubleClick={() => {
              if (hero.status === 'complete' && hero.imageUrl) openFrameLightbox(hero.id);
            }}
          >
            <span className="timeline-beat-frame-role">Frame {hero.sequence}</span>
            <span className="timeline-beat-frame-media">
              {renderMediaContent(hero, 'small', true)}
            </span>
            <span className="timeline-beat-frame-selected">Timeline</span>
          </button>
        </div>
      </section>
    );
  };

  const renderBeatRolodex = () => {
    if (!beatRolodexAnchor || typeof document === 'undefined') return null;
    const beatSet = resolvedBeatFrameSets.find((item) => item.beatId === beatRolodexAnchor.beatSetId);
    if (!beatSet) return null;
    const hero = beatSet.frames.find((frame) => frame.id === beatSet.selectedFrameId) || beatSet.frames[0];
    if (!hero) return null;
    const alternateFrames = beatSet.frames.filter((frame) => frame.id !== hero.id);
    if (alternateFrames.length === 0) return null;
    const beatLabel = beatSet.sceneOrdinal && beatSet.beatOrdinal
      ? `Scene ${beatSet.sceneOrdinal} Â· Beat ${beatSet.beatOrdinal}`
      : `Beat ${beatSet.sequence}`;

    return createPortal(
      <div
        className="timeline-beat-rolodex"
        role="group"
        aria-label={`Other shot options for ${beatLabel}`}
        style={{ left: beatRolodexAnchor.left, top: beatRolodexAnchor.top }}
        onMouseEnter={keepBeatRolodexOpen}
        onMouseLeave={scheduleBeatRolodexClose}
      >
        <div className="timeline-beat-rolodex-title">Shot options · roll to browse</div>
        <div className="timeline-beat-rolodex-wheel">
          {alternateFrames.map((frame, optionIndex) => {
            const timelineIndex = timelineFrames.findIndex((item) => item.id === frame.id);
            const isPrimary = selectedFrameId === frame.id;
            const isReady = frame.status === 'complete' && Boolean(frame.imageUrl);
            return (
              <button
                key={frame.id}
                type="button"
                role="option"
                aria-selected={isPrimary}
                className={`timeline-beat-frame timeline-beat-option ${isPrimary ? 'is-primary' : ''} ${isReady ? 'is-ready' : 'is-pending'}`.trim()}
                data-beat-frame-id={frame.id}
                data-frame-id={frame.id}
                data-timeline-index={timelineIndex}
                style={{ '--rolodex-index': optionIndex } as CSSProperties}
                onClick={() => centerBeatFrame(beatSet, frame)}
                onDoubleClick={() => {
                  if (isReady) openFrameLightbox(frame.id);
                }}
              >
                <span className="timeline-beat-frame-role">Frame {frame.sequence}</span>
                <span className="timeline-beat-frame-media">
                  {renderMediaContent(frame, 'small', true)}
                </span>
                <span className="timeline-beat-option-number">{optionIndex + 2}</span>
              </button>
            );
          })}
        </div>
      </div>,
      document.body,
    );
  };

  */

  const renderVideoClipSegment = (segment: VideoClipSegment, clipIndex: number) => {
    const isSelected = selectedFrameId ? segment.frameIds.includes(selectedFrameId) : false;
    const isMultiSelected = segment.frames.some((frame) => isItemSelected(frame.id));
    const shouldMountMedia =
      segment.endIndex >= timelineMediaStart
      && segment.startIndex <= timelineMediaEnd;
    const clipWidth = Math.max(
      MIN_VIDEO_SEGMENT_WIDTH,
      Math.min(MAX_VIDEO_SEGMENT_WIDTH, Math.round(Math.max(3, segment.duration) * PX_PER_SECOND)),
    );
    const segmentLabel = `#${clipIndex + 1}`;
    const segmentKind = segment.shape === 'bundle' ? 'Video Bundle' : 'Video Clip';
    const stillFrames = segment.frames
      .filter((frame) => frame.thumbnailUrl || frame.imageUrl)
      .slice(0, 5);
    const segmentFrameIds = segment.frames.map((frame) => frame.id);
    const isResizingSegment = resizeState?.segmentFrameIds?.some((frameId) => segmentFrameIds.includes(frameId)) ?? false;
    const resizeSide = isResizingSegment ? resizeState?.side : null;
    const segmentTimings = segment.frames.map((frame) => getFrameTiming(frame));
    const totalTrimStart = roundTiming(segmentTimings.reduce((total, timing) => total + timing.trimStart, 0));
    const totalTrimEnd = roundTiming(segmentTimings.reduce((total, timing) => total + timing.trimEnd, 0));
    const trimStartWidth = Math.min(clipWidth * 0.45, Math.max(0, totalTrimStart * PX_PER_SECOND));
    const trimEndWidth = Math.min(clipWidth * 0.45, Math.max(0, totalTrimEnd * PX_PER_SECOND));
    return (
      <div
        key={segment.id}
        className={`timeline-video-segment ${isTimelineExpanded ? 'expanded' : 'compact'} ${segment.shape} is-${segment.status}`}
        data-timeline-index={segment.startIndex}
        data-timeline-start={segment.startIndex}
        data-timeline-end={segment.endIndex}
        data-frame-id={segment.anchor.id}
        style={{
          width: `${clipWidth + TRIM_HANDLE_WIDTH * 2}px`,
          '--timeline-clip-index': clipIndex,
        } as CSSProperties}
      >
        <div
          className="timeline-video-segment-shell"
          style={{
            gridTemplateColumns: `${TRIM_HANDLE_WIDTH}px minmax(0, ${clipWidth}px) ${TRIM_HANDLE_WIDTH}px`,
          }}
        >
          <button
            type="button"
            className={`timeline-trim-handle timeline-trim-handle-left ${resizeSide === 'left' ? 'is-active' : ''}`}
            onPointerDown={(event) => handleResizeStart(event, segment.anchor.id, 'left', segmentFrameIds)}
            aria-label={`Trim ${segmentKind.toLowerCase()} ${segmentLabel} from the start`}
            title="Trim clip start"
          >
            <ChevronLeft size={14} />
          </button>
          <button
            type="button"
            className={`timeline-video-segment-card ${isSelected ? 'selected' : ''} ${isMultiSelected ? 'multi-selected' : ''} ${
              isResizingSegment ? 'is-resizing' : ''
            } ${activeClipSegment?.id === segment.id ? 'is-playing' : ''}`}
            onClick={() => {
              if (segment.videoUrl) {
                openClipModal(segment.anchor.id);
              } else {
                setTimelineSelection(segment.anchor.id);
              }
            }}
            onContextMenu={(event) => handleFrameContextMenu(segment.anchor.id, event, 'clip')}
            aria-label={segment.videoUrl
              ? `Play ${segmentKind.toLowerCase()} ${segmentLabel}`
              : `${segmentKind} ${segmentLabel} ${segment.status}`}
          >
            <div className="timeline-video-segment-media">
              {shouldMountMedia && segment.videoUrl && segment.posterUrl ? (
                <MediaImage
                  src={segment.posterUrl}
                  alt=""
                  loading="lazy"
                  wrapperClassName="timeline-video-segment-preview"
                  className="timeline-video-segment-preview-image"
                />
              ) : (
                <div className={`timeline-video-segment-preview timeline-media-window-placeholder is-${segment.status}`}>
                  <span className="timeline-video-placeholder-spinner" aria-hidden="true" />
                </div>
              )}
              {totalTrimStart > 0 ? (
                <div className="timeline-trim-overlay timeline-trim-overlay-left" style={{ width: `${trimStartWidth}px` }} />
              ) : null}
              {totalTrimEnd > 0 ? (
                <div className="timeline-trim-overlay timeline-trim-overlay-right" style={{ width: `${trimEndWidth}px` }} />
              ) : null}
              {(totalTrimStart > 0 || totalTrimEnd > 0 || isResizingSegment) ? (
                <div className="timeline-trim-meta">
                  <span className="timeline-trim-chip">In {totalTrimStart.toFixed(1)}s</span>
                  <span className="timeline-trim-chip">Out {totalTrimEnd.toFixed(1)}s</span>
                </div>
              ) : null}
              <div className="timeline-video-sheen" />
              {segment.videoUrl ? (
                <span className="timeline-video-segment-play">
                  <Play size={14} fill="currentColor" />
                </span>
              ) : null}
              {segment.dialogueWarning ? (
                <span
                  className="timeline-video-segment-warning"
                  title={`Dialogue did not fully verify: ${segment.dialogueWarning}. Re-roll this clip if the line matters.`}
                  aria-label="Dialogue verification warning"
                >
                  !
                </span>
              ) : null}
              <span className="timeline-video-segment-number">{segmentLabel}</span>
              {stillFrames.length > 1 ? (
                <div className="timeline-video-segment-stills" aria-hidden="true">
                  {stillFrames.map((frame) => (
                    <MediaImage
                      key={`${segment.id}-${frame.id}`}
                      src={frame.thumbnailUrl || frame.imageUrl}
                      alt=""
                      loading="lazy"
                      wrapperClassName="timeline-video-segment-still"
                    />
                  ))}
                </div>
              ) : null}
            </div>
          </button>
          <button
            type="button"
            className={`timeline-trim-handle timeline-trim-handle-right ${resizeSide === 'right' ? 'is-active' : ''}`}
            onPointerDown={(event) => handleResizeStart(event, segment.anchor.id, 'right', segmentFrameIds)}
            aria-label={`Trim ${segmentKind.toLowerCase()} ${segmentLabel} from the end`}
            title="Trim clip end"
          >
            <ChevronRight size={14} />
          </button>
        </div>
      </div>
    );
  };

  const minimapTotalWeight = timelineMinimapEntries.reduce((total, entry) => total + entry.weight, 0);
  const minimapSelectedWeight = selectedMinimapEntryIndex >= 0
    ? timelineMinimapEntries
        .slice(0, selectedMinimapEntryIndex)
        .reduce((total, entry) => total + entry.weight, 0)
      + (timelineMinimapEntries[selectedMinimapEntryIndex]?.weight ?? 0) / 2
    : 0;
  const minimapSelectedPercent = minimapTotalWeight > 0
    ? (minimapSelectedWeight / minimapTotalWeight) * 100
    : 0;
  const firstVisibleMinimapIndex = Math.max(0, timelineMinimapEntries.findIndex((entry) => entry.endIndex >= timelineMediaStart));
  const reversedVisibleMinimapIndex = [...timelineMinimapEntries]
    .reverse()
    .findIndex((entry) => entry.startIndex <= timelineMediaEnd);
  const lastVisibleMinimapIndex = Math.max(
    firstVisibleMinimapIndex,
    reversedVisibleMinimapIndex >= 0
      ? timelineMinimapEntries.length - 1 - reversedVisibleMinimapIndex
      : firstVisibleMinimapIndex,
  );
  const minimapWindowLeftWeight = timelineMinimapEntries
    .slice(0, firstVisibleMinimapIndex)
    .reduce((total, entry) => total + entry.weight, 0);
  const minimapWindowWeight = timelineMinimapEntries
    .slice(firstVisibleMinimapIndex, lastVisibleMinimapIndex + 1)
    .reduce((total, entry) => total + entry.weight, 0);
  const minimapWindowLeftPercent = minimapTotalWeight > 0
    ? (minimapWindowLeftWeight / minimapTotalWeight) * 100
    : 0;
  const minimapWindowWidthPercent = minimapTotalWeight > 0
    ? (minimapWindowWeight / minimapTotalWeight) * 100
    : 0;
  const minimapActiveEntry = timelineMinimapEntries[activeMinimapEntryIndex];
  const minimapStyle = {
    '--timeline-minimap-selected': `${minimapSelectedPercent}%`,
    '--timeline-minimap-window-left': `${minimapWindowLeftPercent}%`,
    '--timeline-minimap-window-width': `${minimapWindowWidthPercent}%`,
  } as CSSProperties;
  const timelineEdgeStyle = {
    '--timeline-edge-left-color': `rgba(101, 211, 255, ${edgeScrollState.direction === 'left' ? 0.08 + edgeScrollState.intensity * 0.24 : 0})`,
    '--timeline-edge-left-core': `rgba(57, 255, 20, ${edgeScrollState.direction === 'left' ? edgeScrollState.intensity * 0.16 : 0})`,
    '--timeline-edge-right-color': `rgba(101, 211, 255, ${edgeScrollState.direction === 'right' ? 0.08 + edgeScrollState.intensity * 0.24 : 0})`,
    '--timeline-edge-right-core': `rgba(57, 255, 20, ${edgeScrollState.direction === 'right' ? edgeScrollState.intensity * 0.16 : 0})`,
  } as CSSProperties;

  const activeClipLabel = activeClipSegment
    ? activeClipSegment.span > 1
      ? `Frames ${activeClipSegment.startSequence}-${activeClipSegment.endSequence}`
      : `Frame ${activeClipSegment.startSequence}`
    : activeClipFrame
      ? `Frame ${activeClipFrame.sequence}`
      : 'Frame';

  const clipSequence = sequenceProgress(
    videoClipSegments,
    activeTimelineClipIndex,
    clipPreviewClock.currentTime,
    clipPreviewClock.duration,
  );

  const clipModal = activeClipFrame?.videoUrl
    ? createPortal(
        <>
          <button
            type="button"
            className="timeline-clip-backdrop"
            style={{ bottom: `${timelineViewportHeight}px` }}
            onClick={closeClipModal}
            aria-label="Close clip preview"
          />
          <div
            className="timeline-clip-modal-shell"
            style={{ bottom: `${timelineViewportHeight + 18}px` }}
          >
            <div
              className="timeline-clip-modal"
              role="dialog"
              aria-modal="false"
              aria-label={`Clip preview for ${activeClipLabel.toLowerCase()}`}
              onClick={(event) => event.stopPropagation()}
            >
              <div className="timeline-clip-modal-header">
                <div className="timeline-clip-modal-controls">
                  <PlaybackModeToggle
                    compact
                    mode={videoPlaybackMode}
                    onChange={(mode: VideoPlaybackMode) => {
                      setVideoPlaybackMode(mode);
                      setClipSequenceFinished(false);
                    }}
                    testId="timeline-clip-playback-mode"
                  />
                  <RepeatToggle
                    compact
                    repeat={videoRepeat}
                    onChange={setVideoRepeat}
                    testId="timeline-clip-repeat"
                  />
                  <span className="timeline-clip-modal-status" data-testid="timeline-clip-status">
                    {clipWaitingForNext
                      ? 'Waiting for the next clip to render'
                      : clipSequenceFinished
                        ? 'Sequence finished'
                        : playbackModeLabel(videoPlaybackMode, videoRepeat)}
                  </span>
                </div>
                <h3>{activeTimelineClipIndex >= 0 ? `Clip ${activeTimelineClipIndex + 1} / ${videoClipSegments.length}` : activeClipLabel}</h3>
                <button
                  type="button"
                  className="timeline-clip-close-btn"
                  onClick={closeClipModal}
                  aria-label="Close clip preview"
                >
                  <X size={18} />
                </button>
              </div>
              <div className="timeline-clip-modal-stage">
                <button
                  type="button"
                  className="timeline-clip-nav-btn timeline-clip-nav-previous"
                  onClick={() => stepPlayableClip(-1)}
                  disabled={activePlayableIndex <= 0}
                  aria-label="Play previous clip"
                >
                  <ChevronLeft size={28} />
                </button>
                <DualClipPlayer
                  ref={clipPreviewPlayerRef}
                  current={{
                    src: activeClipFrame.videoUrl,
                    poster: activeClipSegment?.posterUrl || activeClipFrame.imageUrl,
                    startTime: activeClipSegment
                      ? getFrameTiming(activeClipSegment.frames[0] ?? activeClipFrame).trimStart
                      : getFrameTiming(activeClipFrame).trimStart,
                    endPadding: activeClipSegment
                      ? getFrameTiming(activeClipSegment.frames[activeClipSegment.frames.length - 1] ?? activeClipFrame).trimEnd
                      : getFrameTiming(activeClipFrame).trimEnd,
                  }}
                  next={nextClipSegment?.videoUrl ? {
                    src: nextClipSegment.videoUrl,
                    poster: nextClipSegment.posterUrl,
                    startTime: getFrameTiming(nextClipSegment.frames[0] ?? nextClipSegment.anchor).trimStart,
                    endPadding: getFrameTiming(
                      nextClipSegment.frames[nextClipSegment.frames.length - 1] ?? nextClipSegment.anchor,
                    ).trimEnd,
                  } : null}
                  clipKey={activeClipSegment?.id || activeClipFrame.id}
                  autoPlay={clipAutoplayArmed}
                  className="timeline-clip-player-stack"
                  playerClassName="timeline-clip-player"
                  onPlay={() => {
                    setClipPreviewPaused(false);
                    setClipWaitingForNext(false);
                  }}
                  onPause={() => setClipPreviewPaused(true)}
                  onEnded={handleClipEnded}
                  onTimeUpdate={handleClipTimeUpdate}
                  onAutoplayBlocked={() => {
                    setClipAutoplayArmed(false);
                    setClipPreviewPaused(true);
                  }}
                />
                {clipPreviewPaused ? (
                  <button
                    type="button"
                    className={`timeline-clip-glass-playhead ${clipSequenceFinished ? 'is-finished' : ''}`.trim()}
                    onClick={() => {
                      if (clipSequenceFinished) {
                        replaySequence();
                        return;
                      }
                      setClipAutoplayArmed(true);
                      clipPreviewPlayerRef.current?.play();
                    }}
                    aria-label={clipSequenceFinished ? 'Replay from the first clip' : `Resume ${activeClipLabel.toLowerCase()}`}
                    title={clipSequenceFinished ? 'Replay from the first clip' : 'Resume clip'}
                  >
                    <Play size={34} fill="currentColor" />
                  </button>
                ) : null}
                <button
                  type="button"
                  className="timeline-clip-nav-btn timeline-clip-nav-next"
                  onClick={() => stepPlayableClip(1)}
                  disabled={activePlayableIndex < 0 || activePlayableIndex >= playableClipSegments.length - 1}
                  aria-label="Play next clip"
                >
                  <ChevronRight size={28} />
                </button>
              </div>
              <div className="timeline-clip-transport" data-testid="timeline-clip-transport">
                <div className="timeline-clip-transport-buttons">
                  <button
                    type="button"
                    className="timeline-clip-transport-btn"
                    onClick={() => stepPlayableClip(-1)}
                    disabled={activePlayableIndex <= 0}
                    aria-label="Previous clip"
                    title="Previous clip (←)"
                  >
                    <SkipBack size={15} />
                  </button>
                  <button
                    type="button"
                    className="timeline-clip-transport-btn is-primary"
                    onClick={toggleClipPlayback}
                    aria-label={clipPreviewPaused ? 'Play' : 'Pause'}
                    title={clipPreviewPaused ? 'Play (space)' : 'Pause (space)'}
                  >
                    {clipPreviewPaused ? <Play size={16} fill="currentColor" /> : <Pause size={16} fill="currentColor" />}
                  </button>
                  <button
                    type="button"
                    className="timeline-clip-transport-btn"
                    onClick={() => stepPlayableClip(1)}
                    disabled={activePlayableIndex < 0 || activePlayableIndex >= playableClipSegments.length - 1}
                    aria-label="Next clip"
                    title="Next clip (→)"
                  >
                    <SkipForward size={15} />
                  </button>
                </div>
                <div className="timeline-clip-scrubber" role="group" aria-label="Clip sequence">
                  {videoClipSegments.map((segment, index) => {
                    const isActive = index === activeTimelineClipIndex;
                    const isDone = index < activeTimelineClipIndex;
                    return (
                      <button
                        key={segment.id}
                        type="button"
                        className={`timeline-clip-scrubber-segment ${isActive ? 'is-active' : ''} ${isDone ? 'is-done' : ''} ${segment.videoUrl ? '' : 'is-pending'}`.replace(/\s+/g, ' ').trim()}
                        style={{
                          '--segment-weight': Math.max(1, segment.duration || 1),
                          '--segment-progress': isActive ? `${Math.round(clipSequence.clipPercent * 100)}%` : isDone ? '100%' : '0%',
                        } as CSSProperties}
                        onClick={() => jumpToClip(segment.id)}
                        disabled={!segment.videoUrl}
                        aria-label={`Clip ${index + 1}${segment.videoUrl ? '' : ' (not rendered yet)'}`}
                        aria-current={isActive ? 'true' : undefined}
                        title={`Clip ${index + 1} · ${videoClipSegmentLabel(segment)}`}
                      >
                        <span className="timeline-clip-scrubber-fill" aria-hidden="true" />
                      </button>
                    );
                  })}
                </div>
                <span className="timeline-clip-clock">
                  {formatClock(clipSequence.elapsedSeconds)} / {formatClock(clipSequence.totalSeconds)}
                </span>
              </div>
            </div>
          </div>
        </>,
        document.body,
      )
    : null;

  return (
    <div
      ref={timelineBarRef}
      className={`timeline-bar ${activeClipFrame ? 'clip-modal-open' : ''} ${isTimelineCollapsed ? 'is-collapsed' : ''} ${isTimelineExpanded ? 'is-expanded' : ''}`.trim()}
      data-testid="timeline-bar"
      style={{
        height: timelineHeight,
        minHeight: timelineMinHeight,
        transition: 'height 0.3s ease',
      }}
    >
      <input
        ref={fileInputRef}
        type="file"
        accept="image/*"
        multiple
        style={{ display: 'none' }}
        onChange={(event) => {
          const files = event.target.files;
          if (!files || files.length === 0) {
            setUploadTargetFrame(null);
            setUploadGapContext(null);
            return;
          }
          if (uploadTargetFrame && files[0]) {
            void handleFileUpload(uploadTargetFrame, files[0]);
          } else if (uploadGapContext && currentProject) {
            void (async () => {
              const gapCtx = uploadGapContext;
              let lastFrameId: string | null = gapCtx.afterFrameId;
              let uploaded = 0;
              for (let i = 0; i < files.length; i++) {
                const file = files[i];
                if (!file) continue;
                try {
                  const result = await addFrame(currentProject.id, {
                    prompt: file.name,
                    after_frame_id: lastFrameId,
                    before_frame_id: i === 0 ? gapCtx.beforeFrameId : null,
                  });
                  await uploadFrameImage(currentProject.id, result.frame_id, file);
                  lastFrameId = result.frame_id;
                  uploaded++;
                } catch (err) {
                  showActionStatus(`upload failed at ${i + 1}/${files.length}: ${err instanceof Error ? err.message : String(err)}`);
                  break;
                }
              }
              if (uploaded > 0) {
                showActionStatus(`${uploaded} frame${uploaded > 1 ? 's' : ''} uploaded ✓`, 6000);
                void refreshAfterMutation();
              }
            })();
          }
          event.target.value = '';
          setUploadTargetFrame(null);
          setUploadGapContext(null);
        }}
      />

      {isTimelineCollapsed ? (
        <button
          type="button"
          className="timeline-restore-btn"
          aria-label="Expand timeline"
          title="Expand timeline"
          onClick={() => setIsTimelineCollapsed(false)}
        >
          <ChevronUp size={16} />
        </button>
      ) : (
      <div className="timeline-bar-header">
        <div className="timeline-bar-side timeline-bar-side-left" data-tour="timeline-overview">
          <button
            type="button"
            className="timeline-header-btn"
            aria-label="Collapse timeline"
            title="Fully minimize timeline"
            onClick={() => {
              closeClipModal();
              setIsTimelineCollapsed(true);
              setIsTimelineExpanded(false);
            }}
          >
            <ChevronDown size={14} />
          </button>
          <span className="timeline-bar-title">Timeline</span>
          {mediaView === 'video' && videoClipSegments.length > 0 ? (
            <PlaybackModeToggle
              compact
              mode={videoPlaybackMode}
              onChange={(mode: VideoPlaybackMode) => {
                setVideoPlaybackMode(mode);
                if (mode === 'playthrough') {
                  startVideoPlaythrough(selectedFrameId ?? undefined);
                }
              }}
              className="timeline-header-mode-toggle"
              testId="timeline-video-playthrough"
            />
          ) : null}
          <button
            type="button"
            className="timeline-header-btn timeline-tour-btn"
            data-testid="timeline-tour-launch"
            aria-label="Take the timeline tools tour"
            title="Tour the timeline media tools"
            onClick={() => {
              window.dispatchEvent(new CustomEvent('morpheus:start-timeline-tour'));
            }}
          >
            <HelpCircle size={14} />
          </button>
        </div>

        <div className="timeline-media-toggle" data-tour="timeline-media-toggle">
          <TimelineToolbar />
          {(['image', 'prompt', 'video'] as const).map((view) => (
            <button
              key={view}
              type="button"
              data-testid={`timeline-media-toggle-${view}`}
              onClick={() => setMediaView(view)}
              className={`timeline-media-pill ${mediaView === view ? 'active' : ''}`}
            >
              {view === 'image' && <Image size={12} />}
              {view === 'prompt' && <FileText size={12} />}
              {view === 'video' && <Play size={12} />}
              {view}
            </button>
          ))}
          <button
            type="button"
            data-testid="timeline-dialogue-toggle"
            onClick={() => setShowDialogueOverlay((current) => !current)}
            className={`timeline-media-pill ${showDialogueOverlay ? 'active' : ''}`}
          >
            <MessageSquare size={12} />
            Display Dialogue
          </button>
        </div>

        <div className="timeline-bar-side timeline-bar-side-right">
          {currentProject ? (
            <span className="timeline-notify-slot">
              <GateNotifyBell
                enabled={notifyEnabled}
                disabled={!notifyReady}
                onToggle={handleNotifyToggle}
              />
            </span>
          ) : null}
          {timelineFrames.length > 0 ? (
            <div
              className={`timeline-minimap is-${mediaView === 'video' ? 'video' : 'frames'} ${isTimelineCollapsed ? 'is-disabled' : ''}`}
              data-tour="timeline-minimap"
              role="slider"
              tabIndex={0}
              aria-label="Timeline minimap navigation"
              aria-valuemin={1}
              aria-valuemax={timelineMinimapEntries.length}
              aria-valuenow={activeMinimapEntryIndex + 1}
              aria-valuetext={minimapActiveEntry?.label ?? (mediaView === 'video' ? 'Clip' : 'Frame')}
              title={isTimelineCollapsed ? 'Expand timeline to use minimap navigation' : `Tap or click to select a timeline ${mediaView === 'video' ? 'clip' : 'frame'}`}
              style={minimapStyle}
              onPointerDown={handleMinimapPointerDown}
              onKeyDown={handleMinimapKeyDown}
            >
              <div className="timeline-minimap-track" aria-hidden="true">
                <span className="timeline-minimap-window" />
                {selectedMinimapEntryIndex >= 0 ? (
                  <span className="timeline-minimap-selected" />
                ) : null}
                {timelineMinimapEntries.map((entry) => {
                  return (
                    <span
                      key={entry.id}
                      className={[
                        'timeline-minimap-segment',
                        `status-${entry.status}`,
                        entry.hasMedia ? 'has-media' : 'is-empty',
                        entry.endIndex >= timelineMediaStart && entry.startIndex <= timelineMediaEnd ? 'in-media-range' : '',
                        entry.isSelected ? 'is-selected' : '',
                      ].filter(Boolean).join(' ')}
                      style={{ flexGrow: entry.weight }}
                    />
                  );
                })}
              </div>
              <span className="timeline-minimap-readout">
                #{activeMinimapEntryIndex + 1}
              </span>
            </div>
          ) : null}
        </div>
      </div>
      )}

      {isTimelineCollapsed ? null : (
        <div
          ref={timelineScrollRef}
          className={[
            'timeline-bar-content',
            edgeScrollState.direction === 'left' ? 'is-edge-scroll-left' : '',
            edgeScrollState.direction === 'right' ? 'is-edge-scroll-right' : '',
            isVerticalScrollLocked ? 'is-vertical-scroll-locked' : '',
          ].filter(Boolean).join(' ')}
          style={timelineEdgeStyle}
          onScroll={handleTimelineScroll}
          onPointerEnter={handleTimelineHoverMove}
          onPointerMoveCapture={handleTimelineHoverMove}
          onPointerLeave={stopEdgeHoverScroll}
          onMouseEnter={handleTimelineHoverMove}
          onMouseMoveCapture={handleTimelineHoverMove}
          onMouseLeave={stopEdgeHoverScroll}
        >
          <div
            ref={linearStripRef}
            className={`timeline-rail timeline-linear-strip ${mediaView === 'video' ? 'is-video-strip' : 'is-frame-strip'} ${timelineToolMode === 'gap' ? 'is-gap-tool' : ''}`}
            data-testid="timeline-linear-strip"
            data-tour="timeline-strip"
            data-tool-mode={timelineToolMode}
            onMouseMove={handleStripMouseMove}
            onMouseLeave={handleStripMouseLeave}
            onContextMenu={handleStripContextMenu}
          >
            {mediaView === 'video'
              ? (
                  videoClipSegments.length > 0
                    ? videoClipSegments.map((segment, clipIndex) => renderVideoClipSegment(segment, clipIndex))
                    : <div className="timeline-empty-slot">No generated clips yet</div>
                )
              // The image/prompt rail is the authored frame timeline, not the
              // one-hero-per-beat video curation. Filtering this list through
              // selectedFrameId hid 40 of 56 authored frames on the live test
              // project even though the workspace payload contained all 56.
              : timelineFrames.map((frame, index) => renderFrame(frame, index))}
            {timelineToolMode === 'gap' && gapSnap ? (
              <div
                className="timeline-gap-snap-line"
                data-testid="timeline-gap-snap-line"
                data-left-frame-id={gapSnap.leftFrameId ?? ''}
                data-right-frame-id={gapSnap.rightFrameId ?? ''}
                style={{ left: gapSnap.x }}
              />
            ) : null}
          </div>
        </div>
      )}
      {clipModal}
      <MediaLightbox
        items={timelineLightboxItems}
        startIndex={timelineLightboxIndex}
        isOpen={timelineLightboxOpen}
        onClose={() => setTimelineLightboxOpen(false)}
      />
      {clipMenu ? (
        <ClipContextMenu
          position={{ x: clipMenu.x, y: clipMenu.y }}
          frameId={clipMenu.frameId}
          hasRevisions={hasClipMenuRevisions}
          variant={clipMenu.variant}
          canTransitionAfter={Boolean(clipMenuVideoContext?.nextClipFrameId)}
          shotOptions={clipMenuShotOptions}
          onShotChoose={handleShotOptionChoose}
          onChoose={handleClipMenuChoose}
          onDismiss={dismissClipMenu}
        />
      ) : null}
      {gapMenu ? (
        <GapContextMenu
          position={{ x: gapMenu.x, y: gapMenu.y }}
          leftFrameId={gapMenu.leftFrameId}
          rightFrameId={gapMenu.rightFrameId}
          onChoose={handleGapMenuChoose}
          onDismiss={dismissGapMenu}
        />
      ) : null}
      {editModalFrameId && projectId ? (
        <EditMediaModal
          projectId={projectId}
          frameId={editModalFrameId}
          thumbnailUrl={editModalThumb}
          mode="edit"
          onSuccess={(result) => {
            setEditModalFrameId(null);
            if (result.image_url) {
              updateFrameImage(result.frame_id, result.image_url, result.thumbnail_url);
            }
            showActionStatus('edit ✓');
            void refreshAfterMutation();
          }}
          onClose={() => setEditModalFrameId(null)}
        />
      ) : null}
      {regenerateModalFrameId && projectId ? (
        <EditMediaModal
          projectId={projectId}
          frameId={regenerateModalFrameId}
          thumbnailUrl={regenerateModalThumb}
          mode="regenerate"
          initialPrompt={regenerateModalFrame?.prompt ?? ''}
          onSuccess={(result) => {
            setRegenerateModalFrameId(null);
            if (result.image_url) {
              updateFrameImage(result.frame_id, result.image_url, result.thumbnail_url);
            }
            showActionStatus('regenerate ✓');
            void refreshAfterMutation();
          }}
          onClose={() => setRegenerateModalFrameId(null)}
        />
      ) : null}
      {extendModalFrameId && projectId ? (
        <ExtendClipModal
          projectId={projectId}
          frameId={extendModalFrameId}
          onSuccess={(_commit, added) => {
            setExtendModalFrameId(null);
            showActionStatus(`extend ✓ +${added}s`, 5000);
            void refreshAfterMutation();
          }}
          onClose={() => setExtendModalFrameId(null)}
        />
      ) : null}
      {transitionModal && projectId ? (
        <TransitionClipsModal
          projectId={projectId}
          leftFrameId={transitionModal.leftFrameId}
          rightFrameId={transitionModal.rightFrameId}
          onSuccess={(outputRel) => {
            setTransitionModal(null);
            showActionStatus(`transition ✓ → ${outputRel}`, 6000);
          }}
          onClose={() => setTransitionModal(null)}
        />
      ) : null}
      {historyFrameId && projectId ? (
        <RevertHistoryMenu
          projectId={projectId}
          frameId={historyFrameId}
          onRestored={(idx) => {
            setHistoryFrameId(null);
            showActionStatus(`restored rev_${idx} ✓`, 5000);
            void refreshAfterMutation();
          }}
          onClose={() => setHistoryFrameId(null)}
        />
      ) : null}
      {addFrameModal && projectId ? (
        <AddFrameModal
          projectId={projectId}
          afterFrameId={addFrameModal.afterFrameId}
          beforeFrameId={addFrameModal.beforeFrameId}
          onSuccess={(res) => {
            setAddFrameModal(null);
            if (res.inserted_in_manifest) {
              showActionStatus(`frame ✓ ${res.frame_id} @ seq ${res.sequence_index}`, 6000);
              void refreshAfterMutation();
            } else {
              showActionStatus(`frame ✓ ${res.frame_id} (file only — manifest splice failed)`, 6000);
            }
          }}
          onClose={() => setAddFrameModal(null)}
        />
      ) : null}
      {actionStatus ? (
        <div className="timeline-action-status" data-testid="timeline-action-status">
          {actionStatus}
        </div>
      ) : null}
    </div>
  );
}
