"use client";

import { useRef, useEffect, useMemo, useState, useCallback } from "react";
import { useAppStore } from "@/lib/store";
import { cn } from "@/lib/utils";
import type { FormatConfig, TimelineCard } from "@/lib/lucidboard-types";
import { TimelineClip, parseDurationSeconds, PX_PER_SECOND, MIN_CLIP_WIDTH } from "./timeline-card";
import { Playhead } from "./playhead";
import { InsertFrameModal } from "./insert-frame-modal";
import { Plus, ZoomIn, ZoomOut } from "lucide-react";

/* ── MiniMap ─────────────────────────────────────────────────────────── */

interface MiniMapProps {
  groups: { label: string; cards: TimelineCard[] }[];
  allCards: TimelineCard[];
  selectedId: string | null;
  onSelectCard: (id: string) => void;
  scrollRef: React.RefObject<HTMLDivElement | null>;
  totalWidthPx: number;
  totalFrames: number;
  totalDuration: string;
  cardLabel: string;
  isPlaying: boolean;
  playbackTimeSec: number;
  zoom: number;
  onZoomChange: (zoom: number) => void;
}

const SCENE_SHADES = ["bg-zinc-800", "bg-zinc-800/60"] as const;

function MiniMap({
  groups,
  allCards,
  selectedId,
  onSelectCard,
  scrollRef,
  totalWidthPx,
  totalFrames,
  totalDuration,
  cardLabel,
  isPlaying,
  playbackTimeSec,
  zoom,
  onZoomChange,
}: MiniMapProps) {
  const barRef = useRef<HTMLDivElement>(null);
  const [viewportLeft, setViewportLeft] = useState(0);
  const [viewportWidth, setViewportWidth] = useState(1);

  // Track scroll position so we can render the viewport overlay
  useEffect(() => {
    const el = scrollRef.current;
    if (!el) return;
    const sync = () => {
      if (totalWidthPx <= 0) return;
      setViewportLeft(el.scrollLeft / totalWidthPx);
      setViewportWidth(el.clientWidth / totalWidthPx);
    };
    sync();
    el.addEventListener("scroll", sync, { passive: true });
    const ro = new ResizeObserver(sync);
    ro.observe(el);
    return () => {
      el.removeEventListener("scroll", sync);
      ro.disconnect();
    };
  }, [scrollRef, totalWidthPx]);

  // Total duration in seconds for proportional widths
  const totalSecs = useMemo(
    () => allCards.reduce((s, c) => s + parseDurationSeconds(c.duration), 0),
    [allCards]
  );

  // Build a flat list with cumulative fractions for hit-testing
  const cardFractions = useMemo(() => {
    if (totalSecs === 0) return [];
    let acc = 0;
    return allCards.map((c) => {
      const start = acc / totalSecs;
      const dur = parseDurationSeconds(c.duration);
      acc += dur;
      return { id: c.id, start, width: dur / totalSecs };
    });
  }, [allCards, totalSecs]);

  const handleClick = (e: React.MouseEvent<HTMLDivElement>) => {
    const bar = barRef.current;
    if (!bar || allCards.length === 0) return;
    const rect = bar.getBoundingClientRect();
    const frac = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));

    // Find which card this fraction falls in
    let acc = 0;
    for (const card of allCards) {
      const dur = parseDurationSeconds(card.duration);
      const cardEnd = (acc + dur) / totalSecs;
      if (frac <= cardEnd) {
        onSelectCard(card.id);
        // Scroll the timeline to that card's proportional position
        if (scrollRef.current) {
          const targetLeft = frac * totalWidthPx - scrollRef.current.clientWidth / 2;
          scrollRef.current.scrollTo({ left: targetLeft, behavior: "smooth" });
        }
        return;
      }
      acc += dur;
    }
    // Fallback: last card
    const last = allCards[allCards.length - 1];
    if (last) onSelectCard(last.id);
  };

  return (
    <div className="shrink-0 px-3 pt-1.5 pb-0.5 flex items-center gap-2">
      {/* Minimap bar */}
      <div
        ref={barRef}
        onClick={handleClick}
        className="relative flex-1 h-[18px] rounded-sm overflow-hidden cursor-pointer"
        style={{ minWidth: 0 }}
      >
        {/* Scene segments */}
        <div className="absolute inset-0 flex">
          {groups.map((group, gi) => {
            const groupDur = group.cards.reduce((s, c) => s + parseDurationSeconds(c.duration), 0);
            const pct = totalSecs > 0 ? (groupDur / totalSecs) * 100 : 0;
            return (
              <div
                key={gi}
                className={cn("h-full relative", SCENE_SHADES[gi % 2])}
                style={{ width: `${pct}%` }}
              >
                {/* Scene boundary divider (except first) */}
                {gi > 0 && <div className="absolute left-0 inset-y-0 w-px bg-zinc-600/60" />}
              </div>
            );
          })}
        </div>

        {/* Viewport overlay */}
        <div
          className="absolute inset-y-0 bg-white/[0.07] pointer-events-none rounded-sm"
          style={{
            left: `${viewportLeft * 100}%`,
            width: `${Math.min(viewportWidth, 1) * 100}%`,
          }}
        />

        {/* Playhead indicator — real-time during playback, selected-frame center when idle */}
        {(() => {
          let indicatorPct: number | null = null;
          if (isPlaying && totalSecs > 0) {
            // Real-time position based on playback time
            indicatorPct = (playbackTimeSec / totalSecs) * 100;
          } else if (selectedId) {
            const entry = cardFractions.find((f) => f.id === selectedId);
            if (entry) {
              indicatorPct = (entry.start + entry.width / 2) * 100;
            }
          }
          if (indicatorPct === null) return null;
          return (
            <div
              className="absolute top-0 bottom-0 w-[3px] -translate-x-1/2 pointer-events-none rounded-full"
              style={{
                left: `${Math.min(100, Math.max(0, indicatorPct))}%`,
                backgroundColor: "#39FF14",
                boxShadow: "0 0 6px #39FF14aa",
              }}
            />
          );
        })()}
      </div>

      {/* Stats + zoom controls */}
      <div className="flex items-center gap-2 shrink-0">
        <span className="text-[10px] font-mono text-zinc-600 whitespace-nowrap">
          {totalFrames} {cardLabel.toLowerCase()}s · {totalDuration}
        </span>
        {/* Zoom control */}
        <div className="flex items-center gap-1 bg-zinc-800/80 rounded px-1.5 py-0.5">
          <button
            onClick={() => onZoomChange(Math.max(0.25, zoom - 0.25))}
            className="text-zinc-500 hover:text-zinc-300 transition-colors"
            title="Zoom out (Cmd+-)"
          >
            <ZoomOut className="h-3 w-3" />
          </button>
          <span className="text-[10px] font-mono text-zinc-400 w-7 text-center select-none">
            {zoom.toFixed(1)}x
          </span>
          <button
            onClick={() => onZoomChange(Math.min(4.0, zoom + 0.25))}
            className="text-zinc-500 hover:text-zinc-300 transition-colors"
            title="Zoom in (Cmd+=)"
          >
            <ZoomIn className="h-3 w-3" />
          </button>
        </div>
      </div>
    </div>
  );
}

