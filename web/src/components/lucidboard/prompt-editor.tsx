"use client";

import { useState, useEffect, useRef, useCallback } from "react";
import { useAppStore } from "@/lib/store";
import { cn, fetchAPI } from "@/lib/utils";
import type { FormatConfig, TimelineCard } from "@/lib/lucidboard-types";
import { Camera, MapPin, Users, Save, Loader2, CheckCircle2 } from "lucide-react";

// Maps frontend camelCase field names to backend snake_case API field names
const FIELD_TO_API: Record<string, string> = {
  imagePrompt: "image_prompt",
  videoPrompt: "video_prompt",
  soundPrompt: "sound_prompt",
  dialogue: "dialogue",
  duration: "duration",
};

type EditableFieldKey = keyof typeof FIELD_TO_API;

function getCardFieldValue(card: TimelineCard, field: EditableFieldKey): string {
  const raw = card[field as keyof TimelineCard];
  if (typeof raw === "string") return raw;
  if (raw != null) return JSON.stringify(raw);
  return "";
}

interface PromptEditorProps {
  card: TimelineCard;
  projectId: string;
  runId: string;
  config: FormatConfig;
}

export function PromptEditor({ card, projectId, runId, config }: PromptEditorProps) {
  const { updateCardPrompt, updateCardField } = useAppStore();

  // Local edits — only fields that differ from card state
  const [editedFields, setEditedFields] = useState<Partial<Record<EditableFieldKey, string>>>({});
  const [isSaving, setIsSaving] = useState(false);
  const [saveSuccess, setSaveSuccess] = useState(false);
  const [saveError, setSaveError] = useState(false);

  const hasChanges = Object.keys(editedFields).length > 0;

  // Reset edits when a different card is selected
  const prevCardIdRef = useRef(card.id);
  useEffect(() => {
    if (prevCardIdRef.current !== card.id) {
      prevCardIdRef.current = card.id;
      setEditedFields({});
      setSaveSuccess(false);
      setSaveError(false);
    }
  }, [card.id]);

  const updateField = useCallback((field: EditableFieldKey, value: string) => {
    const originalValue = getCardFieldValue(card, field);
    if (value === originalValue) {
      // Edited back to original — remove from dirty set
      setEditedFields((prev) => {
        const next = { ...prev };
        delete next[field];
        return next;
      });
    } else {
      setEditedFields((prev) => ({ ...prev, [field]: value }));
    }
  }, [card]);

  const getFieldValue = useCallback((field: EditableFieldKey): string => {
    if (field in editedFields) return editedFields[field] ?? "";
    return getCardFieldValue(card, field);
  }, [card, editedFields]);

  const isFieldDirty = useCallback((field: EditableFieldKey): boolean => {
    return field in editedFields;
  }, [editedFields]);

  // Save all changed fields in a single API call
  const saveChanges = useCallback(async () => {
    if (!hasChanges) return;
    setIsSaving(true);
    setSaveSuccess(false);
    setSaveError(false);

    // Build backend update payload
    const updates: Record<string, unknown> = {};
    for (const [field, value] of Object.entries(editedFields)) {
      const apiField = FIELD_TO_API[field];
      if (apiField) updates[apiField] = value;
    }

    try {
      await fetchAPI(
        `/api/projects/${projectId}/produce/${runId}/prompts/${card.itemPath}`,
        { method: "PUT", body: JSON.stringify({ updates }) }
      );

      // Sync saved values into store
      for (const [field, value] of Object.entries(editedFields)) {
        if (field === "imagePrompt") {
          updateCardPrompt(card.id, value!);
        } else {
          updateCardField(card.id, field as keyof TimelineCard, value!);
        }
      }

      setEditedFields({});
      setSaveSuccess(true);
      setTimeout(() => setSaveSuccess(false), 3000);
    } catch (err) {
      console.error("Failed to save prompt changes:", err);
      setSaveError(true);
      setTimeout(() => setSaveError(false), 5000);
    } finally {
      setIsSaving(false);
    }
  }, [hasChanges, editedFields, projectId, runId, card.itemPath, card.id, updateCardPrompt, updateCardField]);

  // Expose flush for imagePrompt (used by image-viewer before generating)
  useEffect(() => {
    (window as unknown as Record<string, unknown>).__lucidboard_flush_prompt = () => {
      if (hasChanges) saveChanges();
    };
    return () => {
      delete (window as unknown as Record<string, unknown>).__lucidboard_flush_prompt;
    };
  }, [hasChanges, saveChanges]);

  // Warn before leaving with unsaved changes
  useEffect(() => {
    if (!hasChanges) return;
    const handler = (e: BeforeUnloadEvent) => {
      e.preventDefault();
      e.returnValue = "";
    };
    window.addEventListener("beforeunload", handler);
    return () => window.removeEventListener("beforeunload", handler);
  }, [hasChanges]);

  const inputClasses = "w-full bg-secondary/50 border border-border rounded-lg p-3 text-sm resize-y focus:outline-none focus:ring-2 focus:ring-ring transition-shadow duration-300";
  const dirtyRing = "ring-2 ring-amber-400/60";

  // Determine which fields to show
  const fields: {
    field: EditableFieldKey;
    label: string;
    multiline: boolean;
    italic?: boolean;
    placeholder: string;
    minHeight: string;
    show: boolean;
  }[] = [
    { field: "imagePrompt", label: "Image Prompt", multiline: true, placeholder: "Image generation prompt...", minHeight: "160px", show: true },
    { field: "dialogue", label: "Dialogue", multiline: true, italic: true, placeholder: "Character dialogue...", minHeight: "60px", show: card.dialogue !== undefined },
    { field: "videoPrompt", label: "Video Prompt", multiline: true, placeholder: "Video generation prompt...", minHeight: "80px", show: card.videoPrompt !== undefined },
    { field: "soundPrompt", label: "Sound Prompt", multiline: true, placeholder: "Sound/music prompt...", minHeight: "60px", show: card.soundPrompt !== undefined },
    { field: "duration", label: "Duration", multiline: false, placeholder: "e.g. 3s, 5s", minHeight: "0", show: card.duration !== undefined },
  ];

  return (
    <div className="p-3 space-y-2">
      {/* Header: card label + save controls */}
      <div className="flex items-center justify-between gap-2">
        <h3 className="text-sm font-semibold">{card.label}</h3>
        <div className="flex items-center gap-2 flex-shrink-0">
          {hasChanges && (
            <span className="text-[10px] text-amber-400">
              {Object.keys(editedFields).length} unsaved
            </span>
          )}
          {saveSuccess && (
            <span className="flex items-center gap-1 text-xs text-green-400 animate-fade-in">
              <CheckCircle2 className="h-3.5 w-3.5" /> Saved
            </span>
          )}
          {saveError && (
            <span className="text-xs text-destructive">Save failed</span>
          )}
          <button
            onClick={saveChanges}
            disabled={isSaving || !hasChanges}
            className={cn(
              "flex items-center gap-1.5 px-2.5 py-1 text-xs rounded-md transition-all",
              hasChanges
                ? "bg-primary text-primary-foreground hover:bg-primary/90"
                : "bg-secondary text-muted-foreground cursor-not-allowed opacity-50"
            )}
            title={hasChanges ? "Save changes" : "No unsaved changes"}
          >
            {isSaving ? <Loader2 className="h-3 w-3 animate-spin" /> : <Save className="h-3 w-3" />}
            Save
          </button>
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

      {/* Editable fields */}
      {fields.filter((f) => f.show).map(({ field, label, multiline, italic, placeholder, minHeight }) => (
        <div key={field} className="space-y-1">
          <label className="text-xs font-medium text-muted-foreground uppercase tracking-wider">
            {label}
          </label>
          {multiline ? (
            <textarea
              value={getFieldValue(field)}
              onChange={(e) => updateField(field, e.target.value)}
              className={cn(inputClasses, italic && "italic", isFieldDirty(field) && dirtyRing)}
              style={{ minHeight }}
              placeholder={placeholder}
            />
          ) : (
            <input
              type="text"
              value={getFieldValue(field)}
              onChange={(e) => updateField(field, e.target.value)}
              className={cn(inputClasses, isFieldDirty(field) && dirtyRing)}
              placeholder={placeholder}
            />
          )}
        </div>
      ))}

      {/* Beat — read-only */}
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
    </div>
  );
}
