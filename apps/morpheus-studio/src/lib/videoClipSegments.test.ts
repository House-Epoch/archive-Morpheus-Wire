import { describe, expect, it } from 'vitest';

import type { TimelineFrame } from '../types';
import {
  buildVideoClipSegments,
  isolateClipAnchors,
  playableVideoClipSegments,
  queueIndexForFrame,
  videoClipProgressLabel,
  videoClipKeyForFrame,
  videoClipSegmentLabel,
} from './videoClipSegments';

function frame(partial: Partial<TimelineFrame> & Pick<TimelineFrame, 'id' | 'sequence'>): TimelineFrame {
  return {
    storyboardId: 'sb',
    prompt: '',
    status: 'complete',
    duration: 5,
    ...partial,
  };
}

const live1753Frames: TimelineFrame[] = [
  frame({
    id: 'frame_scene_0001_0001',
    sequence: 1,
    videoUrl: 'https://cdn.example/clip_scene_0001_0001.mp4',
    videoPath: 'video/clips/clip_scene_0001_0001.mp4',
    videoPushId: 'vpush_1_clip_scene_0001_0001',
    videoPushFrameIds: ['frame_scene_0001_0001', 'frame_scene_0001_0002', 'frame_scene_0001_0003'],
    videoPushStartSequence: 1,
    videoPushEndSequence: 3,
    videoPushSpan: 3,
    videoShape: 'bundle',
    imageUrl: 'https://cdn.example/still_0001.webp',
    thumbnailUrl: 'https://cdn.example/thumb_0001.webp',
  }),
  frame({
    id: 'frame_scene_0001_0002',
    sequence: 2,
    videoUrl: 'https://cdn.example/clip_scene_0001_0001.mp4',
    videoPath: 'video/clips/clip_scene_0001_0001.mp4',
    videoPushId: 'vpush_1_clip_scene_0001_0001',
    videoPushFrameIds: ['frame_scene_0001_0001', 'frame_scene_0001_0002', 'frame_scene_0001_0003'],
    videoPushStartSequence: 1,
    videoPushEndSequence: 3,
    videoPushSpan: 3,
    videoShape: 'bundle',
    imageUrl: 'https://cdn.example/still_0002.webp',
  }),
  frame({
    id: 'frame_scene_0001_0003',
    sequence: 3,
    videoUrl: 'https://cdn.example/clip_scene_0001_0001.mp4',
    videoPath: 'video/clips/clip_scene_0001_0001.mp4',
    videoPushId: 'vpush_1_clip_scene_0001_0001',
    videoPushFrameIds: ['frame_scene_0001_0001', 'frame_scene_0001_0002', 'frame_scene_0001_0003'],
    videoPushStartSequence: 1,
    videoPushEndSequence: 3,
    videoPushSpan: 3,
    videoShape: 'bundle',
    imageUrl: 'https://cdn.example/still_0003.webp',
  }),
  frame({
    id: 'frame_scene_0002_0001',
    sequence: 4,
    videoUrl: 'https://cdn.example/clip_scene_0002_0001.mp4',
    videoPath: 'video/clips/clip_scene_0002_0001.mp4',
    videoPushId: 'vpush_4_clip_scene_0002_0001',
    videoPushFrameIds: ['frame_scene_0002_0001', 'frame_scene_0002_0002'],
    videoPushStartSequence: 4,
    videoPushEndSequence: 5,
    videoPushSpan: 2,
    videoShape: 'bundle',
    imageUrl: 'https://cdn.example/still_0004.webp',
  }),
  frame({
    id: 'frame_scene_0002_0002',
    sequence: 5,
    videoUrl: 'https://cdn.example/clip_scene_0002_0001.mp4',
    videoPath: 'video/clips/clip_scene_0002_0001.mp4',
    videoPushId: 'vpush_4_clip_scene_0002_0001',
    videoPushFrameIds: ['frame_scene_0002_0001', 'frame_scene_0002_0002'],
    videoPushStartSequence: 4,
    videoPushEndSequence: 5,
    videoPushSpan: 2,
    videoShape: 'bundle',
    imageUrl: 'https://cdn.example/still_0005.webp',
  }),
];

