"use client";

import { useAppStore } from "@/lib/store";
import type { FormatConfig } from "@/lib/lucidboard-types";
import { PromptEditor } from "./prompt-editor";
import { ImageViewer } from "./image-viewer";
import { MousePointerClick } from "lucide-react";

interface DetailPanelProps {
  projectId: string;
  runId: string;
  config: FormatConfig;
}

export function DetailPanel({ projectId, runId, config }: DetailPanelProps) {
  const { lucidboardCards, lucidboardSelectedId } = useAppStore();

  const selectedCard = lucidboardCards.find((c) => c.id === lucidboardSelectedId);

  if (!selectedCard) {
    return (
      <div className="h-full flex items-center justify-center text-muted-foreground">
        <div className="text-center space-y-2">
          <MousePointerClick className="h-8 w-8 mx-auto opacity-50" />
          <p className="text-sm">Select a frame from the timeline above</p>
        </div>
      </div>
    );
  }

  return (
    <div className="h-full flex overflow-hidden">
      {/* Left: Prompt Editor */}
      <div className="w-1/2 border-r border-border overflow-y-auto">
        <PromptEditor
          card={selectedCard}
          projectId={projectId}
          runId={runId}
          config={config}
        />
      </div>

      {/* Right: Image Viewer */}
      <div className="w-1/2 overflow-hidden">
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
