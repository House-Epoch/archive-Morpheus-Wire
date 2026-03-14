"use client";

import { useState, useEffect, useRef, useCallback } from "react";
import { useAppStore } from "@/lib/store";
import { fetchAPI } from "@/lib/utils";
import type { FormatConfig, TimelineCard } from "@/lib/lucidboard-types";
import { Camera, MapPin, Users, Save, Loader2 } from "lucide-react";

// Maps frontend camelCase field names to backend snake_case API field names
const FIELD_TO_API: Record<string, string> = {
  imagePrompt: "image_prompt",
  videoPrompt: "video_prompt",
  soundPrompt: "sound_prompt",
  dialogue: "dialogue",
  duration: "duration",
};

type SaveState = "idle" | "saving" | "saved" | "error";

interface EditableFieldProps {
  card: TimelineCard;
  field: keyof typeof FIELD_TO_API;
  label: string;
  projectId: string;
  runId: string;
  multiline?: boolean;
  italic?: boolean;
  placeholder?: string;
  minHeight?: string;
}

/**
 * A single editable prompt field with debounced save.
 */
function EditableField({
  card,
  field,
  label,
  projectId,
  runId,
  multiline = true,
  italic = false,
  placeholder,
  minHeight = "80px",
}: EditableFieldProps) {
  const { updateCardPrompt, updateCardField } = useAppStore();
  const rawValue = card[field as keyof TimelineCard];
  const initialValue = typeof rawValue === "string" ? rawValue : rawValue ? JSON.stringify(rawValue) : "";

  const [localValue, setLocalValue] = useState(initialValue);
  const [saveState, setSaveState] = useState<SaveState>("idle");
  const debounceRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const lastSavedRef = useRef(initialValue);

  // Sync when card changes (different card selected)
  useEffect(() => {
    const v = typeof card[field as keyof TimelineCard] === "string"
      ? (card[field as keyof TimelineCard] as string)
      : card[field as keyof TimelineCard]
        ? JSON.stringify(card[field as keyof TimelineCard])
        : "";
    setLocalValue(v);
    lastSavedRef.current = v;
    setSaveState("idle");
  }, [card.id, card[field as keyof TimelineCard]]);

  const saveValue = useCallback(async (value: string) => {
    if (value === lastSavedRef.current) return;

    setSaveState("saving");
    const apiField = FIELD_TO_API[field];
    try {
      await fetchAPI(
        `/api/projects/${projectId}/produce/${runId}/prompts/${card.itemPath}`,
        {
          method: "PUT",
          body: JSON.stringify({ updates: { [apiField]: value } }),
        }
      );
      lastSavedRef.current = value;
      // Use the specific updater for imagePrompt (keeps backward compat), generic for others
      if (field === "imagePrompt") {
        updateCardPrompt(card.id, value);
      } else {
        updateCardField(card.id, field as keyof TimelineCard, value);
      }
      setSaveState("saved");
      setTimeout(() => setSaveState("idle"), 1500);
    } catch {
      setSaveState("error");
      setTimeout(() => setSaveState("idle"), 3000);
    }
  }, [projectId, runId, card.itemPath, card.id, field, updateCardPrompt, updateCardField]);

  const handleChange = (value: string) => {
    setLocalValue(value);
    if (debounceRef.current) clearTimeout(debounceRef.current);
    debounceRef.current = setTimeout(() => {
      saveValue(value);
    }, 800);
  };

  // Expose flush for imagePrompt (used by image-viewer before generating)
  useEffect(() => {
    if (field === "imagePrompt") {
      (window as unknown as Record<string, unknown>).__lucidboard_flush_prompt = () => {
        if (debounceRef.current) {
          clearTimeout(debounceRef.current);
          debounceRef.current = null;
        }
        if (localValue !== lastSavedRef.current) {
          saveValue(localValue);
        }
      };
      return () => {
        delete (window as unknown as Record<string, unknown>).__lucidboard_flush_prompt;
      };
    }
  }, [field, localValue, saveValue]);

  // Cleanup debounce on unmount
  useEffect(() => {
    return () => {
      if (debounceRef.current) clearTimeout(debounceRef.current);
    };
  }, []);

  const inputClasses = "w-full bg-secondary/50 border border-border rounded-lg p-3 text-sm resize-y focus:outline-none focus:ring-2 focus:ring-ring";

  return (
    <div className="space-y-1">
      <div className="flex items-center justify-between">
        <label className="text-xs font-medium text-muted-foreground uppercase tracking-wider">
          {label}
        </label>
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
      {multiline ? (
        <textarea
          value={localValue}
          onChange={(e) => handleChange(e.target.value)}
          className={`${inputClasses} ${italic ? "italic" : ""}`}
          style={{ minHeight }}
          placeholder={placeholder || `${label}...`}
        />
      ) : (
        <input
          type="text"
          value={localValue}
          onChange={(e) => handleChange(e.target.value)}
          className={`${inputClasses} ${italic ? "italic" : ""}`}
          placeholder={placeholder || `${label}...`}
        />
      )}
    </div>
  );
}

interface PromptEditorProps {
  card: TimelineCard;
  projectId: string;
  runId: string;
  config: FormatConfig;
}

export function PromptEditor({ card, projectId, runId, config }: PromptEditorProps) {
  return (
    <div className="p-3 space-y-2">
      {/* Card label */}
      <div className="flex items-center justify-between">
        <h3 className="text-sm font-semibold">{card.label}</h3>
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

      {/* Image prompt — always shown */}
      <EditableField
        card={card}
        field="imagePrompt"
        label="Image Prompt"
        projectId={projectId}
        runId={runId}
        minHeight="160px"
        placeholder="Image generation prompt..."
      />

      {/* Beat — read-only structural/contextual field */}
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

      {/* Dialogue — editable */}
      {card.dialogue !== undefined && (
        <EditableField
          card={card}
          field="dialogue"
          label="Dialogue"
          projectId={projectId}
          runId={runId}
          italic
          minHeight="60px"
          placeholder="Character dialogue..."
        />
      )}

      {/* Video prompt — editable */}
      {card.videoPrompt !== undefined && (
        <EditableField
          card={card}
          field="videoPrompt"
          label="Video Prompt"
          projectId={projectId}
          runId={runId}
          minHeight="80px"
          placeholder="Video generation prompt..."
        />
      )}

      {/* Sound prompt — editable */}
      {card.soundPrompt !== undefined && (
        <EditableField
          card={card}
          field="soundPrompt"
          label="Sound Prompt"
          projectId={projectId}
          runId={runId}
          minHeight="60px"
          placeholder="Sound/music prompt..."
        />
      )}

      {/* Duration — editable, single-line input */}
      {card.duration !== undefined && (
        <EditableField
          card={card}
          field="duration"
          label="Duration"
          projectId={projectId}
          runId={runId}
          multiline={false}
          placeholder="e.g. 3s, 5s"
        />
      )}
    </div>
  );
}
