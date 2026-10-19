"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { Card, CardHeader, CardTitle, CardDescription, CardContent } from "@/components/ui/Card";
import { Button } from "@/components/ui/Button";
import { DashboardLayout } from "@/components/layout/Sidebar";
import { storiesAPI, projectBibleAPI, morpheusProjectsAPI, type ProjectBibleSummary, type ProjectBibleWorldConfig } from "@/lib/api";
import type { Story } from "@/lib/supabase";

// Entity symbols for display
const ENTITY_SYMBOLS = ["◆", "■", "▲", "●", "⬡", "⬢"];
const ENTITY_COLORS = ["#4A90D9", "#E53935", "#7CB342", "#FFB300", "#8E24AA", "#00897B"];



export default function DashboardPage() {
  const router = useRouter();
  const [stories, setStories] = useState<Story[]>([]);
  const [isLoading, setIsLoading] = useState(true);

  // Project Bible state
  const [showBibleModal, setShowBibleModal] = useState(false);
  const [projectBibles, setProjectBibles] = useState<ProjectBibleSummary[]>([]);
  const [loadingBibles, setLoadingBibles] = useState(false);
  const [selectedBible, setSelectedBible] = useState<ProjectBibleSummary | null>(null);
  const [loadingWorldConfig, setLoadingWorldConfig] = useState(false);
  const [worldConfigPreview, setWorldConfigPreview] = useState<ProjectBibleWorldConfig | null>(null);

  // File upload state
  const [showUploadModal, setShowUploadModal] = useState(false);
  const [uploadedConfig, setUploadedConfig] = useState<Record<string, unknown> | null>(null);
  const [uploadFileName, setUploadFileName] = useState<string>("");
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [isCreatingProject, setIsCreatingProject] = useState(false);

  useEffect(() => {
    async function loadStories() {
      try {
        const data = await storiesAPI.list();
        setStories(data as Story[]);
      } catch (error) {
        console.error("Failed to load stories:", error);
      } finally {
        setIsLoading(false);
      }
    }
    loadStories();
  }, []);

  // Load project bibles when modal opens
  async function loadProjectBibles() {
    setLoadingBibles(true);
    setShowBibleModal(true);

    try {
      const bibles = await projectBibleAPI.list();
      setProjectBibles(bibles);
    } catch (error) {
      console.error("Failed to load project bibles:", error);
    } finally {
      setLoadingBibles(false);
    }
  }

  // Load world_config when a bible is selected
  async function selectProjectBible(bible: ProjectBibleSummary) {
    setSelectedBible(bible);
    setLoadingWorldConfig(true);

    try {
      const worldConfig = await projectBibleAPI.getWorldConfig(bible.id);
      setWorldConfigPreview(worldConfig);
    } catch (error) {
      console.error("Failed to load world_config:", error);
    } finally {
      setLoadingWorldConfig(false);
    }
  }

  // Create story with world_config from project bible
  async function createStoryFromBible() {
    if (!worldConfigPreview) return;

    try {
      const storyData = {
        title: `Story from ${worldConfigPreview.name}`,
        prompt: worldConfigPreview.description || "",
        world_config: worldConfigPreview.world_config,
        status: "draft"
      };

      const newStory = await storiesAPI.create(storyData) as Story;

      // Close modal and navigate to new story
      setShowBibleModal(false);
      setSelectedBible(null);
      setWorldConfigPreview(null);

      router.push(`/stories/${newStory.id}`);
    } catch (error) {
      console.error("Failed to create story:", error);
    }
  }

  // Handle file upload
  function handleFileUpload(event: React.ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    if (!file) return;

    setUploadError(null);
    setUploadFileName(file.name);

    const reader = new FileReader();
    reader.onload = (e) => {
      try {
        const content = e.target?.result as string;
        const parsed = JSON.parse(content);
        setUploadedConfig(parsed);
      } catch {
        setUploadError("Invalid JSON file. Please upload a valid world.config.json file.");
        setUploadedConfig(null);
      }
    };
    reader.onerror = () => {
      setUploadError("Failed to read file.");
      setUploadedConfig(null);
    };
    reader.readAsText(file);
  }

  // Create project from uploaded config
  async function createProjectFromUpload() {
    if (!uploadedConfig) return;

    setIsCreatingProject(true);
    try {
      // Extract name from config or use filename
      const projectName = (uploadedConfig.name as string) ||
                          uploadFileName.replace(/\.json$/, "") ||
                          "Imported Project";

      const newProject = await morpheusProjectsAPI.create({
        name: projectName,
        description: (uploadedConfig.description as string) || "Imported from world.config.json",
        world_config: uploadedConfig,
      });

      // Close modal and navigate to create a story with this project
      setShowUploadModal(false);
      setUploadedConfig(null);
      setUploadFileName("");

      // Navigate to new story page with project context
      router.push(`/stories/new?projectId=${newProject.id}`);
    } catch (error) {
      console.error("Failed to create project:", error);
      setUploadError("Failed to create project. Please try again.");
    } finally {
      setIsCreatingProject(false);
    }
  }

  const statusColors = {
    draft: "bg-[var(--muted)]",
    outlining: "bg-[var(--accent)]",
    writing: "bg-[var(--primary)]",
    completed: "bg-[var(--secondary)]",
    archived: "bg-[var(--border)]",
  };
  
  return (
    <DashboardLayout>
      <div className="p-8">
        <div className="max-w-6xl mx-auto">
          {/* Header */}
          <div className="flex items-center justify-between mb-8">
            <div>
              <h1 className="text-3xl font-bold">Welcome back</h1>
              <p className="text-[var(--muted)]">
                Manage your stories and narrative projects
              </p>
            </div>
          </div>

          {/* Quick Actions */}
          <Card className="mb-8">
            <CardHeader>
              <CardTitle>Quick Actions</CardTitle>
            </CardHeader>
            <CardContent className="flex gap-3 flex-wrap">
              <Link href="/stories/new">
                <Button>+ New Story</Button>
              </Link>
              <Button variant="secondary" onClick={loadProjectBibles}>
                📋 From Pitch
              </Button>
              <Button variant="secondary" onClick={() => setShowUploadModal(true)}>
                📂 Load World Bible
              </Button>
            </CardContent>
          </Card>

          {/* Recent Stories */}
          <div className="mb-8">
            <h2 className="text-xl font-semibold mb-4">Recent Stories</h2>
            {isLoading ? (
              <div className="text-[var(--muted)]">Loading stories...</div>
            ) : stories.length === 0 ? (
              <Card>
                <CardContent className="py-12 text-center">
                  <p className="text-[var(--muted)] mb-4">
                    No stories yet. Create your first narrative project!
                  </p>
                  <Link href="/stories/new">
                    <Button>Create Story</Button>
                  </Link>
                </CardContent>
              </Card>
            ) : (
              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
                {stories.slice(0, 6).map((story, index) => (
                  <Link key={story.id} href={`/stories/${story.id}`}>
                    <Card variant="interactive" className="h-full">
                      <CardHeader>
                        <div className="flex items-center gap-2">
                          <div
                            className={`w-2 h-2 rounded-full ${statusColors[story.status]}`}
                          />
                          <CardTitle>{story.title}</CardTitle>
                        </div>
                        <CardDescription>
                          {story.genre || "No genre"} • {story.length_tier || "No tier"}
                        </CardDescription>
                      </CardHeader>
                      <CardContent>
                        {/* Progress bar */}
                        <div className="mb-3">
                          <div className="h-2 bg-[var(--border)] rounded-full overflow-hidden">
                            <div
                              className="h-full bg-[var(--primary)] transition-all"
                              style={{ width: `${Math.min(100, (index + 1) * 25)}%` }}
                            />
                          </div>
                          <div className="text-xs text-[var(--muted)] mt-1">
                            {Math.min(100, (index + 1) * 25)}% complete
                          </div>
                        </div>
                        {/* Entity symbols */}
                        {story.active_entities && story.active_entities.length > 0 && (
                          <div className="flex gap-1">
                            {story.active_entities.slice(0, 4).map((_, i) => (
                              <span
                                key={i}
                                className="glyph text-sm"
                                style={{ color: ENTITY_COLORS[i % ENTITY_COLORS.length] }}
                              >
                                {ENTITY_SYMBOLS[i % ENTITY_SYMBOLS.length]}
                              </span>
                            ))}
                            {story.active_entities.length > 4 && (
                              <span className="text-xs text-[var(--muted)]">
                                +{story.active_entities.length - 4}
                              </span>
                            )}
                          </div>
                        )}
                      </CardContent>
                    </Card>
                  </Link>
                ))}
              </div>
            )}
          </div>

          {/* Usage Stats */}
          <Card>
            <CardHeader>
              <CardTitle>Usage This Month</CardTitle>
            </CardHeader>
            <CardContent>
              <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
                <div>
                  <div className="text-2xl font-bold">{stories.length}</div>
                  <div className="text-sm text-[var(--muted)]">Total Stories</div>
                </div>
                <div>
                  <div className="text-2xl font-bold">
                    {stories.filter((s) => s.status === "writing").length}
                  </div>
                  <div className="text-sm text-[var(--muted)]">In Progress</div>
                </div>
                <div>
                  <div className="text-2xl font-bold">
                    {stories.filter((s) => s.status === "completed").length}
                  </div>
                  <div className="text-sm text-[var(--muted)]">Completed</div>
                </div>
                <div>
                  <div className="text-2xl font-bold">
                    {stories.reduce((acc, s) => acc + (s.active_entities?.length || 0), 0)}
                  </div>
                  <div className="text-sm text-[var(--muted)]">Total Entities</div>
                </div>
              </div>
            </CardContent>
          </Card>
        </div>
      </div>

      {/* Project Bible Modal */}
      {showBibleModal && (
        <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50">
          <div className="bg-[var(--card)] rounded-lg shadow-xl max-w-2xl w-full mx-4 max-h-[80vh] overflow-hidden">
            <div className="p-6 border-b border-[var(--border)]">
              <div className="flex items-center justify-between">
                <h2 className="text-xl font-bold">Load Project Bible</h2>
                <button
                  onClick={() => {
                    setShowBibleModal(false);
                    setSelectedBible(null);
                    setWorldConfigPreview(null);
                  }}
                  className="text-[var(--muted)] hover:text-[var(--foreground)]"
                >
                  ✕
                </button>
              </div>
              <p className="text-sm text-[var(--muted)] mt-1">
                Select a project bible to import its world configuration
              </p>
            </div>

            <div className="p-6 overflow-y-auto max-h-[60vh]">
              {loadingBibles ? (
                <div className="text-center py-8 text-[var(--muted)]">
                  Loading project bibles...
                </div>
              ) : projectBibles.length === 0 ? (
                <div className="text-center py-8 text-[var(--muted)]">
                  No project bibles found. Create one in the World Bible app first.
                </div>
              ) : (
                <div className="space-y-3">
                  {projectBibles.map((bible) => (
                    <div
                      key={bible.id}
                      onClick={() => selectProjectBible(bible)}
                      className={`p-4 rounded-lg border cursor-pointer transition-colors ${
                        selectedBible?.id === bible.id
                          ? "border-[var(--primary)] bg-[var(--primary)]/10"
                          : "border-[var(--border)] hover:border-[var(--primary)]/50"
                      }`}
                    >
                      <div className="flex items-center justify-between">
                        <div>
                          <h3 className="font-medium">{bible.name}</h3>
                          {bible.description && (
                            <p className="text-sm text-[var(--muted)] line-clamp-2 mt-1">
                              {bible.description}
                            </p>
                          )}
                        </div>
                        <div className="text-right text-sm">
                          <div className={bible.has_world_config ? "text-green-500" : "text-[var(--muted)]"}>
                            {bible.has_world_config ? "✓ Has Config" : "No Config"}
                          </div>
                          {bible.entity_count !== null && (
                            <div className="text-[var(--muted)]">
                              {bible.entity_count} entities
                            </div>
                          )}
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              )}

              {/* World Config Preview */}
              {selectedBible && (
                <div className="mt-6 pt-6 border-t border-[var(--border)]">
                  <h3 className="font-medium mb-3">World Configuration Preview</h3>
                  {loadingWorldConfig ? (
                    <div className="text-[var(--muted)]">Loading configuration...</div>
                  ) : worldConfigPreview ? (
                    <div className="bg-[var(--muted)]/10 rounded-lg p-4 text-sm">
                      <pre className="whitespace-pre-wrap overflow-x-auto">
                        {JSON.stringify(worldConfigPreview.world_config, null, 2)}
                      </pre>
                    </div>
                  ) : (
                    <div className="text-[var(--muted)]">No configuration available</div>
                  )}
                </div>
              )}
            </div>

            <div className="p-6 border-t border-[var(--border)] flex justify-end gap-3">
              <Button
                variant="secondary"
                onClick={() => {
                  setShowBibleModal(false);
                  setSelectedBible(null);
                  setWorldConfigPreview(null);
                }}
              >
                Cancel
              </Button>
              <Button
                onClick={createStoryFromBible}
                disabled={!worldConfigPreview || loadingWorldConfig}
              >
                Create Story with Config
              </Button>
            </div>
          </div>
        </div>
      )}

      {/* Upload World Bible Modal */}
      {showUploadModal && (
        <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50">
          <div className="bg-[var(--card)] rounded-lg shadow-xl max-w-lg w-full mx-4">
            <div className="p-6 border-b border-[var(--border)]">
              <div className="flex items-center justify-between">
                <h2 className="text-xl font-bold">Load World Bible</h2>
                <button
                  onClick={() => {
                    setShowUploadModal(false);
                    setUploadedConfig(null);
                    setUploadFileName("");
                    setUploadError(null);
                  }}
                  className="text-[var(--muted)] hover:text-[var(--foreground)]"
                >
                  ✕
                </button>
              </div>
              <p className="text-sm text-[var(--muted)] mt-1">
                Import a world.config.json file from another project
              </p>
            </div>

            <div className="p-6">
              <div className="border-2 border-dashed border-[var(--border)] rounded-lg p-8 text-center">
                <input
                  type="file"
                  accept=".json"
                  onChange={handleFileUpload}
                  className="hidden"
                  id="world-config-upload"
                />
                <label
                  htmlFor="world-config-upload"
                  className="cursor-pointer block"
                >
                  <div className="text-4xl mb-3">📂</div>
                  <p className="text-[var(--foreground)] font-medium">
                    {uploadFileName || "Click to select world.config.json"}
                  </p>
                  <p className="text-sm text-[var(--muted)] mt-1">
                    or drag and drop
                  </p>
                </label>
              </div>

              {uploadError && (
                <div className="mt-4 p-3 bg-red-500/10 border border-red-500/30 rounded text-red-400 text-sm">
                  {uploadError}
                </div>
              )}

              {uploadedConfig && !uploadError && (
                <div className="mt-4 p-4 bg-[var(--background)] rounded border border-[var(--border)]">
                  <h3 className="font-medium mb-2">Preview</h3>
                  <div className="text-sm text-[var(--muted)] space-y-1">
                    <p><strong>Name:</strong> {String(uploadedConfig.name || uploadFileName)}</p>
                    {uploadedConfig.description ? (
                      <p><strong>Description:</strong> {String(uploadedConfig.description)}</p>
                    ) : null}
                    <p><strong>Keys:</strong> {Object.keys(uploadedConfig).join(", ")}</p>
                  </div>
                </div>
              )}
            </div>

            <div className="p-6 border-t border-[var(--border)] flex justify-end gap-3">
              <Button
                variant="secondary"
                onClick={() => {
                  setShowUploadModal(false);
                  setUploadedConfig(null);
                  setUploadFileName("");
                  setUploadError(null);
                }}
              >
                Cancel
              </Button>
              <Button
                onClick={createProjectFromUpload}
                disabled={!uploadedConfig || isCreatingProject}
              >
                {isCreatingProject ? "Creating..." : "Create Project"}
              </Button>
            </div>
          </div>
        </div>
      )}
    </DashboardLayout>
  );
}

