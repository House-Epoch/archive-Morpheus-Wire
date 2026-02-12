"use client";

import { useState, useRef } from "react";
import { useAppStore } from "@/lib/store";
import { WorldView } from "./views/world-view";
import { ProgressView } from "./views/progress-view";
import { ProduceView } from "./views/produce-view";
import { ProjectCardsView } from "./views/project-cards-view";
import { NewProjectModal, IngestionModal } from "./modals";
import { PenLine, Scissors, Download } from "lucide-react";

function PlaceholderView({ title, icon: Icon, description }: { title: string; icon: React.ElementType; description: string }) {
  return (
    <div className="flex-1 flex items-center justify-center">
      <div className="text-center space-y-4">
        <Icon className="h-12 w-12 text-muted-foreground mx-auto" />
        <div>
          <h3 className="font-medium text-lg">{title}</h3>
          <p className="text-sm text-muted-foreground mt-1">{description}</p>
        </div>
        <div className="px-3 py-1.5 bg-secondary rounded-full text-xs text-muted-foreground inline-block">
          Coming in a future sprint
        </div>
      </div>
    </div>
  );
}

export function Workspace() {
  const { workspaceMode, currentProject } = useAppStore();
  const [newProjectOpen, setNewProjectOpen] = useState(false);
  const [ingestionOpen, setIngestionOpen] = useState(false);

  // Increment key every time we switch TO a view so it remounts fresh
  // This ensures WorldView refetches data when returning from Progress
  const viewKeyRef = useRef(0);
  const prevModeRef = useRef(workspaceMode);
  if (prevModeRef.current !== workspaceMode) {
    prevModeRef.current = workspaceMode;
    viewKeyRef.current += 1;
  }

  // Progress view doesn't require a project to be loaded
  if (workspaceMode === "progress") {
    return (
      <main className="flex-1 overflow-hidden bg-background">
        <ProgressView />
      </main>
    );
  }

  if (!currentProject) {
    return (
      <main className="flex-1 overflow-hidden bg-background">
        <ProjectCardsView key={`cards-${viewKeyRef.current}`} onNewProject={() => setNewProjectOpen(true)} />
        <NewProjectModal
          open={newProjectOpen}
          onOpenChange={setNewProjectOpen}
          onProjectCreated={() => setIngestionOpen(true)}
        />
        <IngestionModal
          open={ingestionOpen}
          onOpenChange={setIngestionOpen}
          onIngestionComplete={() => setIngestionOpen(false)}
        />
      </main>
    );
  }

  return (
    <main className="flex-1 overflow-hidden bg-background">
      {workspaceMode === "write" && (
        <PlaceholderView
          title="Write"
          icon={PenLine}
          description="Morpheus writing service — scripts, outlines, and prose"
        />
      )}
      {workspaceMode === "world" && <WorldView key={`world-${viewKeyRef.current}`} />}
      {workspaceMode === "produce" && <ProduceView key={`produce-${viewKeyRef.current}`} />}
      {workspaceMode === "edit" && (
        <PlaceholderView
          title="Edit"
          icon={Scissors}
          description="Review and refine produced media"
        />
      )}
      {workspaceMode === "export" && (
        <PlaceholderView
          title="Export"
          icon={Download}
          description="Package and download final deliverables"
        />
      )}
    </main>
  );
}
