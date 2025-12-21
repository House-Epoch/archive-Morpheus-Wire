"use client";

import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { Plus, FolderOpen, Trash2, Clock, FileText } from "lucide-react";
import { projectApi } from "@/lib/api";
import { useAppStore } from "@/lib/store";
import Link from "next/link";

interface Project {
  id: string;
  name: string;
  description: string;
  created_at: string;
  updated_at: string;
}

export function Dashboard() {
  const [showCreateModal, setShowCreateModal] = useState(false);
  const [newProjectName, setNewProjectName] = useState("");
  const [newProjectDescription, setNewProjectDescription] = useState("");
  const queryClient = useQueryClient();
  const setCurrentProject = useAppStore((state) => state.setCurrentProject);

  const { data: projectsResponse, isLoading } = useQuery({
    queryKey: ["projects"],
    queryFn: () => projectApi.list(),
  });

  const createMutation = useMutation({
    mutationFn: () => projectApi.create(newProjectName, newProjectDescription),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["projects"] });
      setShowCreateModal(false);
      setNewProjectName("");
      setNewProjectDescription("");
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) => projectApi.delete(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["projects"] });
    },
  });

  const projects = projectsResponse?.data || [];

  const formatDate = (dateString: string) => {
    return new Date(dateString).toLocaleDateString("en-US", {
      month: "short",
      day: "numeric",
      year: "numeric",
    });
  };

  return (
    <div className="min-h-screen bg-background">
      {/* Header */}
      <header className="border-b border-border px-8 py-6">
        <div className="max-w-6xl mx-auto flex items-center justify-between">
          <div>
            <h1 className="text-2xl font-bold text-foreground">Lucid Lines AI</h1>
            <p className="text-muted-foreground text-sm mt-1">
              AI-powered narrative development and visual pre-production
            </p>
          </div>
          <button
            onClick={() => setShowCreateModal(true)}
            className="btn btn-primary"
          >
            <Plus size={18} />
            New Project
          </button>
        </div>
      </header>

      {/* Main Content */}
      <main className="max-w-6xl mx-auto px-8 py-8">
        <h2 className="text-lg font-semibold mb-6">Your Projects</h2>

        {isLoading ? (
          <div className="text-muted-foreground">Loading projects...</div>
        ) : projects.length === 0 ? (
          <div className="panel p-12 text-center">
            <FolderOpen size={48} className="mx-auto text-muted-foreground mb-4" />
            <h3 className="text-lg font-medium mb-2">No projects yet</h3>
            <p className="text-muted-foreground mb-6">
              Create your first project to start developing your story.
            </p>
            <button
              onClick={() => setShowCreateModal(true)}
              className="btn btn-primary"
            >
              <Plus size={18} />
              Create Project
            </button>
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
            {projects.map((project: Project) => (
              <Link
                key={project.id}
                href={`/project/${project.id}`}
                onClick={() => setCurrentProject(project.id)}
                className="panel p-5 hover:border-accent transition-colors cursor-pointer group"
              >
                <div className="flex items-start justify-between mb-3">
                  <div className="flex items-center gap-3">
                    <div className="w-10 h-10 rounded-lg bg-accent/20 flex items-center justify-center">
                      <FileText size={20} className="text-accent" />
                    </div>
                    <h3 className="font-semibold group-hover:text-accent transition-colors">
                      {project.name}
                    </h3>
                  </div>
                  <button
                    onClick={(e) => {
                      e.preventDefault();
                      e.stopPropagation();
                      if (confirm("Delete this project?")) {
                        deleteMutation.mutate(project.id);
                      }
                    }}
                    className="opacity-0 group-hover:opacity-100 p-2 hover:bg-destructive/20 rounded transition-all"
                  >
                    <Trash2 size={16} className="text-destructive" />
                  </button>
                </div>
                <p className="text-sm text-muted-foreground line-clamp-2 mb-4">
                  {project.description || "No description"}
                </p>
                <div className="flex items-center gap-2 text-xs text-muted-foreground">
                  <Clock size={12} />
                  Updated {formatDate(project.updated_at)}
                </div>
              </Link>
            ))}
          </div>
        )}
      </main>

      {/* Create Project Modal */}
      {showCreateModal && (
        <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50">
          <div className="panel p-6 w-full max-w-md">
            <h2 className="text-lg font-semibold mb-4">Create New Project</h2>
            <div className="space-y-4">
              <div>
                <label className="block text-sm font-medium mb-2">Project Name</label>
                <input
                  type="text"
                  value={newProjectName}
                  onChange={(e) => setNewProjectName(e.target.value)}
                  placeholder="My Story"
                  className="w-full px-3 py-2 bg-muted border border-border rounded-lg focus:outline-none focus:border-accent"
                />
              </div>
              <div>
                <label className="block text-sm font-medium mb-2">Description</label>
                <textarea
                  value={newProjectDescription}
                  onChange={(e) => setNewProjectDescription(e.target.value)}
                  placeholder="A brief description of your story..."
                  rows={3}
                  className="w-full px-3 py-2 bg-muted border border-border rounded-lg focus:outline-none focus:border-accent resize-none"
                />
              </div>
            </div>
            <div className="flex justify-end gap-3 mt-6">
              <button onClick={() => setShowCreateModal(false)} className="btn btn-secondary">
                Cancel
              </button>
              <button
                onClick={() => createMutation.mutate()}
                disabled={!newProjectName.trim() || createMutation.isPending}
                className="btn btn-primary disabled:opacity-50"
              >
                {createMutation.isPending ? "Creating..." : "Create Project"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

