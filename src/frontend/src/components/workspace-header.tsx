"use client";

import Link from "next/link";
import { useAppStore } from "@/lib/store";
import {
  Home,
  PanelRightClose,
  PanelRightOpen,
  Settings,
  Play,
  Loader2,
} from "lucide-react";

interface WorkspaceHeaderProps {
  project: {
    id: string;
    name: string;
  };
}

export function WorkspaceHeader({ project }: WorkspaceHeaderProps) {
  const rightPanelOpen = useAppStore((state) => state.rightPanelOpen);
  const toggleRightPanel = useAppStore((state) => state.toggleRightPanel);
  const isGenerating = useAppStore((state) => state.isGenerating);
  const generationProgress = useAppStore((state) => state.generationProgress);
  const generationMessage = useAppStore((state) => state.generationMessage);

  return (
    <header className="h-14 border-b border-border bg-panel-bg flex items-center justify-between px-4">
      {/* Left section */}
      <div className="flex items-center gap-4">
        <Link
          href="/"
          className="p-2 text-muted-foreground hover:text-foreground transition-colors"
          title="Back to Dashboard"
        >
          <Home size={20} />
        </Link>
        <div className="h-6 w-px bg-border" />
        <div>
          <h1 className="font-semibold text-foreground">{project.name}</h1>
        </div>
      </div>

      {/* Center section - Generation status */}
      {isGenerating && (
        <div className="flex items-center gap-3 px-4 py-2 bg-accent/10 rounded-lg">
          <Loader2 size={16} className="animate-spin text-accent" />
          <span className="text-sm text-accent">{generationMessage}</span>
          {generationProgress > 0 && (
            <div className="w-24 h-1.5 bg-muted rounded-full overflow-hidden">
              <div
                className="h-full bg-accent transition-all"
                style={{ width: `${generationProgress}%` }}
              />
            </div>
          )}
        </div>
      )}

      {/* Right section */}
      <div className="flex items-center gap-2">
        <button
          className="btn btn-primary"
          title="Generate with AI"
        >
          <Play size={16} />
          Generate
        </button>
        <button
          className="p-2 text-muted-foreground hover:text-foreground transition-colors"
          title="Settings"
        >
          <Settings size={20} />
        </button>
        <button
          onClick={toggleRightPanel}
          className="p-2 text-muted-foreground hover:text-foreground transition-colors"
          title={rightPanelOpen ? "Close panel" : "Open panel"}
        >
          {rightPanelOpen ? (
            <PanelRightClose size={20} />
          ) : (
            <PanelRightOpen size={20} />
          )}
        </button>
      </div>
    </header>
  );
}

