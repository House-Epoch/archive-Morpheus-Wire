"use client";

import { useState, useRef, useCallback, useEffect } from "react";
import { useAppStore } from "@/lib/store";
import { FORMAT_CONFIGS } from "@/lib/lucidboard-types";
import { Toolbar } from "./toolbar";
import { Timeline } from "./timeline";
import { DetailPanel } from "./detail-panel";
import { PreviewPlayer } from "./preview-player";
import { GripHorizontal, Play } from "lucide-react";

interface LucidboardProps {
  projectId: string;
  runId: string;
  format: string;
}

export function Lucidboard({ projectId, runId, format }: LucidboardProps) {
  const config = FORMAT_CONFIGS[format] || FORMAT_CONFIGS.storyboard;
  const containerRef = useRef<HTMLDivElement>(null);
  const [topPercent, setTopPercent] = useState(35);
  const isDragging = useRef(false);
  const [previewOpen, setPreviewOpen] = useState(false);

  const { selectNextCard, selectPrevCard } = useAppStore();

  const handlePointerDown = useCallback((e: React.PointerEvent) => {
    e.preventDefault();
    isDragging.current = true;
    (e.target as HTMLElement).setPointerCapture(e.pointerId);
  }, []);

  const handlePointerMove = useCallback((e: React.PointerEvent) => {
    if (!isDragging.current || !containerRef.current) return;
    const rect = containerRef.current.getBoundingClientRect();
    const toolbarEl = containerRef.current.firstElementChild as HTMLElement | null;
    const toolbarH = toolbarEl?.offsetHeight ?? 0;
    const availableHeight = rect.height - toolbarH;
    const mouseY = e.clientY - rect.top - toolbarH;
    const pct = Math.min(Math.max((mouseY / availableHeight) * 100, 15), 75);
    setTopPercent(pct);
  }, []);

  const handlePointerUp = useCallback(() => {
    isDragging.current = false;
  }, []);

  // Prevent text selection while dragging
  useEffect(() => {
    const onSelectStart = (e: Event) => {
      if (isDragging.current) e.preventDefault();
    };
    document.addEventListener("selectstart", onSelectStart);
    return () => document.removeEventListener("selectstart", onSelectStart);
  }, []);

  // Keyboard navigation
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement).tagName;
      const isInput = tag === "INPUT" || tag === "TEXTAREA" || (e.target as HTMLElement).isContentEditable;
      if (isInput) return;

      if (e.key === "ArrowRight" || e.key === "ArrowDown") {
        e.preventDefault();
        selectNextCard();
      } else if (e.key === "ArrowLeft" || e.key === "ArrowUp") {
        e.preventDefault();
        selectPrevCard();
      } else if (e.key === " " && !e.ctrlKey && !e.metaKey) {
        e.preventDefault();
        setPreviewOpen(true);
      }
    };

    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [selectNextCard, selectPrevCard]);

  return (
    <div
      ref={containerRef}
      className="flex-1 flex flex-col overflow-hidden"
      onPointerMove={handlePointerMove}
      onPointerUp={handlePointerUp}
    >
      {/* Toolbar */}
      <Toolbar
        projectId={projectId}
        runId={runId}
        config={config}
        onPreview={() => setPreviewOpen(true)}
      />

      {/* Timeline filmstrip — draggable height */}
      <div
        className="min-h-[120px] border-b border-border"
        style={{ height: `${topPercent}%` }}
      >
        <Timeline config={config} projectId={projectId} runId={runId} />
      </div>

      {/* Drag handle */}
      <div
        onPointerDown={handlePointerDown}
        className="h-2 flex items-center justify-center cursor-row-resize bg-background hover:bg-muted/50 transition-colors shrink-0 group select-none"
      >
        <GripHorizontal className="h-3.5 w-3.5 text-muted-foreground/40 group-hover:text-muted-foreground transition-colors" />
      </div>

      {/* Detail panel — remaining height */}
      <div className="flex-1 min-h-[120px] overflow-hidden">
        <DetailPanel
          projectId={projectId}
          runId={runId}
          config={config}
        />
      </div>

      {/* Preview Player Overlay */}
      {previewOpen && (
        <PreviewPlayer
          config={config}
          onClose={() => setPreviewOpen(false)}
        />
      )}
    </div>
  );
}
