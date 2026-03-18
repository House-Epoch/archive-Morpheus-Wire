/**
 * AudioTrack — Dialogue audio lane rendered above the image filmstrip.
 *
 * Each card (beat) gets a horizontal slot matching the clip width below.
 * Within that slot, dialogue audio segments are rendered as colored blocks
 * proportional to their duration. Clicking a segment plays its audio.
 *
 * The track auto-loads audio segments for all visible point IDs on mount
 * and after batch generation.
 */

import { useEffect, useState, useRef, useCallback, useMemo } from 'react';
import { useLucidboard } from '../../lib/lucidboard-store';
import type { AudioSegment } from '../../lib/lucidboard-store';
import { getAudioSegmentsForPoints } from '../../lib/api';
import { PX_PER_SECOND, MIN_CLIP_WIDTH, parseDurationSeconds } from './timeline-card';
import { Volume2, VolumeX } from 'lucide-react';

// Speaker colors — cycle through these for different characters
const SPEAKER_COLORS = [
  'bg-purple-500/60',
  'bg-cyan-500/60',
  'bg-amber-500/60',
  'bg-green-500/60',
  'bg-pink-500/60',
  'bg-blue-500/60',
  'bg-red-500/60',
  'bg-teal-500/60',
];

export function AudioTrack() {
  const {
    lucidboardCards,
    getAudioSegments,
    setAudioSegments,
    timelineScrollRef,
    timelineZoom: zoom,
  } = useLucidboard();
  const scrollRef = timelineScrollRef;

  const trackScrollRef = useRef<HTMLDivElement>(null);
  const [loaded, setLoaded] = useState(false);
  const [playingSegId, setPlayingSegId] = useState<string | null>(null);
  const audioElRef = useRef<HTMLAudioElement | null>(null);

  // Map pointIds from cards
  const pointIds = useMemo(
    () => [...new Set(lucidboardCards.map(c => c.pointId))],
    [lucidboardCards]
  );

  // Load audio segments on mount
  useEffect(() => {
    if (pointIds.length === 0) return;
    let cancelled = false;

    getAudioSegmentsForPoints(pointIds)
      .then(segments => {
        if (cancelled) return;
        // Group by pointId
        const grouped: Record<string, AudioSegment[]> = {};
        for (const seg of segments) {
          if (!grouped[seg.pointId]) grouped[seg.pointId] = [];
          grouped[seg.pointId].push(seg);
        }
        for (const [pid, segs] of Object.entries(grouped)) {
          setAudioSegments(pid, segs);
        }
        setLoaded(true);
      })
      .catch(() => setLoaded(true));

    return () => { cancelled = true; };
  }, [pointIds.join(',')]); // re-fetch when point set changes

  // Sync scroll with image timeline
  useEffect(() => {
    const imageScroll = scrollRef.current;
    const audioScroll = trackScrollRef.current;
    if (!imageScroll || !audioScroll) return;

    const syncFromImage = () => {
      audioScroll.scrollLeft = imageScroll.scrollLeft;
    };
    const syncFromAudio = () => {
      imageScroll.scrollLeft = audioScroll.scrollLeft;
    };

    imageScroll.addEventListener('scroll', syncFromImage, { passive: true });
    audioScroll.addEventListener('scroll', syncFromAudio, { passive: true });
    // Initial sync
    syncFromImage();

    return () => {
      imageScroll.removeEventListener('scroll', syncFromImage);
      audioScroll.removeEventListener('scroll', syncFromAudio);
    };
  }, [scrollRef]);

  // Build speaker → color index map
  const speakerColorMap = useMemo(() => {
    const map = new Map<string, string>();
    let idx = 0;
    const allSegs = getAudioSegments();
    for (const segs of Object.values(allSegs)) {
      for (const seg of segs) {
        const key = seg.entityId;
        if (!map.has(key)) {
          map.set(key, SPEAKER_COLORS[idx % SPEAKER_COLORS.length]);
          idx++;
        }
      }
    }
    return map;
  }, [loaded]);

  const handlePlaySegment = useCallback((seg: AudioSegment) => {
    // Stop current
    if (audioElRef.current) {
      audioElRef.current.pause();
      audioElRef.current = null;
    }

    if (playingSegId === seg.frameComponentId) {
      setPlayingSegId(null);
      return;
    }

    const audio = new Audio(seg.audioUrl);
    audioElRef.current = audio;
    setPlayingSegId(seg.frameComponentId);
    audio.play().catch(() => {});
    audio.onended = () => {
      setPlayingSegId(null);
      audioElRef.current = null;
    };
  }, [playingSegId]);

  // Cleanup audio on unmount
  useEffect(() => {
    return () => {
      if (audioElRef.current) {
        audioElRef.current.pause();
        audioElRef.current = null;
      }
    };
  }, []);

  const allSegments = getAudioSegments();

  // Check if there are any audio segments at all
  const hasAnyAudio = Object.values(allSegments).some(segs => segs.length > 0);
  if (!hasAnyAudio && loaded) return null; // Hide track when no audio exists
  if (!loaded) return null;

  return (
    <div className="shrink-0 border-b border-zinc-800 bg-zinc-950/80">
      {/* Track label */}
      <div className="flex items-center gap-1.5 px-3 py-1 border-b border-zinc-800/50">
        <Volume2 className="h-3 w-3 text-purple-400" />
        <span className="text-[9px] font-semibold text-zinc-500 uppercase tracking-wider">
          Dialogue Audio
        </span>
      </div>

      {/* Scrollable audio lane — syncs with image timeline */}
      <div
        ref={trackScrollRef}
        className="overflow-x-auto overflow-y-hidden px-3 py-1 timeline-scrollbar"
        style={{ scrollbarWidth: 'none' }}
      >
        <div className="flex items-center min-w-max h-8">
          {lucidboardCards.map((card, ci) => {
            const durationSecs = parseDurationSeconds(card.duration);
            const effectivePxPerSec = PX_PER_SECOND * zoom;
            const effectiveMinClip = MIN_CLIP_WIDTH * zoom;
            const clipWidth = Math.max(effectiveMinClip, Math.round(durationSecs * effectivePxPerSec));

            const segments = allSegments[card.pointId] || [];
            const totalSegDurationMs = segments.reduce((s, seg) => s + seg.durationMs, 0);

            return (
              <div key={card.id} className="flex items-center">
                <div
                  className="relative h-7 rounded bg-zinc-900/60 border border-zinc-800/40 overflow-hidden flex items-center"
                  style={{ width: clipWidth }}
                >
                  {segments.length === 0 ? (
                    // Empty slot — no audio for this beat
                    <div className="w-full h-full flex items-center justify-center">
                      <VolumeX className="h-3 w-3 text-zinc-800" />
                    </div>
                  ) : (
                    // Render segments proportionally
                    <div className="flex items-center h-full w-full gap-px px-0.5">
                      {segments.map(seg => {
                        const widthPct = totalSegDurationMs > 0
                          ? (seg.durationMs / totalSegDurationMs) * 100
                          : 100 / segments.length;
                        const colorClass = speakerColorMap.get(seg.entityId) || SPEAKER_COLORS[0];
                        const isPlaying = playingSegId === seg.frameComponentId;

                        return (
                          <button
                            key={seg.frameComponentId}
                            onClick={() => handlePlaySegment(seg)}
                            className={`h-5 rounded-sm transition-all cursor-pointer hover:opacity-100 ${colorClass} ${
                              isPlaying ? 'opacity-100 ring-1 ring-white/50' : 'opacity-70'
                            }`}
                            style={{ width: `${widthPct}%`, minWidth: 4 }}
                            title={`${seg.speaker || 'Unknown'}: "${seg.content?.slice(0, 60)}…"`}
                          />
                        );
                      })}
                    </div>
                  )}
                </div>

                {/* Spacer matching insert zone / gap */}
                <div className="w-2 flex-shrink-0" />
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
