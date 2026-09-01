import type { TimelineFrame } from '../types';

const MIN_DURATION = 2;
const MAX_DURATION = 15;

export interface ClipFrameTiming {
  duration: number;
  trimStart: number;
  trimEnd: number;
}

export interface VideoClipSegment {
  id: string;
  frames: TimelineFrame[];
  anchor: TimelineFrame;
  frameIds: string[];
  startIndex: number;
  endIndex: number;
  startSequence: number;
  endSequence: number;
  span: number;
  duration: number;
  videoUrl: string;
  status: 'queued' | 'generating' | 'ready' | 'failed';
  posterUrl?: string;
  shape: 'single' | 'bundle';
  /** Set when the clip was delivered but its spoken line did not verify. */
  dialogueWarning?: string;
}

export function roundClipTiming(value: number): number {
  return Math.round(value * 10) / 10;
}

export function clampClipDuration(value: number): number {
  return roundClipTiming(Math.max(MIN_DURATION, Math.min(MAX_DURATION, value)));
}

export function defaultClipFrameTiming(frame: TimelineFrame): ClipFrameTiming {
  return {
    duration: clampClipDuration(frame.duration ?? 5),
    trimStart: roundClipTiming(Math.max(0, frame.trimStart ?? 0)),
    trimEnd: roundClipTiming(Math.max(0, frame.trimEnd ?? 0)),
  };
}

function mediaStem(value: string | null | undefined): string {
  const raw = String(value || '').replace(/\\/g, '/').split('?')[0];
  if (!raw) {
    return '';
  }
  const base = raw.split('/').pop() || raw;
  return base.replace(/\.[^.]+$/, '');
}

export function videoClipKeyForFrame(frame: TimelineFrame): string | null {
  if (frame.videoPushId) {
    return frame.videoPushId;
  }
  if (frame.videoPushFrameIds && frame.videoPushFrameIds.length > 0) {
    return `bundle:${frame.videoPushFrameIds.join(',')}`;
  }
  if (!frame.videoUrl && !frame.videoPath) {
    // Once the authored graph details exist, the 1:1 planner contract means
    // this frame is already a future clip even if the paid clip planner or
    // renderer has not stamped a videoPushId yet. Materialise its queued card
    // now so the timeline does not jump from empty to a batch of media later.
    const hasGraphDetails = Boolean(
      String(frame.prompt || '').trim()
      || (frame.storyAtom && Object.keys(frame.storyAtom).length > 0),
    );
    return hasGraphDetails ? `planned:${frame.id}` : null;
  }
  const stem = mediaStem(frame.videoPath) || mediaStem(frame.videoUrl);
  if (!stem) {
    return frame.videoUrl || frame.id;
  }
  // Frame-row aliases (`video/clips/frame_scene_0001_0001.mp4`) are the same
  // generated take as `clip_scene_0001_0001`. Treat them as one clip so
  // play-through does not replay the same audio.
  return stem.replace(/^frame_scene_/, 'clip_scene_').replace(/^video_frame_scene_/, 'clip_scene_');
}

export function clipPosterUrl(frame: TimelineFrame | null | undefined): string | undefined {
  if (!frame) {
    return undefined;
  }
  return frame.thumbnailUrl || frame.imageUrl || undefined;
}

export function videoClipSegmentLabel(segment: Pick<VideoClipSegment, 'span' | 'startSequence' | 'endSequence'>): string {
  return segment.span > 1
    ? `Frames ${segment.startSequence}-${segment.endSequence}`
    : `Frame ${segment.startSequence}`;
}

