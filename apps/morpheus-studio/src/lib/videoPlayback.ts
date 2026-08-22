/** Start the next clip this far before the current file reports ended. */
export const CLIP_HANDOFF_LEAD_SECONDS = 0.12;

export function remainingClipTime(currentTime: number, duration: number): number {
  if (!Number.isFinite(currentTime) || !Number.isFinite(duration) || duration <= 0) {
    return Number.POSITIVE_INFINITY;
  }
  return Math.max(0, duration - currentTime);
}

export function shouldHandoffToNextClip(
  currentTime: number,
  duration: number,
  leadSeconds: number = CLIP_HANDOFF_LEAD_SECONDS,
): boolean {
  return remainingClipTime(currentTime, duration) <= leadSeconds;
}

export function nextPlaybackIndex(currentIndex: number, queueLength: number): number | null {
  if (currentIndex < 0 || currentIndex >= queueLength - 1) {
    return null;
  }
  return currentIndex + 1;
}
