"use client";

import { useState, useRef, useEffect } from "react";
import { useAppStore } from "@/lib/store";
import { WorldView } from "./views/world-view";
import { ProduceView } from "./views/produce-view";
import { ProjectCardsView } from "./views/project-cards-view";
import { NewProjectModal, IngestionModal, EntityConfirmationModal } from "./modals";
import { TabLandingPage } from "./tab-landing-page";
import { ErrorBoundary } from "./error-boundary";

export function Workspace() {
  const { workspaceMode, currentProject } = useAppStore();
  const [newProjectOpen, setNewProjectOpen] = useState(false);
  const [ingestionOpen, setIngestionOpen] = useState(false);
  const [entityConfirmOpen, setEntityConfirmOpen] = useState(false);

  // Listen for ingestion modal open events from landing pages
  useEffect(() => {
    const handleOpenIngestion = () => setIngestionOpen(true);
    window.addEventListener("greenlight:open-ingestion", handleOpenIngestion);
    return () => window.removeEventListener("greenlight:open-ingestion", handleOpenIngestion);
  }, []);

  // Increment key every time we switch TO a view so it remounts fresh
  // This ensures WorldView refetches data when returning from Progress
  const viewKeyRef = useRef(0);
  const prevModeRef = useRef(workspaceMode);
  if (prevModeRef.current !== workspaceMode) {
    prevModeRef.current = workspaceMode;
    viewKeyRef.current += 1;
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
    <main className="flex-1 overflow-hidden bg-background relative">
      {/* Animated view transitions */}
      <div className="h-full animate-view-fade-in">
        {workspaceMode === "write" && (
          <ErrorBoundary key={`write-${viewKeyRef.current}`}>
            <TabLandingPage tab="write" />
          </ErrorBoundary>
        )}
        {workspaceMode === "world" && (
          <ErrorBoundary key={`world-${viewKeyRef.current}`}>
            <WorldView />
          </ErrorBoundary>
        )}
        {workspaceMode === "produce" && (
          <ErrorBoundary key={`produce-${viewKeyRef.current}`}>
            <ProduceView />
          </ErrorBoundary>
        )}
        {workspaceMode === "edit" && (
          <ErrorBoundary key={`edit-${viewKeyRef.current}`}>
            <TabLandingPage tab="edit" />
          </ErrorBoundary>
        )}
        {workspaceMode === "export" && (
          <ErrorBoundary key={`export-${viewKeyRef.current}`}>
            <TabLandingPage tab="export" />
          </ErrorBoundary>
        )}
      </div>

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