interface TimelineProps {
  config: FormatConfig;
  projectId: string;
  runId: string;
}

function InsertZone({
  prevCard,
  nextCard,
  config,
  projectId,
  runId,
}: {
  prevCard: TimelineCard;
  nextCard: TimelineCard | null;
  config: FormatConfig;
  projectId: string;
  runId: string;
}) {
  const [hovered, setHovered] = useState(false);
  const [modalOpen, setModalOpen] = useState(false);

  return (
    <>
      <div
        className={cn(
          "flex-shrink-0 flex items-center justify-center transition-all duration-150 relative cursor-pointer h-full",
          hovered ? "w-8" : "w-2"
        )}
        onMouseEnter={() => setHovered(true)}
        onMouseLeave={() => setHovered(false)}
        onClick={() => setModalOpen(true)}
      >
        {/* Subtle divider */}
        <div
          className={cn(
            "absolute inset-y-3 w-px transition-colors duration-150",
            hovered ? "bg-[#39FF14]/30" : "bg-zinc-800"
          )}
        />
        {/* Plus button */}
        {hovered && (
          <div className="relative z-10 w-6 h-6 rounded-full bg-[#39FF14] flex items-center justify-center shadow-lg shadow-[#39FF14]/25">
            <Plus className="h-3.5 w-3.5 text-black" />
          </div>
        )}
      </div>

      {modalOpen && (
        <InsertFrameModal
          prevCard={prevCard}
          nextCard={nextCard}
          config={config}
          projectId={projectId}
          runId={runId}
          onClose={() => setModalOpen(false)}
        />
      )}
    </>
  );
}

