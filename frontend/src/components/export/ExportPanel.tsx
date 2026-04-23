"use client";

import React, { useState } from "react";
import { storiesAPI, actsAPI, scenesAPI, chronographAPI } from "@/lib/api";

interface ExportPanelProps {
  storyId: string;
  storyTitle: string;
}

type ExportFormat = "json" | "markdown" | "docx" | "fountain";

export function ExportPanel({ storyId, storyTitle }: ExportPanelProps) {
  const [isExporting, setIsExporting] = useState(false);
  const [exportFormat, setExportFormat] = useState<ExportFormat>("markdown");
  const [includeOutline, setIncludeOutline] = useState(true);
  const [includeProse, setIncludeProse] = useState(true);
  const [includeMetadata, setIncludeMetadata] = useState(false);
  const [exportMessage, setExportMessage] = useState<string | null>(null);

  const handleExport = async () => {
    setIsExporting(true);
    setExportMessage(null);

    try {
      // Fetch story data
      const story = await storiesAPI.get(storyId) as Record<string, unknown>;
      const actsData = await actsAPI.listByStory(storyId) as Array<{
        id: string;
        act_number: number;
        content: Record<string, unknown>;
      }>;

      // Fetch scenes for each act
      const scenesPromises = actsData.map((act) =>
        scenesAPI.listByAct(act.id) as Promise<Array<{
          scene_number: number;
          location_tag?: string;
          prose?: string;
          characters?: string[];
          purpose?: string;
        }>>
      );
      const scenesData = await Promise.all(scenesPromises);

      let content = "";
      let filename = "";
      let mimeType = "";

      switch (exportFormat) {
        case "json":
          content = generateJSON(story, actsData, scenesData);
          filename = `${sanitizeFilename(storyTitle)}.json`;
          mimeType = "application/json";
          break;

        case "markdown":
          content = generateMarkdown(story, actsData, scenesData);
          filename = `${sanitizeFilename(storyTitle)}.md`;
          mimeType = "text/markdown";
          break;

        case "fountain":
          content = generateFountain(story, actsData, scenesData);
          filename = `${sanitizeFilename(storyTitle)}.fountain`;
          mimeType = "text/plain";
          break;

        case "docx":
          // For DOCX, we'll generate markdown and let the user know
          content = generateMarkdown(story, actsData, scenesData);
          filename = `${sanitizeFilename(storyTitle)}.md`;
          mimeType = "text/markdown";
          setExportMessage(
            "DOCX export is not yet available. Exported as Markdown instead."
          );
          break;
      }

      // Download the file
      downloadFile(content, filename, mimeType);

      if (exportFormat !== "docx") {
        setExportMessage(`Successfully exported ${filename}`);
      }
    } catch (error) {
      console.error("Export failed:", error);
      setExportMessage(`Export failed: ${error}`);
    } finally {
      setIsExporting(false);
    }
  };

  const generateJSON = (
    story: Record<string, unknown>,
    acts: Array<{ id: string; act_number: number; content: Record<string, unknown> }>,
    scenes: Array<Array<{ scene_number: number; prose?: string }>>
  ) => {
    const exportData = {
      story: includeMetadata ? story : { title: story.title, genre: story.genre },
      acts: acts.map((act, i) => ({
        act_number: act.act_number,
        content: includeOutline ? act.content : undefined,
        scenes: includeProse
          ? scenes[i]?.map((scene) => ({
              scene_number: scene.scene_number,
              prose: scene.prose,
            }))
          : undefined,
      })),
      exported_at: new Date().toISOString(),
    };

    return JSON.stringify(exportData, null, 2);
  };

  const generateMarkdown = (
    story: Record<string, unknown>,
    acts: Array<{ act_number: number; content: Record<string, unknown> }>,
    scenes: Array<Array<{
      scene_number: number;
      location_tag?: string;
      prose?: string;
      characters?: string[];
      purpose?: string;
    }>>
  ) => {
    let md = `# ${story.title}\n\n`;

    if (includeMetadata) {
      md += `**Genre:** ${story.genre || "N/A"}\n`;
      md += `**Status:** ${story.status || "draft"}\n\n`;
      md += `---\n\n`;
    }

    acts.forEach((act, actIndex) => {
      const actContent = act.content as { title?: string; summary?: string };
      md += `## Act ${act.act_number}${actContent.title ? `: ${actContent.title}` : ""}\n\n`;

      if (includeOutline && actContent.summary) {
        md += `*${actContent.summary}*\n\n`;
      }

      const actScenes = scenes[actIndex] || [];
      actScenes.forEach((scene) => {
        md += `### Scene ${scene.scene_number}`;
        if (scene.location_tag) {
          md += ` - ${scene.location_tag}`;
        }
        md += "\n\n";

        if (includeOutline && scene.purpose) {
          md += `> **Purpose:** ${scene.purpose}\n\n`;
        }

        if (includeOutline && scene.characters && scene.characters.length > 0) {
          md += `> **Characters:** ${scene.characters.join(", ")}\n\n`;
        }

        if (includeProse && scene.prose) {
          md += scene.prose + "\n\n";
        }

        md += "---\n\n";
      });
    });

    return md;
  };

  const generateFountain = (
    story: Record<string, unknown>,
    acts: Array<{ act_number: number; content: Record<string, unknown> }>,
    scenes: Array<Array<{
      scene_number: number;
      location_tag?: string;
      prose?: string;
      characters?: string[];
    }>>
  ) => {
    let fountain = `Title: ${story.title}\n`;
    fountain += `Author: Morpheus Scripts\n`;
    fountain += `Draft date: ${new Date().toLocaleDateString()}\n\n`;
    fountain += `===\n\n`;

    acts.forEach((act, actIndex) => {
      const actContent = act.content as { title?: string };
      fountain += `# ACT ${act.act_number}${actContent.title ? ` - ${actContent.title.toUpperCase()}` : ""}\n\n`;

      const actScenes = scenes[actIndex] || [];
      actScenes.forEach((scene) => {
        // Scene heading
        const location = scene.location_tag || "UNKNOWN LOCATION";
        fountain += `INT. ${location.toUpperCase()} - DAY\n\n`;

        if (includeProse && scene.prose) {
          // Convert prose to Fountain format (simplified)
          const proseLines = scene.prose.split("\n\n");
          proseLines.forEach((para) => {
            if (para.trim()) {
              fountain += para.trim() + "\n\n";
            }
          });
        }
      });
    });

    return fountain;
  };

  const sanitizeFilename = (name: string) => {
    return name.replace(/[^a-z0-9]/gi, "_").toLowerCase();
  };

  const downloadFile = (content: string, filename: string, mimeType: string) => {
    const blob = new Blob([content], { type: mimeType });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  };

  return (
    <div className="bg-gray-800 rounded-lg p-6 space-y-6">
      <h3 className="text-lg font-semibold text-white">Export Story</h3>

      {/* Format Selection */}
      <div className="space-y-2">
        <label className="block text-sm text-gray-400">Export Format</label>
        <div className="grid grid-cols-2 md:grid-cols-4 gap-2">
          {(["markdown", "json", "fountain", "docx"] as ExportFormat[]).map(
            (format) => (
              <button
                key={format}
                onClick={() => setExportFormat(format)}
                className={`px-4 py-2 rounded text-sm font-medium transition-colors ${
                  exportFormat === format
                    ? "bg-blue-600 text-white"
                    : "bg-gray-700 text-gray-300 hover:bg-gray-600"
                }`}
              >
                {format.toUpperCase()}
              </button>
            )
          )}
        </div>
      </div>

      {/* Options */}
      <div className="space-y-3">
        <label className="block text-sm text-gray-400">Include</label>

        <label className="flex items-center space-x-3 cursor-pointer">
          <input
            type="checkbox"
            checked={includeOutline}
            onChange={(e) => setIncludeOutline(e.target.checked)}
            className="w-4 h-4 rounded border-gray-600 bg-gray-700 text-blue-600 focus:ring-blue-500"
          />
          <span className="text-sm text-gray-300">Outline & Structure</span>
        </label>

        <label className="flex items-center space-x-3 cursor-pointer">
          <input
            type="checkbox"
            checked={includeProse}
            onChange={(e) => setIncludeProse(e.target.checked)}
            className="w-4 h-4 rounded border-gray-600 bg-gray-700 text-blue-600 focus:ring-blue-500"
          />
          <span className="text-sm text-gray-300">Scene Prose</span>
        </label>

        <label className="flex items-center space-x-3 cursor-pointer">
          <input
            type="checkbox"
            checked={includeMetadata}
            onChange={(e) => setIncludeMetadata(e.target.checked)}
            className="w-4 h-4 rounded border-gray-600 bg-gray-700 text-blue-600 focus:ring-blue-500"
          />
          <span className="text-sm text-gray-300">Full Metadata</span>
        </label>
      </div>

      {/* Export Button */}
      <button
        onClick={handleExport}
        disabled={isExporting}
        className={`w-full py-3 rounded-lg font-medium transition-colors ${
          isExporting
            ? "bg-gray-600 text-gray-400 cursor-not-allowed"
            : "bg-blue-600 text-white hover:bg-blue-700"
        }`}
      >
        {isExporting ? (
          <span className="flex items-center justify-center space-x-2">
            <svg
              className="animate-spin h-5 w-5"
              fill="none"
              viewBox="0 0 24 24"
            >
              <circle
                className="opacity-25"
                cx="12"
                cy="12"
                r="10"
                stroke="currentColor"
                strokeWidth="4"
              />
              <path
                className="opacity-75"
                fill="currentColor"
                d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4z"
              />
            </svg>
            <span>Exporting...</span>
          </span>
        ) : (
          `Export as ${exportFormat.toUpperCase()}`
        )}
      </button>

      {/* Status Message */}
      {exportMessage && (
        <div
          className={`p-3 rounded text-sm ${
            exportMessage.includes("failed")
              ? "bg-red-900/50 text-red-300"
              : "bg-green-900/50 text-green-300"
          }`}
        >
          {exportMessage}
        </div>
      )}

      {/* Format Info */}
      <div className="text-xs text-gray-500">
        {exportFormat === "markdown" && (
          <p>Markdown format works with most writing apps and can be converted to other formats.</p>
        )}
        {exportFormat === "json" && (
          <p>JSON includes structured data that can be imported into other systems.</p>
        )}
        {exportFormat === "fountain" && (
          <p>Fountain is a screenplay format compatible with Final Draft, Highland, and other screenplay software.</p>
        )}
        {exportFormat === "docx" && (
          <p>DOCX export is coming soon. For now, export as Markdown and convert using Pandoc or online tools.</p>
        )}
      </div>
    </div>
  );
}

export default ExportPanel;
