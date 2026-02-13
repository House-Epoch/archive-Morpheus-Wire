"use client";

import { useEffect, useCallback, useState } from "react";
import { useRouter } from "next/navigation";
import { Sidebar } from "@/components/sidebar";
import { Header } from "@/components/header";
import { Workspace } from "@/components/workspace";
import { AssistantPanel } from "@/components/assistant-panel";
import { SettingsModal, EntityConfirmationModal } from "@/components/modals";
import { useAppStore, useHasHydrated, Project } from "@/lib/store";
import { fetchAPI } from "@/lib/utils";

export default function Home() {
  const router = useRouter();
  const hasHydrated = useHasHydrated();
  const [isRestoring, setIsRestoring] = useState(true);

  const {
    settingsOpen,
    setSettingsOpen,
    entityConfirmationOpen,
    setEntityConfirmationOpen,
    pendingEntityConfirmation,
    setPendingEntityConfirmation,
    projectId,
    currentProject,
    isAuthenticated,
    sessionChecked,
    setCurrentProject,
    setProjects,
    hasRunningProcesses,
  } = useAppStore();

  // Redirect to login only AFTER Supabase getSession() has resolved
  useEffect(() => {
    if (hasHydrated && sessionChecked && !isAuthenticated) {
      router.push("/login");
    }
  }, [hasHydrated, sessionChecked, isAuthenticated, router]);

  // On startup, always land on project list (no auto-restore)
  useEffect(() => {
    if (!hasHydrated || !sessionChecked || !isAuthenticated) return;

    const init = async () => {
      // Clear any previously selected project so user lands on ProjectCardsView
      if (currentProject) {
        setCurrentProject(null);
      }

      try {
        const projects = await fetchAPI<Project[]>("/api/projects");
        setProjects(projects);
      } catch (error) {
        console.error("Failed to load projects:", error);
      } finally {
        setIsRestoring(false);
      }
    };

    init();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [hasHydrated, sessionChecked, isAuthenticated]);

  // Check for pending entity confirmation when project loads
  const checkPendingConfirmation = useCallback(async () => {
    if (!projectId) {
      setPendingEntityConfirmation(false);
      return;
    }

    try {
      const result = await fetchAPI<{
        pending: boolean;
        entity_counts?: { total: number };
      }>(`/api/ingestion/pending-confirmation/${projectId}`);

      setPendingEntityConfirmation(result.pending);
    } catch {
      // Silently fail - project may not have any ingestion data yet
      setPendingEntityConfirmation(false);
    }
  }, [projectId, setPendingEntityConfirmation]);

  // Check on project change
  useEffect(() => {
    checkPendingConfirmation();
  }, [checkPendingConfirmation, currentProject]);

  // Handle entity confirmation completion
  const handleEntityConfirmComplete = useCallback(() => {
    setPendingEntityConfirmation(false);
    setEntityConfirmationOpen(false);
  }, [setPendingEntityConfirmation, setEntityConfirmationOpen]);

  // Warn before closing if pipelines are running
  useEffect(() => {
    const handleBeforeUnload = (e: BeforeUnloadEvent) => {
      if (hasRunningProcesses()) {
        e.preventDefault();
        e.returnValue = "Pipelines are still running. Are you sure you want to leave?";
        return e.returnValue;
      }
    };

    window.addEventListener("beforeunload", handleBeforeUnload);
    return () => window.removeEventListener("beforeunload", handleBeforeUnload);
  }, [hasRunningProcesses]);

  // Show loading state while checking auth or loading projects
  if (!hasHydrated || !sessionChecked || isRestoring || !isAuthenticated) {
    return (
      <div className="h-screen flex items-center justify-center bg-background">
        <div className="text-center">
          <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-primary mx-auto mb-4"></div>
          <p className="text-muted-foreground text-sm">Loading...</p>
        </div>
      </div>
    );
  }

  return (
    <div className="h-screen flex flex-col overflow-hidden">
      <Header />
      <div className="flex-1 flex overflow-hidden">
        <Sidebar />
        <Workspace />
        <AssistantPanel />
      </div>

      {/* Global Modals */}
      <SettingsModal open={settingsOpen} onOpenChange={setSettingsOpen} />

      {/* Entity Confirmation Modal - Globally accessible for recovery */}
      <EntityConfirmationModal
        open={entityConfirmationOpen}
        onOpenChange={setEntityConfirmationOpen}
        onConfirmComplete={handleEntityConfirmComplete}
      />
    </div>
  );
}
