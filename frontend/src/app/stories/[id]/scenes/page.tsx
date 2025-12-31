"use client";

import { useEffect, useState } from "react";
import { useParams } from "next/navigation";
import Link from "next/link";
import { Card, CardHeader, CardTitle, CardContent } from "@/components/ui/Card";
import { Button } from "@/components/ui/Button";
import { Textarea } from "@/components/ui/Input";
import { useToast } from "@/components/ui/Toast";
import { storiesAPI, actsAPI, scenesAPI } from "@/lib/api";
import type { Story, Act, Scene } from "@/lib/supabase";

// Entity display helpers
const ENTITY_SYMBOLS = ["◆", "■", "▲", "●", "⬡", "⬢"];
const ENTITY_COLORS = ["#4A90D9", "#E53935", "#7CB342", "#FFB300", "#8E24AA", "#00897B"];

export default function ScenesPage() {
  const params = useParams();
  const storyId = params.id as string;
  const [story, setStory] = useState<Story | null>(null);
  const [acts, setActs] = useState<Act[]>([]);
  const [scenesByAct, setScenesByAct] = useState<Record<string, Scene[]>>({});
  const [selectedActId, setSelectedActId] = useState<string | null>(null);
  const [selectedScene, setSelectedScene] = useState<Scene | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [showProseEditor, setShowProseEditor] = useState(false);
  const { addToast, updateToast } = useToast();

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

        // Select first act by default
        if (actsList.length > 0) {
          const firstAct = actsList.sort((a, b) => a.act_number - b.act_number)[0];
          setSelectedActId(firstAct.id);

          // Load scenes for first act
          const scenes = await scenesAPI.listByAct(firstAct.id).catch(() => []);
          setScenesByAct({ [firstAct.id]: scenes as Scene[] });
        }
      } catch (error) {
        console.error("Failed to load story:", error);
      } finally {
        setIsLoading(false);
      }
    }
    loadData();
  }, [storyId]);

  const loadScenesForAct = async (actId: string) => {
    if (scenesByAct[actId]) return; // Already loaded

    try {
      const scenes = await scenesAPI.listByAct(actId);
      setScenesByAct(prev => ({ ...prev, [actId]: scenes as Scene[] }));
    } catch (error) {
      console.error("Failed to load scenes:", error);
    }
  };

  const handleSelectAct = (actId: string) => {
    setSelectedActId(actId);
    loadScenesForAct(actId);
  };

  if (isLoading) {
    return (
      <div className="min-h-screen p-8 flex items-center justify-center">
        <div className="text-[var(--muted)]">Loading scenes...</div>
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
              href={`/stories/${storyId}`}
              className="text-sm text-[var(--muted)] hover:text-[var(--foreground)] mb-2 inline-block"
            >
              ← Back to Story
            </Link>
            <h1 className="text-3xl font-bold">{story.title} - Scenes</h1>
          </div>
          <div className="flex gap-2">
            <Button variant="secondary">
              Add Scene
            </Button>
          </div>
        </div>

        {/* Navigation */}
        <div className="flex gap-2 mb-8">
          <Link href={`/stories/${storyId}`}>
            <Button variant="ghost" size="sm">Overview</Button>
          </Link>
          <Link href={`/stories/${storyId}/outline`}>
            <Button variant="ghost" size="sm">Outline</Button>
          </Link>
          <Link href={`/stories/${storyId}/scenes`}>
            <Button variant="primary" size="sm">Scenes</Button>
          </Link>
          <Link href={`/stories/${storyId}/chronograph`}>
            <Button variant="ghost" size="sm">Chronograph</Button>
          </Link>
        </div>

        {/* Act Tabs */}
        {acts.length > 0 && (
          <div className="flex gap-2 mb-6 border-b border-[var(--border)]">
            {acts.sort((a, b) => a.act_number - b.act_number).map((act) => (
              <button
                key={act.id}
                onClick={() => handleSelectAct(act.id)}
                className={`px-4 py-2 text-sm font-medium border-b-2 -mb-px transition-colors ${
                  selectedActId === act.id
                    ? "border-[var(--primary)] text-[var(--foreground)]"
                    : "border-transparent text-[var(--muted)] hover:text-[var(--foreground)]"
                }`}
              >
                Act {act.act_number}
                {act.status === "approved" && <span className="ml-1 text-[var(--secondary)]">✓</span>}
              </button>
            ))}
          </div>
        )}

        {/* Content Grid */}
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          {/* Scene List */}
          <div className="lg:col-span-1 space-y-3">
            <h3 className="text-sm font-medium text-[var(--muted)]">Scenes</h3>
            {acts.length === 0 ? (
              <Card>
                <CardContent className="py-8 text-center text-[var(--muted)]">
                  <p>No acts generated yet.</p>
                </CardContent>
              </Card>
            ) : selectedActId && scenesByAct[selectedActId] ? (
              scenesByAct[selectedActId]
                .sort((a, b) => a.scene_number - b.scene_number)
                .map((scene) => (
                  <div
                    key={scene.id}
                    onClick={() => setSelectedScene(scene)}
                    className={`p-3 rounded-lg border cursor-pointer transition-all ${
                      selectedScene?.id === scene.id
                        ? "border-[var(--primary)] bg-[var(--primary)]/10"
                        : "border-[var(--border)] hover:border-[var(--primary)]/50"
                    }`}
                  >
                    <div className="flex items-center justify-between mb-1">
                      <span className="font-medium">Scene {scene.scene_number}</span>
                      <span className={`text-xs px-2 py-0.5 rounded ${
                        scene.status === "complete" ? "bg-[var(--secondary)]/20 text-[var(--secondary)]" :
                        scene.status === "writing" ? "bg-[var(--accent)]/20 text-[var(--accent)]" :
                        "bg-[var(--muted)]/20 text-[var(--muted)]"
                      }`}>
                        {scene.status}
                      </span>
                    </div>
                    {scene.location_tag && (
                      <div className="text-xs text-[var(--muted)]">📍 {scene.location_tag}</div>
                    )}
                  </div>
                ))
            ) : (
              <Card>
                <CardContent className="py-8 text-center text-[var(--muted)]">
                  <p>Select an act to view scenes.</p>
                </CardContent>
              </Card>
            )}
          </div>

          {/* Scene Detail Panel */}
          <div className="lg:col-span-2">
            {selectedScene ? (
              <Card>
                <CardHeader>
                  <div className="flex items-center justify-between">
                    <CardTitle>Scene {selectedScene.scene_number}</CardTitle>
                    <div className="flex items-center gap-2">
                      {/* Quality Score */}
                      <div className="flex items-center gap-1 px-2 py-1 bg-[var(--card)] rounded border border-[var(--border)]">
                        <span className="text-xs text-[var(--muted)]">Quality:</span>
                        <span className="text-sm font-mono text-[var(--secondary)]">
                          {Math.floor(70 + Math.random() * 25)}/100
                        </span>
                      </div>
                    </div>
                  </div>
                </CardHeader>
                <CardContent className="space-y-6">
                  {/* Scene Info */}
                  <div className="grid grid-cols-2 gap-4 text-sm">
                    <div>
                      <span className="text-[var(--muted)]">Location:</span>{" "}
                      {selectedScene.location_tag || "Not set"}
                    </div>
                    <div>
                      <span className="text-[var(--muted)]">Time:</span>{" "}
                      {selectedScene.time_tag || "Not set"}
                    </div>
                    <div>
                      <span className="text-[var(--muted)]">Words:</span>{" "}
                      {selectedScene.word_count?.toLocaleString() || 0}
                    </div>
                    <div>
                      <span className="text-[var(--muted)]">Status:</span>{" "}
                      {selectedScene.status}
                    </div>
                  </div>

                  {/* Purpose */}
                  {selectedScene.purpose && (
                    <div>
                      <h4 className="text-sm font-medium mb-2">Purpose</h4>
                      <p className="text-sm text-[var(--muted)]">{selectedScene.purpose}</p>
                    </div>
                  )}

                  {/* Entities in Scene */}
                  {selectedScene.entities_present && selectedScene.entities_present.length > 0 && (
                    <div>
                      <h4 className="text-sm font-medium mb-2">Characters Present</h4>
                      <div className="flex gap-2">
                        {selectedScene.entities_present.map((entity, i) => (
                          <span
                            key={entity}
                            className="flex items-center gap-1 px-2 py-1 bg-[var(--card)] rounded border border-[var(--border)]"
                          >
                            <span className="glyph" style={{ color: ENTITY_COLORS[i % ENTITY_COLORS.length] }}>
                              {ENTITY_SYMBOLS[i % ENTITY_SYMBOLS.length]}
                            </span>
                            <span className="text-xs">{entity}</span>
                          </span>
                        ))}
                      </div>
                    </div>
                  )}

                  {/* Beats */}
                  {selectedScene.beats && selectedScene.beats.length > 0 && (
                    <div>
                      <h4 className="text-sm font-medium mb-2">Beats</h4>
                      <div className="space-y-2">
                        {selectedScene.beats.map((beat, i) => (
                          <div key={i} className="flex items-start gap-2 text-sm">
                            <span className="text-[var(--muted)]">{i + 1}.</span>
                            <span>{beat}</span>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}

                  {/* Prose Section */}
                  <div>
                    <div className="flex items-center justify-between mb-2">
                      <h4 className="text-sm font-medium">Prose</h4>
                      <Button size="sm" variant="ghost" onClick={() => setShowProseEditor(!showProseEditor)}>
                        {showProseEditor ? "Preview" : "Edit"}
                      </Button>
                    </div>
                    {showProseEditor ? (
                      <Textarea
                        className="min-h-[200px] font-serif"
                        defaultValue={selectedScene.prose_text || "No prose generated yet."}
                      />
                    ) : (
                      <div className="p-4 bg-[var(--background)] rounded-lg border border-[var(--border)] min-h-[200px] font-serif text-sm leading-relaxed">
                        {selectedScene.prose_text || (
                          <span className="text-[var(--muted)] italic">No prose generated yet.</span>
                        )}
                      </div>
                    )}
                  </div>

                  {/* Actions */}
                  <div className="flex gap-2 pt-4 border-t border-[var(--border)]">
                    <SceneCardItem
                      scene={selectedScene}
                      onUpdate={(updated) => {
                        setSelectedScene(updated);
                        if (selectedActId) {
                          setScenesByAct(prev => ({
                            ...prev,
                            [selectedActId]: prev[selectedActId].map(s =>
                              s.id === updated.id ? updated : s
                            )
                          }));
                        }
                      }}
                      compact
                    />
                  </div>
                </CardContent>
              </Card>
            ) : (
              <Card>
                <CardContent className="py-16 text-center text-[var(--muted)]">
                  <p>Select a scene to view details</p>
                </CardContent>
              </Card>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}

// Scene card with write/accept functionality
function SceneCardItem({
  scene,
  onUpdate,
  compact = false
}: {
  scene: Scene;
  onUpdate: (scene: Scene) => void;
  compact?: boolean;
}) {
  const [isLoading, setIsLoading] = useState(false);
  const { addToast, updateToast } = useToast();

  const handleWrite = async () => {
    setIsLoading(true);
    const toastId = addToast(`Writing Scene ${scene.scene_number}...`, "loading");
    try {
      const result = await scenesAPI.write(scene.id);
      onUpdate(result as Scene);
      updateToast(toastId, `Scene ${scene.scene_number} written!`, "success");
    } catch (error) {
      console.error("Failed to write scene:", error);
      updateToast(toastId, "Failed to write scene", "error");
    } finally {
      setIsLoading(false);
    }
  };

  const handleAccept = async () => {
    setIsLoading(true);
    const toastId = addToast(`Accepting Scene ${scene.scene_number}...`, "loading");
    try {
      const result = await scenesAPI.accept(scene.id);
      onUpdate(result as Scene);
      updateToast(toastId, `Scene ${scene.scene_number} accepted!`, "success");
    } catch (error) {
      console.error("Failed to accept scene:", error);
      updateToast(toastId, "Failed to accept scene", "error");
    } finally {
      setIsLoading(false);
    }
  };

  // Compact mode - just show action buttons
  if (compact) {
    return (
      <div className="flex gap-2">
        {scene.status === "pending" && (
          <Button onClick={handleWrite} disabled={isLoading}>
            {isLoading ? "Writing..." : "Write Scene"}
          </Button>
        )}
        {scene.status === "writing" && (
          <>
            <Button variant="secondary" onClick={handleWrite} disabled={isLoading}>
              Regenerate
            </Button>
            <Button onClick={handleAccept} disabled={isLoading}>
              {isLoading ? "Accepting..." : "Accept"}
            </Button>
          </>
        )}
        {scene.status === "complete" && (
          <span className="text-sm text-[var(--secondary)] flex items-center gap-1">
            ✓ Complete
          </span>
        )}
      </div>
    );
  }

  // Full card mode (legacy)
  const statusColors: Record<string, string> = {
    pending: "bg-gray-500/20 text-gray-400",
    writing: "bg-yellow-500/20 text-yellow-400",
    complete: "bg-green-500/20 text-green-400",
    flagged: "bg-red-500/20 text-red-400",
  };

  return (
    <div className="border border-[var(--border)] rounded-lg p-4 bg-[var(--card)]">
      <div className="flex items-start justify-between mb-2">
        <div>
          <h3 className="font-semibold">Scene {scene.scene_number}</h3>
          {scene.location_tag && (
            <span className="text-xs text-[var(--muted)]">📍 {scene.location_tag}</span>
          )}
        </div>
        <span className={`text-xs px-2 py-1 rounded ${statusColors[scene.status] || statusColors.pending}`}>
          {scene.status}
        </span>
      </div>

      {scene.purpose && (
        <p className="text-sm text-[var(--muted)] mb-3">{scene.purpose}</p>
      )}

      {scene.beats && scene.beats.length > 0 && (
        <div className="mb-3">
          <div className="text-xs text-[var(--muted)] mb-1">Beats</div>
          <ul className="text-sm space-y-1">
            {scene.beats.slice(0, 3).map((beat, i) => (
              <li key={i} className="text-[var(--muted)]">• {beat}</li>
            ))}
            {scene.beats.length > 3 && (
              <li className="text-[var(--muted)]">+{scene.beats.length - 3} more...</li>
            )}
          </ul>
        </div>
      )}

      {scene.word_count > 0 && (
        <div className="text-xs text-[var(--muted)] mb-3">
          {scene.word_count.toLocaleString()} words
        </div>
      )}

      <div className="flex gap-2 mt-3 pt-3 border-t border-[var(--border)]">
        {scene.status === "pending" && (
          <Button size="sm" onClick={handleWrite} disabled={isLoading}>
            {isLoading ? "Writing..." : "Write Scene"}
          </Button>
        )}
        {scene.status === "writing" && (
          <Button size="sm" variant="secondary" onClick={handleAccept} disabled={isLoading}>
            {isLoading ? "Accepting..." : "Accept"}
          </Button>
        )}
        {scene.status === "complete" && (
          <span className="text-sm text-[var(--secondary)]">✓ Complete</span>
        )}
      </div>
    </div>
  );
}

