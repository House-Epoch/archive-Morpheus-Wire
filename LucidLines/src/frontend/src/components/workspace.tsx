"use client";

import { useAppStore, WorkspaceView } from "@/lib/store";
import { Sidebar } from "./sidebar";
import { RightPanel } from "./right-panel";
import { WorkspaceHeader } from "./workspace-header";
import { WorldBibleView } from "./views/world-bible-view";
import { NarrativeView } from "./views/narrative-view";
import { ScriptView } from "./views/script-view";
import { VisualScriptView } from "./views/visual-script-view";
import { StoryboardView } from "./views/storyboard-view";
import { ContextGraphView } from "./views/context-graph-view";
import { ProjectDashboard } from "./views/project-dashboard";

interface WorkspaceProps {
  project: {
    id: string;
    name: string;
    description: string;
  };
}

export function Workspace({ project }: WorkspaceProps) {
  const workspaceView = useAppStore((state) => state.workspaceView);
  const leftSidebarOpen = useAppStore((state) => state.leftSidebarOpen);
  const rightPanelOpen = useAppStore((state) => state.rightPanelOpen);

  const renderView = () => {
    switch (workspaceView) {
      case "world-bible":
        return <WorldBibleView projectId={project.id} />;
      case "narrative":
        return <NarrativeView projectId={project.id} />;
      case "script":
        return <ScriptView projectId={project.id} />;
      case "visual-script":
        return <VisualScriptView projectId={project.id} />;
      case "storyboard":
        return <StoryboardView projectId={project.id} />;
      case "context-graph":
        return <ContextGraphView projectId={project.id} />;
      case "dashboard":
      default:
        return <ProjectDashboard project={project} />;
    }
  };

  return (
    <div className="h-screen flex flex-col bg-background overflow-hidden">
      {/* Header */}
      <WorkspaceHeader project={project} />

      {/* Main workspace area */}
      <div className="flex-1 flex overflow-hidden">
        {/* Left Sidebar */}
        <Sidebar isOpen={leftSidebarOpen} projectId={project.id} />

        {/* Main Content */}
        <main className="flex-1 overflow-auto">
          {renderView()}
        </main>

        {/* Right Panel */}
        <RightPanel isOpen={rightPanelOpen} projectId={project.id} />
      </div>
    </div>
  );
}

