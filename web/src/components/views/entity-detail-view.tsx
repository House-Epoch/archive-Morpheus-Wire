"use client";

import { useState, useRef, useEffect } from "react";
import {
  ArrowLeft, User, MapPin, Package, Upload, Sparkles, Save,
  Loader2, Images, CheckCircle2, AlertCircle, MinusCircle, Trash2, Scan
} from "lucide-react";
import * as ScrollArea from "@radix-ui/react-scroll-area";
import { fetchAPI, fetchAPIFormData, API_BASE_URL, cn } from "@/lib/utils";
import { useAppStore } from "@/lib/store";
import { ReferenceModal } from "@/components/modals/reference-modal";

interface CharacterAppearance {
  body?: string;
  head_face?: string;
  voice?: string;
  clothing?: string;
}

interface WorldEntity {
  tag: string;
  name: string;
  description?: string;
  imagePath?: string;
  relationships?: string[];
  scenes?: number[];
  role?: string;
  age?: string;
  gender?: string;
  appearance?: string | CharacterAppearance;
  clothing?: string;
  personality?: string;
  psychology?: string;
  summary?: string;
  want?: string;
  need?: string;
  flaw?: string;
  backstory?: string;
  voice_signature?: string;
  emotional_tells?: Record<string, string>;
  physicality?: string;
  speech_patterns?: string;
  // v2 location fields
  structures?: string;
  north?: string;
  east?: string;
  south?: string;
  west?: string;
  // Legacy location fields
  time_of_day?: string;
  view_north?: string;
  view_east?: string;
  view_south?: string;
  view_west?: string;
}

function computeDossierStatus(
  entity: WorldEntity,
  tabType: string
): { level: "complete" | "partial" | "empty"; filled: number; total: number } {
  let fields: (string | undefined)[] = [];

  if (tabType === "characters") {
    // v2: nested appearance subfields + psychology; fallback to v1 flat fields
    const appearance = entity.appearance;
    const appearanceFields = typeof appearance === 'object'
      ? [appearance?.body, appearance?.head_face, appearance?.voice, appearance?.clothing]
      : [appearance as string | undefined, entity.clothing];
    fields = [
      entity.summary, ...appearanceFields,
      entity.psychology || entity.personality,
    ];
  } else if (tabType === "locations") {
    // v2: summary, structures, directional views; fallback to v1 names
    fields = [
      entity.summary || entity.description,
      entity.structures,
      entity.north || entity.view_north,
      entity.east || entity.view_east,
      entity.south || entity.view_south,
      entity.west || entity.view_west,
    ];
  } else {
    // Props: v2 summary + appearance; fallback to v1 description
    fields = [entity.summary || entity.description, (entity as any).appearance];
  }

  const filled = fields.filter((f) => f && f.trim().length > 0).length;
  const total = fields.length;
  const hasImage = !!(entity.imagePath);
  const totalWithImage = total + 1;
  const filledWithImage = filled + (hasImage ? 1 : 0);

  const ratio = total > 0 ? filled / total : 0;
  const level =
    ratio >= 0.8 && hasImage ? "complete" :
    ratio >= 0.3 || hasImage ? "partial" :
    "empty";

  return { level, filled: filledWithImage, total: totalWithImage };
}

function getEntityIcon(tabType: string) {
  switch (tabType) {
    case "characters": return User;
    case "locations": return MapPin;
    case "props": return Package;
    default: return User;
  }
}

function getTagColorClasses(tag: string): string {
  if (tag.startsWith("CHAR_")) return "text-blue-400 bg-blue-500/10 border-blue-500/20";
  if (tag.startsWith("LOC_")) return "text-green-400 bg-green-500/10 border-green-500/20";
  if (tag.startsWith("PROP_")) return "text-orange-400 bg-orange-500/10 border-orange-500/20";
  return "text-primary bg-primary/10 border-primary/20";
}

// ─── Dossier Field ────────────────────────────────────────────────────────────

type AccentColor = "blue" | "green" | "purple" | "red" | "orange" | "muted";

type FieldHighlight = "analyzed" | "unsaved" | null;

