"use client";

import { useState, useRef, useEffect } from "react";
import { useAppStore } from "@/lib/store";
import { WorldView } from "./views/world-view";
import { ProduceView } from "./views/produce-view";
import { BoardView } from "./views/board-view";
import { ProjectCardsView } from "./views/project-cards-view";
import { NewProjectModal, NewProjectWizard, IngestionModal, EntityConfirmationModal } from "./modals";
import { TabLandingPage } from "./tab-landing-page";
import { ErrorBoundary } from "./error-boundary";
import { OnboardingTour } from "./onboarding-tour";
import { cn } from "@/lib/utils";

export function Workspace() {
  const { workspaceMode, currentProject, onboardingComplete } = useAppStore();
  const [newProjectOpen, setNewProjectOpen] = useState(false);
  const [ingestionOpen, setIngestionOpen] = useState(false);
  const [entityConfirmOpen, setEntityConfirmOpen] = useState(false);

  // Track which modes have been visited so we mount them lazily and keep them alive.
  // Hiding with CSS (display:none via "hidden") instead of unmounting preserves
  // in-flight fetches and component state when the user switches tabs.
  const [mountedModes, setMountedModes] = useState<Set<string>>(() => new Set([workspaceMode]));
  const prevProjectIdRef = useRef(currentProject?.id);

  // Listen for ingestion modal open events from landing pages
  useEffect(() => {
    const handleOpenIngestion = () => setIngestionOpen(true);
    window.addEventListener("greenlight:open-ingestion", handleOpenIngestion);
    return () => window.removeEventListener("greenlight:open-ingestion", handleOpenIngestion);
  }, []);

  // Add each mode to the mounted set the first time it's visited
  useEffect(() => {
    setMountedModes(prev => {
      if (prev.has(workspaceMode)) return prev;
      const next = new Set(prev);
      next.add(workspaceMode);
      return next;
    });
  }, [workspaceMode]);

  // When project changes, reset mounted modes so views start fresh for the new project
  useEffect(() => {
    if (prevProjectIdRef.current !== currentProject?.id) {
      prevProjectIdRef.current = currentProject?.id;
      setMountedModes(new Set([workspaceMode]));
    }
  }, [currentProject?.id, workspaceMode]);

  // Wizard state (replaces separate project + ingestion + confirm modals for new projects)
  const [wizardOpen, setWizardOpen] = useState(false);

  if (!currentProject) {
    return (
      <main className="flex-1 overflow-hidden bg-background">
        <ProjectCardsView onNewProject={() => setWizardOpen(true)} />
        <NewProjectWizard
          open={wizardOpen}
          onOpenChange={setWizardOpen}
        />
      </main>
    );
  }

  return (
    <main className="flex-1 overflow-hidden bg-background relative">
      {/* Each view is mounted once on first visit then kept alive with CSS hide/show.
          This prevents in-flight fetches and component state from being destroyed
          when the user switches tabs. */}
      <div className={cn("h-full", workspaceMode !== "world" && "hidden")}>
        {mountedModes.has("world") && (
          <ErrorBoundary>
            <WorldView />
          </ErrorBoundary>
        )}
      </div>
      <div className={cn("h-full", workspaceMode !== "produce" && "hidden")}>
        {mountedModes.has("produce") && (
          <ErrorBoundary>
            <ProduceView />
          </ErrorBoundary>
        )}
      </div>
      <div className={cn("h-full", workspaceMode !== "board" && "hidden")}>
        {mountedModes.has("board") && (
          <ErrorBoundary>
            <BoardView />
          </ErrorBoundary>
        )}
      </div>
      <div className={cn("h-full", workspaceMode !== "export" && "hidden")}>
        {mountedModes.has("export") && (
          <ErrorBoundary>
            <TabLandingPage tab="export" />
          </ErrorBoundary>
        )}
      </div>

      {/* Onboarding tour — shown on first visit with a project */}
      {!onboardingComplete && <OnboardingTour />}

      {/* Ingestion Modals - triggered from landing pages */}
      <IngestionModal
        open={ingestionOpen}
        onOpenChange={setIngestionOpen}
        onIngestionComplete={() => {
          setIngestionOpen(false);
          setEntityConfirmOpen(true);
        }}
      />
      <EntityConfirmationModal
        open={entityConfirmOpen}
        onOpenChange={setEntityConfirmOpen}
        onConfirmComplete={() => {
          // Panel stays open — user may want to confirm more entities
        }}
      />
    </main>
  );
}
