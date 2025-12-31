"use client";

import { useEffect, useState } from "react";
import { useParams } from "next/navigation";
import Link from "next/link";
import { Card, CardHeader, CardTitle, CardContent } from "@/components/ui/Card";
import { Button } from "@/components/ui/Button";
import { storiesAPI, scenesAPI, actsAPI } from "@/lib/api";
import type { Story, Scene, Act } from "@/lib/supabase";

const EXPORT_FORMATS = [
  { id: "markdown", label: "Markdown", icon: "📝", desc: "Plain text with formatting" },
  { id: "docx", label: "Word Document", icon: "📄", desc: "Microsoft Word format" },
  { id: "pdf", label: "PDF", icon: "📕", desc: "Portable Document Format" },
  { id: "epub", label: "EPUB", icon: "📚", desc: "E-book format" },
  { id: "json", label: "JSON", icon: "🔧", desc: "Raw data export" },
];

export default function ExportPage() {
  const params = useParams();
  const storyId = params.id as string;
  const [story, setStory] = useState<Story | null>(null);
  const [scenes, setScenes] = useState<Scene[]>([]);
  const [acts, setActs] = useState<Act[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [selectedFormat, setSelectedFormat] = useState("markdown");
  const [isExporting, setIsExporting] = useState(false);

  useEffect(() => {
    async function loadData() {
      try {
        const [storyData, actsData] = await Promise.all([
          storiesAPI.get(storyId),
          actsAPI.listByStory(storyId).catch(() => [])
        ]);
        setStory(storyData as Story);
        const actsList = actsData as Act[];
        setActs(actsList);

        // Load all scenes
        const allScenes: Scene[] = [];
        for (const act of actsList) {
          const actScenes = await scenesAPI.listByAct(act.id).catch(() => []);
          allScenes.push(...(actScenes as Scene[]));
        }
        setScenes(allScenes.sort((a, b) => a.scene_number - b.scene_number));
      } catch (error) {
        console.error("Failed to load story:", error);
      } finally {
        setIsLoading(false);
      }
    }
    loadData();
  }, [storyId]);

  const handleExport = async () => {
    setIsExporting(true);
    // Simulate export
    await new Promise(resolve => setTimeout(resolve, 1500));

    // Generate markdown content
    const content = generateMarkdown();

    // Download file
    const blob = new Blob([content], { type: "text/markdown" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${story?.title || "story"}.md`;
    a.click();
    URL.revokeObjectURL(url);

    setIsExporting(false);
  };

  const generateMarkdown = () => {
    let md = `# ${story?.title || "Untitled Story"}\n\n`;
    md += `*${story?.genre || ""}* | ${story?.length_tier?.replace("_", " ") || ""}\n\n`;
    md += `---\n\n`;

    if (story?.prompt) {
      md += `## Premise\n\n${story.prompt}\n\n`;
    }

    acts.sort((a, b) => a.act_number - b.act_number).forEach((act) => {
      md += `## Act ${act.act_number}\n\n`;
      const actScenes = scenes.filter(s => s.act_id === act.id);
      actScenes.forEach((scene) => {
        md += `### Scene ${scene.scene_number}\n\n`;
        if (scene.prose_text) {
          md += `${scene.prose_text}\n\n`;
        } else {
          md += `*Scene not yet written*\n\n`;
        }
      });
    });

    return md;
  };

  const totalWords = scenes.reduce((acc, s) => acc + (s.word_count || 0), 0);
  const completedScenes = scenes.filter(s => s.status === "complete").length;

  if (isLoading) {
    return (
      <div className="min-h-screen p-8 flex items-center justify-center">
        <div className="text-[var(--muted)]">Loading...</div>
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
      <div className="max-w-4xl mx-auto">
        {/* Header */}
        <div className="mb-8">
          <Link
            href={`/stories/${storyId}`}
            className="text-sm text-[var(--muted)] hover:text-[var(--foreground)] mb-2 inline-block"
          >
            ← Back to Story
          </Link>
          <h1 className="text-3xl font-bold">Export: {story.title}</h1>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          {/* Format Selection */}
          <Card>
            <CardHeader>
              <CardTitle>Export Format</CardTitle>
            </CardHeader>
            <CardContent className="space-y-2">
              {EXPORT_FORMATS.map((format) => (
                <div
                  key={format.id}
                  onClick={() => setSelectedFormat(format.id)}
                  className={`p-3 rounded-lg border cursor-pointer transition-all flex items-center gap-3 ${
                    selectedFormat === format.id
                      ? "border-[var(--primary)] bg-[var(--primary)]/10"
                      : "border-[var(--border)] hover:border-[var(--primary)]/50"
                  }`}
                >
                  <span className="text-2xl">{format.icon}</span>
                  <div className="flex-1">
                    <div className="font-medium">{format.label}</div>
                    <div className="text-xs text-[var(--muted)]">{format.desc}</div>
                  </div>
                  <span className={selectedFormat === format.id ? "text-[var(--primary)]" : "text-[var(--muted)]"}>
                    {selectedFormat === format.id ? "●" : "○"}
                  </span>
                </div>
              ))}
            </CardContent>
          </Card>

          {/* Preview & Stats */}
          <div className="space-y-6">
            {/* Stats */}
            <Card>
              <CardHeader>
                <CardTitle>Export Summary</CardTitle>
              </CardHeader>
              <CardContent className="space-y-3">
                <div className="flex justify-between text-sm">
                  <span className="text-[var(--muted)]">Total Words</span>
                  <span className="font-mono">{totalWords.toLocaleString()}</span>
                </div>
                <div className="flex justify-between text-sm">
                  <span className="text-[var(--muted)]">Scenes</span>
                  <span className="font-mono">{completedScenes} / {scenes.length}</span>
                </div>
                <div className="flex justify-between text-sm">
                  <span className="text-[var(--muted)]">Acts</span>
                  <span className="font-mono">{acts.length}</span>
                </div>
                <div className="flex justify-between text-sm">
                  <span className="text-[var(--muted)]">Characters</span>
                  <span className="font-mono">{story.active_entities?.length || 0}</span>
                </div>
              </CardContent>
            </Card>

            {/* Preview */}
            <Card>
              <CardHeader>
                <CardTitle>Preview</CardTitle>
              </CardHeader>
              <CardContent>
                <div className="p-4 bg-[var(--background)] rounded border border-[var(--border)] max-h-64 overflow-auto font-mono text-xs">
                  <pre className="whitespace-pre-wrap">{generateMarkdown().slice(0, 500)}...</pre>
                </div>
              </CardContent>
            </Card>

            {/* Export Button */}
            <Button
              className="w-full"
              onClick={handleExport}
              disabled={isExporting || completedScenes === 0}
            >
              {isExporting ? "Exporting..." : `Export as ${EXPORT_FORMATS.find(f => f.id === selectedFormat)?.label}`}
            </Button>

            {completedScenes === 0 && (
              <p className="text-sm text-[var(--muted)] text-center">
                Complete at least one scene before exporting.
              </p>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
