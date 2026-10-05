import type { BeatFrameSet, TimelineFrame } from '../types';

export function resolveEffectiveBeatFrameSets(
  beatFrameSets?: BeatFrameSet[] | null,
  timelineFrames?: TimelineFrame[] | null
): BeatFrameSet[] {
  if (beatFrameSets && beatFrameSets.length > 0) return beatFrameSets;
  if (!timelineFrames || timelineFrames.length === 0) return [];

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
    const selected =
      frames.find((frame) => frame.isHero) ||
      frames.find((frame) => frame.status === 'complete' && frame.imageUrl) ||
      frames[0];
    const readyFrameCount = frames.filter(
      (frame) => frame.status === 'complete' && Boolean(frame.imageUrl)
    ).length;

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
}

export function areTimelineFramesReady(
  beatFrameSets?: BeatFrameSet[] | null,
  timelineFrames?: TimelineFrame[] | null,
  isComicProject?: boolean
): boolean {
  if (isComicProject) return true;
  const effective = resolveEffectiveBeatFrameSets(beatFrameSets, timelineFrames);
  return effective.length > 0 && effective.every((beatSet) => beatSet.ready && Boolean(beatSet.selectedFrameId));
}
