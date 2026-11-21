"use client";

import { useQuery } from "@tanstack/react-query";
import { contextApi, projectApi } from "@/lib/api";
import { useAppStore } from "@/lib/store";
import {
  BookOpen,
  GitBranch,
  FileText,
  Film,
  Image,
  ArrowRight,
  Sparkles,
} from "lucide-react";

interface ProjectDashboardProps {
  project: {
    id: string;
    name: string;
    description: string;
  };
}

const workflowSteps = [
  {
    id: "world-bible",
    title: "World Bible",
    description: "Define characters, locations, and world rules",
    icon: <BookOpen size={24} />,
    action: "Create World Bible",
  },
  {
    id: "narrative",
    title: "Narrative Outline",
    description: "Structure your plot and story arcs",
    icon: <GitBranch size={24} />,
    action: "Build Narrative",
  },
  {
    id: "script",
    title: "Script Writing",
    description: "Write your screenplay with AI assistance",
    icon: <FileText size={24} />,
    action: "Write Script",
  },
  {
    id: "visual-script",
    title: "Visual Script",
    description: "Break down scenes into visual frames",
    icon: <Film size={24} />,
    action: "Create Visual Script",
  },
  {
    id: "storyboard",
    title: "Storyboard",
    description: "Generate images for each frame",
    icon: <Image size={24} />,
    action: "Generate Storyboard",
  },
];

export function ProjectDashboard({ project }: ProjectDashboardProps) {
  const setWorkspaceView = useAppStore((state) => state.setWorkspaceView);

  const { data: statsResponse } = useQuery({
    queryKey: ["context-stats", project.id],
    queryFn: () => contextApi.getStats(project.id),
  });

  const { data: worldBibleResponse } = useQuery({
    queryKey: ["world-bible", project.id],
    queryFn: () => projectApi.getWorldBible(project.id),
  });

  const stats = statsResponse?.data;
  const worldBible = worldBibleResponse?.data;

  const hasWorldBible = worldBible && (
    worldBible.characters?.length > 0 ||
    worldBible.locations?.length > 0
  );

  return (
    <div className="p-8 max-w-5xl mx-auto">
      {/* Project Header */}
      <div className="mb-8">
        <h1 className="text-3xl font-bold mb-2">{project.name}</h1>
        <p className="text-muted-foreground">
          {project.description || "No description provided"}
        </p>
      </div>

      {/* Quick Stats */}
      {stats && (stats.nodeCount > 0 || stats.characterCount > 0) && (
        <div className="grid grid-cols-4 gap-4 mb-8">
          <div className="panel p-4">
            <div className="text-3xl font-bold text-accent">{stats.characterCount}</div>
            <div className="text-sm text-muted-foreground">Characters</div>
          </div>
          <div className="panel p-4">
            <div className="text-3xl font-bold">{stats.locationCount}</div>
            <div className="text-sm text-muted-foreground">Locations</div>
          </div>
          <div className="panel p-4">
            <div className="text-3xl font-bold">{stats.plotPointCount}</div>
            <div className="text-sm text-muted-foreground">Plot Points</div>
          </div>
          <div className="panel p-4">
            <div className="text-3xl font-bold">{stats.edgeCount}</div>
            <div className="text-sm text-muted-foreground">Connections</div>
          </div>
        </div>
      )}

      {/* Workflow Steps */}
      <div className="mb-8">
        <h2 className="text-xl font-semibold mb-4">Story Development Workflow</h2>
        <div className="space-y-4">
          {workflowSteps.map((step, index) => (
            <div
              key={step.id}
              className="panel p-5 flex items-center gap-4 hover:border-accent transition-colors cursor-pointer"
              onClick={() => setWorkspaceView(step.id as any)}
            >
              <div className="w-12 h-12 rounded-lg bg-accent/20 flex items-center justify-center text-accent">
                {step.icon}
              </div>
              <div className="flex-1">
                <div className="flex items-center gap-2">
                  <span className="text-xs text-muted-foreground">Step {index + 1}</span>
                  {index === 0 && !hasWorldBible && (
                    <span className="text-xs bg-accent/20 text-accent px-2 py-0.5 rounded">
                      Start Here
                    </span>
                  )}
                </div>
                <h3 className="font-semibold">{step.title}</h3>
                <p className="text-sm text-muted-foreground">{step.description}</p>
              </div>
              <button className="btn btn-secondary">
                {step.action}
                <ArrowRight size={16} />
              </button>
            </div>
          ))}
        </div>
      </div>

      {/* AI Quick Actions */}
      <div className="panel p-6">
        <div className="flex items-center gap-3 mb-4">
          <Sparkles size={24} className="text-accent" />
          <h2 className="text-xl font-semibold">AI Quick Actions</h2>
        </div>
        <p className="text-muted-foreground mb-4">
          Let AI help you get started quickly with your story development.
        </p>
        <div className="flex gap-3">
          <button className="btn btn-primary">
            <Sparkles size={16} />
            Generate World Bible from Pitch
          </button>
          <button className="btn btn-secondary">
            Import Existing Script
          </button>
        </div>
      </div>
    </div>
  );
}

