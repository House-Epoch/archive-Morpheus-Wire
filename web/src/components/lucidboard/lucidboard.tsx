"use client";

import { useState, useEffect } from "react";
import { useAppStore } from "@/lib/store";
import { FORMAT_CONFIGS } from "@/lib/lucidboard-types";
import { Toolbar } from "./toolbar";
import { Timeline } from "./timeline";
import { DetailPanel } from "./detail-panel";
import { PreviewPlayer } from "./preview-player";
import { StoryboardTutorial } from "./storyboard-tutorial";

interface LucidboardProps {
  projectId: string;
  runId: string;
  format: string;
}

export function Lucidboard({ projectId, runId, format }: LucidboardProps) {
  const config = FORMAT_CONFIGS[format] || FORMAT_CONFIGS.storyboard;
  const [previewOpen, setPreviewOpen] = useState(false);
  const { selectNextCard, selectPrevCard } = useAppStore();

  // Keyboard navigation
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement).tagName;
      const isInput =
        tag === "INPUT" ||
        tag === "TEXTAREA" ||
        (e.target as HTMLElement).isContentEditable;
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
    <div className="h-full flex flex-col overflow-hidden">
      {/* TOP: Toolbar */}
      <div data-tutorial="toolbar">
        <Toolbar
          projectId={projectId}
          runId={runId}
          config={config}
          onPreview={() => setPreviewOpen(true)}
        />
      </div>

      {/* MIDDLE: Detail panel + image viewer — takes all remaining space */}
      <div className="flex-1 min-h-0 overflow-hidden">
        <DetailPanel
          projectId={projectId}
          runId={runId}
          config={config}
        />
      </div>

      {/* BOTTOM: Timeline strip — fixed height */}
      <div className="h-[140px] shrink-0 border-t border-zinc-800" data-tutorial="timeline">
        <Timeline config={config} projectId={projectId} runId={runId} />
      </div>

      {previewOpen && (
        <PreviewPlayer config={config} onClose={() => setPreviewOpen(false)} />
      )}

      {/* First-time tutorial overlay */}
      <StoryboardTutorial />
    </div>
  );
}
