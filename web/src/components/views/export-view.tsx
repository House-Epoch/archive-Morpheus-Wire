"use client";

import { useState, useEffect, useRef, useCallback } from "react";
import { useAppStore } from "@/lib/store";
import { useShallow } from "zustand/react/shallow";
import { fetchAPI } from "@/lib/utils";
import { cn, API_BASE_URL } from "@/lib/utils";
import {
  Download,
  Image as ImageIcon,
  FileText,
  Film,
  Archive,
  Loader2,
  CheckCircle2,
  XCircle,
  ExternalLink,
  Youtube,
  Smartphone,
} from "lucide-react";

// ── Format definitions ─────────────────────────────────────────────────────

const EXPORT_FORMATS = [
  {
    id: "png_zip",
    label: "PNG (ZIP)",
    description: "Lossless images in a ZIP archive",
    icon: Archive,
    ext: ".zip",
    v2Endpoint: "assets-zip",
    v2Body: { image_format: "png" },
  },
  {
    id: "jpeg_zip",
    label: "JPEG (ZIP)",
    description: "Compressed images in a ZIP archive",
    icon: Archive,
    ext: ".zip",
    v2Endpoint: "assets-zip",
    v2Body: { image_format: "jpeg" },
  },
  {
    id: "webp",
    label: "WebP",
    description: "Animated WebP or single image",
    icon: ImageIcon,
    ext: ".webp",
    v2Endpoint: null, // stays on v1 sync — fast, in-memory PIL
    v2Body: {},
  },
  {
    id: "pdf",
    label: "PDF",
    description: "All frames in a PDF document",
    icon: FileText,
    ext: ".pdf",
    v2Endpoint: null, // stays on v1 sync — fast, in-memory PIL
    v2Body: {},
  },
  {
    id: "mp4",
    label: "MP4 Video",
    description: "Stitched video — clips trimmed to frame durations",
    icon: Film,
    ext: ".mp4",
    v2Endpoint: "video",
    v2Body: {},
  },
  {
    id: "mp4_zip",
    label: "MP4 Segments (ZIP)",
    description: "Individual trimmed clips as separate files",
    icon: Archive,
    ext: ".zip",
    v2Endpoint: null, // stays on v1
    v2Body: {},
  },
];

const RESOLUTIONS = [
  { id: "480p", label: "480p", dims: "854×480" },
  { id: "720p", label: "720p", dims: "1280×720" },
  { id: "1080p", label: "1080p", dims: "1920×1080" },
  { id: "4k", label: "4K", dims: "3840×2160" },
];

const QUALITIES = [
  { id: "low", label: "Low" },
  { id: "medium", label: "Medium" },
  { id: "high", label: "High" },
];

const ASPECT_RATIOS = [
  { id: "16:9", label: "16:9", viewBox: "0 0 32 18" },
  { id: "9:16", label: "9:16", viewBox: "0 0 18 32" },
  { id: "1:1", label: "1:1", viewBox: "0 0 24 24" },
  { id: "4:5", label: "4:5", viewBox: "0 0 20 25" },
];

const PLATFORM_PRESETS = [
  {
    id: "youtube",
    label: "YouTube",
    icon: Youtube,
    resolution: "1080p",
    quality: "high",
    aspect_ratio: "16:9",
  },
  {
    id: "instagram_reel",
    label: "Instagram Reel",
    icon: Smartphone,
    resolution: "1080p",
    quality: "medium",
    aspect_ratio: "9:16",
  },
  {
    id: "tiktok",
    label: "TikTok",
    icon: Smartphone,
    resolution: "1080p",
    quality: "medium",
    aspect_ratio: "9:16",
  },
];

// ── Types ──────────────────────────────────────────────────────────────────

interface ExportResult {
  success: boolean;
  export_id?: string;
  format?: string;
  filename?: string;
  size_bytes?: number;
  frame_count?: number;
  download_url?: string;
  error?: string;
}

interface V2ExportResponse {
  success: boolean;
  export_id: string;
  status: string;
  message: string;
  download_url?: string;
  progress: number;
  current_step: string;
  file_size: number;
  created_at: string;
  completed_at?: string;
}

