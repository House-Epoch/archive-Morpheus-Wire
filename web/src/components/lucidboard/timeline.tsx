"use client";

import { useRef, useEffect, useMemo, useState, useCallback } from "react";
import { useAppStore } from "@/lib/store";
import { cn } from "@/lib/utils";
import type { FormatConfig, TimelineCard } from "@/lib/lucidboard-types";
import { TimelineClip, parseDurationSeconds, PX_PER_SECOND, MIN_CLIP_WIDTH } from "./timeline-card";
import { Playhead } from "./playhead";
import { InsertFrameModal } from "./insert-frame-modal";
import { Plus } from "lucide-react";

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
  const { lucidboardCards, lucidboardSelectedId, setLucidboardSelectedId } = useAppStore();
  const scrollRef = useRef<HTMLDivElement>(null);
  const selectedRef = useRef<HTMLDivElement>(null);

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
        sum + Math.max(MIN_CLIP_WIDTH, Math.round(parseDurationSeconds(card.duration) * PX_PER_SECOND)),
      0
    );
    // Add insert zones (2px each) + scene dividers
    const insertZones = Math.max(0, lucidboardCards.length) * 8;
    return clipsWidth + insertZones;
  }, [lucidboardCards]);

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
      {/* Header row: scene labels + stats */}
      <div className="flex items-center justify-between px-3 pt-1.5 pb-1 shrink-0">
        <div className="flex items-center gap-3 overflow-hidden">
          {groups.map((group, gi) => (
            <span key={gi} className="text-[10px] font-medium text-zinc-500 uppercase tracking-wider truncate">
              {group.label}
              <span className="text-zinc-700 font-normal ml-1">({group.cards.length})</span>
            </span>
          ))}
        </div>
        <span className="text-[10px] font-mono text-zinc-600 shrink-0 ml-2">
          {lucidboardCards.length} {config.cardLabel.toLowerCase()}s · {formatDuration(totalSecs)}
        </span>
      </div>

      {/* Scrollable clip track */}
      <div
        ref={scrollRef}
        className="flex-1 overflow-x-auto overflow-y-hidden px-3 pb-2"
        style={{ scrollbarWidth: "thin", scrollbarColor: "#3f3f46 transparent" }}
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