function DossierField({
  label,
  value,
  onChange,
  placeholder,
  multiline = false,
  rows = 10,
  accent = "muted",
  highlight = null,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  placeholder?: string;
  multiline?: boolean;
  rows?: number;
  accent?: AccentColor;
  highlight?: FieldHighlight;
}) {
  const accentMap: Record<AccentColor, string> = {
    blue: "text-blue-400",
    green: "text-green-400",
    purple: "text-purple-400",
    red: "text-red-400",
    orange: "text-orange-400",
    muted: "text-muted-foreground",
  };

  const highlightRing =
    highlight === "analyzed"
      ? "ring-2 ring-red-400/80 animate-pulse-subtle"
      : highlight === "unsaved"
      ? "ring-2 ring-amber-400/60"
      : "";

  const baseInputClass = "w-full px-3 py-2.5 bg-card border border-border rounded-md text-sm focus:outline-none focus:ring-1 focus:ring-primary/50 placeholder:text-muted-foreground/40 transition-shadow duration-300";

  return (
    <div className="space-y-1.5">
      <label className={cn("text-[11px] font-semibold uppercase tracking-wider", accentMap[accent])}>
        {label}
      </label>
      {multiline ? (
        <textarea
          value={value}
          onChange={(e) => onChange(e.target.value)}
          placeholder={placeholder}
          rows={rows}
          className={cn(baseInputClass, "resize-y leading-relaxed", highlightRing)}
        />
      ) : (
        <input
          type="text"
          value={value}
          onChange={(e) => onChange(e.target.value)}
          placeholder={placeholder}
          className={cn(baseInputClass, highlightRing)}
        />
      )}
    </div>
  );
}

// ─── Entity Detail View ───────────────────────────────────────────────────────

interface EntityDetailViewProps {
  entity: WorldEntity;
  tabType: string;
  projectId?: string;
  onBack: () => void;
  onRefresh: () => void;
  onDelete?: (tag: string, name: string) => void;
}