export function buildVideoClipSegments(
  frames: TimelineFrame[],
  getTiming: (frame: TimelineFrame) => ClipFrameTiming = defaultClipFrameTiming,
): VideoClipSegment[] {
  const segments: VideoClipSegment[] = [];
  let cursor = 0;

  while (cursor < frames.length) {
    const key = videoClipKeyForFrame(frames[cursor]);
    if (!key) {
      cursor += 1;
      continue;
    }

    let end = cursor + 1;
    while (end < frames.length && videoClipKeyForFrame(frames[end]) === key) {
      end += 1;
    }

    const segmentFrames = frames.slice(cursor, end);
    const anchor = segmentFrames[0];
    const segmentFrameIds = Array.from(new Set([
      ...(anchor.videoPushFrameIds ?? []),
      ...segmentFrames.map((frame) => frame.id),
    ]));
    // The authored clip package owns clip duration. Frame duration is a
    // storyboard fallback and historically defaults to 5s, so summing it
    // first made every 1:1 clip appear five seconds long even when Story Atom
    // requested 2..10s and the provider/billing path used that exact value.
    const duration = roundClipTiming(
      anchor.videoPushDuration
        || segmentFrames.reduce((total, frame) => total + getTiming(frame).duration, 0)
        || anchor.duration
        || 0,
    );
    const startSequence = anchor.videoPushStartSequence ?? anchor.sequence;
    const endSequence = anchor.videoPushEndSequence ?? segmentFrames[segmentFrames.length - 1].sequence;
    const span = Math.max(anchor.videoPushSpan ?? segmentFrames.length, segmentFrameIds.length, 1);

    segments.push({
      id: anchor.videoPushId || key || `${anchor.id}-${cursor}`,
      frames: segmentFrames,
      anchor,
      frameIds: segmentFrameIds,
      startIndex: cursor,
      endIndex: end - 1,
      startSequence,
      endSequence,
      span,
      duration,
      videoUrl: anchor.videoUrl || '',
      status: anchor.videoUrl
        ? 'ready'
        : anchor.videoGenerationStatus === 'failed'
          ? 'failed'
          : anchor.videoGenerationStatus === 'rendering'
            ? 'generating'
            : 'queued',
      posterUrl: clipPosterUrl(anchor) || clipPosterUrl(segmentFrames.find((frame) => clipPosterUrl(frame))),
      shape: span > 1 || anchor.videoShape === 'bundle' ? 'bundle' : 'single',
      ...(anchor.videoUrl && anchor.videoDialogueWarning
        ? { dialogueWarning: anchor.videoDialogueWarning }
        : {}),
    });

    cursor = end;
  }

  return segments;
}

export function playableVideoClipSegments(segments: VideoClipSegment[]): VideoClipSegment[] {
  return segments.filter((segment) => Boolean(segment.videoUrl));
}

export function videoClipProgressLabel(segments: VideoClipSegment[], duration: number): string {
  const counts = segments.reduce<Record<VideoClipSegment['status'], number>>(
    (current, segment) => ({ ...current, [segment.status]: current[segment.status] + 1 }),
    { queued: 0, generating: 0, ready: 0, failed: 0 },
  );
  const status = (['ready', 'generating', 'queued', 'failed'] as const)
    .filter((key) => counts[key] > 0)
    .map((key) => `${counts[key]} ${key}`)
    .join(' · ');
  return `${segments.length} clips${status ? ` · ${status}` : ''} · ${duration.toFixed(1)}s`;
}

export function segmentForFrame(
  segments: VideoClipSegment[],
  frameId: string | null | undefined,
): VideoClipSegment | null {
  if (!frameId) {
    return null;
  }
  return segments.find((segment) => (
    segment.anchor.id === frameId
    || segment.frameIds.includes(frameId)
    || segment.frames.some((frame) => frame.id === frameId)
  )) ?? null;
}

export function isolateClipAnchors(
  segments: VideoClipSegment[],
  selectedFrameIds: Set<string>,
): TimelineFrame[] {
  if (selectedFrameIds.size === 0) {
    return [];
  }
  return segments
    .filter((segment) => (
      selectedFrameIds.has(segment.anchor.id)
      || segment.frameIds.some((frameId) => selectedFrameIds.has(frameId))
      || segment.frames.some((frame) => selectedFrameIds.has(frame.id))
    ))
    .map((segment) => segment.anchor);
}

export function queueIndexForFrame(
  queue: TimelineFrame[],
  segments: VideoClipSegment[],
  frameId: string | null | undefined,
): number {
  const segment = segmentForFrame(segments, frameId);
  const targetId = segment?.anchor.id ?? frameId;
  if (!targetId) {
    return -1;
  }
  return queue.findIndex((frame) => frame.id === targetId);
}
