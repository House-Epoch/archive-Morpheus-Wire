"use client";

import { useState, useEffect, useRef, useCallback } from "react";
import { useAppStore } from "@/lib/store";
import { fetchAPI } from "@/lib/utils";
import type { FormatConfig, TimelineCard } from "@/lib/lucidboard-types";
import { Camera, MapPin, Users, Save, Loader2 } from "lucide-react";

interface PromptEditorProps {
  card: TimelineCard;
  projectId: string;
  runId: string;
  config: FormatConfig;
}

export function PromptEditor({ card, projectId, runId, config }: PromptEditorProps) {
  const { updateCardPrompt } = useAppStore();
  const [localPrompt, setLocalPrompt] = useState(card.imagePrompt);
  const [saveState, setSaveState] = useState<"idle" | "saving" | "saved" | "error">("idle");
  const debounceRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const lastSavedRef = useRef(card.imagePrompt);

  // Sync local prompt when card changes (different card selected)
  useEffect(() => {
    setLocalPrompt(card.imagePrompt);
    lastSavedRef.current = card.imagePrompt;
    setSaveState("idle");
  }, [card.id, card.imagePrompt]);

  const savePrompt = useCallback(async (prompt: string) => {
    if (prompt === lastSavedRef.current) return;

    setSaveState("saving");
    try {
      await fetchAPI(
        `/api/projects/${projectId}/produce/${runId}/prompts/${card.itemPath}`,
        {
          method: "PUT",
          body: JSON.stringify({ image_prompt: prompt }),
        }
      );
      lastSavedRef.current = prompt;
      updateCardPrompt(card.id, prompt);
      setSaveState("saved");
      setTimeout(() => setSaveState("idle"), 1500);
    } catch {
      setSaveState("error");
      setTimeout(() => setSaveState("idle"), 3000);
    }
  }, [projectId, runId, card.itemPath, card.id, updateCardPrompt]);

  // Expose flush function for image-viewer to call before generating
  useEffect(() => {
    (window as unknown as Record<string, unknown>).__lucidboard_flush_prompt = () => {
      if (debounceRef.current) {
        clearTimeout(debounceRef.current);
        debounceRef.current = null;
      }
      if (localPrompt !== lastSavedRef.current) {
        savePrompt(localPrompt);
      }
    };
    return () => {
      delete (window as unknown as Record<string, unknown>).__lucidboard_flush_prompt;
    };
  }, [localPrompt, savePrompt]);

  const handleChange = (value: string) => {
    setLocalPrompt(value);

    // Debounce save
    if (debounceRef.current) clearTimeout(debounceRef.current);
    debounceRef.current = setTimeout(() => {
      savePrompt(value);
    }, 800);
  };

  // Cleanup debounce on unmount
  useEffect(() => {
    return () => {
      if (debounceRef.current) clearTimeout(debounceRef.current);
    };
  }, []);

  return (
    <div className="p-4 space-y-3">
      {/* Card label */}
      <div className="flex items-center justify-between">
        <h3 className="text-sm font-semibold">{card.label}</h3>
        <div className="flex items-center gap-1.5 text-xs text-muted-foreground">
          {saveState === "saving" && (
            <>
              <Loader2 className="h-3 w-3 animate-spin" />
              <span>Saving...</span>
            </>
          )}
          {saveState === "saved" && (
            <>
              <Save className="h-3 w-3 text-green-400" />
              <span className="text-green-400">Saved</span>
            </>
          )}
          {saveState === "error" && (
            <span className="text-destructive">Save failed</span>
          )}
        </div>
      </div>

      {/* Metadata pills */}
      <div className="flex flex-wrap gap-1.5">
        {card.camera && (
          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-secondary text-[10px] text-muted-foreground">
            <Camera className="h-2.5 w-2.5" />
            {card.camera}
          </span>
        )}
        {card.location && (
          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-secondary text-[10px] text-muted-foreground">
            <MapPin className="h-2.5 w-2.5" />
            {card.location}
          </span>
        )}
        {card.characters.length > 0 && (
          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-secondary text-[10px] text-muted-foreground">
            <Users className="h-2.5 w-2.5" />
            {card.characters.join(", ")}
          </span>
        )}
      </div>

      {/* Image prompt textarea */}
      <div className="space-y-1">
        <label className="text-xs font-medium text-muted-foreground uppercase tracking-wider">
          Image Prompt
        </label>
        <textarea
          value={localPrompt}
          onChange={(e) => handleChange(e.target.value)}
          className="w-full min-h-[160px] bg-secondary/50 border border-border rounded-lg p-3 text-sm resize-y focus:outline-none focus:ring-2 focus:ring-ring"
          placeholder="Image generation prompt..."
        />
      </div>

      {/* Read-only sections */}
      {card.beat && (
        <div className="space-y-1">
          <label className="text-xs font-medium text-muted-foreground uppercase tracking-wider">
            Beat
          </label>
          <p className="text-sm text-muted-foreground bg-secondary/30 rounded-lg p-2">
            {card.beat}
          </p>
        </div>
      )}

      {card.dialogue && (
        <div className="space-y-1">
          <label className="text-xs font-medium text-muted-foreground uppercase tracking-wider">
            Dialogue
          </label>
          <p className="text-sm text-muted-foreground bg-secondary/30 rounded-lg p-2 italic">
            {card.dialogue}
          </p>
        </div>
      )}

      {card.videoPrompt && (
        <div className="space-y-1">
          <label className="text-xs font-medium text-muted-foreground uppercase tracking-wider">
            Video Prompt
          </label>
          <p className="text-sm text-muted-foreground bg-secondary/30 rounded-lg p-2">
            {typeof card.videoPrompt === "string" ? card.videoPrompt : JSON.stringify(card.videoPrompt)}
          </p>
        </div>
      )}

      {card.dialoguePrompt && (
        <div className="space-y-1">
          <label className="text-xs font-medium text-muted-foreground uppercase tracking-wider">
            Dialogue Prompt
          </label>
          <p className="text-sm text-muted-foreground bg-secondary/30 rounded-lg p-2">
            {typeof card.dialoguePrompt === "string" ? card.dialoguePrompt : JSON.stringify(card.dialoguePrompt)}
          </p>
        </div>
      )}

      {card.soundPrompt && (
        <div className="space-y-1">
          <label className="text-xs font-medium text-muted-foreground uppercase tracking-wider">
            Sound Prompt
          </label>
          <p className="text-sm text-muted-foreground bg-secondary/30 rounded-lg p-2">
            {card.soundPrompt}
          </p>
        </div>
      )}

      {card.duration && (
        <div className="space-y-1">
          <label className="text-xs font-medium text-muted-foreground uppercase tracking-wider">
            Duration
          </label>
          <p className="text-sm text-muted-foreground bg-secondary/30 rounded-lg p-2">
            {card.duration}
          </p>
        </div>
      )}
    </div>
  );
}