export function EntityDetailView({
  entity: initialEntity,
  tabType,
  projectId,
  onBack,
  onRefresh,
  onDelete,
}: EntityDetailViewProps) {
  const { addPipelineProcess, updatePipelineProcess } = useAppStore();
  const [entity, setEntity] = useState<WorldEntity>(initialEntity);

  // Edit state — all fields always editable; save button appears on change
  const [editedFields, setEditedFields] = useState<Partial<WorldEntity>>({});
  const [isSaving, setIsSaving] = useState(false);
  const [saveSuccess, setSaveSuccess] = useState(false);

  // Image state
  const [localImageUrl, setLocalImageUrl] = useState<string | null>(null);
  const [imageCacheBuster, setImageCacheBuster] = useState(Date.now());
  const [imgLoaded, setImgLoaded] = useState(!!initialEntity.imagePath);
  const [isGenerating, setIsGenerating] = useState(false);
  const [isUploading, setIsUploading] = useState(false);
  const [isDraggingOver, setIsDraggingOver] = useState(false);
  const [referenceModalOpen, setReferenceModalOpen] = useState(false);
  const [isAnalyzing, setIsAnalyzing] = useState(false);
  const [analyzeResult, setAnalyzeResult] = useState<{ count: number; fields: string[] } | null>(null);
  const [analyzeError, setAnalyzeError] = useState<string | null>(null);
  const [highlightedFields, setHighlightedFields] = useState<Set<string>>(new Set());
  const highlightTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const Icon = getEntityIcon(tabType);
  const tagColor = getTagColorClasses(entity.tag);
  const tagType =
    tabType === "characters" ? "character" :
    tabType === "locations" ? "location" :
    "prop";

  const dossierStatus = computeDossierStatus({ ...entity, imagePath: localImageUrl || entity.imagePath }, tabType);
  const hasChanges = Object.keys(editedFields).length > 0;

  // Sync local entity state when parent passes new data (e.g. after loadWorld refresh)
  // Preserve editedFields so local unsaved work is not lost
  useEffect(() => {
    setEntity(initialEntity);
  }, [initialEntity]);

  // Warn on browser navigation away (tab close, reload) with unsaved changes
  useEffect(() => {
    if (!hasChanges) return;
    const handler = (e: BeforeUnloadEvent) => {
      e.preventDefault();
      e.returnValue = "";
    };
    window.addEventListener("beforeunload", handler);
    return () => window.removeEventListener("beforeunload", handler);
  }, [hasChanges]);

  // Guarded back handler — confirms if there are unsaved changes
  const handleBack = () => {
    if (hasChanges) {
      const confirmed = window.confirm(
        "You have unsaved changes. Leave without saving?"
      );
      if (!confirmed) return;
    }
    setEditedFields({});
    onBack();
  };

  // Clean up highlight timer on unmount
  useEffect(() => {
    return () => {
      if (highlightTimerRef.current) clearTimeout(highlightTimerRef.current);
    };
  }, []);

  // Determine highlight state for a given field key
  const getFieldHighlight = (fieldKey: string): FieldHighlight => {
    if (highlightedFields.has(fieldKey)) return "analyzed";
    if (fieldKey in editedFields) return "unsaved";
    return null;
  };

  const updateField = (field: keyof WorldEntity, value: string) => {
    // Resolve the original value for this field
    let originalValue: string;
    const fieldStr = field as string;
    if (fieldStr.startsWith("appearance.")) {
      const subKey = fieldStr.replace("appearance.", "") as keyof CharacterAppearance;
      originalValue = (typeof entity.appearance === "object" ? entity.appearance?.[subKey] : "") ?? "";
    } else {
      originalValue = (entity[field] as string) ?? "";
    }

    // If edited back to original, remove from editedFields (no longer dirty)
    if (value === originalValue) {
      setEditedFields((prev) => {
        const next = { ...prev };
        delete (next as any)[fieldStr];
        return next;
      });
    } else {
      setEditedFields((prev) => ({ ...prev, [fieldStr]: value }));
    }
  };

  const getFieldValue = (field: keyof WorldEntity): string => {
    if (field in editedFields) return (editedFields[field] as string) ?? "";
    return (entity[field] as string) ?? "";
  };

  const saveChanges = async () => {
    if (!projectId || !hasChanges) return;
    setIsSaving(true);
    setSaveSuccess(false);
    try {
      await fetchAPI(`/api/projects/${projectId}/world/entity/${entity.tag}`, {
        method: "PATCH",
        body: JSON.stringify(editedFields),
      });
      setEntity((prev) => ({ ...prev, ...editedFields }));
      setEditedFields({});
      setSaveSuccess(true);
      setTimeout(() => setSaveSuccess(false), 3000);
      // Don't call onRefresh() - local state already updated via setEntity
    } catch (err) {
      console.error("Failed to save entity:", err);
    } finally {
      setIsSaving(false);
    }
  };

  const handleImageUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file || !projectId) return;

    const validTypes = ["image/png", "image/jpeg", "image/jpg", "image/webp"];
    if (!validTypes.includes(file.type)) return;

    setIsUploading(true);
    try {
      const formData = new FormData();
      formData.append("file", file);
      const result = await fetchAPIFormData<{
        success: boolean;
        imagePath?: string;
        error?: string;
      }>(
        `/api/projects/${projectId}/references/upload?tag=${encodeURIComponent(entity.tag)}`,
        formData
      );

      if (result.success && result.imagePath) {
        const url = result.imagePath.startsWith("http")
          ? result.imagePath
          : `${API_BASE_URL}/api/images/${encodeURIComponent(result.imagePath)}?t=${Date.now()}`;
        await new Promise<void>((r) => {
          const img = new window.Image();
          img.onload = img.onerror = () => r();
          img.src = url;
        });
        setImgLoaded(false);
        setLocalImageUrl(result.imagePath);
        setImageCacheBuster(Date.now());
        setEntity((prev) => ({ ...prev, imagePath: result.imagePath }));
        // Don't call onRefresh() - local state already updated, prevents view flash
      }
    } catch (err) {
      console.error("Upload failed:", err);
    } finally {
      setIsUploading(false);
      if (fileInputRef.current) fileInputRef.current.value = "";
    }
  };

  const uploadImageFile = async (file: File) => {
    const validTypes = ["image/png", "image/jpeg", "image/jpg", "image/webp"];
    if (!validTypes.includes(file.type) || !projectId) return;
    setIsUploading(true);
    try {
      const formData = new FormData();
      formData.append("file", file);
      const result = await fetchAPIFormData<{ success: boolean; imagePath?: string; error?: string }>(
        `/api/projects/${projectId}/references/upload?tag=${encodeURIComponent(entity.tag)}`,
        formData
      );
      if (result.success && result.imagePath) {
        const url = result.imagePath.startsWith("http")
          ? result.imagePath
          : `${API_BASE_URL}/api/images/${encodeURIComponent(result.imagePath)}?t=${Date.now()}`;
        await new Promise<void>((r) => {
          const img = new window.Image();
          img.onload = img.onerror = () => r();
          img.src = url;
        });
        setImgLoaded(false);
        setLocalImageUrl(result.imagePath);
        setImageCacheBuster(Date.now());
        setEntity((prev) => ({ ...prev, imagePath: result.imagePath }));
        // Don't call onRefresh() - local state already updated, prevents view flash
      }
    } catch (err) {
      console.error("Upload failed:", err);
    } finally {
      setIsUploading(false);
    }
  };

  const handleDragOver = (e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    setIsDraggingOver(true);
  };

  const handleDragLeave = (e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    setIsDraggingOver(false);
  };

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    setIsDraggingOver(false);
    const file = e.dataTransfer.files?.[0];
    if (file) uploadImageFile(file);
  };

  const handleGenerateReference = async () => {
    if (!projectId || isGenerating) return;
    setIsGenerating(true);

    const processId = `ref-single-${entity.tag}-${Date.now()}`;
    addPipelineProcess({
      id: processId,
      name: `Ref: ${entity.name}`,
      status: "running",
      progress: 0.1,
      startTime: new Date(),
    });

    try {
      updatePipelineProcess(processId, { progress: 0.3, currentStage: "Generating image" });
      const response = await fetchAPI<{
        success: boolean;
        imagePath?: string;
        error?: string;
      }>(`/api/projects/${projectId}/references/generate`, {
        method: "POST",
        body: JSON.stringify({ tag: entity.tag, overwrite: true }),
      });

      if (response.success && response.imagePath) {
        updatePipelineProcess(processId, { progress: 0.8, currentStage: "Loading image" });
        const url = response.imagePath.startsWith("http")
          ? response.imagePath
          : `${API_BASE_URL}/api/images/${encodeURIComponent(response.imagePath)}?t=${Date.now()}`;
        await new Promise<void>((r) => {
          const img = new window.Image();
          img.onload = img.onerror = () => r();
          img.src = url;
        });
        setImgLoaded(false);
        setLocalImageUrl(response.imagePath);
        setImageCacheBuster(Date.now());
        // Don't call onRefresh() - local state already updated, prevents view flash
        updatePipelineProcess(processId, { status: "complete", progress: 1, endTime: new Date() });
      } else {
        updatePipelineProcess(processId, {
          status: "error",
          error: response.error || "Generation failed",
          endTime: new Date(),
        });
      }
    } catch (err) {
      const errMsg = err instanceof Error ? err.message : "Generation failed";
      updatePipelineProcess(processId, { status: "error", error: errMsg, endTime: new Date() });
    } finally {
      setIsGenerating(false);
    }
  };

  const handleAnalyzeReference = async () => {
    if (!projectId || isAnalyzing) return;
    setIsAnalyzing(true);
    setAnalyzeResult(null);
    setAnalyzeError(null);

    try {
      const response = await fetchAPI<{
        success: boolean;
        updated_fields?: string[];
        suggestions?: Record<string, string>;
        message?: string;
        error?: string;
      }>(`/api/projects/${projectId}/entities/${entity.tag}/analyze-image?dry_run=true`, {
        method: "POST",
      });

      if (response.success && response.suggestions && response.updated_fields && response.updated_fields.length > 0) {
        const fieldNames = response.updated_fields;
        setAnalyzeResult({ count: fieldNames.length, fields: fieldNames });

        // Populate editedFields with suggestions so user can review and Save
        setEditedFields((prev) => {
          const next = { ...prev };
          for (const [key, value] of Object.entries(response.suggestions!)) {
            if (value && typeof value === "string" && value.trim()) {
              (next as any)[key] = value.trim();
            }
          }
          return next;
        });

        // Highlight the analyzed fields (amber "unsaved" ring will show via editedFields)
        const newHighlights = new Set(fieldNames);
        setHighlightedFields(newHighlights);
        if (highlightTimerRef.current) clearTimeout(highlightTimerRef.current);
        highlightTimerRef.current = setTimeout(() => {
          setHighlightedFields(new Set());
        }, 8000);

        // Auto-clear success message after 8 seconds
        setTimeout(() => setAnalyzeResult(null), 8000);
      } else if (response.success) {
        setAnalyzeResult({ count: 0, fields: [] });
        setTimeout(() => setAnalyzeResult(null), 5000);
      } else {
        setAnalyzeError(response.error || "Analysis failed");
        setTimeout(() => setAnalyzeError(null), 5000);
      }
    } catch (err) {
      const errMsg = err instanceof Error ? err.message : "Analysis failed";
      setAnalyzeError(errMsg);
      setTimeout(() => setAnalyzeError(null), 5000);
    } finally {
      setIsAnalyzing(false);
    }
  };

  const imageUrl = (() => {
    const url = localImageUrl || entity.imagePath;
    if (!url) return null;
    return url.startsWith("http")
      ? url
      : `${API_BASE_URL}/api/images/${encodeURIComponent(url)}?t=${imageCacheBuster}`;
  })();

  return (
    <div
      className="h-full flex flex-col bg-background animate-view-fade-in relative"
      onDragOver={handleDragOver}
      onDragEnter={(e) => { e.preventDefault(); e.stopPropagation(); if (e.dataTransfer.types.includes("Files")) setIsDraggingOver(true); }}
      onDragLeave={(e) => {
        e.preventDefault();
        e.stopPropagation();
        const rect = (e.currentTarget as HTMLElement).getBoundingClientRect();
        const { clientX, clientY } = e;
        if (clientX <= rect.left || clientX >= rect.right || clientY <= rect.top || clientY >= rect.bottom) {
          setIsDraggingOver(false);
        }
      }}
      onDrop={handleDrop}
    >
      {/* Full-view drop overlay */}
      {isDraggingOver && (
        <div className="absolute inset-0 z-50 bg-black/60 backdrop-blur-sm flex flex-col items-center justify-center gap-3 pointer-events-none rounded-lg">
          <div className="w-24 h-24 rounded-full bg-[#39FF14]/15 flex items-center justify-center">
            <Upload className="h-10 w-10 text-[#39FF14]" />
          </div>
          <span className="text-lg font-semibold text-[#39FF14]">Drop reference image for {entity.name}</span>
          <span className="text-sm text-zinc-400">PNG, JPEG, or WebP</span>
        </div>
      )}

      {/* ── Header ─────────────────────────────────────────────────────── */}
      <div className="flex items-center gap-3 px-4 py-3 border-b border-border bg-card/50 flex-shrink-0 min-w-0">
        <button
          onClick={handleBack}
          className="flex items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground transition-colors flex-shrink-0"
        >
          <ArrowLeft className="h-4 w-4" />
          <span className="hidden sm:inline">
            Back to {tabType.charAt(0).toUpperCase() + tabType.slice(1)}
          </span>
        </button>

        <span className="text-border hidden sm:inline">|</span>

        <span className={cn("px-2 py-0.5 text-xs font-mono rounded border flex-shrink-0", tagColor)}>
          [{entity.tag}]
        </span>

        <h1 className="text-base font-semibold flex-1 truncate min-w-0">{entity.name}</h1>

        {entity.role && (
          <span className="px-2 py-0.5 bg-primary/10 text-primary text-xs rounded capitalize flex-shrink-0 hidden md:inline">
            {entity.role.replace(/_/g, " ")}
          </span>
        )}

        {/* Dossier status badge */}
        <div
          className={cn(
            "flex items-center gap-1.5 px-2 py-1 rounded-md text-xs font-medium flex-shrink-0",
            dossierStatus.level === "complete"
              ? "bg-green-500/10 text-green-400"
              : dossierStatus.level === "partial"
              ? "bg-yellow-500/10 text-yellow-400"
              : "bg-secondary text-muted-foreground"
          )}
          title={
            dossierStatus.level === "complete"
              ? "Dossier is complete"
              : dossierStatus.level === "partial"
              ? "Dossier is partially filled"
              : "Dossier is empty"
          }
        >
          {dossierStatus.level === "complete" ? (
            <CheckCircle2 className="h-3.5 w-3.5" />
          ) : dossierStatus.level === "partial" ? (
            <AlertCircle className="h-3.5 w-3.5" />
          ) : (
            <MinusCircle className="h-3.5 w-3.5" />
          )}
          <span className="hidden sm:inline">
            Dossier {dossierStatus.filled}/{dossierStatus.total}
          </span>
        </div>

        {/* Save button — enabled when there are unsaved changes */}
        {saveSuccess && (
          <span className="flex items-center gap-1 text-xs text-green-400 flex-shrink-0 animate-fade-in">
            <CheckCircle2 className="h-3.5 w-3.5" /> Saved
          </span>
        )}
        <button
          onClick={saveChanges}
          disabled={isSaving || !hasChanges}
          className={cn(
            "flex items-center gap-1.5 px-3 py-1.5 text-sm rounded-md transition-all flex-shrink-0",
            hasChanges
              ? "bg-primary text-primary-foreground hover:bg-primary/90"
              : "bg-secondary text-muted-foreground cursor-not-allowed opacity-50"
          )}
          title={hasChanges ? "Save changes" : "No unsaved changes"}
        >
          {isSaving ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
          <span className="hidden sm:inline">Save Changes</span>
        </button>
      </div>

      {/* ── Main Content ────────────────────────────────────────────────── */}
      <div className="flex-1 overflow-hidden flex">

        {/* Left Panel: Reference Image */}
        <div className="w-64 lg:w-72 flex-shrink-0 border-r border-border p-4 flex flex-col gap-3 overflow-y-auto">
          <input
            ref={fileInputRef}
            type="file"
            accept="image/png,image/jpeg,image/jpg,image/webp"
            onChange={handleImageUpload}
            className="hidden"
          />

          {/* Image Display */}
          <div
            className="relative bg-secondary rounded-lg overflow-hidden flex items-center justify-center aspect-[9/16]"
          >
            {imageUrl ? (
              <img
                src={imageUrl}
                alt={entity.name}
                onLoad={() => setImgLoaded(true)}
                className={cn(
                  "w-full h-full object-contain bg-black transition-opacity duration-200",
                  imgLoaded ? "opacity-100" : "opacity-0"
                )}
              />
            ) : (
              <div className="flex flex-col items-center gap-3 text-muted-foreground p-4">
                <Icon className="h-14 w-14 opacity-20" />
                <span className="text-xs text-center">No reference image</span>
              </div>
            )}
          </div>

          {/* Image Action Buttons */}
          <div className="space-y-2">
            <button
              onClick={() => fileInputRef.current?.click()}
              disabled={isUploading}
              className="w-full flex items-center justify-center gap-2 px-3 py-2 bg-green-600 hover:bg-green-700 text-white text-sm rounded-md transition-colors disabled:opacity-50"
            >
              {isUploading ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <Upload className="h-4 w-4" />
              )}
              {isUploading ? "Uploading..." : "Upload Image"}
            </button>

            <button
              onClick={handleGenerateReference}
              disabled={isGenerating || isUploading}
              className="w-full flex items-center justify-center gap-2 px-3 py-2 bg-primary hover:bg-primary/90 text-primary-foreground text-sm rounded-md transition-colors disabled:opacity-50"
            >
              {isGenerating ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <Sparkles className="h-4 w-4" />
              )}
              {isGenerating ? "Generating..." : "Generate Reference"}
            </button>

            <button
              onClick={() => setReferenceModalOpen(true)}
              className="w-full flex items-center justify-center gap-2 px-3 py-2 bg-secondary hover:bg-secondary/80 text-sm rounded-md transition-colors"
            >
              <Images className="h-4 w-4" />
              Manage References
            </button>

            {/* Analyze Reference — only shown when entity has a reference image */}
            {(localImageUrl || entity.imagePath) && (
              <button
                onClick={handleAnalyzeReference}
                disabled={isAnalyzing}
                className="w-full flex items-center justify-center gap-2 px-3 py-2 bg-violet-600 hover:bg-violet-700 text-white text-sm rounded-md transition-colors disabled:opacity-50"
              >
                {isAnalyzing ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : (
                  <Scan className="h-4 w-4" />
                )}
                {isAnalyzing ? "Analyzing..." : "Analyze Reference"}
              </button>
            )}

            {/* Analyze feedback */}
            {analyzeResult && (
              <div className="flex items-start gap-2 px-3 py-2 bg-green-500/10 text-green-400 text-xs rounded-md">
                <CheckCircle2 className="h-3.5 w-3.5 flex-shrink-0 mt-0.5" />
                <span>
                  {analyzeResult.count > 0
                    ? <>Updated: {analyzeResult.fields.map(f => f.replace('appearance.', '')).join(', ')}</>
                    : "All fields already populated"}
                </span>
              </div>
            )}
            {analyzeError && (
              <div className="flex items-center gap-2 px-3 py-2 bg-red-500/10 text-red-400 text-xs rounded-md">
                <AlertCircle className="h-3.5 w-3.5 flex-shrink-0" />
                <span>{analyzeError}</span>
              </div>
            )}
          </div>

          {/* Relationships (compact) */}
          {entity.relationships && entity.relationships.length > 0 && (
            <div className="pt-2 border-t border-border">
              <p className="text-[10px] font-semibold uppercase tracking-wider text-muted-foreground mb-1.5">
                Relationships
              </p>
              <div className="flex flex-wrap gap-1">
                {entity.relationships.map((rel) => (
                  <span key={rel} className="px-1.5 py-0.5 bg-secondary text-[10px] rounded">
                    {rel}
                  </span>
                ))}
              </div>
            </div>
          )}

          {/* Scenes (compact) */}
          {entity.scenes && entity.scenes.length > 0 && (
            <div className="border-t border-border pt-2">
              <p className="text-[10px] font-semibold uppercase tracking-wider text-muted-foreground mb-1.5">
                Appears In
              </p>
              <div className="flex flex-wrap gap-1">
                {entity.scenes.map((scene) => (
                  <span key={scene} className="px-1.5 py-0.5 bg-primary/10 text-primary text-[10px] rounded">
                    S{scene}
                  </span>
                ))}
              </div>
            </div>
          )}
        </div>

        {/* Right Panel: Dossier Fields */}
        <ScrollArea.Root className="flex-1">
          <ScrollArea.Viewport className="h-full w-full">
            <div className="max-w-2xl mx-auto p-6 space-y-5">

              <div className="flex items-center justify-between mb-2">
                <h2 className="text-sm font-semibold text-muted-foreground uppercase tracking-wider">
                  Dossier
                </h2>
                <span className="text-xs text-muted-foreground">
                  {hasChanges
                    ? `${Object.keys(editedFields).length} unsaved change${Object.keys(editedFields).length > 1 ? "s" : ""} — click Save Changes`
                    : "Edit fields below — changes are saved only when you click Save"}
                </span>
              </div>

              {/* ── Characters ──────────────────────────────────────── */}
              {tabType === "characters" && (
                <>
                  <DossierField
                    label="Summary"
                    value={getFieldValue("summary")}
                    onChange={(v) => updateField("summary", v)}
                    placeholder="One-paragraph character summary..."
                    multiline
                    highlight={getFieldHighlight("summary")}
                  />
                  <div className="grid grid-cols-2 gap-4">
                    <DossierField
                      label="Age"
                      value={getFieldValue("age")}
                      onChange={(v) => updateField("age", v)}
                      placeholder="e.g. 30s, teenager, elderly"
                      highlight={getFieldHighlight("age")}
                    />
                    <DossierField
                      label="Gender"
                      value={getFieldValue("gender")}
                      onChange={(v) => updateField("gender", v)}
                      placeholder="e.g. male, female, non-binary"
                      highlight={getFieldHighlight("gender")}
                    />
                  </div>
                  <DossierField
                    label="Body"
                    value={(editedFields as any)?.['appearance.body'] ?? (typeof entity.appearance === 'object' ? entity.appearance?.body : entity.appearance) ?? ''}
                    onChange={(v) => updateField('appearance.body' as any, v)}
                    placeholder="Build, height, skin tone, ethnicity..."
                    multiline accent="blue"
                    highlight={getFieldHighlight("appearance.body")}
                  />
                  <DossierField
                    label="Head & Face"
                    value={(editedFields as any)?.['appearance.head_face'] ?? (typeof entity.appearance === 'object' ? entity.appearance?.head_face : '') ?? ''}
                    onChange={(v) => updateField('appearance.head_face' as any, v)}
                    placeholder="Face shape, eyes, hair, distinguishing features..."
                    multiline accent="blue"
                    highlight={getFieldHighlight("appearance.head_face")}
                  />
                  <DossierField
                    label="Voice"
                    value={(editedFields as any)?.['appearance.voice'] ?? (typeof entity.appearance === 'object' ? entity.appearance?.voice : '') ?? ''}
                    onChange={(v) => updateField('appearance.voice' as any, v)}
                    placeholder="Vocal register, cadence, accent..."
                    multiline accent="purple"
                    highlight={getFieldHighlight("appearance.voice")}
                  />
                  <DossierField
                    label="Clothing"
                    value={(editedFields as any)?.['appearance.clothing'] ?? (typeof entity.appearance === 'object' ? entity.appearance?.clothing : getFieldValue("clothing")) ?? ''}
                    onChange={(v) => updateField('appearance.clothing' as any, v)}
                    placeholder="Default costume, fabrics, colors..."
                    multiline accent="purple"
                    highlight={getFieldHighlight("appearance.clothing")}
                  />
                  <DossierField
                    label="Psychology"
                    value={getFieldValue("psychology") || getFieldValue("personality")}
                    onChange={(v) => updateField("psychology", v)}
                    placeholder="Core personality, motivations, fears, interaction style..."
                    multiline
                    accent="green"
                    highlight={getFieldHighlight("psychology")}
                  />
                </>
              )}

              {/* ── Locations ───────────────────────────────────────── */}
              {tabType === "locations" && (
                <>
                  <DossierField
                    label="Summary"
                    value={getFieldValue("summary") || getFieldValue("description")}
                    onChange={(v) => updateField("summary", v)}
                    placeholder="Location summary — atmosphere, key visual elements..."
                    multiline
                    rows={4}
                    highlight={getFieldHighlight("summary")}
                  />
                  <DossierField
                    label="Structures"
                    value={getFieldValue("structures")}
                    onChange={(v) => updateField("structures", v)}
                    placeholder="Buildings, landmarks, fixtures that define this space..."
                    multiline
                    rows={3}
                    accent="green"
                    highlight={getFieldHighlight("structures")}
                  />
                  <div className="space-y-2">
                    <p className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
                      Directional Views
                    </p>
                    <div className="grid grid-cols-2 gap-4">
                      <DossierField
                        label="North"
                        value={getFieldValue("north") || getFieldValue("view_north")}
                        onChange={(v) => updateField("north", v)}
                        placeholder="What a camera sees looking north..."
                        multiline
                        rows={4}
                        accent="blue"
                        highlight={getFieldHighlight("north")}
                      />
                      <DossierField
                        label="East"
                        value={getFieldValue("east") || getFieldValue("view_east")}
                        onChange={(v) => updateField("east", v)}
                        placeholder="What a camera sees looking east..."
                        multiline
                        rows={4}
                        accent="green"
                        highlight={getFieldHighlight("east")}
                      />
                      <DossierField
                        label="South"
                        value={getFieldValue("south") || getFieldValue("view_south")}
                        onChange={(v) => updateField("south", v)}
                        placeholder="What a camera sees looking south..."
                        multiline
                        rows={4}
                        accent="orange"
                        highlight={getFieldHighlight("south")}
                      />
                      <DossierField
                        label="West"
                        value={getFieldValue("west") || getFieldValue("view_west")}
                        onChange={(v) => updateField("west", v)}
                        placeholder="What a camera sees looking west..."
                        multiline
                        rows={4}
                        accent="purple"
                        highlight={getFieldHighlight("west")}
                      />
                    </div>
                  </div>
                </>
              )}

              {/* ── Props ───────────────────────────────────────────── */}
              {tabType === "props" && (
                <>
                  <DossierField
                    label="Summary"
                    value={getFieldValue("summary") || getFieldValue("description")}
                    onChange={(v) => updateField("summary", v)}
                    placeholder="What this prop is, why it matters, how it's used..."
                    multiline
                    rows={4}
                    highlight={getFieldHighlight("summary")}
                  />
                  <DossierField
                    label="Appearance"
                    value={getFieldValue("appearance" as any)}
                    onChange={(v) => updateField("appearance" as any, v)}
                    placeholder="Material, color, texture, size, distinctive visual features..."
                    multiline
                    rows={4}
                    accent="blue"
                    highlight={getFieldHighlight("appearance")}
                  />
                </>
              )}

              {/* Bottom Save + Delete */}
              <div className="pt-2 pb-8 flex justify-between items-center border-t border-border">
                {onDelete ? (
                  <button
                    onClick={() => onDelete(entity.tag, entity.name)}
                    className="flex items-center gap-2 px-4 py-2.5 rounded-md font-medium text-sm bg-red-600/10 text-red-500 hover:bg-red-600/20 transition-all"
                  >
                    <Trash2 className="h-4 w-4" />
                    Delete Entity
                  </button>
                ) : <div />}
                <div className="flex items-center gap-3">
                  {saveSuccess && (
                    <span className="flex items-center gap-1 text-xs text-green-400 animate-fade-in">
                      <CheckCircle2 className="h-3.5 w-3.5" /> Changes saved
                    </span>
                  )}
                  <button
                    onClick={saveChanges}
                    disabled={isSaving || !hasChanges}
                    className={cn(
                      "flex items-center gap-2 px-5 py-2.5 rounded-md font-medium text-sm transition-all",
                      hasChanges
                        ? "bg-primary text-primary-foreground hover:bg-primary/90"
                        : "bg-secondary text-muted-foreground cursor-not-allowed opacity-50"
                    )}
                  >
                    {isSaving ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
                    Save Changes
                  </button>
                </div>
              </div>
            </div>
          </ScrollArea.Viewport>
          <ScrollArea.Scrollbar
            className="flex select-none touch-none p-0.5 bg-secondary w-2"
            orientation="vertical"
          >
            <ScrollArea.Thumb className="flex-1 bg-muted-foreground rounded-full" />
          </ScrollArea.Scrollbar>
        </ScrollArea.Root>
      </div>

      {/* Reference Modal */}
      {projectId && (
        <ReferenceModal
          open={referenceModalOpen}
          onOpenChange={setReferenceModalOpen}
          tag={entity.tag}
          name={entity.name}
          tagType={tagType}
          projectId={projectId}
          onRefresh={() => {
            onRefresh();
            setImageCacheBuster(Date.now());
          }}
        />
      )}
    </div>
  );
}
