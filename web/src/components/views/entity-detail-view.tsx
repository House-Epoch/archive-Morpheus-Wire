"use client";

import { useState, useRef } from "react";
import {
  ArrowLeft, User, MapPin, Package, Upload, Sparkles, Save,
  Loader2, Images, CheckCircle2, AlertCircle, MinusCircle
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
      entity.want, entity.need, entity.flaw, entity.backstory,
      entity.voice_signature, entity.physicality,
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

function DossierField({
  label,
  value,
  onChange,
  placeholder,
  multiline = false,
  rows = 3,
  accent = "muted",
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  placeholder?: string;
  multiline?: boolean;
  rows?: number;
  accent?: AccentColor;
}) {
  const accentMap: Record<AccentColor, string> = {
    blue: "text-blue-400",
    green: "text-green-400",
    purple: "text-purple-400",
    red: "text-red-400",
    orange: "text-orange-400",
    muted: "text-muted-foreground",
  };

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
          className="w-full px-3 py-2.5 bg-card border border-border rounded-md text-sm resize-y focus:outline-none focus:ring-1 focus:ring-primary/50 placeholder:text-muted-foreground/40 leading-relaxed"
        />
      ) : (
        <input
          type="text"
          value={value}
          onChange={(e) => onChange(e.target.value)}
          placeholder={placeholder}
          className="w-full px-3 py-2.5 bg-card border border-border rounded-md text-sm focus:outline-none focus:ring-1 focus:ring-primary/50 placeholder:text-muted-foreground/40"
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
}

export function EntityDetailView({
  entity: initialEntity,
  tabType,
  projectId,
  onBack,
  onRefresh,
}: EntityDetailViewProps) {
  const { addPipelineProcess, updatePipelineProcess } = useAppStore();
  const [entity, setEntity] = useState<WorldEntity>(initialEntity);

  // Edit state — all fields always editable; save button appears on change
  const [editedFields, setEditedFields] = useState<Partial<WorldEntity>>({});
  const [isSaving, setIsSaving] = useState(false);

  // Image state
  const [localImageUrl, setLocalImageUrl] = useState<string | null>(null);
  const [imageCacheBuster, setImageCacheBuster] = useState(Date.now());
  const [imgLoaded, setImgLoaded] = useState(!!initialEntity.imagePath);
  const [isGenerating, setIsGenerating] = useState(false);
  const [isUploading, setIsUploading] = useState(false);
  const [isDraggingOver, setIsDraggingOver] = useState(false);
  const [referenceModalOpen, setReferenceModalOpen] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const Icon = getEntityIcon(tabType);
  const tagColor = getTagColorClasses(entity.tag);
  const tagType =
    tabType === "characters" ? "character" :
    tabType === "locations" ? "location" :
    "prop";

  const dossierStatus = computeDossierStatus({ ...entity, imagePath: localImageUrl || entity.imagePath }, tabType);
  const hasChanges = Object.keys(editedFields).length > 0;

  const updateField = (field: keyof WorldEntity, value: string) => {
    setEditedFields((prev) => ({ ...prev, [field]: value }));
  };

  const getFieldValue = (field: keyof WorldEntity): string => {
    if (field in editedFields) return (editedFields[field] as string) ?? "";
    return (entity[field] as string) ?? "";
  };

  const saveChanges = async () => {
    if (!projectId || !hasChanges) return;
    setIsSaving(true);
    try {
      await fetchAPI(`/api/projects/${projectId}/world/entity/${entity.tag}`, {
        method: "PATCH",
        body: JSON.stringify(editedFields),
      });
      setEntity((prev) => ({ ...prev, ...editedFields }));
      setEditedFields({});
      onRefresh();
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
        onRefresh();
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
        onRefresh();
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
        onRefresh();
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

  const imageUrl = (() => {
    const url = localImageUrl || entity.imagePath;
    if (!url) return null;
    return url.startsWith("http")
      ? url
      : `${API_BASE_URL}/api/images/${encodeURIComponent(url)}?t=${imageCacheBuster}`;
  })();

  return (
    <div className="h-full flex flex-col bg-background animate-view-fade-in">
      {/* ── Header ─────────────────────────────────────────────────────── */}
      <div className="flex items-center gap-3 px-4 py-3 border-b border-border bg-card/50 flex-shrink-0 min-w-0">
        <button
          onClick={onBack}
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

        {/* Save button — appears when there are unsaved changes */}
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
            className={cn(
              "relative bg-secondary rounded-lg overflow-hidden flex items-center justify-center aspect-[3/4] transition-colors",
              isDraggingOver && "ring-2 ring-primary ring-offset-1"
            )}
            onDragOver={handleDragOver}
            onDragLeave={handleDragLeave}
            onDrop={handleDrop}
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
            {isDraggingOver && (
              <div className="absolute inset-0 flex items-center justify-center bg-primary/20 border-2 border-dashed border-primary rounded-lg pointer-events-none">
                <span className="text-sm font-medium text-primary">Drop image here</span>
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
                  All changes auto-staged — click Save Changes to commit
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
                    rows={3}
                  />

                  {/* Appearance — v2 nested subfields or v1 flat string */}
                  {(() => {
                    const appearance = entity.appearance;
                    if (typeof appearance === 'object' && appearance) {
                      return (
                        <div className="space-y-3">
                          <p className="text-[11px] font-semibold uppercase tracking-wider text-blue-400">
                            Appearance
                          </p>
                          <div className="grid grid-cols-2 gap-3">
                            <DossierField
                              label="Body"
                              value={(editedFields as any)?.['appearance.body'] ?? appearance.body ?? ''}
                              onChange={(v) => updateField('appearance.body' as any, v)}
                              placeholder="Build, height, skin tone, ethnicity..."
                              multiline rows={3} accent="blue"
                            />
                            <DossierField
                              label="Head & Face"
                              value={(editedFields as any)?.['appearance.head_face'] ?? appearance.head_face ?? ''}
                              onChange={(v) => updateField('appearance.head_face' as any, v)}
                              placeholder="Face shape, eyes, hair, distinguishing features..."
                              multiline rows={3} accent="blue"
                            />
                            <DossierField
                              label="Voice"
                              value={(editedFields as any)?.['appearance.voice'] ?? appearance.voice ?? ''}
                              onChange={(v) => updateField('appearance.voice' as any, v)}
                              placeholder="Vocal register, cadence, accent..."
                              multiline rows={2} accent="purple"
                            />
                            <DossierField
                              label="Clothing"
                              value={(editedFields as any)?.['appearance.clothing'] ?? appearance.clothing ?? ''}
                              onChange={(v) => updateField('appearance.clothing' as any, v)}
                              placeholder="Default costume, fabrics, colors..."
                              multiline rows={2} accent="purple"
                            />
                          </div>
                        </div>
                      );
                    }
                    // v1 fallback: flat appearance + clothing
                    return (
                      <>
                        <DossierField
                          label="Appearance"
                          value={getFieldValue("appearance" as any)}
                          onChange={(v) => updateField("appearance" as any, v)}
                          placeholder="Physical appearance, distinguishing features..."
                          multiline rows={4} accent="blue"
                        />
                        <DossierField
                          label="Clothing"
                          value={getFieldValue("clothing")}
                          onChange={(v) => updateField("clothing", v)}
                          placeholder="Typical clothing style and colors..."
                          multiline rows={3} accent="purple"
                        />
                      </>
                    );
                  })()}

                  <DossierField
                    label="Psychology"
                    value={getFieldValue("psychology") || getFieldValue("personality")}
                    onChange={(v) => updateField("psychology", v)}
                    placeholder="Core personality, motivations, fears, interaction style..."
                    multiline
                    rows={4}
                    accent="green"
                  />
                  <div className="grid grid-cols-3 gap-4">
                    <DossierField
                      label="Want"
                      value={getFieldValue("want")}
                      onChange={(v) => updateField("want", v)}
                      placeholder="External goal..."
                      multiline
                      rows={4}
                      accent="green"
                    />
                    <DossierField
                      label="Need"
                      value={getFieldValue("need")}
                      onChange={(v) => updateField("need", v)}
                      placeholder="Internal need..."
                      multiline
                      rows={4}
                      accent="blue"
                    />
                    <DossierField
                      label="Flaw"
                      value={getFieldValue("flaw")}
                      onChange={(v) => updateField("flaw", v)}
                      placeholder="Fatal flaw..."
                      multiline
                      rows={4}
                      accent="red"
                    />
                  </div>
                  <DossierField
                    label="Backstory"
                    value={getFieldValue("backstory")}
                    onChange={(v) => updateField("backstory", v)}
                    placeholder="Background history, formative events..."
                    multiline
                    rows={5}
                  />
                  <DossierField
                    label="Physicality"
                    value={getFieldValue("physicality")}
                    onChange={(v) => updateField("physicality", v)}
                    placeholder="Physical mannerisms, gait, posture, gestures..."
                    multiline
                    rows={3}
                  />
                  <DossierField
                    label="Voice Signature"
                    value={getFieldValue("voice_signature")}
                    onChange={(v) => updateField("voice_signature", v)}
                    placeholder="How the character sounds — tone, pace, accent..."
                    multiline
                    rows={3}
                    accent="purple"
                  />
                  <DossierField
                    label="Speech Patterns"
                    value={getFieldValue("speech_patterns")}
                    onChange={(v) => updateField("speech_patterns", v)}
                    placeholder="Unique verbal habits, favorite phrases, vocabulary..."
                    multiline
                    rows={3}
                    accent="purple"
                  />
                  {/* Emotional tells — read-only (complex Record type, not editable inline) */}
                  {entity.emotional_tells && Object.keys(entity.emotional_tells).length > 0 && (
                    <div className="space-y-2">
                      <p className="text-[11px] font-semibold uppercase tracking-wider text-orange-400">
                        Emotional Tells
                      </p>
                      <div className="grid grid-cols-2 gap-2">
                        {Object.entries(entity.emotional_tells).map(([emotion, tell]) => (
                          <div key={emotion} className="p-2.5 bg-card border border-border rounded-md">
                            <span className="text-xs font-medium text-orange-400 capitalize">{emotion}</span>
                            <p className="text-sm text-muted-foreground mt-1">{tell}</p>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}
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
                  />
                  <DossierField
                    label="Structures"
                    value={getFieldValue("structures")}
                    onChange={(v) => updateField("structures", v)}
                    placeholder="Buildings, landmarks, fixtures that define this space..."
                    multiline
                    rows={3}
                    accent="green"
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
                      />
                      <DossierField
                        label="East"
                        value={getFieldValue("east") || getFieldValue("view_east")}
                        onChange={(v) => updateField("east", v)}
                        placeholder="What a camera sees looking east..."
                        multiline
                        rows={4}
                        accent="green"
                      />
                      <DossierField
                        label="South"
                        value={getFieldValue("south") || getFieldValue("view_south")}
                        onChange={(v) => updateField("south", v)}
                        placeholder="What a camera sees looking south..."
                        multiline
                        rows={4}
                        accent="orange"
                      />
                      <DossierField
                        label="West"
                        value={getFieldValue("west") || getFieldValue("view_west")}
                        onChange={(v) => updateField("west", v)}
                        placeholder="What a camera sees looking west..."
                        multiline
                        rows={4}
                        accent="purple"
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
                  />
                  <DossierField
                    label="Appearance"
                    value={getFieldValue("appearance" as any)}
                    onChange={(v) => updateField("appearance" as any, v)}
                    placeholder="Material, color, texture, size, distinctive visual features..."
                    multiline
                    rows={4}
                    accent="blue"
                  />
                </>
              )}

              {/* Bottom Save */}
              <div className="pt-2 pb-8 flex justify-end border-t border-border">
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
