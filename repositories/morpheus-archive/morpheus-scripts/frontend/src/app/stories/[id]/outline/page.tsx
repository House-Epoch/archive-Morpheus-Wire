"use client";

import { useEffect, useState } from "react";
import { useParams } from "next/navigation";
import Link from "next/link";
import { Card, CardHeader, CardTitle, CardContent } from "@/components/ui/Card";
import { Button } from "@/components/ui/Button";
import { useToast } from "@/components/ui/Toast";
import { storiesAPI, outlineCardsAPI } from "@/lib/api";
import type { Story } from "@/lib/supabase";

interface OutlineCard {
  id: string;
  act: number;
  scene_number: number;
  story_position: number;
  title: string;
  summary: string;
  primary_color: string;
  is_locked: boolean;
}

// Mock options for demonstration - in production these would come from AI
interface OutlineOption {
  id: string;
  title: string;
  summary: string;
  tension: number;
  selected: boolean;
}

interface ActOptions {
  act: number;
  options: OutlineOption[];
  selectedId: string | null;
}

const ACTS = [1, 2, 3];
const ACT_LABELS = { 1: "Setup", 2: "Confrontation", 3: "Resolution" };

// Generate mock options for demonstration
function generateMockOptions(act: number): OutlineOption[] {
  const templates = {
    1: [
      { title: "Quiet Opening", summary: "Begin with character in their ordinary world, subtle hints of conflict", tension: 2 },
      { title: "In Medias Res", summary: "Start in the middle of action, flashback to explain", tension: 7 },
      { title: "Mystery Hook", summary: "Open with an intriguing question or puzzle", tension: 5 },
    ],
    2: [
      { title: "Rising Stakes", summary: "Escalate conflict through a series of challenges", tension: 6 },
      { title: "Dark Night", summary: "Character faces their greatest fear, all seems lost", tension: 9 },
      { title: "Revelation", summary: "A major secret is revealed, changing everything", tension: 7 },
    ],
    3: [
      { title: "Triumphant Victory", summary: "Character overcomes through strength and allies", tension: 4 },
      { title: "Pyrrhic Win", summary: "Victory comes at great personal cost", tension: 6 },
      { title: "Bittersweet End", summary: "Resolution with both gains and losses", tension: 5 },
    ],
  };
  return (templates[act as keyof typeof templates] || templates[1]).map((t, i) => ({
    id: `act${act}-opt${i}`,
    ...t,
    selected: false,
  }));
}

