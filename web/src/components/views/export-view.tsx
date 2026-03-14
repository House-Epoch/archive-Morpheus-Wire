"use client";

import { useState } from "react";
import { useAppStore } from "@/lib/store";
import { useShallow } from "zustand/react/shallow";
import { fetchAPI } from "@/lib/utils";
import { cn } from "@/lib/utils";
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
} from "lucide-react";

const EXPORT_FORMATS = [
  {
    id: "png_zip",
    label: "PNG (ZIP)",
    description: "Lossless images in a ZIP archive",
    icon: Archive,
    ext: ".zip",
  },
  {
    id: "jpeg_zip",
    label: "JPEG (ZIP)",
    description: "Compressed images in a ZIP archive",
    icon: Archive,
    ext: ".zip",
  },
  {
    id: "webp",
    label: "WebP",
    description: "Animated WebP or single image",
    icon: ImageIcon,
    ext: ".webp",
  },
  {
    id: "pdf",
    label: "PDF",
    description: "All frames in a PDF document",
    icon: FileText,
    ext: ".pdf",
  },
  {
    id: "mp4",
    label: "MP4 Video",
    description: "Stitched video — clips trimmed to frame durations",
    icon: Film,
    ext: ".mp4",
  },
  {
    id: "mp4_zip",
    label: "MP4 Segments (ZIP)",
    description: "Individual trimmed clips as separate files",
    icon: Archive,
    ext: ".zip",
  },
];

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

export function ExportView() {
  const currentProject = useAppStore(s => s.currentProject);
  const productionRunId = useAppStore(s => s.productionRunId);
  const productionFormat = useAppStore(s => s.productionFormat);
  const lucidboardCards = useAppStore(useShallow(s => s.lucidboardCards));

  const [selectedFormat, setSelectedFormat] = useState<string | null>(null);
  const [isExporting, setIsExporting] = useState(false);
  const [result, setResult] = useState<ExportResult | null>(null);

  const generatedCount = lucidboardCards.filter((c) => c.imageUrl).length;
  const hasImages = generatedCount > 0;

  const handleExport = async () => {
    if (!selectedFormat || !currentProject || !productionRunId) return;

    setIsExporting(true);
    setResult(null);

    try {
      const data = await fetchAPI<ExportResult>(
        `/api/projects/${currentProject.id}/export`,
        {
          method: "POST",
          body: JSON.stringify({
            run_id: productionRunId,
            format: selectedFormat,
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

  // No production run — prompt user to produce first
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

  return (
    <div className="flex-1 overflow-auto p-6">
      <div className="max-w-2xl mx-auto space-y-6">
        {/* Header */}
        <div>
          <h2 className="text-lg font-semibold">Export</h2>
          <p className="text-sm text-muted-foreground mt-1">
            Download your {generatedCount} generated {productionFormat || "storyboard"} frames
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
                  isExporting && "opacity-50 pointer-events-none",
                )}
              >
                <div className={cn(
                  "p-2 rounded-lg shrink-0",
                  isSelected ? "bg-primary/20 text-primary" : "bg-secondary text-muted-foreground"
                )}>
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
                Export {selectedFormat ? EXPORT_FORMATS.find(f => f.id === selectedFormat)?.label : ""}
              </>
            )}
          </button>
        </div>

        {/* Result */}
        {result && (
          <div className={cn(
            "p-4 rounded-lg border",
            result.success
              ? "bg-green-500/5 border-green-500/30"
              : "bg-destructive/5 border-destructive/30"
          )}>
            {result.success ? (
              <div className="space-y-3">
                <div className="flex items-center gap-2">
                  <CheckCircle2 className="h-5 w-5 text-green-500" />
                  <span className="font-medium text-sm">Export ready</span>
                </div>
                <div className="text-xs text-muted-foreground space-y-1">
                  <div>{result.frame_count} frames exported</div>
                  <div>{result.filename} ({((result.size_bytes || 0) / 1024 / 1024).toFixed(1)} MB)</div>
                </div>
                {result.download_url && (
                  <a
                    href={result.download_url}
                    download={result.filename}
                    className="inline-flex items-center gap-2 px-4 py-2 bg-green-500/15 text-green-500 rounded-lg hover:bg-green-500/25 transition-colors text-sm font-medium"
                  >
                    <Download className="h-4 w-4" />
                    Download
                    <ExternalLink className="h-3 w-3" />
                  </a>
                )}
              </div>
            ) : (
              <div className="flex items-start gap-2">
                <XCircle className="h-5 w-5 text-destructive shrink-0 mt-0.5" />
                <div>
                  <span className="font-medium text-sm">Export failed</span>
                  <p className="text-xs text-muted-foreground mt-1">{result.error}</p>
                </div>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
