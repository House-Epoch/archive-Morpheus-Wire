"use client";

import { useState, useEffect, useCallback } from "react";
import { useAppStore } from "@/lib/store";
import { FORMAT_CONFIGS } from "@/lib/lucidboard-types";
import type { TimelineCard } from "@/lib/lucidboard-types";
import { fetchAPI } from "@/lib/utils";
import { Toolbar } from "./toolbar";
import { Timeline } from "./timeline";
import { DetailPanel } from "./detail-panel";
import { PreviewPlayer } from "./preview-player";
import { StoryboardTutorial } from "./storyboard-tutorial";
import { ShortcutSheet } from "./shortcut-sheet";

interface LucidboardProps {
  projectId: string;
  runId: string;
  format: string;
}

export function Lucidboard({ projectId, runId, format }: LucidboardProps) {
  const config = FORMAT_CONFIGS[format] || FORMAT_CONFIGS.storyboard;
  const [previewOpen, setPreviewOpen] = useState(false);
  const [showShortcutSheet, setShowShortcutSheet] = useState(false);

  const {
    selectNextCard,
    selectPrevCard,
    lucidboardSelectedId,
    lucidboardCards,
    deleteCardById,
    insertCardAfter,
    setPlaybackSpeed,
    playbackSpeed,
    isPlaying,
    setIsPlaying,
    setPlayheadPosition,
    setPlaybackTimeSec,
    updateCardField,
    timelineZoom,
    setTimelineZoom,
  } = useAppStore();

  const deleteSelected = useCallback(async () => {
    const card = lucidboardCards.find((c) => c.id === lucidboardSelectedId);
    if (!card) return;
    try {
      const result = await fetchAPI<{ success: boolean }>(
        `/api/projects/${projectId}/produce/${runId}/frames/${card.itemPath}`,
        { method: "DELETE" }
      );
      if (result.success) deleteCardById(card.id);
    } catch (err) {
      console.error("Failed to delete frame:", err);
    }
  }, [lucidboardCards, lucidboardSelectedId, projectId, runId, deleteCardById]);

  const duplicateSelected = useCallback(async () => {
    const card = lucidboardCards.find((c) => c.id === lucidboardSelectedId);
    if (!card) return;
    try {
      const result = await fetchAPI<{ success: boolean; inserted_path: string }>(
        `/api/projects/${projectId}/produce/${runId}/frames/insert`,
        {
          method: "POST",
          body: JSON.stringify({
            after_item_path: card.itemPath,
            new_item: { image_prompt: card.imagePrompt },
          }),
        }
      );
      if (result.success) {
        const newCard: TimelineCard = {
          ...card,
          id: `dup-${Date.now()}`,
          itemPath: result.inserted_path,
          imageUrl: null,
          generatedAt: null,
          modelUsed: null,
          videoUrl: null,
        };
        insertCardAfter(card.id, newCard);
      }
    } catch (err) {
      console.error("Failed to duplicate frame:", err);
    }
  }, [lucidboardCards, lucidboardSelectedId, projectId, runId, insertCardAfter]);

  const nudgeTrimStart = useCallback(() => {
    const card = lucidboardCards.find((c) => c.id === lucidboardSelectedId);
    if (!card) return;
    const currentDur = card.duration ? parseFloat(card.duration) : 3;
    const newDur = Math.max(0.5, currentDur - 0.5);
    const newDuration = `${newDur.toFixed(1)}s`;
    updateCardField(card.id, "duration", newDuration);
    fetchAPI(
      `/api/projects/${projectId}/produce/${runId}/prompts/${card.itemPath}`,
      { method: "PUT", body: JSON.stringify({ updates: { duration: newDuration } }) }
    ).catch((err) => console.error("Failed to save trim:", err));
  }, [lucidboardCards, lucidboardSelectedId, projectId, runId, updateCardField]);

  const nudgeTrimEnd = useCallback(() => {
    const card = lucidboardCards.find((c) => c.id === lucidboardSelectedId);
    if (!card) return;
    const currentDur = card.duration ? parseFloat(card.duration) : 3;
    const newDur = Math.max(0.5, currentDur - 0.5);
    const newDuration = `${newDur.toFixed(1)}s`;
    updateCardField(card.id, "duration", newDuration);
    fetchAPI(
      `/api/projects/${projectId}/produce/${runId}/prompts/${card.itemPath}`,
      { method: "PUT", body: JSON.stringify({ updates: { duration: newDuration } }) }
    ).catch((err) => console.error("Failed to save trim:", err));
  }, [lucidboardCards, lucidboardSelectedId, projectId, runId, updateCardField]);

  // Keyboard navigation
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement).tagName;
      const isInput =
        tag === "INPUT" ||
        tag === "TEXTAREA" ||
        (e.target as HTMLElement).isContentEditable;
      if (isInput) return;

      // Arrow navigation
      if (e.key === "ArrowRight" || e.key === "ArrowDown") {
        e.preventDefault();
        selectNextCard();
      } else if (e.key === "ArrowLeft" || e.key === "ArrowUp") {
        e.preventDefault();
        selectPrevCard();

      // Space — open full preview
      } else if (e.key === " " && !e.ctrlKey && !e.metaKey) {
        e.preventDefault();
        setPreviewOpen(true);

      // J — reverse playback
      } else if (e.key === "j" || e.key === "J") {
        e.preventDefault();
        const next = playbackSpeed > 0 ? -1 : Math.max(-4, playbackSpeed - 1);
        setPlaybackSpeed(next);
        setIsPlaying(true);

      // K — pause / play toggle
      } else if (e.key === "k" || e.key === "K") {
        e.preventDefault();
        setIsPlaying(!isPlaying);

      // L — forward playback
      } else if (e.key === "l" || e.key === "L") {
        e.preventDefault();
        const next = playbackSpeed < 0 ? 1 : Math.min(4, playbackSpeed + 1);
        setPlaybackSpeed(next);
        setIsPlaying(true);

      // Delete / Backspace — delete selected clip
      } else if (e.key === "Delete" || e.key === "Backspace") {
        e.preventDefault();
        deleteSelected();

      // Cmd+D / Ctrl+D — duplicate selected clip
      } else if (e.key === "d" && (e.metaKey || e.ctrlKey)) {
        e.preventDefault();
        duplicateSelected();

      // [ — trim start in by 0.5s
      } else if (e.key === "[") {
        e.preventDefault();
        nudgeTrimStart();

      // ] — trim end in by 0.5s
      } else if (e.key === "]") {
        e.preventDefault();
        nudgeTrimEnd();

      // Cmd/Ctrl + = : zoom in
      } else if ((e.key === "=" || e.key === "+") && (e.metaKey || e.ctrlKey)) {
        e.preventDefault();
        setTimelineZoom(Math.min(4.0, timelineZoom + 0.25));

      // Cmd/Ctrl + - : zoom out
      } else if (e.key === "-" && (e.metaKey || e.ctrlKey)) {
        e.preventDefault();
        setTimelineZoom(Math.max(0.25, timelineZoom - 0.25));

      // Cmd/Ctrl + 0 : reset zoom
      } else if (e.key === "0" && (e.metaKey || e.ctrlKey)) {
        e.preventDefault();
        setTimelineZoom(1.0);

      // ? — toggle shortcut cheat sheet
      } else if (e.key === "?") {
        e.preventDefault();
        setShowShortcutSheet((v) => !v);

      // Home — jump to start
      } else if (e.key === "Home") {
        e.preventDefault();
        setPlayheadPosition(0);
        setPlaybackTimeSec(0);

      // End — jump to end
      } else if (e.key === "End") {
        e.preventDefault();
        setPlayheadPosition(1);
      }
    };

    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [
    selectNextCard,
    selectPrevCard,
    isPlaying,
    playbackSpeed,
    setIsPlaying,
    setPlaybackSpeed,
    setPlayheadPosition,
    setPlaybackTimeSec,
    deleteSelected,
    duplicateSelected,
    nudgeTrimStart,
    nudgeTrimEnd,
    timelineZoom,
    setTimelineZoom,
  ]);

  return (
    <div className="h-full flex flex-col overflow-hidden">
      {/* TOP: Toolbar */}
      <div data-tutorial="toolbar">
        <Toolbar
          projectId={projectId}
          runId={runId}
          config={config}
          onPreview={() => setPreviewOpen(true)}
        />
      </div>

      {/* MIDDLE: Detail panel + image viewer — takes all remaining space */}
      <div className="flex-1 min-h-0 overflow-hidden">
        <DetailPanel
          projectId={projectId}
          runId={runId}
          config={config}
        />
      </div>

      {/* BOTTOM: Timeline strip — fixed height */}
      <div className="h-[168px] shrink-0 border-t border-zinc-800" data-tutorial="timeline">
        <Timeline config={config} projectId={projectId} runId={runId} />
      </div>

      {previewOpen && (
        <PreviewPlayer config={config} onClose={() => setPreviewOpen(false)} />
      )}

      {showShortcutSheet && (
        <ShortcutSheet onClose={() => setShowShortcutSheet(false)} />
      )}

      {/* First-time tutorial overlay — disabled: clips off-screen */}
      {/* <StoryboardTutorial /> */}
    </div>
  );
}
