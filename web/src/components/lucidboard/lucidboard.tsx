"use client";

import { useState, useRef, useCallback, useEffect } from "react";
import { FORMAT_CONFIGS } from "@/lib/lucidboard-types";
import { Toolbar } from "./toolbar";
import { Timeline } from "./timeline";
import { DetailPanel } from "./detail-panel";
import { GripHorizontal } from "lucide-react";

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

  const handlePointerDown = useCallback((e: React.PointerEvent) => {
    e.preventDefault();
    isDragging.current = true;
    (e.target as HTMLElement).setPointerCapture(e.pointerId);
  }, []);

  const handlePointerMove = useCallback((e: React.PointerEvent) => {
    if (!isDragging.current || !containerRef.current) return;
    const rect = containerRef.current.getBoundingClientRect();
    // Offset for toolbar height (toolbar sits inside the container)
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
      />

      {/* Timeline filmstrip — draggable height */}
      <div
        className="min-h-[120px] border-b border-border"
        style={{ height: `${topPercent}%` }}
      >
        <Timeline config={config} />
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
    </div>
  );
}
