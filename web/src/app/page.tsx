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
  const [showWelcomeBack, setShowWelcomeBack] = useState(false);

  const {
    settingsOpen,
    setSettingsOpen,
    entityConfirmationOpen,
    setEntityConfirmationOpen,
    pendingEntityConfirmation,
    setPendingEntityConfirmation,
    projectId,
    currentProject,
    lastProjectId,
    lastSessionTime,
    isAuthenticated,
    setCurrentProject,
    setProjects,
    hasRunningProcesses,
  } = useAppStore();

  // Redirect to login if not authenticated
  useEffect(() => {
    if (hasHydrated && !isAuthenticated) {
      router.push("/login");
    }
  }, [hasHydrated, isAuthenticated, router]);

  // Restore last project on startup
  const restoreLastProject = useCallback(async () => {
    if (!lastProjectId) {
      setIsRestoring(false);
      return;
    }

    try {
      // Fetch all projects
      const projects = await fetchAPI<Project[]>("/api/projects");
      setProjects(projects);

      // Find the last project
      const lastProject = projects.find((p) => p.id === lastProjectId);
      if (lastProject) {
        setCurrentProject(lastProject);

        // Show welcome back message if session was recent (within 24 hours)
        if (lastSessionTime) {
          const lastTime = new Date(lastSessionTime);
          const hoursSince = (Date.now() - lastTime.getTime()) / (1000 * 60 * 60);
          if (hoursSince < 24) {
            setShowWelcomeBack(true);
            setTimeout(() => setShowWelcomeBack(false), 3000);
          }
        }
      }

    } catch (error) {
      console.error("Failed to restore last project:", error);
    } finally {
      setIsRestoring(false);
    }
  }, [lastProjectId, lastSessionTime, setCurrentProject, setProjects]);

  // Restore session after hydration
  useEffect(() => {
    if (hasHydrated && isAuthenticated && !currentProject) {
      restoreLastProject();
    } else if (hasHydrated && isAuthenticated) {
      setIsRestoring(false);
    } else if (hasHydrated) {
      setIsRestoring(false);
    }
  }, [hasHydrated, isAuthenticated, currentProject, restoreLastProject]);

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

  // Show loading state while restoring or not authenticated
  if (!hasHydrated || isRestoring || !isAuthenticated) {
    return (
      <div className="h-screen flex items-center justify-center bg-background">
        <div className="text-center">
          <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-primary mx-auto mb-4"></div>
          <p className="text-muted-foreground text-sm">
            {isRestoring ? "Restoring session..." : "Loading..."}
          </p>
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

      {/* Welcome back toast */}
      {showWelcomeBack && currentProject && (
        <div className="fixed bottom-4 right-4 bg-primary text-primary-foreground px-4 py-2 rounded-lg shadow-lg animate-in slide-in-from-bottom-2 z-50">
          <p className="text-sm font-medium">
            Welcome back! Restored: {currentProject.name}
          </p>
        </div>
      )}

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
