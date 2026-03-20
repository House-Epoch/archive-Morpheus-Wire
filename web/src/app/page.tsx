"use client";

import { useEffect, useCallback, useState, useRef } from "react";
import { useRouter } from "next/navigation";
import { Sidebar } from "@/components/sidebar";
import { Header } from "@/components/header";
import { Workspace } from "@/components/workspace";
import { AssistantPanel } from "@/components/assistant-panel";
import { SettingsModal, EntityConfirmationModal, NewProjectModal } from "@/components/modals";
import { useAppStore, useHasHydrated, Project } from "@/lib/store";
import { fetchAPI } from "@/lib/utils";
import { LandingPage } from "@/components/views/landing-page";

const VALID_TABS = ["world", "produce", "export"] as const;
type WorkspaceTab = (typeof VALID_TABS)[number];

export default function Home() {
  const router = useRouter();
  const hasHydrated = useHasHydrated();
  const [isRestoring, setIsRestoring] = useState(true);
  const [showHint, setShowHint] = useState(false);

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
    workspaceMode,
    setWorkspaceMode,
  } = useAppStore();

  // Show a refresh hint if any loading spinner persists for too long
  useEffect(() => {
    if ((!hasHydrated || !sessionChecked || isRestoring) && isAuthenticated !== false) {
      const timer = setTimeout(() => setShowHint(true), 4000);
      return () => clearTimeout(timer);
    }
    setShowHint(false);
  }, [hasHydrated, sessionChecked, isRestoring, isAuthenticated]);

  const [newProjectOpen, setNewProjectOpen] = useState(false);
  const autoOpenedForProjectRef = useRef<string | null>(null);

  // On startup: read URL params and restore state, or land on project list
  useEffect(() => {
    if (!hasHydrated || !sessionChecked || !isAuthenticated) return;

    const init = async () => {
      const params = new URLSearchParams(window.location.search);
      const projectParam = params.get("project");
      const tabParam = params.get("tab");

      // Restore tab from URL param if valid
      if (tabParam && (VALID_TABS as readonly string[]).includes(tabParam)) {
        setWorkspaceMode(tabParam as WorkspaceTab);
      }

      // If no project in URL, clear any stale store project so user sees project list
      if (!projectParam && currentProject) {
        setCurrentProject(null);
      }

      try {
        const projects = await fetchAPI<Project[]>("/api/projects");
        setProjects(projects);

        // Restore project from URL param
        if (projectParam) {
          const match = projects.find((p) => p.id === projectParam);
          if (match) {
            setCurrentProject(match);
          }
        }
      } catch (error) {
        console.error("Failed to load projects:", error);
      } finally {
        setIsRestoring(false);
      }
    };

    init();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [hasHydrated, sessionChecked, isAuthenticated]);

  // Sync state → URL after initial load (enables deep linking and refresh survival)
  useEffect(() => {
    if (isRestoring) return;

    const params = new URLSearchParams();
    if (currentProject?.id) {
      params.set("project", currentProject.id);
      params.set("tab", workspaceMode);
    }

    const search = params.toString();
    router.replace(search ? `/?${search}` : "/", { scroll: false });
  }, [currentProject?.id, workspaceMode, isRestoring, router]);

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

      // Auto-open the confirmation modal once per project when entities are pending
      if (result.pending && autoOpenedForProjectRef.current !== projectId) {
        autoOpenedForProjectRef.current = projectId;
        setEntityConfirmationOpen(true);
      }
    } catch {
      // Silently fail - project may not have any ingestion data yet
      setPendingEntityConfirmation(false);
    }
  }, [projectId, setPendingEntityConfirmation, setEntityConfirmationOpen]);

  // Check on project change
  useEffect(() => {
    checkPendingConfirmation();
  }, [checkPendingConfirmation, currentProject]);

  // Handle entity confirmation completion
  const handleEntityConfirmComplete = useCallback(() => {
    setPendingEntityConfirmation(false);
    setEntityConfirmationOpen(false);
  }, [setPendingEntityConfirmation, setEntityConfirmationOpen]);

  // Global keyboard shortcuts
  useEffect(() => {
    const TABS = ["world", "produce", "export"] as const;

    const handleKeyDown = (e: KeyboardEvent) => {
      // Skip if any modal is open or an input/textarea is focused
      const tag = (e.target as HTMLElement).tagName;
      const isInputFocused = tag === "INPUT" || tag === "TEXTAREA" || (e.target as HTMLElement).isContentEditable;
      const isModalOpen = settingsOpen || entityConfirmationOpen;
      if (isInputFocused || isModalOpen) return;

      if (e.ctrlKey || e.metaKey) {
        const num = parseInt(e.key);
        if (num >= 1 && num <= 3 && currentProject) {
          e.preventDefault();
          setWorkspaceMode(TABS[num - 1]);
        } else if (e.key === "n" || e.key === "N") {
          e.preventDefault();
          setNewProjectOpen(true);
        }
      }
    };

    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [settingsOpen, entityConfirmationOpen, currentProject, setWorkspaceMode]);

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

  // Show loading spinner while session is being established
  if (!hasHydrated || !sessionChecked) {
    return (
      <div className="h-screen flex items-center justify-center bg-background">
        <div className="text-center">
          <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-primary mx-auto mb-4"></div>
          <p className="text-muted-foreground text-sm">Loading...</p>
          {showHint && (
            <p className="text-xs text-zinc-500 mt-3 animate-fadeIn">
              If you run into a long spinner, hit refresh — we&apos;re figuring it out still
            </p>
          )}
        </div>
      </div>
    );
  }

  // Show landing page for unauthenticated visitors
  if (!isAuthenticated) {
    return <LandingPage />;
  }

  // Show loading spinner while restoring authenticated session
  if (isRestoring) {
    return (
      <div className="h-screen flex items-center justify-center bg-background">
        <div className="text-center">
          <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-primary mx-auto mb-4"></div>
          <p className="text-muted-foreground text-sm">Loading...</p>
          {showHint && (
            <p className="text-xs text-zinc-500 mt-3 animate-fadeIn">
              If you run into a long spinner, hit refresh — we&apos;re figuring it out still
            </p>
          )}
        </div>
      </div>
    );
  }

  return (
    <div className="h-screen flex flex-col overflow-hidden">
      <Header />
      <div className="flex-1 flex min-h-0 overflow-hidden">
        {currentProject && <Sidebar />}
        <Workspace />
        {currentProject && <AssistantPanel />}
      </div>

      {/* Global Modals */}
      <SettingsModal open={settingsOpen} onOpenChange={setSettingsOpen} />
      <NewProjectModal open={newProjectOpen} onOpenChange={setNewProjectOpen} onProjectCreated={() => setNewProjectOpen(false)} />

      {/* Entity Confirmation Modal - Globally accessible for recovery */}
      <EntityConfirmationModal
        open={entityConfirmationOpen}
        onOpenChange={setEntityConfirmationOpen}
        onConfirmComplete={handleEntityConfirmComplete}
      />
    </div>
  );
}