describe('videoClipSegments', () => {
  it('groups consecutive stills that share one generated clip', () => {
    const segments = buildVideoClipSegments(live1753Frames);

    expect(segments).toHaveLength(2);
    expect(segments[0].id).toBe('vpush_1_clip_scene_0001_0001');
    expect(segments[0].anchor.id).toBe('frame_scene_0001_0001');
    expect(segments[0].frames.map((item) => item.id)).toEqual([
      'frame_scene_0001_0001',
      'frame_scene_0001_0002',
      'frame_scene_0001_0003',
    ]);
    expect(segments[0].span).toBe(3);
    expect(segments[0].duration).toBe(15);
    expect(segments[0].posterUrl).toBe('https://cdn.example/thumb_0001.webp');
    expect(videoClipSegmentLabel(segments[0])).toBe('Frames 1-3');

    expect(segments[1].id).toBe('vpush_4_clip_scene_0002_0001');
    expect(segments[1].anchor.id).toBe('frame_scene_0002_0001');
    expect(segments[1].frames).toHaveLength(2);
    expect(videoClipSegmentLabel(segments[1])).toBe('Frames 4-5');
  });

  it('keeps playthrough and isolate queues at one entry per clip', () => {
    const segments = buildVideoClipSegments(live1753Frames);
    const playthrough = segments.map((segment) => segment.anchor);
    const isolated = isolateClipAnchors(
      segments,
      new Set(['frame_scene_0001_0002', 'frame_scene_0001_0003', 'frame_scene_0002_0002']),
    );

    expect(playthrough.map((item) => item.id)).toEqual([
      'frame_scene_0001_0001',
      'frame_scene_0002_0001',
    ]);
    expect(isolated.map((item) => item.id)).toEqual([
      'frame_scene_0001_0001',
      'frame_scene_0002_0001',
    ]);
    expect(queueIndexForFrame(playthrough, segments, 'frame_scene_0001_0003')).toBe(0);
    expect(queueIndexForFrame(playthrough, segments, 'frame_scene_0002_0002')).toBe(1);
  });

  it('keeps pending clips visible while excluding them from playback', () => {
    const segments = buildVideoClipSegments([
      live1753Frames[0],
      frame({
        id: 'frame_scene_0001_0004',
        sequence: 4,
        videoPushId: 'planned_clip',
        videoGenerationStatus: 'rendering',
      }),
      live1753Frames[3],
    ]);

    expect(segments.map((segment) => segment.status)).toEqual(['ready', 'generating', 'ready']);
    expect(playableVideoClipSegments(segments).map((segment) => segment.anchor.id)).toEqual([
      'frame_scene_0001_0001',
      'frame_scene_0002_0001',
    ]);
    expect(videoClipProgressLabel(segments, 15)).toBe('3 clips · 2 ready · 1 generating · 15.0s');
  });

  it('collapses frame-row aliases onto the same clip as clip_scene paths', () => {
    const frames = [
      frame({
        id: 'frame_scene_0001_0001',
        sequence: 1,
        videoUrl: 'https://cdn.example/clip_scene_0001_0001.mp4',
        videoPath: 'video/clips/clip_scene_0001_0001.mp4',
      }),
      frame({
        id: 'frame_scene_0001_0002',
        sequence: 2,
        videoUrl: 'https://cdn.example/frame_scene_0001_0001.mp4',
        videoPath: 'video/clips/frame_scene_0001_0001.mp4',
      }),
      frame({
        id: 'frame_scene_0002_0001',
        sequence: 3,
        videoUrl: 'https://cdn.example/clip_scene_0002_0001.mp4',
        videoPath: 'video/clips/clip_scene_0002_0001.mp4',
      }),
    ];

    expect(videoClipKeyForFrame(frames[0])).toBe('clip_scene_0001_0001');
    expect(videoClipKeyForFrame(frames[1])).toBe('clip_scene_0001_0001');
    const segments = buildVideoClipSegments(frames);
    expect(segments).toHaveLength(2);
    expect(segments[0].frames.map((item) => item.id)).toEqual([
      'frame_scene_0001_0001',
      'frame_scene_0001_0002',
    ]);
    expect(segments[1].anchor.id).toBe('frame_scene_0002_0001');
  });

  it('skips stills without video and treats a missing clip key as no clip', () => {
    const frames = [
      frame({ id: 'still_only', sequence: 1, imageUrl: 'https://cdn.example/still.webp' }),
      frame({
        id: 'clip_a',
        sequence: 2,
        videoUrl: 'https://cdn.example/a.mp4',
        videoPath: 'video/clips/a.mp4',
      }),
      frame({
        id: 'clip_b',
        sequence: 3,
        videoUrl: 'https://cdn.example/b.mp4',
        videoPath: 'video/clips/b.mp4',
      }),
    ];

    expect(videoClipKeyForFrame(frames[0])).toBeNull();
    const segments = buildVideoClipSegments(frames);
    expect(segments).toHaveLength(2);
    expect(segments.map((segment) => segment.anchor.id)).toEqual(['clip_a', 'clip_b']);
    expect(segments[0].shape).toBe('single');
  });

  it('keeps planned clips as queued or generating placeholders before media arrives', () => {
    const segments = buildVideoClipSegments([
      frame({
        id: 'planned_a',
        sequence: 1,
        videoPushId: 'clip_planned',
        videoPushFrameIds: ['planned_a', 'planned_b'],
        videoGenerationStatus: 'rendering',
      }),
      frame({
        id: 'planned_b',
        sequence: 2,
        videoPushId: 'clip_planned',
        videoPushFrameIds: ['planned_a', 'planned_b'],
        videoGenerationStatus: 'rendering',
      }),
    ]);

    expect(segments).toHaveLength(1);
    expect(segments[0].id).toBe('clip_planned');
    expect(segments[0].videoUrl).toBe('');
    expect(segments[0].status).toBe('generating');
    expect(segments[0].span).toBe(2);
  });

  it('materialises one queued clip per authored graph frame before clip planning', () => {
    const segments = buildVideoClipSegments([
      frame({ id: 'planned_a', sequence: 1, prompt: 'Wide studio arrival.' }),
      frame({ id: 'planned_b', sequence: 2, storyAtom: { video_prompt: 'Dolly toward the console.' } }),
    ]);

    expect(segments.map((segment) => segment.id)).toEqual(['planned:planned_a', 'planned:planned_b']);
    expect(segments.map((segment) => segment.status)).toEqual(['queued', 'queued']);
  });

  it('uses the authored clip duration instead of the five-second frame default', () => {
    const segments = buildVideoClipSegments([
      frame({
        id: 'frame_scene_0001_0001',
        sequence: 1,
        duration: 5,
        videoPushId: 'clip_scene_0001_0001',
        videoPushDuration: 2,
      }),
    ]);

    expect(segments[0].duration).toBe(2);
  });
});

