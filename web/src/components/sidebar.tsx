"use client";

import { cn } from "@/lib/utils";
import { useAppStore } from "@/lib/store";
import { SidebarJobStack } from "@/components/job-progress-stack";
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
  { id: "write" as const, label: "Write", icon: PenLine, phase: "write" },
  { id: "world" as const, label: "World", icon: Globe, phase: "world_building" },
  { id: "produce" as const, label: "Produce", icon: Clapperboard, phase: "producing" },
  { id: "edit" as const, label: "Edit", icon: Scissors, phase: "editing" },
  { id: "export" as const, label: "Export", icon: Download, phase: "exported" },
];

export function Sidebar() {
  const {
    workspaceMode,
    setWorkspaceMode,
    sidebarOpen,
    setSidebarOpen,
    currentProject,
  } = useAppStore();

  return (
    <aside
      className={cn(
        "flex flex-col bg-card border-r border-border transition-all duration-300",
        sidebarOpen ? "w-56" : "w-14"
      )}
    >
      {/* Project Header */}
      <div className="flex items-center justify-between p-3 border-b border-border">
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
          return (
            <button
              key={item.id}
              onClick={() => setWorkspaceMode(item.id)}
              className={cn(
                "w-full flex items-center gap-3 px-3 py-2 rounded-md transition-colors",
                isActive
                  ? "bg-primary text-primary-foreground"
                  : "hover:bg-secondary text-muted-foreground hover:text-foreground"
              )}
            >
              <Icon className="h-4 w-4 shrink-0" />
              {sidebarOpen && (
                <span className="text-sm font-medium">{item.label}</span>
              )}
            </button>
          );
        })}

      </nav>

      {/* Job Progress Stack */}
      <SidebarJobStack sidebarOpen={sidebarOpen} />

      {/* Footer */}
      <div className="p-3 border-t border-border">
        {sidebarOpen && (
          <div className="text-xs text-muted-foreground">
            Project Greenlight v2
          </div>
        )}
      </div>
    </aside>
  );
}
