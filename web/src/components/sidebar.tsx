"use client";

import { cn } from "@/lib/utils";
import { useAppStore } from "@/lib/store";
import { SidebarJobStack } from "@/components/job-progress-stack";
import { PipelineStepper } from "@/components/pipeline-stepper";
import {
  PenLine,
  Globe,
  Clapperboard,
  Scissors,
  Download,
  FolderOpen,
  ChevronLeft,
  ChevronRight,
} from "lucide-react";

const navItems = [
  {
    id: "write" as const,
    label: "Write",
    icon: PenLine,
    phase: "write",
    // Match pipeline process names that relate to this tab
    processKeywords: ["ingestion", "writer"],
  },
  {
    id: "world" as const,
    label: "World",
    icon: Globe,
    phase: "world_building",
    processKeywords: ["world", "bible", "reference"],
  },
  {
    id: "produce" as const,
    label: "Produce",
    icon: Clapperboard,
    phase: "producing",
    processKeywords: ["produce", "cinepro", "director", "storyboard", "staging"],
  },
  {
    id: "edit" as const,
    label: "Edit",
    icon: Scissors,
    phase: "editing",
    processKeywords: [],
  },
  {
    id: "export" as const,
    label: "Export",
    icon: Download,
    phase: "exported",
    processKeywords: [],
  },
];

export function Sidebar() {
  const {
    workspaceMode,
    setWorkspaceMode,
    sidebarOpen,
    setSidebarOpen,
    currentProject,
    pipelineProcesses,
  } = useAppStore();

  // Determine which tabs have active processes
  const runningProcessNames = pipelineProcesses
    .filter((p) => p.status === "running" || p.status === "initializing")
    .map((p) => p.name.toLowerCase());

  const getTabHasActiveProcess = (keywords: string[]) => {
    if (keywords.length === 0) return false;
    return runningProcessNames.some((name) =>
      keywords.some((kw) => name.includes(kw))
    );
  };

  return (
    <aside
      className={cn(
        "flex flex-col bg-card border-r border-border transition-all duration-300",
        sidebarOpen ? "w-56" : "w-14"
      )}
    >
      {/* Project Header */}
      <div data-onboarding="project-header" className="flex items-center justify-between p-3 border-b border-border">
        {sidebarOpen && (
          <div className="flex items-center gap-2 overflow-hidden">
            <FolderOpen className="h-4 w-4 text-primary shrink-0" />
            <span className="text-sm font-medium truncate">
              {currentProject?.name || "No Project"}
            </span>
          </div>
        )}
        <button
          onClick={() => setSidebarOpen(!sidebarOpen)}
          className="p-1 hover:bg-secondary rounded"
        >
          {sidebarOpen ? (
            <ChevronLeft className="h-4 w-4" />
          ) : (
            <ChevronRight className="h-4 w-4" />
          )}
        </button>
      </div>

      {/* Navigation */}
      <nav className="flex-1 p-2 space-y-1">
        {navItems.map((item) => {
          const Icon = item.icon;
          const isActive = workspaceMode === item.id;
          const hasProcess = getTabHasActiveProcess(item.processKeywords);

          return (
            <button
              key={item.id}
              data-onboarding={`${item.id}-tab`}
              onClick={() => setWorkspaceMode(item.id)}
              className={cn(
                "w-full flex items-center gap-3 px-3 py-2 rounded-md transition-colors relative",
                isActive
                  ? "bg-primary text-primary-foreground"
                  : "hover:bg-secondary text-muted-foreground hover:text-foreground"
              )}
            >
              <div className="relative shrink-0">
                <Icon className={cn(
                  "h-4 w-4",
                  hasProcess && !isActive && "text-primary"
                )} />
                {/* Active process indicator dot */}
                {hasProcess && (
                  <span className={cn(
                    "absolute -top-1 -right-1 w-2 h-2 rounded-full",
                    isActive ? "bg-primary-foreground" : "bg-primary",
                    "animate-pulse-gentle"
                  )} />
                )}
              </div>
              {sidebarOpen && (
                <span className={cn(
                  "text-sm font-medium flex-1 text-left",
                  hasProcess && !isActive && "text-foreground"
                )}>
                  {item.label}
                </span>
              )}
              {/* Processing badge - expanded sidebar only */}
              {sidebarOpen && hasProcess && !isActive && (
                <span className="text-[9px] px-1.5 py-0.5 bg-primary/15 text-primary rounded-full shrink-0 animate-pulse-gentle">
                  active
                </span>
              )}
            </button>
          );
        })}
      </nav>

      {/* Job Progress Stack */}
      <SidebarJobStack sidebarOpen={sidebarOpen} />

      {/* Pipeline Progress Stepper */}
      <PipelineStepper sidebarOpen={sidebarOpen} />
    </aside>
  );
}
