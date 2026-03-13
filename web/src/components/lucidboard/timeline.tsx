"use client";

import { useRef, useEffect, useMemo } from "react";
import { useAppStore } from "@/lib/store";
import type { FormatConfig, TimelineCard } from "@/lib/lucidboard-types";
import { TimelineCardItem } from "./timeline-card";

interface TimelineProps {
  config: FormatConfig;
  projectId: string;
  runId: string;
}

export function Timeline({ config, projectId, runId }: TimelineProps) {
  const { lucidboardCards, lucidboardSelectedId } = useAppStore();
  const scrollRef = useRef<HTMLDivElement>(null);
  const selectedRef = useRef<HTMLDivElement>(null);

  // Auto-scroll to selected card
  useEffect(() => {
    if (selectedRef.current && scrollRef.current) {
      const container = scrollRef.current;
      const card = selectedRef.current;
      const cardLeft = card.offsetLeft;
      const cardWidth = card.offsetWidth;
      const scrollLeft = container.scrollLeft;
      const containerWidth = container.clientWidth;

      // Only scroll if card is outside visible area
      if (cardLeft < scrollLeft || cardLeft + cardWidth > scrollLeft + containerWidth) {
        container.scrollTo({
          left: cardLeft - containerWidth / 2 + cardWidth / 2,
          behavior: "smooth",
        });
      }
    }
  }, [lucidboardSelectedId]);

  // Group cards by groupNumber — memoized so it only recomputes when cards change
  const groups = useMemo(() => {
    const result: { label: string; cards: TimelineCard[] }[] = [];
    let currentGroup: { label: string; cards: TimelineCard[] } | null = null;
    for (const card of lucidboardCards) {
      if (!currentGroup || currentGroup.label !== card.groupLabel) {
        currentGroup = { label: card.groupLabel, cards: [] };
        result.push(currentGroup);
      }
      currentGroup.cards.push(card);
    }
    return result;
  }, [lucidboardCards]);

  if (lucidboardCards.length === 0) {
    return (
      <div className="h-full flex items-center justify-center text-muted-foreground text-sm">
        No frames to display
      </div>
    );
  }

  return (
    <div className="h-full flex flex-col">
      {/* Layer label */}
      <div className="flex items-center gap-1.5 px-3 pt-1.5 pb-0.5">
        <span className="text-[10px] font-medium text-muted-foreground uppercase tracking-wider">
          {config.layers[0]} Layer
        </span>
        <span className="text-[10px] text-muted-foreground">
          ({lucidboardCards.length} {config.cardLabel.toLowerCase()}s)
        </span>
      </div>

      {/* Scrollable timeline */}
      <div
        ref={scrollRef}
        className="flex-1 overflow-x-auto overflow-y-hidden px-3 pb-1"
      >
        <div className="flex items-start gap-1 h-full">
          {groups.map((group, gi) => (
            <div key={gi} className="flex items-start gap-1 h-full">
              {/* Group divider */}
              {gi > 0 && (
                <div className="flex flex-col items-center justify-center h-full px-1">
                  <div className="w-px flex-1 bg-border" />
                </div>
              )}

              {/* Group header + cards */}
              <div className="flex flex-col gap-1 h-full">
                <span className="text-[10px] font-medium text-muted-foreground truncate max-w-[140px]">
                  {group.label}
                </span>
                <div className="flex items-start gap-3 flex-1">
                  {group.cards.map((card) => (
                    <div
                      key={card.id}
                      ref={card.id === lucidboardSelectedId ? selectedRef : undefined}
                    >
                      <TimelineCardItem
                        card={card}
                        config={config}
                        projectId={projectId}
                        runId={runId}
                      />
                    </div>
                  ))}
                </div>
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
