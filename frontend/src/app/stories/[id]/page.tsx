"use client";

import { useEffect, useState } from "react";
import { useParams } from "next/navigation";
import Link from "next/link";
import { Card, CardHeader, CardTitle, CardContent } from "@/components/ui/Card";
import { Button } from "@/components/ui/Button";
import { TagList } from "@/components/tags/TagBadge";
import { useToast } from "@/components/ui/Toast";
import { storiesAPI, actsAPI, scenesAPI } from "@/lib/api";
import type { Story, Act, Scene } from "@/lib/supabase";

// Entity display helpers
const ENTITY_SYMBOLS = ["◆", "■", "▲", "●", "⬡", "⬢"];
const ENTITY_COLORS = ["#4A90D9", "#E53935", "#7CB342", "#FFB300", "#8E24AA", "#00897B"];

// Mock agent tasks for demonstration
const MOCK_AGENT_TASKS = [
  { id: "1", type: "writing", description: "Writing Scene 3 of Act 2", progress: 65, status: "running" },
  { id: "2", type: "analysis", description: "Analyzing character consistency", progress: 100, status: "complete" },
  { id: "3", type: "pending", description: "Generate Act 3 outline", progress: 0, status: "pending" },
];

export default function StoryPage() {
  const params = useParams();
  const storyId = params.id as string;
  const [story, setStory] = useState<Story | null>(null);
  const [acts, setActs] = useState<Act[]>([]);
  const [scenes, setScenes] = useState<Scene[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [isGenerating, setIsGenerating] = useState(false);
  const { addToast, updateToast } = useToast();

  // Calculate progress
  const totalScenes = scenes.length || 1;
  const completedScenes = scenes.filter(s => s.status === "complete").length;
  const progressPercent = Math.round((completedScenes / totalScenes) * 100);

  useEffect(() => {
    async function loadData() {
      try {
        const [storyData, actsData] = await Promise.all([
          storiesAPI.get(storyId),
          actsAPI.listByStory(storyId).catch(() => [])
        ]);
        setStory(storyData as Story);
        const actsList = actsData as Act[];
        setActs(actsList);

        // Load scenes for all acts
        if (actsList.length > 0) {
          const allScenes: Scene[] = [];
          for (const act of actsList) {
            const actScenes = await scenesAPI.listByAct(act.id).catch(() => []);
            allScenes.push(...(actScenes as Scene[]));
          }
          setScenes(allScenes);
        }
      } catch (error) {
        console.error("Failed to load story:", error);
      } finally {
        setIsLoading(false);
      }
    }
    loadData();
  }, [storyId]);

  const handleGenerateOutline = async () => {
    setIsGenerating(true);
    const toastId = addToast("Generating outline...", "loading");

    try {
      await storiesAPI.generateOutline(storyId);
      updateToast(toastId, "Outline generation started! Check back soon.", "success");

      // Reload acts after a short delay
      setTimeout(async () => {
        const newActs = await actsAPI.listByStory(storyId).catch(() => []);
        setActs(newActs as Act[]);
      }, 2000);
    } catch (error) {
      console.error("Failed to generate outline:", error);
      updateToast(toastId, "Failed to generate outline. Please try again.", "error");
    } finally {
      setIsGenerating(false);
    }
  };
  
  if (isLoading) {
    return (
      <div className="min-h-screen p-8 flex items-center justify-center">
        <div className="text-[var(--muted)]">Loading story...</div>
      </div>
    );
  }
  
  if (!story) {
    return (
      <div className="min-h-screen p-8 flex items-center justify-center">
        <div className="text-center">
          <h1 className="text-2xl font-bold mb-4">Story not found</h1>
          <Link href="/dashboard">
            <Button>Back to Dashboard</Button>
          </Link>
        </div>
      </div>
    );
  }
  
  return (
    <div className="min-h-screen p-8">
      <div className="max-w-6xl mx-auto">
        {/* Header */}
        <div className="flex items-center justify-between mb-8">
          <div>
            <Link
              href="/dashboard"
              className="text-sm text-[var(--muted)] hover:text-[var(--foreground)] mb-2 inline-block"
            >
              ← Back to Dashboard
            </Link>
            <h1 className="text-3xl font-bold">{story.title}</h1>
            <div className="flex items-center gap-4 mt-2 text-[var(--muted)]">
              <span>{story.genre || "No genre"}</span>
              <span>•</span>
              <span>{story.length_tier?.replace("_", " ") || "No tier"}</span>
              <span>•</span>
              <span className="capitalize">{story.status}</span>
            </div>
          </div>
          <div className="flex gap-2">
            <Button
              variant="secondary"
              onClick={handleGenerateOutline}
              disabled={isGenerating}
            >
              {isGenerating ? "Generating..." : "Generate Outline"}
            </Button>
          </div>
        </div>

        {/* Navigation */}
        <div className="flex gap-2 mb-8">
          <Link href={`/stories/${storyId}`}>
            <Button variant="primary" size="sm">Overview</Button>
          </Link>
          <Link href={`/stories/${storyId}/outline`}>
            <Button variant="ghost" size="sm">Outline</Button>
          </Link>
          <Link href={`/stories/${storyId}/scenes`}>
            <Button variant="ghost" size="sm">Scenes</Button>
          </Link>
          <Link href={`/stories/${storyId}/chronograph`}>
            <Button variant="ghost" size="sm">Chronograph</Button>
          </Link>
        </div>
        
        {/* Progress Bar */}
        <Card className="mb-6">
          <CardContent className="py-4">
            <div className="flex items-center justify-between mb-2">
              <span className="text-sm font-medium">Story Progress</span>
              <span className="text-sm text-[var(--muted)]">{progressPercent}%</span>
            </div>
            <div className="h-3 bg-[var(--border)] rounded-full overflow-hidden">
              <div
                className="h-full bg-gradient-to-r from-[var(--primary)] to-[var(--secondary)] transition-all"
                style={{ width: `${progressPercent}%` }}
              />
            </div>
            <div className="flex justify-between mt-2 text-xs text-[var(--muted)]">
              <span>{completedScenes} of {totalScenes} scenes complete</span>
              <span>{acts.filter(a => a.status === "approved").length} of {acts.length} acts approved</span>
            </div>
          </CardContent>
        </Card>

        {/* Content */}
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          {/* Main info */}
          <div className="lg:col-span-2 space-y-6">
            {/* Story Prompt */}
            <Card>
              <CardHeader>
                <CardTitle>Story Prompt</CardTitle>
              </CardHeader>
              <CardContent>
                <p className="text-[var(--muted)]">
                  {story.prompt || "No prompt provided"}
                </p>
              </CardContent>
            </Card>

            {/* Cast Cards */}
            {story.active_entities && story.active_entities.length > 0 && (
              <Card>
                <CardHeader>
                  <CardTitle>Cast</CardTitle>
                </CardHeader>
                <CardContent>
                  <div className="grid grid-cols-2 md:grid-cols-3 gap-3">
                    {story.active_entities.map((entity, i) => (
                      <div
                        key={entity}
                        className="p-3 bg-[var(--background)] rounded-lg border border-[var(--border)] flex items-center gap-3"
                      >
                        <span
                          className="glyph text-2xl"
                          style={{ color: ENTITY_COLORS[i % ENTITY_COLORS.length] }}
                        >
                          {ENTITY_SYMBOLS[i % ENTITY_SYMBOLS.length]}
                        </span>
                        <div>
                          <div className="font-medium text-sm">{entity.replace(/\[CHAR_|\]/g, "").replace(/_/g, " ")}</div>
                          <div className="text-xs text-[var(--muted)]">
                            {scenes.filter(s => s.entities_present?.includes(entity)).length} scenes
                          </div>
                        </div>
                      </div>
                    ))}
                  </div>
                </CardContent>
              </Card>
            )}

            {/* Conflict Flags */}
            <Card>
              <CardHeader>
                <CardTitle>Conflict Flags</CardTitle>
              </CardHeader>
              <CardContent>
                {scenes.filter(s => s.status === "flagged").length > 0 ? (
                  <div className="space-y-2">
                    {scenes.filter(s => s.status === "flagged").map((scene) => (
                      <div key={scene.id} className="flex items-center gap-2 p-2 bg-[var(--destructive)]/10 rounded border border-[var(--destructive)]/30">
                        <span className="text-[var(--destructive)]">⚠</span>
                        <span className="text-sm">Scene {scene.scene_number}: Needs attention</span>
                      </div>
                    ))}
                  </div>
                ) : (
                  <p className="text-sm text-[var(--muted)]">No conflicts detected ✓</p>
                )}
              </CardContent>
            </Card>

            {/* Acts Section */}
            <Card>
              <CardHeader>
                <div className="flex items-center justify-between">
                  <CardTitle>Story Acts</CardTitle>
                  {acts.length === 0 && (
                    <Button
                      size="sm"
                      onClick={handleGenerateOutline}
                      disabled={isGenerating}
                    >
                      {isGenerating ? "Generating..." : "Generate"}
                    </Button>
                  )}
                </div>
              </CardHeader>
              <CardContent>
                {acts.length === 0 ? (
                  <div className="text-center py-8 text-[var(--muted)]">
                    <p>No acts generated yet.</p>
                    <p className="text-sm mt-2">Click &quot;Generate Outline&quot; to create your story structure.</p>
                  </div>
                ) : (
                  <div className="space-y-4">
                    {acts.sort((a, b) => a.act_number - b.act_number).map((act) => (
                      <ActCard
                        key={act.id}
                        act={act}
                        storyId={storyId}
                        onUpdate={(updatedAct) => {
                          setActs(prev => prev.map(a => a.id === updatedAct.id ? updatedAct : a));
                        }}
                      />
                    ))}
                  </div>
                )}
              </CardContent>
            </Card>
          </div>
          
          {/* Sidebar */}
          <div className="space-y-6">
            {/* Agent Tasks */}
            <Card>
              <CardHeader>
                <CardTitle>Agent Tasks</CardTitle>
              </CardHeader>
              <CardContent className="space-y-3">
                {MOCK_AGENT_TASKS.map((task) => (
                  <div key={task.id} className="space-y-1">
                    <div className="flex items-center justify-between text-sm">
                      <span className={
                        task.status === "running" ? "text-[var(--accent)]" :
                        task.status === "complete" ? "text-[var(--secondary)]" :
                        "text-[var(--muted)]"
                      }>
                        {task.status === "running" ? "⟳" : task.status === "complete" ? "✓" : "○"}
                      </span>
                      <span className="flex-1 ml-2 truncate">{task.description}</span>
                    </div>
                    {task.status === "running" && (
                      <div className="h-1 bg-[var(--border)] rounded-full overflow-hidden">
                        <div
                          className="h-full bg-[var(--accent)] transition-all"
                          style={{ width: `${task.progress}%` }}
                        />
                      </div>
                    )}
                  </div>
                ))}
              </CardContent>
            </Card>

            {/* Quick Actions */}
            <Card>
              <CardHeader>
                <CardTitle>Quick Actions</CardTitle>
              </CardHeader>
              <CardContent className="space-y-2">
                <Link href={`/stories/${storyId}/outline`} className="block">
                  <Button variant="secondary" className="w-full justify-start">
                    📝 Edit Outline
                  </Button>
                </Link>
                <Link href={`/stories/${storyId}/scenes`} className="block">
                  <Button variant="secondary" className="w-full justify-start">
                    🎬 Manage Scenes
                  </Button>
                </Link>
                <Link href={`/stories/${storyId}/chronograph`} className="block">
                  <Button variant="secondary" className="w-full justify-start">
                    📊 Open Chronograph
                  </Button>
                </Link>
                <Link href={`/stories/${storyId}/export`} className="block">
                  <Button variant="secondary" className="w-full justify-start">
                    📤 Export Story
                  </Button>
                </Link>
              </CardContent>
            </Card>

            {/* Story Info */}
            <Card>
              <CardHeader>
                <CardTitle>Story Info</CardTitle>
              </CardHeader>
              <CardContent className="space-y-2 text-sm">
                <div className="flex justify-between">
                  <span className="text-[var(--muted)]">Created</span>
                  <span>{new Date(story.created_at).toLocaleDateString()}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-[var(--muted)]">Updated</span>
                  <span>{new Date(story.updated_at).toLocaleDateString()}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-[var(--muted)]">Total Words</span>
                  <span>{scenes.reduce((acc, s) => acc + (s.word_count || 0), 0).toLocaleString()}</span>
                </div>
              </CardContent>
            </Card>
          </div>
        </div>
      </div>
    </div>
  );
}

// ActCard component for displaying individual acts
function ActCard({
  act,
  storyId,
  onUpdate
}: {
  act: Act;
  storyId: string;
  onUpdate: (act: Act) => void;
}) {
  const [isLoading, setIsLoading] = useState(false);
  const { addToast, updateToast } = useToast();

  const statusColors = {
    pending: "border-l-[var(--accent)]",
    approved: "border-l-[var(--secondary)]",
    rejected: "border-l-[var(--destructive)]",
  };

  const statusIcons = {
    pending: "⏳",
    approved: "✓",
    rejected: "✗",
  };

  const handleApprove = async () => {
    setIsLoading(true);
    const toastId = addToast("Approving act...", "loading");
    try {
      const result = await actsAPI.approve(act.id);
      onUpdate(result as Act);
      updateToast(toastId, `Act ${act.act_number} approved!`, "success");
    } catch (error) {
      console.error("Failed to approve act:", error);
      updateToast(toastId, "Failed to approve act", "error");
    } finally {
      setIsLoading(false);
    }
  };

  const handleReject = async () => {
    setIsLoading(true);
    const toastId = addToast("Rejecting act...", "loading");
    try {
      const result = await actsAPI.reject(act.id);
      onUpdate(result as Act);
      updateToast(toastId, `Act ${act.act_number} rejected`, "info");
    } catch (error) {
      console.error("Failed to reject act:", error);
      updateToast(toastId, "Failed to reject act", "error");
    } finally {
      setIsLoading(false);
    }
  };

  const handleSpin = async () => {
    setIsLoading(true);
    const toastId = addToast("Generating new version...", "loading");
    try {
      const result = await actsAPI.spin(act.id);
      onUpdate(result as Act);
      updateToast(toastId, `New version of Act ${act.act_number} generated!`, "success");
    } catch (error) {
      console.error("Failed to spin act:", error);
      updateToast(toastId, "Failed to generate new version", "error");
    } finally {
      setIsLoading(false);
    }
  };

  const content = act.content as { title?: string; summary?: string; scenes?: unknown[] } | null;

  return (
    <div className={`border-l-4 ${statusColors[act.status]} bg-[var(--card)] rounded-r p-4`}>
      <div className="flex items-start justify-between">
        <div className="flex-1">
          <div className="flex items-center gap-2 mb-2">
            <span className="text-lg font-semibold">Act {act.act_number}</span>
            <span className="text-sm">{statusIcons[act.status]}</span>
            {act.version > 1 && (
              <span className="text-xs text-[var(--muted)]">v{act.version}</span>
            )}
          </div>
          {content?.title && (
            <h4 className="font-medium mb-1">{content.title}</h4>
          )}
          {content?.summary && (
            <p className="text-sm text-[var(--muted)] mb-2">{content.summary}</p>
          )}
          {content?.scenes && (
            <p className="text-xs text-[var(--muted)]">
              {(content.scenes as unknown[]).length} scene(s) planned
            </p>
          )}
        </div>

        {act.status === "pending" && (
          <div className="flex gap-2 ml-4">
            <Button
              size="sm"
              variant="secondary"
              onClick={handleApprove}
              disabled={isLoading}
            >
              Approve
            </Button>
            <Button
              size="sm"
              variant="ghost"
              onClick={handleReject}
              disabled={isLoading}
            >
              Reject
            </Button>
            <Button
              size="sm"
              variant="ghost"
              onClick={handleSpin}
              disabled={isLoading}
            >
              Spin
            </Button>
          </div>
        )}
      </div>
    </div>
  );
}
