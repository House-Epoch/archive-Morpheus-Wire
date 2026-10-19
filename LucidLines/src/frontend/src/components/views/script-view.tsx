"use client";

import { useState } from "react";
import { FileText, Plus, Sparkles, ChevronRight, Play, Users } from "lucide-react";
import clsx from "clsx";

interface ScriptViewProps {
  projectId: string;
}

// Mock data for demo
const mockScenes = [
  {
    id: "1",
    number: 1,
    heading: "INT. MEMORY BUREAU - NIGHT",
    summary: "Maya infiltrates the Memory Bureau to steal classified memories.",
    status: "written",
    pageCount: 3,
  },
  {
    id: "2",
    number: 2,
    heading: "EXT. CITY STREETS - NIGHT",
    summary: "Maya escapes through the neon-lit streets, pursued by agents.",
    status: "draft",
    pageCount: 2,
  },
];

const mockSceneContent = `INT. MEMORY BUREAU - NIGHT

The sterile corridors of the Memory Bureau gleam under harsh fluorescent lights. MAYA (25, sharp eyes, moves like a shadow) presses against the wall, her breath steady despite the danger.

                    MAYA
          (whispering into earpiece)
          I'm in. Third floor, east wing.

She peers around the corner. Two GUARDS patrol the hallway.

                    CONTROL (V.O.)
          Copy that. You have four minutes
          before the shift change.

Maya checks her wrist device - a sleek memory extractor glowing faint blue.

                    MAYA
          That's all I need.

She waits for the guards to pass, then slips through a door marked "CLASSIFIED - LEVEL 5 ACCESS ONLY."`;

export function ScriptView({ projectId }: ScriptViewProps) {
  const [selectedScene, setSelectedScene] = useState<string | null>("1");
  const [showEmpty, setShowEmpty] = useState(false);

  const scenes = showEmpty ? [] : mockScenes;
  const hasContent = scenes.length > 0;

  return (
    <div className="h-full flex flex-col">
      {/* Header */}
      <div className="p-6 border-b border-border">
        <div className="flex items-center justify-between">
          <div>
            <h1 className="text-2xl font-bold">Script Writing</h1>
            <p className="text-muted-foreground">
              Write your screenplay with AI assistance
            </p>
          </div>
          <div className="flex gap-2">
            <button className="btn btn-secondary">
              <Plus size={16} />
              New Scene
            </button>
            <button className="btn btn-primary">
              <Sparkles size={16} />
              AI Write
            </button>
          </div>
        </div>
      </div>

      {/* Content */}
      <div className="flex-1 overflow-hidden">
        {!hasContent ? (
          <div className="p-6">
            <div className="panel p-12 text-center">
              <div className="w-16 h-16 rounded-full bg-muted flex items-center justify-center mx-auto mb-4">
                <FileText size={32} className="text-muted-foreground" />
              </div>
              <h3 className="text-lg font-medium mb-2">No script content yet</h3>
              <p className="text-muted-foreground mb-6 max-w-md mx-auto">
                Start writing your screenplay. AI can help generate scenes based on
                your narrative outline and world bible.
              </p>
              <div className="flex gap-3 justify-center">
                <button className="btn btn-secondary" onClick={() => setShowEmpty(false)}>
                  <Plus size={16} />
                  Start Writing
                </button>
                <button className="btn btn-primary">
                  <Sparkles size={16} />
                  Generate from Outline
                </button>
              </div>
            </div>
          </div>
        ) : (
          <div className="flex h-full">
            {/* Scene List */}
            <div className="w-72 border-r border-border overflow-auto">
              <div className="p-4">
                <h3 className="text-sm font-semibold text-muted-foreground mb-3">SCENES</h3>
                <div className="space-y-2">
                  {scenes.map((scene) => (
                    <button
                      key={scene.id}
                      onClick={() => setSelectedScene(scene.id)}
                      className={clsx(
                        "w-full text-left p-3 rounded-lg transition-colors",
                        selectedScene === scene.id
                          ? "bg-accent/20 border border-accent"
                          : "hover:bg-muted"
                      )}
                    >
                      <div className="flex items-center justify-between mb-1">
                        <span className="text-xs text-muted-foreground">Scene {scene.number}</span>
                        <span className={clsx(
                          "text-xs px-2 py-0.5 rounded",
                          scene.status === "written" ? "bg-green-500/20 text-green-400" : "bg-yellow-500/20 text-yellow-400"
                        )}>
                          {scene.status}
                        </span>
                      </div>
                      <div className="font-medium text-sm truncate">{scene.heading}</div>
                      <p className="text-xs text-muted-foreground mt-1 line-clamp-2">{scene.summary}</p>
                    </button>
                  ))}
                  <button className="w-full p-3 border border-dashed border-border rounded-lg text-muted-foreground hover:border-accent hover:text-accent transition-colors text-sm">
                    <Plus size={14} className="inline mr-2" />
                    Add Scene
                  </button>
                </div>
              </div>
            </div>

            {/* Script Editor */}
            <div className="flex-1 flex flex-col">
              {/* Editor Toolbar */}
              <div className="p-3 border-b border-border flex items-center gap-2">
                <button className="btn btn-secondary text-sm py-1">
                  <Play size={14} />
                  Preview
                </button>
                <button className="btn btn-secondary text-sm py-1">
                  <Users size={14} />
                  Characters
                </button>
                <div className="flex-1" />
                <button className="btn btn-primary text-sm py-1">
                  <Sparkles size={14} />
                  Continue with AI
                </button>
              </div>

              {/* Editor Content */}
              <div className="flex-1 overflow-auto p-6">
                <div className="max-w-3xl mx-auto">
                  <pre className="font-mono text-sm whitespace-pre-wrap leading-relaxed">
                    {mockSceneContent}
                  </pre>
                  <div className="mt-8 border-t border-dashed border-border pt-4">
                    <button className="text-accent hover:underline text-sm flex items-center gap-1">
                      <Sparkles size={14} />
                      Continue writing with AI...
                    </button>
                  </div>
                </div>
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