describe('dialogue verification warning', () => {
  it('carries the advisory Whisper verdict onto a delivered clip segment', () => {
    const frames: TimelineFrame[] = [
      frame({
        id: 'frame_a',
        sequence: 1,
        videoUrl: 'https://cdn.example/clip_a.mp4',
        videoPath: 'video/clips/clip_a.mp4',
        videoDialogueStatus: 'dialogue_incomplete',
        videoDialogueWarning: 'no_transcript_progress: needs_extension',
      }),
      frame({
        id: 'frame_b',
        sequence: 2,
        videoUrl: 'https://cdn.example/clip_b.mp4',
        videoPath: 'video/clips/clip_b.mp4',
      }),
      frame({
        id: 'frame_c',
        sequence: 3,
        videoPath: 'video/clips/clip_c.mp4',
        videoGenerationStatus: 'rendering',
        videoDialogueWarning: 'stale warning without a clip',
      }),
    ];

    const segments = buildVideoClipSegments(frames);

    expect(segments.map((segment) => segment.status)).toEqual(['ready', 'ready', 'generating']);
    expect(segments[0].dialogueWarning).toBe('no_transcript_progress: needs_extension');
    expect(segments[1].dialogueWarning).toBeUndefined();
    // A warning only means something on a delivered clip.
    expect(segments[2].dialogueWarning).toBeUndefined();
  });
});