export function Timeline({ config, projectId, runId }: TimelineProps) {
  const { lucidboardCards, lucidboardSelectedId, setLucidboardSelectedId, isPlaying, playbackTimeSec, setTimelineScrollRef, timelineZoom, setTimelineZoom } = useAppStore();
  const scrollRef = useRef<HTMLDivElement>(null);
  const selectedRef = useRef<HTMLDivElement>(null);

  // Register scrollRef in store so PlaybackControls can access it
  useEffect(() => {
    setTimelineScrollRef(scrollRef);
  }, [setTimelineScrollRef]);

  // Map playhead position (0-1) to the card under that position and select it
  const handleScrubToFrame = useCallback((position: number) => {
    if (lucidboardCards.length === 0) return;
    let accumulated = 0;
    const totalDuration = lucidboardCards.reduce((sum, c) => sum + parseDurationSeconds(c.duration), 0);
    const targetTime = position * totalDuration;

    for (const card of lucidboardCards) {
      const dur = parseDurationSeconds(card.duration);
      if (accumulated + dur >= targetTime) {
        if (card.id !== lucidboardSelectedId) {
          setLucidboardSelectedId(card.id);
        }
        return;
      }
      accumulated += dur;
    }
    // Fallback: select last card
    const last = lucidboardCards[lucidboardCards.length - 1];
    if (last && last.id !== lucidboardSelectedId) {
      setLucidboardSelectedId(last.id);
    }
  }, [lucidboardCards, lucidboardSelectedId, setLucidboardSelectedId]);

  // Auto-scroll to selected clip
  useEffect(() => {
    if (selectedRef.current && scrollRef.current) {
      const container = scrollRef.current;
      const card = selectedRef.current;
      const cardLeft = card.offsetLeft;
      const cardWidth = card.offsetWidth;
      const scrollLeft = container.scrollLeft;
      const containerWidth = container.clientWidth;

      if (cardLeft < scrollLeft || cardLeft + cardWidth > scrollLeft + containerWidth) {
        container.scrollTo({
          left: cardLeft - containerWidth / 2 + cardWidth / 2,
          behavior: "smooth",
        });
      }
    }
  }, [lucidboardSelectedId]);

  // Group cards by groupLabel
  const groups = useMemo(() => {
    const result: { label: string; cards: TimelineCard[] }[] = [];
    let current: { label: string; cards: TimelineCard[] } | null = null;
    for (const card of lucidboardCards) {
      if (!current || current.label !== card.groupLabel) {
        current = { label: card.groupLabel, cards: [] };
        result.push(current);
      }
      current.cards.push(card);
    }
    return result;
  }, [lucidboardCards]);

  // Total content width (for playhead)
  const totalWidthPx = useMemo(() => {
    const clipsWidth = lucidboardCards.reduce(
      (sum, card) =>
        sum + Math.max(MIN_CLIP_WIDTH * timelineZoom, Math.round(parseDurationSeconds(card.duration) * PX_PER_SECOND * timelineZoom)),
      0
    );
    // Add insert zones (2px each) + scene dividers
    const insertZones = Math.max(0, lucidboardCards.length) * 8;
    return clipsWidth + insertZones;
  }, [lucidboardCards, timelineZoom]);

  // Total duration for display
  const totalSecs = useMemo(
    () => lucidboardCards.reduce((sum, c) => sum + parseDurationSeconds(c.duration), 0),
    [lucidboardCards]
  );

  const formatDuration = (secs: number) => {
    const m = Math.floor(secs / 60);
    const s = Math.round(secs % 60);
    return m > 0 ? `${m}:${s.toString().padStart(2, "0")}` : `${s}s`;
  };

  if (lucidboardCards.length === 0) {
    return (
      <div className="h-full flex items-center justify-center text-zinc-600 text-sm bg-zinc-950">
        No frames — generate your storyboard first
      </div>
    );
  }

  return (
    <div className="h-full flex flex-col bg-zinc-950 select-none">
      {/* MiniMap + Playback Controls row */}
      <MiniMap
        groups={groups}
        allCards={lucidboardCards}
        selectedId={lucidboardSelectedId}
        onSelectCard={setLucidboardSelectedId}
        scrollRef={scrollRef}
        totalWidthPx={totalWidthPx}
        totalFrames={lucidboardCards.length}
        totalDuration={formatDuration(totalSecs)}
        cardLabel={config.cardLabel}
        isPlaying={isPlaying}
        playbackTimeSec={playbackTimeSec}
        zoom={timelineZoom}
        onZoomChange={setTimelineZoom}
      />

      {/* Scrollable clip track */}
      <div
        ref={scrollRef}
        className="flex-1 overflow-x-auto overflow-y-hidden px-3 pb-2 timeline-scrollbar"
      >
        <div className="relative flex items-center h-full min-w-max">
          {/* Playhead */}
          <Playhead totalWidthPx={totalWidthPx} containerRef={scrollRef} onScrubToFrame={handleScrubToFrame} />

          {/* Groups with clips and insert zones */}
          {groups.map((group, gi) => (
            <div key={gi} className="flex items-center h-full">
              {/* Scene divider between groups */}
              {gi > 0 && (
                <div className="w-px h-12 bg-zinc-700 mx-2 flex-shrink-0" />
              )}

              {group.cards.map((card) => {
                const globalIdx = lucidboardCards.indexOf(card);
                const nextCard = lucidboardCards[globalIdx + 1] || null;
                return (
                  <div
                    key={card.id}
                    ref={card.id === lucidboardSelectedId ? selectedRef : undefined}
                    className="flex items-center h-full"
                  >
                    <TimelineClip
                      card={card}
                      config={config}
                      projectId={projectId}
                      runId={runId}
                      zoom={timelineZoom}
                    />
                    <InsertZone
                      prevCard={card}
                      nextCard={nextCard}
                      config={config}
                      projectId={projectId}
                      runId={runId}
                    />
                  </div>
                );
              })}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