export default function OutlinePage() {
  const params = useParams();
  const storyId = params.id as string;
  const [story, setStory] = useState<Story | null>(null);
  const [outlineCards, setOutlineCards] = useState<OutlineCard[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [isGenerating, setIsGenerating] = useState(false);
  const [activeAct, setActiveAct] = useState(1);
  const [actOptions, setActOptions] = useState<ActOptions[]>([]);
  const [operatorMode, setOperatorMode] = useState(false);
  const { addToast, updateToast } = useToast();

  // Initialize act options
  useEffect(() => {
    setActOptions(ACTS.map(act => ({
      act,
      options: generateMockOptions(act),
      selectedId: null,
    })));
  }, []);

  useEffect(() => {
    async function loadData() {
      try {
        const [storyData, cardsData] = await Promise.all([
          storiesAPI.get(storyId),
          outlineCardsAPI.listByStory(storyId).catch(() => [])
        ]);
        setStory(storyData as Story);
        setOutlineCards(cardsData as OutlineCard[]);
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
      updateToast(toastId, "Outline generation started!", "success");

      // Reload outline cards after a delay
      setTimeout(async () => {
        const cards = await outlineCardsAPI.listByStory(storyId).catch(() => []);
        setOutlineCards(cards as OutlineCard[]);
      }, 2000);
    } catch (error) {
      console.error("Failed to generate outline:", error);
      updateToast(toastId, "Failed to generate outline", "error");
    } finally {
      setIsGenerating(false);
    }
  };

  if (isLoading) {
    return (
      <div className="min-h-screen p-8 flex items-center justify-center">
        <div className="text-[var(--muted)]">Loading outline...</div>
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
            <h1 className="text-3xl font-bold">{story.title} - Outline</h1>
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
            <Button variant="ghost" size="sm">Overview</Button>
          </Link>
          <Link href={`/stories/${storyId}/outline`}>
            <Button variant="primary" size="sm">Outline</Button>
          </Link>
          <Link href={`/stories/${storyId}/scenes`}>
            <Button variant="ghost" size="sm">Scenes</Button>
          </Link>
          <Link href={`/stories/${storyId}/chronograph`}>
            <Button variant="ghost" size="sm">Chronograph</Button>
          </Link>
        </div>

        {/* Main Content Grid */}
        <div className="grid grid-cols-1 lg:grid-cols-4 gap-6">
          {/* Left: Act Tabs and Options */}
          <div className="lg:col-span-3 space-y-4">
            {/* Act Tabs */}
            <div className="flex gap-2 p-1 bg-[var(--card)] rounded-lg">
              {ACTS.map((act) => {
                const actData = actOptions.find(a => a.act === act);
                const isSelected = actData?.selectedId !== null;
                return (
                  <button
                    key={act}
                    onClick={() => setActiveAct(act)}
                    className={`flex-1 px-4 py-2 rounded-md text-sm font-medium transition-colors ${
                      activeAct === act
                        ? "bg-[var(--primary)] text-white"
                        : "hover:bg-[var(--border)]"
                    }`}
                  >
                    <span className="flex items-center justify-center gap-2">
                      {isSelected && <span className="text-[var(--secondary)]">✓</span>}
                      Act {act}: {ACT_LABELS[act as keyof typeof ACT_LABELS]}
                    </span>
                  </button>
                );
              })}
            </div>

            {/* 3 Options for Current Act */}
            <Card>
              <CardHeader>
                <div className="flex items-center justify-between">
                  <CardTitle>Choose Direction for Act {activeAct}</CardTitle>
                  <Button size="sm" variant="secondary" onClick={handleGenerateOutline} disabled={isGenerating}>
                    {isGenerating ? "Generating..." : "Regenerate Options"}
                  </Button>
                </div>
              </CardHeader>
              <CardContent>
                <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                  {actOptions.find(a => a.act === activeAct)?.options.map((option) => {
                    const isSelected = actOptions.find(a => a.act === activeAct)?.selectedId === option.id;
                    return (
                      <div
                        key={option.id}
                        onClick={() => {
                          setActOptions(prev => prev.map(a =>
                            a.act === activeAct ? { ...a, selectedId: option.id } : a
                          ));
                        }}
                        className={`p-4 rounded-lg border-2 cursor-pointer transition-all ${
                          isSelected
                            ? "border-[var(--primary)] bg-[var(--primary)]/10"
                            : "border-[var(--border)] hover:border-[var(--primary)]/50"
                        }`}
                      >
                        <div className="flex items-center justify-between mb-2">
                          <h4 className="font-semibold">{option.title}</h4>
                          <span className={isSelected ? "text-[var(--primary)]" : "text-[var(--muted)]"}>
                            {isSelected ? "●" : "○"}
                          </span>
                        </div>
                        <p className="text-sm text-[var(--muted)] mb-3">{option.summary}</p>
                        <div className="flex items-center gap-2">
                          <span className="text-xs text-[var(--muted)]">Tension:</span>
                          <div className="flex-1 h-2 bg-[var(--border)] rounded-full overflow-hidden">
                            <div
                              className="h-full bg-gradient-to-r from-[var(--secondary)] to-[var(--accent)]"
                              style={{ width: `${option.tension * 10}%` }}
                            />
                          </div>
                          <span className="text-xs font-mono">{option.tension}/10</span>
                        </div>
                      </div>
                    );
                  })}
                </div>
              </CardContent>
            </Card>

            {/* Existing Outline Cards */}
            {outlineCards.length > 0 && (
              <Card>
                <CardHeader>
                  <CardTitle>Generated Outline</CardTitle>
                </CardHeader>
                <CardContent>
                  <div className="space-y-3">
                    {outlineCards
                      .filter(c => c.act === activeAct)
                      .sort((a, b) => a.story_position - b.story_position)
                      .map((card) => (
                        <div
                          key={card.id}
                          className="border-l-4 pl-4 py-2 bg-[var(--background)] rounded-r"
                          style={{ borderLeftColor: card.primary_color || 'var(--primary)' }}
                        >
                          <div className="flex items-center justify-between mb-1">
                            <span className="text-xs text-[var(--muted)]">Scene {card.scene_number}</span>
                            {card.is_locked && <span className="text-xs text-[var(--accent)]">🔒</span>}
                          </div>
                          <h3 className="font-semibold">{card.title}</h3>
                          <p className="text-sm text-[var(--muted)]">{card.summary}</p>
                        </div>
                      ))}
                  </div>
                </CardContent>
              </Card>
            )}
          </div>

          {/* Right: Operator Mode Panel */}
          <div className="space-y-4">
            <Card>
              <CardHeader>
                <div className="flex items-center justify-between">
                  <CardTitle className="text-sm">Operator Mode</CardTitle>
                  <button
                    onClick={() => setOperatorMode(!operatorMode)}
                    className={`w-10 h-5 rounded-full transition-colors ${
                      operatorMode ? "bg-[var(--primary)]" : "bg-[var(--border)]"
                    }`}
                  >
                    <div className={`w-4 h-4 rounded-full bg-white transition-transform ${
                      operatorMode ? "translate-x-5" : "translate-x-0.5"
                    }`} />
                  </button>
                </div>
              </CardHeader>
              <CardContent className="text-sm text-[var(--muted)]">
                {operatorMode ? (
                  <div className="space-y-3">
                    <p>Advanced controls enabled</p>
                    <div className="space-y-2">
                      <label className="block">
                        <span className="text-xs">Tension Target</span>
                        <input type="range" min="1" max="10" className="w-full" />
                      </label>
                      <label className="block">
                        <span className="text-xs">Pacing</span>
                        <select className="w-full p-1 rounded border border-[var(--border)] bg-[var(--background)] text-xs">
                          <option>Slow burn</option>
                          <option>Balanced</option>
                          <option>Fast-paced</option>
                        </select>
                      </label>
                    </div>
                  </div>
                ) : (
                  <p>Enable for advanced outline controls</p>
                )}
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle className="text-sm">Progress</CardTitle>
              </CardHeader>
              <CardContent>
                <div className="space-y-2">
                  {ACTS.map((act) => {
                    const actData = actOptions.find(a => a.act === act);
                    const isComplete = actData?.selectedId !== null;
                    return (
                      <div key={act} className="flex items-center gap-2">
                        <span className={isComplete ? "text-[var(--secondary)]" : "text-[var(--muted)]"}>
                          {isComplete ? "✓" : "○"}
                        </span>
                        <span className="text-sm">Act {act}</span>
                      </div>
                    );
                  })}
                </div>
                <Button
                  className="w-full mt-4"
                  size="sm"
                  disabled={!actOptions.every(a => a.selectedId !== null)}
                >
                  Finalize Outline →
                </Button>
              </CardContent>
            </Card>
          </div>
        </div>
      </div>
    </div>
  );
}

