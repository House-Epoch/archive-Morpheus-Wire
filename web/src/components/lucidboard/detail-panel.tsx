"use client";

import { useState, useRef, useCallback, useEffect } from "react";
import { useAppStore } from "@/lib/store";
import type { FormatConfig } from "@/lib/lucidboard-types";
import { PromptEditor } from "./prompt-editor";
import { ImageViewer } from "./image-viewer";
import { PlaybackControls } from "./playback-controls";
import { MousePointerClick, GripVertical } from "lucide-react";

interface DetailPanelProps {
  projectId: string;
  runId: string;
  config: FormatConfig;
}

export function DetailPanel({ projectId, runId, config }: DetailPanelProps) {
  const { lucidboardCards, lucidboardSelectedId } = useAppStore();
  const containerRef = useRef<HTMLDivElement>(null);
  const [leftPercent, setLeftPercent] = useState(50);
  const isDragging = useRef(false);

  const handlePointerDown = useCallback((e: React.PointerEvent) => {
    e.preventDefault();
    isDragging.current = true;
    (e.target as HTMLElement).setPointerCapture(e.pointerId);
  }, []);

  const handlePointerMove = useCallback((e: React.PointerEvent) => {
    if (!isDragging.current || !containerRef.current) return;
    const rect = containerRef.current.getBoundingClientRect();
    const pct = Math.min(Math.max(((e.clientX - rect.left) / rect.width) * 100, 20), 80);
    setLeftPercent(pct);
  }, []);

  const handlePointerUp = useCallback(() => {
    isDragging.current = false;
  }, []);

  useEffect(() => {
    const onSelectStart = (e: Event) => {
      if (isDragging.current) e.preventDefault();
    };
    document.addEventListener("selectstart", onSelectStart);
    return () => document.removeEventListener("selectstart", onSelectStart);
  }, []);

  const selectedCard = lucidboardCards.find((c) => c.id === lucidboardSelectedId);

  if (!selectedCard) {
    return (
      <div className="h-full relative flex items-center justify-center text-muted-foreground">
        <div className="text-center space-y-2">
          <MousePointerClick className="h-8 w-8 mx-auto opacity-50" />
          <p className="text-sm">Select a frame from the timeline above</p>
        </div>
        <div className="absolute bottom-0 left-0 right-0 z-10 flex items-center gap-2 px-3 py-1.5 bg-black/60 backdrop-blur-sm">
          <PlaybackControls />
        </div>
      </div>
    );
  }

  return (
    <div
      ref={containerRef}
      className="h-full flex overflow-hidden"
      onPointerMove={handlePointerMove}
      onPointerUp={handlePointerUp}
    >
      {/* Left: Prompt Editor */}
      <div
        className="min-w-[200px] border-r border-border overflow-y-auto"
        style={{ width: `${leftPercent}%` }}
        data-tutorial="prompt-editor"
      >
        <PromptEditor
          card={selectedCard}
          projectId={projectId}
          runId={runId}
          config={config}
        />
      </div>

      {/* Drag handle */}
      <div
        onPointerDown={handlePointerDown}
        className="w-2 flex items-center justify-center cursor-col-resize bg-background hover:bg-muted/50 transition-colors shrink-0 group select-none"
      >
        <GripVertical className="h-5 w-5 text-muted-foreground/40 group-hover:text-muted-foreground transition-colors" />
      </div>

      {/* Right: Image Viewer */}
      <div className="flex-1 min-w-[200px] overflow-hidden" data-tutorial="image-viewer">
        <ImageViewer
          card={selectedCard}
          projectId={projectId}
          runId={runId}
          config={config}
        />
      </div>
    </div>
  );
}