interface V2StatusResponse {
  export_id: string;
  status: string;
  progress: number;
  current_step: string;
  error_message?: string;
  download_url?: string;
  file_size: number;
  created_at: string;
  completed_at?: string;
}

// ── Helpers ────────────────────────────────────────────────────────────────

function AspectRatioIcon({ viewBox }: { viewBox: string }) {
  const [, , w, h] = viewBox.split(" ").map(Number);
  return (
    <svg viewBox={viewBox} className="h-5 w-auto" fill="none">
      <rect
        x="1"
        y="1"
        width={w - 2}
        height={h - 2}
        rx="1.5"
        stroke="currentColor"
        strokeWidth="2"
      />
    </svg>
  );
}

// ── Component ──────────────────────────────────────────────────────────────

export function ExportView() {
  const currentProject = useAppStore((s) => s.currentProject);
  const productionRunId = useAppStore((s) => s.productionRunId);
  const productionFormat = useAppStore((s) => s.productionFormat);
  const lucidboardCards = useAppStore(useShallow((s) => s.lucidboardCards));
  const addPipelineProcess = useAppStore((s) => s.addPipelineProcess);
  const updatePipelineProcess = useAppStore((s) => s.updatePipelineProcess);
  const setHighlightedProcessId = useAppStore((s) => s.setHighlightedProcessId);

  const [selectedFormat, setSelectedFormat] = useState<string | null>(null);
  const [resolution, setResolution] = useState("1080p");
  const [quality, setQuality] = useState("medium");
  const [aspectRatio, setAspectRatio] = useState("16:9");
  const [isExporting, setIsExporting] = useState(false);
  const [result, setResult] = useState<ExportResult | null>(null);

  // Track active v2 export for polling
  const pollRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const activeExportRef = useRef<{ exportId: string; processId: string } | null>(null);

  const generatedCount = lucidboardCards.filter((c) => c.imageUrl).length;
  const hasImages = generatedCount > 0;

  // Cleanup polling on unmount
  useEffect(() => {
    return () => {
      if (pollRef.current) clearTimeout(pollRef.current);
    };
  }, []);

  const applyPreset = (preset: (typeof PLATFORM_PRESETS)[number]) => {
    setResolution(preset.resolution);
    setQuality(preset.quality);
    setAspectRatio(preset.aspect_ratio);
  };

  // Poll v2 export status and update the sidebar process
  const pollExportStatus = useCallback(
    async (exportId: string, processId: string) => {
      if (!currentProject) return;
      try {
        const status = await fetchAPI<V2StatusResponse>(
          `/api/v2/projects/${currentProject.id}/exports/${exportId}/status`
        );

        updatePipelineProcess(processId, {
          progress: status.progress,
          currentStage: status.current_step,
        });

        if (status.status === "complete") {
          updatePipelineProcess(processId, {
            status: "complete",
            progress: 1,
            endTime: new Date(),
            currentStage: undefined,
          });
          setResult({
            success: true,
            export_id: exportId,
            download_url: status.download_url || undefined,
            size_bytes: status.file_size,
            filename: `export_${exportId.slice(0, 8)}`,
          });
          setIsExporting(false);
          activeExportRef.current = null;
        } else if (status.status === "error") {
          updatePipelineProcess(processId, {
            status: "error",
            error: status.error_message || "Export failed",
            endTime: new Date(),
          });
          setResult({
            success: false,
            error: status.error_message || "Export failed",
          });
          setIsExporting(false);
          activeExportRef.current = null;
        } else if (status.status === "cancelled") {
          updatePipelineProcess(processId, {
            status: "cancelled",
            endTime: new Date(),
          });
          setIsExporting(false);
          activeExportRef.current = null;
        } else {
          // Still running — poll again
          pollRef.current = setTimeout(
            () => pollExportStatus(exportId, processId),
            2000
          );
        }
      } catch (e) {
        console.error("Export poll failed:", e);
        updatePipelineProcess(processId, {
          status: "error",
          error: "Lost connection to export service",
          endTime: new Date(),
        });
        setIsExporting(false);
        activeExportRef.current = null;
      }
    },
    [currentProject, updatePipelineProcess]
  );

  // ── Export handler ─────────────────────────────────────────────────────

  const handleExport = async () => {
    if (!selectedFormat || !currentProject || !productionRunId) return;

    setIsExporting(true);
    setResult(null);

    const formatDef = EXPORT_FORMATS.find((f) => f.id === selectedFormat);
    if (!formatDef) return;

    // v2 async path — for formats that support background processing
    if (formatDef.v2Endpoint) {
      try {
        const body: Record<string, unknown> = {
          ...formatDef.v2Body,
          run_id: productionRunId,
          async_mode: true,
        };

        // Add video-specific settings
        if (formatDef.v2Endpoint === "video") {
          body.resolution = resolution;
          body.aspect_ratio = aspectRatio;
        }

        const resp = await fetchAPI<V2ExportResponse>(
          `/api/v2/projects/${currentProject.id}/export/${formatDef.v2Endpoint}`,
          {
            method: "POST",
            body: JSON.stringify(body),
          }
        );

        if (!resp.export_id) {
          throw new Error(resp.message || "Failed to start export");
        }

        // If the response is already complete (sync mode fell through), show result
        if (resp.status === "complete" && resp.download_url) {
          setResult({
            success: true,
            export_id: resp.export_id,
            download_url: resp.download_url,
            size_bytes: resp.file_size,
          });
          setIsExporting(false);
          return;
        }

        // Create sidebar job for progress tracking
        const processId = `export-${resp.export_id}`;
        addPipelineProcess({
          id: processId,
          backendId: resp.export_id,
          name: `Export ${formatDef.label}`,
          status: "running",
          progress: 0,
          startTime: new Date(),
        });
        setHighlightedProcessId(processId);

        activeExportRef.current = {
          exportId: resp.export_id,
          processId,
        };

        // Start polling
        pollRef.current = setTimeout(
          () => pollExportStatus(resp.export_id, processId),
          1500
        );
      } catch (err) {
        setResult({
          success: false,
          error: err instanceof Error ? err.message : "Export failed",
        });
        setIsExporting(false);
      }
      return;
    }

    // v1 sync path — for fast formats (webp, pdf, mp4_zip)
    try {
      const data = await fetchAPI<ExportResult>(
        `/api/projects/${currentProject.id}/export`,
        {
          method: "POST",
          body: JSON.stringify({
            run_id: productionRunId,
            format: selectedFormat,
            resolution,
            quality,
            aspect_ratio: aspectRatio,
          }),
        }
      );
      setResult(data);
    } catch (err) {
      setResult({
        success: false,
        error: err instanceof Error ? err.message : "Export failed",
      });
    } finally {
      setIsExporting(false);
    }
  };

  // ── Empty state ────────────────────────────────────────────────────────

  if (!productionRunId || !hasImages) {
    return (
      <div className="flex-1 flex items-center justify-center h-full">
        <div className="max-w-md text-center space-y-4 px-6">
          <div className="w-16 h-16 bg-muted rounded-2xl flex items-center justify-center mx-auto">
            <Download className="h-8 w-8 text-muted-foreground" />
          </div>
          <div>
            <h3 className="text-lg font-semibold">Export</h3>
            <p className="text-sm text-muted-foreground mt-1">
              {!productionRunId
                ? "Produce your project first — choose a format and generate frames in the Produce tab."
                : "Generate images in the Produce tab before exporting."}
            </p>
          </div>
          <button
            onClick={() => useAppStore.getState().setWorkspaceMode("produce")}
            className="px-4 py-2 bg-primary text-primary-foreground rounded-md text-sm hover:bg-primary/90"
          >
            Go to Produce
          </button>
        </div>
      </div>
    );
  }

  // ── Main view ──────────────────────────────────────────────────────────

  return (
    <div className="flex-1 overflow-auto p-6">
      <div className="max-w-2xl mx-auto space-y-6">
        {/* Header */}
        <div>
          <h2 className="text-lg font-semibold">Export</h2>
          <p className="text-sm text-muted-foreground mt-1">
            Download your {generatedCount} generated{" "}
            {productionFormat || "storyboard"} frames
          </p>
        </div>

        {/* Format grid */}
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          {EXPORT_FORMATS.map((fmt) => {
            const Icon = fmt.icon;
            const isSelected = selectedFormat === fmt.id;

            return (
              <button
                key={fmt.id}
                onClick={() => setSelectedFormat(fmt.id)}
                disabled={isExporting}
                className={cn(
                  "flex items-start gap-3 p-4 rounded-lg border-2 text-left transition-all",
                  isSelected
                    ? "border-primary bg-primary/5"
                    : "border-border hover:border-primary/30 hover:bg-secondary/30",
                  isExporting && "opacity-50 pointer-events-none"
                )}
              >
                <div
                  className={cn(
                    "p-2 rounded-lg shrink-0",
                    isSelected
                      ? "bg-primary/20 text-primary"
                      : "bg-secondary text-muted-foreground"
                  )}
                >
                  <Icon className="h-5 w-5" />
                </div>
                <div>
                  <div className="font-medium text-sm">{fmt.label}</div>
                  <div className="text-xs text-muted-foreground mt-0.5">
                    {fmt.description}
                  </div>
                </div>
              </button>
            );
          })}
        </div>

        {/* Video quality settings */}
        <div className="space-y-4">
          <div className="flex items-center gap-2">
            <Film className="h-4 w-4 text-muted-foreground" />
            <span className="text-sm font-medium">Video Settings</span>
            <span className="text-xs text-muted-foreground">
              (applies to MP4 exports)
            </span>
          </div>

          {/* Platform presets */}
          <div>
            <p className="text-xs text-muted-foreground mb-2">
              Platform presets
            </p>
            <div className="flex flex-wrap gap-2">
              {PLATFORM_PRESETS.map((preset) => {
                const Icon = preset.icon;
                const isActive =
                  resolution === preset.resolution &&
                  quality === preset.quality &&
                  aspectRatio === preset.aspect_ratio;
                return (
                  <button
                    key={preset.id}
                    onClick={() => applyPreset(preset)}
                    disabled={isExporting}
                    className={cn(
                      "inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border text-xs font-medium transition-all",
                      isActive
                        ? "border-primary bg-primary/10 text-primary"
                        : "border-border hover:border-primary/40 hover:bg-secondary/40 text-muted-foreground hover:text-foreground",
                      isExporting && "opacity-50 pointer-events-none"
                    )}
                  >
                    <Icon className="h-3.5 w-3.5" />
                    {preset.label}
                  </button>
                );
              })}
            </div>
          </div>

          {/* Resolution + Quality row */}
          <div className="grid grid-cols-2 gap-4">
            <div>
              <p className="text-xs text-muted-foreground mb-2">Resolution</p>
              <div className="flex gap-1.5 flex-wrap">
                {RESOLUTIONS.map((r) => (
                  <button
                    key={r.id}
                    onClick={() => setResolution(r.id)}
                    disabled={isExporting}
                    title={r.dims}
                    className={cn(
                      "px-2.5 py-1 rounded-md border text-xs font-medium transition-all",
                      resolution === r.id
                        ? "border-primary bg-primary/10 text-primary"
                        : "border-border hover:border-primary/40 hover:bg-secondary/40 text-muted-foreground hover:text-foreground",
                      isExporting && "opacity-50 pointer-events-none"
                    )}
                  >
                    {r.label}
                  </button>
                ))}
              </div>
            </div>

            <div>
              <p className="text-xs text-muted-foreground mb-2">Quality</p>
              <div className="flex gap-1.5">
                {QUALITIES.map((q) => (
                  <button
                    key={q.id}
                    onClick={() => setQuality(q.id)}
                    disabled={isExporting}
                    className={cn(
                      "px-2.5 py-1 rounded-md border text-xs font-medium transition-all",
                      quality === q.id
                        ? "border-primary bg-primary/10 text-primary"
                        : "border-border hover:border-primary/40 hover:bg-secondary/40 text-muted-foreground hover:text-foreground",
                      isExporting && "opacity-50 pointer-events-none"
                    )}
                  >
                    {q.label}
                  </button>
                ))}
              </div>
            </div>
          </div>

          {/* Aspect ratio */}
          <div>
            <p className="text-xs text-muted-foreground mb-2">Aspect ratio</p>
            <div className="flex gap-2">
              {ASPECT_RATIOS.map((ar) => (
                <button
                  key={ar.id}
                  onClick={() => setAspectRatio(ar.id)}
                  disabled={isExporting}
                  className={cn(
                    "flex flex-col items-center gap-1.5 px-3 py-2 rounded-lg border transition-all",
                    aspectRatio === ar.id
                      ? "border-primary bg-primary/10 text-primary"
                      : "border-border hover:border-primary/40 hover:bg-secondary/40 text-muted-foreground hover:text-foreground",
                    isExporting && "opacity-50 pointer-events-none"
                  )}
                >
                  <AspectRatioIcon viewBox={ar.viewBox} />
                  <span className="text-xs font-medium">{ar.label}</span>
                </button>
              ))}
            </div>
          </div>
        </div>

        {/* Export button */}
        <div className="flex items-center gap-3">
          <button
            onClick={handleExport}
            disabled={!selectedFormat || isExporting}
            className="inline-flex items-center gap-2 px-5 py-2.5 bg-primary text-primary-foreground rounded-lg hover:bg-primary/90 transition-colors text-sm font-medium disabled:opacity-50 disabled:pointer-events-none"
          >
            {isExporting ? (
              <>
                <Loader2 className="h-4 w-4 animate-spin" />
                Exporting...
              </>
            ) : (
              <>
                <Download className="h-4 w-4" />
                Export{" "}
                {selectedFormat
                  ? EXPORT_FORMATS.find((f) => f.id === selectedFormat)?.label
                  : ""}
              </>
            )}
          </button>
          {isExporting && (
            <span className="text-xs text-muted-foreground">
              Progress in the sidebar
            </span>
          )}
        </div>

        {/* Result */}
        {result && (
          <div
            className={cn(
              "p-4 rounded-lg border",
              result.success
                ? "bg-green-500/5 border-green-500/30"
                : "bg-destructive/5 border-destructive/30"
            )}
          >
            {result.success ? (
              <div className="space-y-3">
                <div className="flex items-center gap-2">
                  <CheckCircle2 className="h-5 w-5 text-green-500" />
                  <span className="font-medium text-sm">Export ready</span>
                </div>
                <div className="text-xs text-muted-foreground space-y-1">
                  {result.frame_count && (
                    <div>{result.frame_count} frames exported</div>
                  )}
                  {result.size_bytes && (
                    <div>
                      {((result.size_bytes || 0) / 1024 / 1024).toFixed(1)} MB
                    </div>
                  )}
                </div>
                {result.download_url && (
                  <button
                    onClick={async () => {
                      try {
                        // Use fetchAPI-style auth for the direct download endpoint
                        const { createClient } = await import("@supabase/supabase-js");
                        const supabaseUrl = process.env.NEXT_PUBLIC_SUPABASE_URL || "";
                        const supabaseKey = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY || "";
                        const sb = createClient(supabaseUrl, supabaseKey);
                        const { data: sessionData } = await sb.auth.getSession();
                        const token = sessionData?.session?.access_token;

                        const resp = await fetch(`${API_BASE_URL}${result.download_url}`, {
                          headers: token ? { Authorization: `Bearer ${token}` } : {},
                        });
                        if (!resp.ok) throw new Error(`Download failed: ${resp.status}`);
                        const blob = await resp.blob();
                        const url = URL.createObjectURL(blob);
                        const a = document.createElement("a");
                        a.href = url;
                        a.download = result.filename || "export";
                        document.body.appendChild(a);
                        a.click();
                        a.remove();
                        URL.revokeObjectURL(url);
                      } catch (e) {
                        console.error("Download failed:", e);
                      }
                    }}
                    className="inline-flex items-center gap-2 px-4 py-2 bg-green-500/15 text-green-500 rounded-lg hover:bg-green-500/25 transition-colors text-sm font-medium"
                  >
                    <Download className="h-4 w-4" />
                    Download
                    <ExternalLink className="h-3 w-3" />
                  </button>
                )}
              </div>
            ) : (
              <div className="flex items-start gap-2">
                <XCircle className="h-5 w-5 text-destructive shrink-0 mt-0.5" />
                <div>
                  <span className="font-medium text-sm">Export failed</span>
                  <p className="text-xs text-muted-foreground mt-1">
                    {result.error}
                  </p>
                </div>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
